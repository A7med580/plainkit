"""One HTTP shape and one urllib transport, shared by the Supabase and Gemini clients.

Standard library only. Tests pass their own transport function, so no test opens a
socket. Anything that raises a network failure raises NetworkError, and the clients
decide whether that is worth a retry.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional


@dataclass(frozen=True)
class HttpRequest:
    method: str
    url: str
    headers: Mapping[str, str] = field(default_factory=dict)
    body: Optional[bytes] = None
    timeout: float = 15.0


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str] = field(default_factory=dict)
    body: bytes = b""

    def json(self) -> Any:
        """Decode the body as JSON. Empty body returns None."""
        if not self.body:
            return None
        return json.loads(self.body.decode("utf-8"))

    def header(self, name: str) -> Optional[str]:
        return self.headers.get(name.lower())


class NetworkError(Exception):
    """The request never produced a response: DNS, TLS, timeout, connection reset."""


Transport = Callable[[HttpRequest], HttpResponse]


def urllib_transport(request: HttpRequest) -> HttpResponse:
    """Default transport: one request, one response, no retries of its own."""
    body = request.body
    http_request = urllib.request.Request(
        request.url, data=body, method=request.method, headers=dict(request.headers)
    )
    try:
        with urllib.request.urlopen(http_request, timeout=request.timeout) as response:
            headers = {key.lower(): value for key, value in response.headers.items()}
            return HttpResponse(status=response.status, headers=headers, body=response.read())
    except urllib.error.HTTPError as error:
        headers = {key.lower(): value for key, value in (error.headers or {}).items()}
        return HttpResponse(status=error.code, headers=headers, body=error.read() or b"")
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise NetworkError(str(error)) from error
