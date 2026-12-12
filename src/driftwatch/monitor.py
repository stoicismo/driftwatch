from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor

from .config import Settings
from .differ import diff_texts
from .extract import extract_text
from .fetcher import Fetcher
from .models import CheckResult, Watch
from .store import Store


class Monitor:
    """Coordinates fetching, extraction, diffing, and storage per watch."""

    def __init__(self, fetcher: Fetcher, store: Store, settings: Settings) -> None:
        self._fetcher = fetcher
        self._store = store
        self._settings = settings

    def check(self, watch: Watch) -> CheckResult:
        self._store.upsert_watch(watch)
        validators = self._store.validators(watch.url)
        outcome = self._fetcher.fetch(watch.url, validators)

        if outcome.kind == "blocked":
            self._store.record(
                watch, outcome="blocked", detail=outcome.detail
            )
            return CheckResult(watch=watch, outcome="blocked", detail=outcome.detail)
        if outcome.kind == "error":
            self._store.record(watch, outcome="error", detail=outcome.detail)
            return CheckResult(
                watch=watch, outcome="error", detail=outcome.detail
            )
        if outcome.kind == "not_modified":
            self._store.record(
                watch, outcome="not_modified", detail=outcome.detail
            )
            return CheckResult(
                watch=watch, outcome="not_modified", detail=outcome.detail
            )

        html = outcome.content.decode(
            outcome.encoding or "utf-8", errors="replace"
        )
        extracted = extract_text(html)
        full_text = extracted.to_text()
        limit = self._settings.max_text_chars
        truncated = len(full_text) > limit
        text = full_text[:limit] if truncated else full_text
        content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()

        previous = self._store.latest_snapshot(watch.url)
        if previous is None:
            snapshot_id = self._store.record(
                watch,
                outcome="new",
                detail="first snapshot stored",
                validators=outcome.validators,
                status_code=outcome.status_code,
                content_hash=content_hash,
                text=text,
                truncated=truncated,
            )
            return CheckResult(
                watch=watch, outcome="new", detail="first snapshot stored",
                snapshot_id=snapshot_id,
            )

        if previous["content_hash"] == content_hash:
            self._store.record(
                watch,
                outcome="unchanged",
                detail="content hash matches previous snapshot",
                validators=outcome.validators,
            )
            return CheckResult(
                watch=watch, outcome="unchanged",
                detail="content hash matches previous snapshot",
            )

        summary = diff_texts(previous["text"], text)
        detail = (
            f"+{summary.added_lines}/-{summary.removed_lines} lines "
            f"({summary.classification})"
        )
        if truncated:
            detail += "; stored text truncated"
        snapshot_id = self._store.record(
            watch,
            outcome="changed",
            detail=detail,
            validators=outcome.validators,
            status_code=outcome.status_code,
            content_hash=content_hash,
            text=text,
            truncated=truncated,
        )
        return CheckResult(
            watch=watch,
            outcome="changed",
            detail=detail,
            added_lines=summary.added_lines,
            removed_lines=summary.removed_lines,
            classification=summary.classification,
            snapshot_id=snapshot_id,
            unified_diff=summary.unified_diff,
        )

    def run(self, watches: list[Watch]) -> list[CheckResult]:
        workers = max(1, min(self._settings.max_workers, len(watches) or 1))
        if workers == 1 or len(watches) <= 1:
            return [self.check(watch) for watch in watches]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            # map preserves input order; each result is independent.
            return list(pool.map(self.check, watches))
