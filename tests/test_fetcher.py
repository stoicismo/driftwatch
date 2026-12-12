import unittest

import httpx

from driftwatch.config import Settings
from driftwatch.fetcher import Fetcher
from driftwatch.models import Validators


def make_fetcher(handler, sleeps, **settings_kwargs):
    settings = Settings(
        min_interval_per_host_seconds=0.0,
        retry_base_delay_seconds=0.5,
        user_agent="driftwatch-test/1.0",
        **settings_kwargs,
    )
    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        timeout=5.0,
        max_redirects=5,
        follow_redirects=True,
    )
    return Fetcher(client, settings, sleep=sleeps.append, jitter=lambda: 0.0)


class FetcherTests(unittest.TestCase):
    def test_robots_disallow_blocks_without_fetching_page(self):
        page_calls = []

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200, text="User-agent: *\nDisallow: /private\n"
                )
            page_calls.append(request.url.path)
            return httpx.Response(200, text="secret")

        sleeps = []
        fetcher = make_fetcher(handler, sleeps)
        outcome = fetcher.fetch("https://example.test/private/page", Validators())
        self.assertEqual(outcome.kind, "blocked")
        self.assertEqual(page_calls, [])

    def test_conditional_request_and_304(self):
        seen_headers = []

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404, text="")
            seen_headers.append(dict(request.headers))
            if request.headers.get("if-none-match") == '"abc"':
                return httpx.Response(304)
            return httpx.Response(
                200, text="<p>hi</p>", headers={"ETag": '"abc"'}
            )

        sleeps = []
        fetcher = make_fetcher(handler, sleeps)
        first = fetcher.fetch("https://example.test/page", Validators())
        self.assertEqual(first.kind, "ok")
        self.assertEqual(first.validators.etag, '"abc"')

        second = fetcher.fetch(
            "https://example.test/page", first.validators
        )
        self.assertEqual(second.kind, "not_modified")
        self.assertEqual(seen_headers[-1].get("if-none-match"), '"abc"')

    def test_retry_after_is_respected(self):
        calls = {"count": 0}

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404, text="")
            calls["count"] += 1
            if calls["count"] == 1:
                return httpx.Response(503, headers={"Retry-After": "2"})
            return httpx.Response(200, text="<p>recovered</p>")

        sleeps = []
        fetcher = make_fetcher(handler, sleeps, max_retries=2)
        outcome = fetcher.fetch("https://example.test/page", Validators())
        self.assertEqual(outcome.kind, "ok")
        self.assertEqual(calls["count"], 2)
        self.assertEqual(sleeps, [2.0])

    def test_exponential_backoff_without_retry_after(self):
        calls = {"count": 0}

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404, text="")
            calls["count"] += 1
            if calls["count"] < 3:
                return httpx.Response(500, text="")
            return httpx.Response(200, text="<p>ok</p>")

        sleeps = []
        fetcher = make_fetcher(handler, sleeps, max_retries=3)
        outcome = fetcher.fetch("https://example.test/page", Validators())
        self.assertEqual(outcome.kind, "ok")
        self.assertEqual(sleeps, [0.5, 1.0])

    def test_404_is_not_retried(self):
        calls = {"count": 0}

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404, text="")
            calls["count"] += 1
            return httpx.Response(404, text="nope")

        sleeps = []
        fetcher = make_fetcher(handler, sleeps, max_retries=3)
        outcome = fetcher.fetch("https://example.test/missing", Validators())
        self.assertEqual(outcome.kind, "error")
        self.assertEqual(outcome.status_code, 404)
        self.assertEqual(calls["count"], 1)
        self.assertEqual(sleeps, [])

    def test_retries_exhausted_reports_error(self):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404, text="")
            return httpx.Response(503, text="")

        sleeps = []
        fetcher = make_fetcher(handler, sleeps, max_retries=1)
        outcome = fetcher.fetch("https://example.test/page", Validators())
        self.assertEqual(outcome.kind, "error")
        self.assertEqual(outcome.attempts, 2)
        self.assertEqual(len(sleeps), 1)

    def test_user_agent_is_sent(self):
        seen = {}

        def handler(request):
            seen[request.url.path] = request.headers.get("user-agent")
            if request.url.path == "/robots.txt":
                return httpx.Response(404, text="")
            return httpx.Response(200, text="<p>ok</p>")

        sleeps = []
        fetcher = make_fetcher(handler, sleeps)
        fetcher.fetch("https://example.test/page", Validators())
        self.assertEqual(seen["/page"], "driftwatch-test/1.0")


if __name__ == "__main__":
    unittest.main()
