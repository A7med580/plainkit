import json
import unittest

from plainkit._http import HttpResponse, NetworkError
from plainkit.gemini import GeminiAuthError, GeminiClient, GeminiError, GeminiQuotaError, generate


class FakeTransport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def reply(text="ok", finish="STOP"):
    body = {
        "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}],
        "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 5},
    }
    return HttpResponse(status=200, body=json.dumps(body).encode())


def error(status, message, code=None, retry_delay=None):
    details = [{"retryDelay": retry_delay}] if retry_delay else []
    body = {"error": {"message": message, "status": code or "", "details": details}}
    return HttpResponse(status=status, body=json.dumps(body).encode())


class ClientTests(unittest.TestCase):
    def make(self, *responses, **kwargs):
        transport = FakeTransport(*responses)
        sleeps = []
        client = GeminiClient(
            "key",
            model="gemini-test",
            transport=transport,
            sleep=sleeps.append,
            random_value=lambda: 0.0,
            **kwargs,
        )
        return client, transport, sleeps

    def test_returns_the_text_and_the_usage(self):
        client, transport, _ = self.make(reply("hello"))
        result = client.generate("hi")
        self.assertEqual(result.text, "hello")
        self.assertEqual(result.model, "gemini-test")
        self.assertEqual(result.finish_reason, "STOP")
        self.assertEqual(result.usage["promptTokenCount"], 12)
        request = transport.requests[0]
        self.assertEqual(request.headers["x-goog-api-key"], "key")
        self.assertIn("/models/gemini-test:generateContent", request.url)

    def test_the_token_cap_and_system_prompt_reach_the_payload(self):
        client, transport, _ = self.make(reply())
        client.generate("hi", system="be brief", temperature=0.2, max_output_tokens=64)
        payload = json.loads(transport.requests[0].body)
        self.assertEqual(payload["generationConfig"]["maxOutputTokens"], 64)
        self.assertEqual(payload["generationConfig"]["temperature"], 0.2)
        self.assertEqual(payload["systemInstruction"]["parts"][0]["text"], "be brief")

    def test_retries_a_rate_limit_with_growing_backoff(self):
        client, transport, sleeps = self.make(
            error(429, "Rate limit exceeded for requests per minute"),
            error(503, "The model is overloaded"),
            reply("third time"),
        )
        result = client.generate("hi")
        self.assertEqual(result.text, "third time")
        self.assertEqual(len(transport.requests), 3)
        self.assertEqual(sleeps, [1.5, 3.0])

    def test_retries_a_network_failure(self):
        client, _, sleeps = self.make(NetworkError("connection reset"), reply("recovered"))
        self.assertEqual(client.generate("hi").text, "recovered")
        self.assertEqual(len(sleeps), 1)

    def test_quota_wall_raises_immediately_with_the_retry_delay(self):
        client, transport, sleeps = self.make(
            error(429, "You exceeded your current quota, please check your plan and billing details", code="RESOURCE_EXHAUSTED", retry_delay="23s")
        )
        with self.assertRaises(GeminiQuotaError) as caught:
            client.generate("hi")
        self.assertEqual(caught.exception.retry_after, 23.0)
        self.assertIn("quota", str(caught.exception))
        self.assertEqual(sleeps, [])
        self.assertEqual(len(transport.requests), 1)

    def test_a_bad_key_is_an_auth_error(self):
        client, _, _ = self.make(error(400, "API key not valid. Please pass a valid API key.", code="INVALID_ARGUMENT"))
        with self.assertRaises(GeminiAuthError):
            client.generate("hi")

    def test_no_candidates_explains_why(self):
        blocked = HttpResponse(status=200, body=json.dumps({"promptFeedback": {"blockReason": "SAFETY"}}).encode())
        client, _, _ = self.make(blocked)
        with self.assertRaises(GeminiError) as caught:
            client.generate("hi")
        self.assertIn("SAFETY", str(caught.exception))

    def test_gives_up_after_the_last_attempt(self):
        client, _, sleeps = self.make(error(500, "internal"), error(500, "internal"), max_attempts=2)
        with self.assertRaises(GeminiError) as caught:
            client.generate("hi")
        self.assertIn("gave up after 2 attempts", str(caught.exception))
        self.assertEqual(sleeps, [1.5])

    def test_empty_prompt_is_rejected_before_any_request(self):
        client, transport, _ = self.make()
        with self.assertRaises(ValueError):
            client.generate("   ")
        self.assertEqual(transport.requests, [])


class FunctionTests(unittest.TestCase):
    def test_generate_returns_just_the_text(self):
        transport = FakeTransport(reply("one line"))
        self.assertEqual(generate("key", "summarise", transport=transport), "one line")


if __name__ == "__main__":
    unittest.main()
