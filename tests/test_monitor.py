import unittest

import httpx

from driftwatch.cli import build_monitor
from driftwatch.config import Settings
from driftwatch.models import Watch


class MonitorFlowTests(unittest.TestCase):
    def setUp(self):
        self.page = {"html": "<title>T</title><p>Version one</p>"}
        self.etag_support = True

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404, text="")
            if self.etag_support and request.headers.get("if-none-match") == '"v1"':
                return httpx.Response(304)
            headers = {"ETag": '"v1"'} if self.etag_support else {}
            return httpx.Response(200, html=self.page["html"], headers=headers)

        settings = Settings(min_interval_per_host_seconds=0.0, max_retries=0)
        self.monitor, self.store = build_monitor(
            settings, ":memory:", transport=httpx.MockTransport(handler)
        )
        self.watch = Watch(url="https://example.test/news", name="News")

    def tearDown(self):
        self.store.close()

    def test_new_then_unchanged_then_changed(self):
        first = self.monitor.check(self.watch)
        self.assertEqual(first.outcome, "new")

        second = self.monitor.check(self.watch)
        self.assertEqual(second.outcome, "not_modified")

        self.page["html"] = "<title>T</title><p>Version two</p>"
        # Server still validates with the old etag only on exact match;
        # our handler returns 304 whenever If-None-Match arrives, so
        # disable etag support to simulate a changed page.
        self.etag_support = False
        third = self.monitor.check(self.watch)
        self.assertEqual(third.outcome, "changed")
        self.assertIn("Version two", third.unified_diff)

        snapshots = self.store.snapshots(self.watch.url)
        self.assertEqual(len(snapshots), 2)
        checks = self.store.checks(self.watch.url)
        self.assertEqual(len(checks), 3)

    def test_unchanged_when_body_repeats_without_validators(self):
        self.etag_support = False
        self.assertEqual(self.monitor.check(self.watch).outcome, "new")
        self.assertEqual(self.monitor.check(self.watch).outcome, "unchanged")
        self.assertEqual(len(self.store.snapshots(self.watch.url)), 1)

    def test_latest_change_pair(self):
        self.etag_support = False
        self.monitor.check(self.watch)
        self.page["html"] = "<title>T</title><p>Different now</p>"
        self.monitor.check(self.watch)
        pair = self.store.latest_change_pair(self.watch.url)
        self.assertIsNotNone(pair)
        older, newer = pair
        self.assertIn("Version one", older["text"])
        self.assertIn("Different now", newer["text"])

    def test_error_is_recorded_without_snapshot(self):
        settings = Settings(min_interval_per_host_seconds=0.0, max_retries=0)

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404, text="")
            return httpx.Response(500, text="boom")

        monitor, store = build_monitor(
            settings, ":memory:", transport=httpx.MockTransport(handler)
        )
        try:
            result = monitor.check(self.watch)
            self.assertEqual(result.outcome, "error")
            self.assertEqual(store.snapshots(self.watch.url), [])
            self.assertEqual(len(store.checks(self.watch.url)), 1)
        finally:
            store.close()

    def test_blocked_by_robots(self):
        settings = Settings(min_interval_per_host_seconds=0.0, max_retries=0)

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200, text="User-agent: *\nDisallow: /\n"
                )
            return httpx.Response(200, text="<p>never reached</p>")

        monitor, store = build_monitor(
            settings, ":memory:", transport=httpx.MockTransport(handler)
        )
        try:
            result = monitor.check(self.watch)
            self.assertEqual(result.outcome, "blocked")
            self.assertEqual(store.snapshots(self.watch.url), [])
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
