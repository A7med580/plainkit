"""A small Supabase REST wrapper for the tables these projects share.

It talks to PostgREST over plain HTTPS with the standard library, so it works on a
free CI runner, a laptop, or a Supabase edge function's Python runtime without
extra packages. Pass a ``transport`` in tests and nothing touches the network.

Environment variable names are the ones a Supabase project and CI already use:
``SUPABASE_URL`` and ``SUPABASE_SERVICE_KEY``.
"""
from __future__ import annotations

import json
import os
from typing import Any, Iterable, Iterator, Mapping, Optional, Sequence, TypedDict
from urllib.parse import urlencode

from ._http import HttpRequest, HttpResponse, NetworkError, Transport, urllib_transport

Row = dict[str, Any]
# (column, PostgREST operator, value), such as ("score", "gte", 80)
Filter = tuple[str, str, Any]

GENERATED_LEADS = "generated_leads"
CONTACT_SUBMISSIONS = "contact_submissions"
EVENTS = "events"


class LeadRow(TypedDict, total=False):
    """Row shape of ``generated_leads``. Edit the fields to match your columns."""

    id: str
    name: str
    website: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    city: Optional[str]
    sector: Optional[str]
    score: Optional[int]
    status: Optional[str]
    created_at: str


class ContactSubmissionRow(TypedDict, total=False):
    """Row shape of ``contact_submissions``, the public contact form."""

    id: str
    name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    message: Optional[str]
    created_at: str


class EventRow(TypedDict, total=False):
    """Row shape of ``events``, the site's own analytics rows."""

    id: str
    name: Optional[str]
    path: Optional[str]
    created_at: str


class SupabaseError(Exception):
    """A request reached Supabase and came back with an error status."""

    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        code: Optional[str] = None,
        details: Optional[str] = None,
        hint: Optional[str] = None,
        table: Optional[str] = None,
    ) -> None:
        self.status = status
        self.code = code
        self.details = details
        self.hint = hint
        self.table = table
        parts = [message]
        if status is not None:
            parts.append(f"(HTTP {status})")
        if code:
            parts.append(f"[{code}]")
        if hint:
            parts.append(f"hint: {hint}")
        super().__init__(" ".join(parts))


