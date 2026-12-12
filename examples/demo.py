"""Offline demo with a mocked transport: new, unchanged, then changed.

Run from the repository root after ``pip install -e .``:

    python examples/demo.py
"""

import tempfile
from pathlib import Path

import httpx

from driftwatch.cli import build_monitor
from driftwatch.config import Settings
from driftwatch.models import Watch

PAGE_V1 = "<html><head><title>News</title></head><body><p>First edition</p></body></html>"
PAGE_V2 = "<html><head><title>News</title></head><body><p>Breaking update</p></body></html>"
current_page = {"html": PAGE_V1}


def handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/robots.txt":
        return httpx.Response(200, text="User-agent: *\nAllow: /\n")
    return httpx.Response(200, html=current_page["html"])


def main() -> None:
    settings = Settings(min_interval_per_host_seconds=0.0, max_retries=0)
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "demo.sqlite3")
        transport = httpx.MockTransport(handler)
        monitor, store = build_monitor(settings, db, transport=transport)
        watch = Watch(url="https://example.test/news", name="Example news")

        print("check 1:", monitor.check(watch).outcome)
        print("check 2:", monitor.check(watch).outcome)

        current_page["html"] = PAGE_V2
        changed = monitor.check(watch)
        print("check 3:", changed.outcome, "-", changed.detail)
        print(changed.unified_diff)
        store.close()


if __name__ == "__main__":
    main()
