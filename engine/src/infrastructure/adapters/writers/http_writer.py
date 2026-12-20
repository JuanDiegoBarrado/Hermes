import base64
import urllib.request

from application.ports.writer import Writer


class HttpWriter(Writer):
    """Sends the bytes as the body of a request. Options: `url`, `method` (POST), `headers` (optional) and
    `basic_auth` (optional): "<user>:<password>", which is sent as the header Authorization: Basic."""

    def __init__(
        self, url: str, method: str = "POST", headers: dict[str, str] | None = None, basic_auth: str | None = None
    ) -> None:
        self._url = url
        self._method = method
        self._headers = dict(headers or {})
        if basic_auth is not None:
            if ":" not in basic_auth:
                raise ValueError("basic_auth must be '<user>:<password>'")
            self._headers["Authorization"] = "Basic " + base64.b64encode(basic_auth.encode("utf-8")).decode("ascii")

    def write(self, content: bytes) -> None:
        request = urllib.request.Request(self._url, data=content, headers=self._headers, method=self._method)
        with urllib.request.urlopen(request):
            pass
