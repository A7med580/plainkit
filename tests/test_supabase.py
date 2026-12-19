import json
import unittest
from urllib.parse import parse_qs, urlparse

from plainkit._http import HttpResponse, NetworkError
from plainkit.supabase import SupabaseClient, SupabaseError


class FakeTransport:
    """Records every request and answers with queued responses."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def ok(payload, headers=None):
    return HttpResponse(status=200, headers=headers or {}, body=json.dumps(payload).encode())


class SelectTests(unittest.TestCase):
    def test_builds_the_query_and_sends_the_key(self):
        transport = FakeTransport(ok([{"id": "1"}]))
        client = SupabaseClient("https://project.supabase.co/", "secret", transport=transport)
        rows = client.select(
            "generated_leads",
            columns="id,city",
            equals={"city": "Alexandria"},
            order="created_at.desc",
            limit=10,
            offset=20,
        )
        self.assertEqual(rows, [{"id": "1"}])
        request = transport.requests[0]
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.headers["apikey"], "secret")
        self.assertEqual(request.headers["Authorization"], "Bearer secret")
        url = urlparse(request.url)
        self.assertEqual(url.path, "/rest/v1/generated_leads")
        self.assertEqual(
            parse_qs(url.query),
            {"select": ["id,city"], "city": ["eq.Alexandria"], "order": ["created_at.desc"], "limit": ["10"], "offset": ["20"]},
        )

    def test_operators_beyond_equality(self):
        transport = FakeTransport(ok([]))
        client = SupabaseClient("https://project.supabase.co", "secret", transport=transport)
        client.select("generated_leads", filters=[("score", "gte", 80), ("status", "is", "null")])
        query = parse_qs(urlparse(transport.requests[0].url).query)
        self.assertEqual(query["score"], ["gte.80"])
        self.assertEqual(query["status"], ["is.null"])

    def test_select_all_pages_until_a_short_page(self):
        transport = FakeTransport(
            ok([{"id": "1"}, {"id": "2"}]),
            ok([{"id": "3"}, {"id": "4"}]),
            ok([{"id": "5"}]),
        )
        client = SupabaseClient("https://project.supabase.co", "secret", transport=transport)
        rows = list(client.select_all("generated_leads", page_size=2, order="id.asc"))
        self.assertEqual([row["id"] for row in rows], ["1", "2", "3", "4", "5"])
        offsets = [parse_qs(urlparse(r.url).query).get("offset", ["0"])[0] for r in transport.requests]
        self.assertEqual(offsets, ["0", "2", "4"])

    def test_count_reads_the_content_range(self):
        transport = FakeTransport(HttpResponse(status=200, headers={"content-range": "0-0/42"}, body=b""))
        client = SupabaseClient("https://project.supabase.co", "secret", transport=transport)
        self.assertEqual(client.count("generated_leads", equals={"status": "new"}), 42)
        self.assertEqual(transport.requests[0].method, "HEAD")
        self.assertEqual(transport.requests[0].headers["Prefer"], "count=exact")


class WriteTests(unittest.TestCase):
    def test_insert_posts_json_and_returns_the_rows(self):
        transport = FakeTransport(ok([{"id": "9", "name": "Alpha"}]))
        client = SupabaseClient("https://project.supabase.co", "secret", transport=transport)
        written = client.insert("generated_leads", [{"name": "Alpha"}])
        self.assertEqual(written, [{"id": "9", "name": "Alpha"}])
        request = transport.requests[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(json.loads(request.body), [{"name": "Alpha"}])
        self.assertEqual(request.headers["Prefer"], "return=representation")

    def test_update_needs_a_filter(self):
        client = SupabaseClient("https://project.supabase.co", "secret", transport=FakeTransport())
        with self.assertRaises(ValueError):
            client.update("generated_leads", {"status": "contacted"}, equals={})

    def test_update_sends_the_patch(self):
        transport = FakeTransport(ok([{"id": "1", "status": "contacted"}]))
        client = SupabaseClient("https://project.supabase.co", "secret", transport=transport)
        client.update("generated_leads", {"status": "contacted"}, equals={"id": "1"})
        request = transport.requests[0]
        self.assertEqual(request.method, "PATCH")
        self.assertEqual(parse_qs(urlparse(request.url).query)["id"], ["eq.1"])

    def test_delete_needs_a_filter(self):
        client = SupabaseClient("https://project.supabase.co", "secret", transport=FakeTransport())
        with self.assertRaises(ValueError):
            client.delete("generated_leads", equals={})


class ErrorTests(unittest.TestCase):
    def test_a_postgrest_error_keeps_its_code_and_hint(self):
        body = json.dumps({"message": "duplicate key value violates unique constraint", "code": "23505", "hint": "use upsert"}).encode()
        transport = FakeTransport(HttpResponse(status=409, body=body))
        client = SupabaseClient("https://project.supabase.co", "secret", transport=transport)
        with self.assertRaises(SupabaseError) as caught:
            client.insert("generated_leads", [{"name": "Alpha"}])
        self.assertEqual(caught.exception.code, "23505")
        self.assertEqual(caught.exception.status, 409)
        self.assertIn("use upsert", str(caught.exception))

    def test_a_network_failure_is_a_supabase_error(self):
        transport = FakeTransport(NetworkError("timed out"))
        client = SupabaseClient("https://project.supabase.co", "secret", transport=transport)
        with self.assertRaises(SupabaseError) as caught:
            client.select("generated_leads")
        self.assertIn("could not reach Supabase", str(caught.exception))

    def test_from_env_explains_what_is_missing(self):
        import os

        saved = {key: os.environ.pop(key, None) for key in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY")}
        try:
            with self.assertRaises(RuntimeError) as caught:
                SupabaseClient.from_env()
            self.assertIn("SUPABASE_URL", str(caught.exception))
        finally:
            for key, value in saved.items():
                if value is not None:
                    os.environ[key] = value


if __name__ == "__main__":
    unittest.main()