class SupabaseClient:
    """Minimal PostgREST client: select, page through, insert, update, delete, count.

    ``key`` may be the anon key or the service key. The service key bypasses row
    level security, so keep it on the server side only.
    """

    def __init__(
        self,
        url: str,
        key: str,
        *,
        transport: Transport = urllib_transport,
        timeout: float = 15.0,
        page_size: int = 500,
    ) -> None:
        if not url or not key:
            raise ValueError("SupabaseClient needs both a project URL and an API key")
        if page_size < 1:
            raise ValueError("page_size must be at least 1")
        self.url = url.rstrip("/")
        self.key = key
        self.timeout = timeout
        self.page_size = page_size
        self._transport = transport

    @classmethod
    def from_env(
        cls,
        *,
        url_var: str = "SUPABASE_URL",
        key_var: str = "SUPABASE_SERVICE_KEY",
        **kwargs: Any,
    ) -> "SupabaseClient":
        url = os.environ.get(url_var)
        key = os.environ.get(key_var)
        if not url or not key:
            raise RuntimeError(
                f"set {url_var} and {key_var} before calling from_env()"
            )
        return cls(url, key, **kwargs)

    # -- reads ---------------------------------------------------------

    def select(
        self,
        table: str,
        *,
        columns: str = "*",
        equals: Optional[Mapping[str, Any]] = None,
        filters: Sequence[Filter] = (),
        order: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> list[Row]:
        """One page of rows. ``order`` is PostgREST syntax, such as 'created_at.desc'."""
        params: dict[str, Any] = {"select": columns}
        _apply_filters(params, equals, filters)
        if order:
            params["order"] = order
        if limit is not None:
            params["limit"] = limit
        if offset:
            params["offset"] = offset
        response = self._request("GET", table, params=params)
        return _rows(response, table)

    def select_all(
        self,
        table: str,
        *,
        columns: str = "*",
        equals: Optional[Mapping[str, Any]] = None,
        filters: Sequence[Filter] = (),
        order: Optional[str] = None,
        page_size: Optional[int] = None,
    ) -> Iterator[Row]:
        """Every matching row, fetched a page at a time and yielded as it arrives."""
        size = page_size or self.page_size
        offset = 0
        while True:
            page = self.select(
                table,
                columns=columns,
                equals=equals,
                filters=filters,
                order=order,
                limit=size,
                offset=offset,
            )
            yield from page
            if len(page) < size:
                return
            offset += len(page)

    def count(
        self,
        table: str,
        *,
        equals: Optional[Mapping[str, Any]] = None,
        filters: Sequence[Filter] = (),
    ) -> int:
        """Exact row count without downloading the rows."""
        params: dict[str, Any] = {"select": "id"}
        _apply_filters(params, equals, filters)
        response = self._request(
            "HEAD", table, params=params, extra_headers={"Prefer": "count=exact"}
        )
        content_range = response.header("content-range") or ""
        _, _, total = content_range.partition("/")
        if not total or total == "*":
            raise SupabaseError(
                "Supabase did not return an exact count; check that the table has an id column",
                status=response.status,
                table=table,
            )
        return int(total)

    # -- writes --------------------------------------------------------

    def insert(self, table: str, rows: Mapping[str, Any] | Sequence[Mapping[str, Any]]) -> list[Row]:
        """Insert one row or a list of rows and return what was written."""
        payload = [rows] if isinstance(rows, Mapping) else list(rows)
        if not payload:
            return []
        response = self._request(
            "POST",
            table,
            body=payload,
            extra_headers={"Prefer": "return=representation"},
        )
        return _rows(response, table)

    def update(
        self,
        table: str,
        values: Mapping[str, Any],
        *,
        equals: Mapping[str, Any],
        filters: Sequence[Filter] = (),
    ) -> list[Row]:
        """Update matching rows. Refuses to run without a filter, so it cannot rewrite a table."""
        if not values:
            raise ValueError("update needs at least one column to change")
        params: dict[str, Any] = {}
        _apply_filters(params, equals, filters)
        if not params:
            raise ValueError(
                "update needs a filter (equals=...); updating every row is almost never what you want"
            )
        response = self._request(
            "PATCH",
            table,
            params=params,
            body=dict(values),
            extra_headers={"Prefer": "return=representation"},
        )
        return _rows(response, table)

    def delete(
        self,
        table: str,
        *,
        equals: Mapping[str, Any],
        filters: Sequence[Filter] = (),
    ) -> list[Row]:
        """Delete matching rows. Refuses to run without a filter."""
        params: dict[str, Any] = {}
        _apply_filters(params, equals, filters)
        if not params:
            raise ValueError(
                "delete needs a filter (equals=...); deleting a whole table by accident is not recoverable"
            )
        response = self._request(
            "DELETE", table, params=params, extra_headers={"Prefer": "return=representation"}
        )
        return _rows(response, table)

    # -- plumbing ------------------------------------------------------

    def _request(
        self,
        method: str,
        table: str,
        *,
        params: Optional[Mapping[str, Any]] = None,
        body: Any = None,
        extra_headers: Optional[Mapping[str, str]] = None,
    ) -> HttpResponse:
        url = f"{self.url}/rest/v1/{table}"
        if params:
            url += "?" + urlencode({key: value for key, value in params.items()})
        headers = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
            "Accept": "application/json",
        }
        data: Optional[bytes] = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        if extra_headers:
            headers.update(extra_headers)
        try:
            response = self._transport(
                HttpRequest(method=method, url=url, headers=headers, body=data, timeout=self.timeout)
            )
        except NetworkError as error:
            raise SupabaseError(f"could not reach Supabase for {table}: {error}", table=table) from error
        if response.status >= 300:
            raise _error_from(response, table)
        return response


def _apply_filters(
    params: dict[str, Any],
    equals: Optional[Mapping[str, Any]],
    filters: Sequence[Filter],
) -> None:
    for column, value in (equals or {}).items():
        params[column] = f"eq.{_literal(value)}"
    for column, operator, value in filters:
        params[column] = f"{operator}.{_literal(value)}"


def _literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _rows(response: HttpResponse, table: str) -> list[Row]:
    payload = response.json()
    if payload is None:
        return []
    if not isinstance(payload, list):
        raise SupabaseError(f"unexpected response shape from {table}: {type(payload).__name__}", table=table)
    return payload


def _error_from(response: HttpResponse, table: str) -> SupabaseError:
    message = f"Supabase rejected the request to {table}"
    code = None
    details = None
    hint = None
    try:
        payload = response.json() or {}
    except ValueError:
        payload = {}
    if isinstance(payload, dict):
        message = payload.get("message") or message
        code = payload.get("code")
        details = payload.get("details")
        hint = payload.get("hint")
    return SupabaseError(
        str(message), status=response.status, code=code, details=details, hint=hint, table=table
    )
