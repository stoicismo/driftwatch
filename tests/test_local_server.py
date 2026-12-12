import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from driftwatch.cli import build_monitor
from driftwatch.config import Settings
from driftwatch.models import Watch


class _Handler(BaseHTTPRequestHandler):
    page_html = "<html><head><title>Local</title></head><body><p>one</p></body></html>"

    def log_message(self, *args):  # keep test output clean
        pass

    def do_GET(self):
        if self.path == "/robots.txt":
            self.send_response(404)
            self.end_headers()
            return
        body = self.page_html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class LocalServerTests(unittest.TestCase):
    def test_real_http_round_trip_on_localhost(self):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        except OSError as exc:
            self.skipTest(f"cannot bind a local server: {exc}")
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        settings = Settings(min_interval_per_host_seconds=0.0, max_retries=0)
        monitor, store = build_monitor(settings, ":memory:")
        watch = Watch(url=f"http://127.0.0.1:{port}/page", name="Local page")
        try:
            self.assertEqual(monitor.check(watch).outcome, "new")
            self.assertEqual(monitor.check(watch).outcome, "unchanged")
            _Handler.page_html = (
                "<html><head><title>Local</title></head>"
                "<body><p>two</p></body></html>"
            )
            changed = monitor.check(watch)
            self.assertEqual(changed.outcome, "changed")
            self.assertIn("two", changed.unified_diff)
        finally:
            store.close()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
