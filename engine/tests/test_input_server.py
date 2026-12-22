"""
Tests of the input server. Each test starts it in this process, on a free port and a data/input/ of its own
with the folder sales/, and calls it over HTTP as whoever uploads a file would.
"""

import base64
import json
import socket
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import input_server

USERS = {"jd": "secret", "phone": "other"}
CONTENT = b"PK\x03\x04" + bytes(range(256))
# The two ways in: POST adds a file, PUT replaces the one with its name
METHODS = ["POST", "PUT"]


class Client:
    def __init__(self, port: int) -> None:
        self.port = port

    def upload(self, path: str, body: bytes = CONTENT, user: str | None = "jd",
               password: str = "secret", method: str = "POST") -> tuple[int, dict]:
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=body, method=method)
        if user is not None:
            request.add_header("Authorization", basic(user, password))
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())


def basic(user: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


@pytest.fixture
def client(tmp_path) -> Client:
    (tmp_path / "sales").mkdir()
    server = input_server.make_server(tmp_path, USERS, host="127.0.0.1", port=0)
    # A short poll interval, so shutdown() doesn't wait half a second per test
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield Client(server.server_address[1])
    server.shutdown()
    server.server_close()


def files(root: Path) -> dict[str, bytes]:
    """Every file under root, the ones being written included, by path relative to it."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_keeps_an_uploaded_file_with_its_name(client, tmp_path):
    """
    Checks: a file is kept, byte for byte, in the folder and with the name of its URL, and the answer (201)
    says where. Nothing is left in .incoming/, where it was written.

    If it fails: the jobs wouldn't find the files uploaded, or would read them altered.
    """
    assert client.upload("/input/sales/march.xlsx") == (201, {"file": "input/sales/march.xlsx", "replaced": False})
    assert files(tmp_path) == {"sales/march.xlsx": CONTENT}


def test_put_replaces_a_pending_file_with_the_same_name(client, tmp_path):
    """
    Checks: a PUT with the name of a file still pending replaces it, without a suffix, and the answer (200)
    says so. Nothing is left in .incoming/.

    If it fails: a file read with `path` on every run would keep its first version, or pile up copies.
    """
    client.upload("/input/sales/march.xlsx", b"old")

    answer = client.upload("/input/sales/march.xlsx", b"new", method="PUT")

    assert answer == (200, {"file": "input/sales/march.xlsx", "replaced": True})
    assert files(tmp_path) == {"sales/march.xlsx": b"new"}


def test_put_keeps_a_file_that_is_not_there_yet(client, tmp_path):
    """
    Checks: a PUT with a name that isn't in the folder keeps the file as a POST would (201).

    If it fails: the first upload of a file that is then always replaced would fail.
    """
    assert client.upload("/input/sales/march.xlsx", method="PUT") == (
        201, {"file": "input/sales/march.xlsx", "replaced": False})
    assert files(tmp_path) == {"sales/march.xlsx": CONTENT}


def test_put_replaces_only_the_file_with_its_name(client, tmp_path):
    """
    Checks: a PUT leaves the other files of the folder, and the copies with a suffix, as they were.

    If it fails: replacing one file would touch others that the jobs haven't read.
    """
    for body in (b"0", b"1"):
        client.upload("/input/sales/march.xlsx", body)
    client.upload("/input/sales/april.xlsx", b"a")

    client.upload("/input/sales/march.xlsx", b"new", method="PUT")

    assert files(tmp_path) == {"sales/march.xlsx": b"new", "sales/march_2.xlsx": b"1", "sales/april.xlsx": b"a"}


def test_keeps_one_whole_file_when_put_at_once(client, tmp_path):
    """
    Checks: twenty PUTs at the same time with the same name leave one file, whole, which is one of them.

    If it fails: two uploads at once could mix their bytes, or leave copies with a suffix.
    """
    bodies = [str(i).encode() * 1000 for i in range(20)]
    with ThreadPoolExecutor(20) as pool:
        answers = list(pool.map(lambda b: client.upload("/input/sales/a.csv", b, method="PUT")[0], bodies))

    assert sorted(answers) == [200] * 19 + [201]
    assert list(files(tmp_path)) == ["sales/a.csv"]
    assert files(tmp_path)["sales/a.csv"] in bodies


def test_takes_names_with_spaces_and_accents(client, tmp_path):
    """
    Checks: a name with spaces and accents, escaped in the URL as curl and browsers do, is kept as it is.

    If it fails: files named by people would be rejected, or get unreadable names.
    """
    assert client.upload("/input/sales/mi%20a%C3%B1o.xlsx")[0] == 201
    assert list(files(tmp_path)) == ["sales/mi año.xlsx"]


def test_does_not_replace_a_pending_file_with_the_same_name(client, tmp_path):
    """
    Checks: a second file with the name of one still pending gets the suffix _2, and a third _3, and the
    answers say so.

    If it fails: an upload would replace a file that no job has read yet.
    """
    names = [client.upload("/input/sales/march.xlsx", str(i).encode())[1]["file"] for i in range(3)]

    assert names == ["input/sales/march.xlsx", "input/sales/march_2.xlsx", "input/sales/march_3.xlsx"]
    assert files(tmp_path) == {"sales/march.xlsx": b"0", "sales/march_2.xlsx": b"1", "sales/march_3.xlsx": b"2"}


def test_keeps_every_file_uploaded_at_once(client, tmp_path):
    """
    Checks: twenty files uploaded at the same time with the same name are all kept.

    If it fails: two uploads at once could get the same name, and one of them be lost.
    """
    with ThreadPoolExecutor(20) as pool:
        answers = list(pool.map(lambda i: client.upload("/input/sales/a.csv", str(i).encode())[0], range(20)))

    assert answers == [201] * 20
    assert sorted(files(tmp_path).values(), key=int) == [str(i).encode() for i in range(20)]


@pytest.mark.parametrize(
    "credentials",
    [
        pytest.param({"user": None}, id="no credentials"),
        pytest.param({"password": "wrong"}, id="wrong password"),
        pytest.param({"user": "phone", "password": "secret"}, id="password of another user"),
        pytest.param({"user": "nobody"}, id="unknown user"),
    ],
)
@pytest.mark.parametrize("method", METHODS)
def test_rejects_a_file_without_a_user_and_its_password(client, tmp_path, method, credentials):
    """
    Checks: an upload without credentials, or with ones that aren't a user of INPUT_USERS and its password
    (the test id says which), is answered 401, and nothing is kept.

    If it fails: anyone who can reach the port could put files where the jobs read them.
    """
    assert client.upload("/input/sales/march.xlsx", method=method, **credentials)[0] == 401
    assert files(tmp_path) == {}


def test_every_user_uploads_with_its_own_password(client):
    """
    Checks: each user of INPUT_USERS uploads with its own password.

    If it fails: only one of the users configured would work.
    """
    assert client.upload("/input/sales/a.csv", user="jd", password="secret")[0] == 201
    assert client.upload("/input/sales/b.csv", user="phone", password="other")[0] == 201


@pytest.mark.parametrize("method", METHODS)
def test_rejects_a_folder_that_does_not_exist(client, tmp_path, method):
    """
    Checks: a file for a folder that isn't in data/input/ is answered 404, and the folder isn't created.

    If it fails: a mistyped folder would keep a file that no job reads, and whoever uploaded it would think
    it was on its way.
    """
    assert client.upload("/input/saels/march.xlsx", method=method)[0] == 404
    assert not (tmp_path / "saels").exists()


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/input/sales/..", 400),
        ("/input/../march.xlsx", 400),
        ("/input/%2e%2e/march.xlsx", 400),
        ("/input/sales/..%2Fmarch.xlsx", 400),
        ("/input/sales/..%5Cmarch.xlsx", 400),
        ("/input/.incoming/march.xlsx", 400),
        ("/input/sales/.march.xlsx", 400),
        ("/input/sales/a%0Ab.xlsx", 400),
        ("/input/sales/" + "a" * 201, 400),
        ("/input/sales/", 400),
        ("/input/sales", 404),
        ("/input/sales/done/march.xlsx", 404),
        ("/other/sales/march.xlsx", 404),
        ("/", 404),
    ],
)
@pytest.mark.parametrize("method", METHODS)
def test_rejects_anything_but_a_file_of_a_folder(client, tmp_path, method, path, expected):
    """
    Checks: a path that leaves the folder (also escaped), a hidden or unusable name, or a URL that isn't
    /input/<folder>/<file> (the test id says which) is rejected, and nothing is kept.

    If it fails: an upload could write outside data/input/, or where no job would read it.
    """
    assert client.upload(path, method=method)[0] == expected
    assert files(tmp_path) == {}


@pytest.mark.parametrize("method", METHODS)
def test_rejects_an_empty_file(client, tmp_path, method):
    """
    Checks: a file without content is answered 400, and nothing is kept.

    If it fails: a wrong path in curl, which sends nothing, would leave a file that makes its job fail.
    """
    assert client.upload("/input/sales/march.xlsx", b"", method=method)[0] == 400
    assert files(tmp_path) == {}


@pytest.mark.parametrize("method", METHODS)
def test_rejects_a_file_larger_than_the_limit(client, tmp_path, method, monkeypatch):
    """
    Checks: a file larger than MAX_FILE_BYTES is answered 413, and nothing is kept. One of exactly the
    limit is kept.

    If it fails: a mistake could fill the disk of the machine.
    """
    monkeypatch.setattr(input_server, "MAX_FILE_BYTES", len(CONTENT))

    assert client.upload("/input/sales/a.xlsx", CONTENT + b"x", method=method)[0] == 413
    assert files(tmp_path) == {}
    assert client.upload("/input/sales/a.xlsx", CONTENT, method=method)[0] == 201


def cut_off(client, method: str, path: str) -> bytes:
    """Sends an upload that ends before everything it announced, and returns the answer."""
    with socket.create_connection(("127.0.0.1", client.port)) as connection:
        connection.sendall(
            f"{method} {path} HTTP/1.1\r\nAuthorization: {basic('jd', 'secret')}\r\n"
            "Content-Length: 100\r\n\r\nonly this".encode()
        )
        connection.shutdown(socket.SHUT_WR)
        return connection.makefile("rb").read()


@pytest.mark.parametrize("method", METHODS)
def test_does_not_keep_an_upload_that_is_cut_off(client, tmp_path, method):
    """
    Checks: a connection that ends before sending everything it announced is answered 400, and nothing is
    kept.

    If it fails: half a file would be left for a job to read, as if it were the whole one.
    """
    answer = cut_off(client, method, "/input/sales/a.csv")

    assert b" 400 " in answer.splitlines()[0]
    assert files(tmp_path) == {}


def test_a_put_that_is_cut_off_leaves_the_file_it_would_replace(client, tmp_path):
    """
    Checks: a PUT cut off before the end is answered 400, and the file with its name stays as it was.

    If it fails: a failed upload would leave the job without its file, or with half of the new one.
    """
    client.upload("/input/sales/a.csv", b"old")

    answer = cut_off(client, "PUT", "/input/sales/a.csv")

    assert b" 400 " in answer.splitlines()[0]
    assert files(tmp_path) == {"sales/a.csv": b"old"}


def test_only_takes_files_in(client, tmp_path):
    """
    Checks: GET and DELETE of a file that is there are errors, and the file stays.

    If it fails: whoever can upload could also read or delete what others left.
    """
    client.upload("/input/sales/march.xlsx")

    for method in ("GET", "DELETE"):
        request = urllib.request.Request(
            f"http://127.0.0.1:{client.port}/input/sales/march.xlsx", method=method,
            headers={"Authorization": basic("jd", "secret")},
        )
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request)
        assert error.value.code == 501
    assert list(files(tmp_path)) == ["sales/march.xlsx"]


def test_reads_the_users_of_input_users():
    """
    Checks: INPUT_USERS is read as name:password pairs separated by commas, spaces around them ignored, and
    a password may contain a colon (only the first one separates).

    If it fails: users written as the README says couldn't upload.
    """
    assert input_server.parse_users("jd:secret, phone:a:b") == {"jd": "secret", "phone": "a:b"}


@pytest.mark.parametrize("value", ["", "jd", "jd:", ":secret", "jd:secret,", "jd:a,jd:b"])
def test_wrong_users_stop_the_server(value):
    """
    Checks: an empty INPUT_USERS, a user without password or name, a trailing comma or a repeated user (the
    test id says which) fails with an error, so the server doesn't start.

    If it fails: the server would start with no users, or with one whose password is empty.
    """
    with pytest.raises(ValueError, match="INPUT_USERS"):
        input_server.parse_users(value)
