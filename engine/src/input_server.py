"""The way in for files: a small HTTP server that leaves what is uploaded in data/input/ of the workspace,
where the jobs whose origin is the system `input` read it.

    POST /input/<folder>/<file>   the body is the file, of any format. HTTP Basic auth, with a user of INPUT_USERS
                                  201 {"file": "input/<folder>/<file>", "replaced": false}
    PUT  /input/<folder>/<file>   the same, but it replaces a file with that name if there is one
                                  201 as POST if there wasn't; 200 {"file": ..., "replaced": true} if there was

    curl -u jd:secret --data-binary @march.xlsx http://localhost:9001/input/sales/march.xlsx
    curl -u jd:secret -T finanzas.xlsx http://localhost:9001/input/finanzas/finanzas.xlsx

- It only takes files in: it doesn't list, send or delete them.
- The folder must exist: whoever runs Hermes creates one per job, so a mistyped name is an error instead of a
  file that no job reads.
- The file keeps its name, which the jobs can use ({name}). If one with that name is still pending, a POST
  adds the new one with a suffix (`_2`, `_3`...), and the jobs read both; a PUT replaces it, for a file that a
  job reads with `path` on every run and that is uploaded again with the same name.
- A file is written in .incoming/ and renamed into its folder when it is complete, so a job never reads half a
  file. An upload that is cut off is not kept, and the file it would have replaced stays as it was.
- A file has to have something, and at most MAX_FILE_BYTES. Nothing else of it is checked here.
- INPUT_USERS is `name:password,name:password...`. A password can't contain a comma, and the name only shows in
  the log.

It is optional, and runs on its own: it shares nothing with the rest of Hermes but the folder. Python's standard
library only.
"""

import base64
import binascii
import hmac
import json
import logging
import os
import signal
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

PORT = 9001
MAX_FILE_BYTES = 50 * 1024 * 1024
# In bytes. File systems take 255, and a processed file gets its time added to the name
MAX_NAME_BYTES = 200
INCOMING = ".incoming"

logger = logging.getLogger("hermes-input")


def parse_users(value: str) -> dict[str, str]:
    """The users of INPUT_USERS (`name:password,...`), as {name: password}."""
    users = {}
    for entry in (part.strip() for part in value.split(",")):
        name, _, password = entry.partition(":")
        if not name or not password:
            raise ValueError("INPUT_USERS must be name:password pairs separated by commas")
        if name in users:
            raise ValueError(f"INPUT_USERS repeats the user {name!r}")
        users[name] = password
    return users


def is_plain_name(name: str) -> bool:
    """Whether `name` can be that of a folder or file: one that isn't hidden, nor a path to somewhere else."""
    return (
        name.isprintable()
        and not name.startswith(".")
        and "/" not in name
        and "\\" not in name
        and 0 < len(name.encode("utf-8", "surrogatepass")) <= MAX_NAME_BYTES
    )


class InputFolder:
    """data/input/, where each job has its folder."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._incoming = root / INCOMING
        self._incoming.mkdir(exist_ok=True)
        # Choosing a free name and renaming into it must not interleave between two requests
        self._naming = threading.Lock()

    def has(self, folder: str) -> bool:
        return (self._root / folder).is_dir()

    def keep(self, folder: str, name: str, content: bytes, replace: bool = False) -> tuple[str, bool]:
        """Keeps a file in `folder`, and returns the name it got and whether it replaced one. With `replace`, a
        file with that name is replaced; without it, the new one gets a free name."""
        partial = self._incoming / f"{uuid.uuid4().hex}.part"
        try:
            with open(partial, "wb") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            with self._naming:
                target, copy = self._root / folder / name, 1
                replaced = replace and target.exists()
                while not replace and target.exists():
                    copy += 1
                    target = target.with_name(f"{Path(name).stem}_{copy}{Path(name).suffix}")
                # One step, also over an existing file: a job finds the old file or the new one, never none or half
                os.replace(partial, target)
        finally:
            partial.unlink(missing_ok=True)
        return target.name, replaced


def make_handler(files: InputFolder, users: dict[str, str]) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "hermes-input"
        # Seconds without receiving anything before a connection is dropped
        timeout = 60

        def do_POST(self) -> None:
            self._upload(replace=False)

        def do_PUT(self) -> None:
            self._upload(replace=True)

        def _upload(self, replace: bool) -> None:
            user = self._authenticated_user()
            if user is None:
                return self._reply(401, {"error": "wrong user or password"},
                                   {"WWW-Authenticate": 'Basic realm="hermes-input"'})
            # Split before decoding, so a %2F doesn't count as a separator
            parts = [unquote(part) for part in urlsplit(self.path).path.split("/")[1:]]
            if len(parts) != 3 or parts[0] != "input":
                return self._reply(404, {"error": "not found: upload files with POST or PUT "
                                                  "/input/<folder>/<file>"})
            _, folder, name = parts
            if not is_plain_name(folder) or not is_plain_name(name):
                return self._reply(400, {"error": "the folder and the file must be plain names"})
            if not files.has(folder):
                return self._reply(404, {"error": f"there is no folder {folder!r} in data/input/"})
            length = self.headers.get("Content-Length")
            if length is None or not length.isdigit():
                return self._reply(411, {"error": "Content-Length is required"})
            if int(length) > MAX_FILE_BYTES:
                return self._reply(413, {"error": f"the file is larger than {MAX_FILE_BYTES} bytes"})
            content = self.rfile.read(int(length))
            if len(content) < int(length):
                return self._reply(400, {"error": "the upload was cut off"})
            if not content:
                return self._reply(400, {"error": "the file is empty"})
            kept, replaced = files.keep(folder, name, content, replace)
            path = f"input/{folder}/{kept}"
            logger.info("%s %s %s (%d bytes)", user, "replaced" if replaced else "uploaded", path, len(content))
            self._reply(200 if replaced else 201, {"file": path, "replaced": replaced})

        def _authenticated_user(self) -> str | None:
            scheme, _, credentials = (self.headers.get("Authorization") or "").partition(" ")
            if scheme.lower() != "basic":
                return None
            try:
                name, _, password = base64.b64decode(credentials, validate=True).decode("utf-8").partition(":")
            except (binascii.Error, UnicodeDecodeError):
                return None
            expected = users.get(name)
            # Compared in constant time, so the time of an answer gives no hint of the password
            if expected is None or not hmac.compare_digest(password.encode(), expected.encode()):
                return None
            return name

        def _reply(self, status: int, body: dict, headers: dict | None = None) -> None:
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args) -> None:
            logger.info("%s %s", self.address_string(), format % args)

    return Handler


def make_server(root: Path, users: dict[str, str], host: str = "0.0.0.0", port: int = PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(InputFolder(root), users))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", stream=sys.stdout)
    users = parse_users(os.environ.get("INPUT_USERS", ""))
    server = make_server(Path(os.environ["INPUT_DIR"]), users)
    # It is the container's main process: without this, docker stop would wait 10 s and kill it
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    logger.info("Listening on port %d with %d users", PORT, len(users))
    server.serve_forever()


if __name__ == "__main__":
    main()
