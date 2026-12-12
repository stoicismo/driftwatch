from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

from .config import ConfigError, Settings, WatchConfig, load_config
from .differ import diff_texts
from .fetcher import Fetcher
from .models import Watch
from .monitor import Monitor
from .store import Store

DEFAULT_DB = "driftwatch.sqlite3"


def build_monitor(
    settings: Settings,
    db_path: str,
    *,
    transport: httpx.BaseTransport | None = None,
    fetcher: Fetcher | None = None,
) -> tuple[Monitor, Store]:
    store = Store(db_path)
    if fetcher is None:
        client = httpx.Client(
            transport=transport,
            timeout=settings.timeout_seconds,
            max_redirects=settings.max_redirects,
            follow_redirects=True,
        )
        fetcher = Fetcher(client, settings)
    return Monitor(fetcher, store, settings), store


def _result_payload(result) -> dict:
    return {
        "url": result.watch.url,
        "name": result.watch.display_name,
        "outcome": result.outcome,
        "detail": result.detail,
        "added_lines": result.added_lines,
        "removed_lines": result.removed_lines,
        "classification": result.classification,
        "snapshot_id": result.snapshot_id,
    }


def _print_text_results(results) -> None:
    for result in results:
        line = f"[{result.outcome}] {result.watch.display_name}"
        if result.detail:
            line += f" - {result.detail}"
        print(line)
        print(f"    {result.watch.url}")


def _run_watches(watches, settings, db_path, *, as_json, show_diff, transport=None) -> int:
    monitor, store = build_monitor(settings, db_path, transport=transport)
    try:
        results = monitor.run(list(watches))
    finally:
        store.close()

    if as_json:
        payload = {
            "results": [_result_payload(r) for r in results],
            "summary": {
                "total": len(results),
                "changed": sum(1 for r in results if r.outcome in {"new", "changed"}),
                "errors": sum(1 for r in results if r.is_error),
            },
        }
        if show_diff:
            payload["diffs"] = {
                r.watch.url: r.unified_diff for r in results if r.unified_diff
            }
        print(json.dumps(payload, indent=2))
    else:
        _print_text_results(results)
        changed = sum(1 for r in results if r.outcome in {"new", "changed"})
        errors = sum(1 for r in results if r.is_error)
        print(
            f"\n{len(results)} checked, {changed} new/changed, {errors} error(s)",
            file=sys.stderr,
        )
        if show_diff:
            for result in results:
                if result.unified_diff:
                    print(f"\n--- {result.watch.display_name} ---\n{result.unified_diff}")
    return 1 if any(r.is_error for r in results) else 0


def _cmd_run(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return _run_watches(
        config.watches, config.settings, args.db,
        as_json=args.json, show_diff=args.show_diff,
    )


def _cmd_check(args: argparse.Namespace) -> int:
    parsed = httpx.URL(args.url)
    if parsed.scheme not in {"http", "https"} or not parsed.host:
        print(f"error: url must be an http(s) URL: {args.url!r}", file=sys.stderr)
        return 2
    settings = Settings()
    return _run_watches(
        (Watch(url=args.url),), settings, args.db,
        as_json=args.json, show_diff=args.show_diff,
    )


def _open_existing_store(db_path: str) -> Store | None:
    if not Path(db_path).exists():
        print(f"error: database not found: {db_path}", file=sys.stderr)
        return None
    return Store(db_path)


def _cmd_history(args: argparse.Namespace) -> int:
    store = _open_existing_store(args.db)
    if store is None:
        return 2
    try:
        rows = store.checks(args.url, limit=args.limit)
        if args.json:
            print(json.dumps([
                {
                    "id": row["id"], "url": row["url"],
                    "checked_at": row["checked_at"],
                    "outcome": row["outcome"], "detail": row["detail"],
                }
                for row in rows
            ], indent=2))
        elif not rows:
            print("no checks recorded")
        else:
            for row in rows:
                print(
                    f"{row['checked_at']}  [{row['outcome']}]  {row['url']}"
                    + (f" - {row['detail']}" if row["detail"] else "")
                )
        return 0
    finally:
        store.close()


def _cmd_show(args: argparse.Namespace) -> int:
    store = _open_existing_store(args.db)
    if store is None:
        return 2
    try:
        pair = store.latest_change_pair(args.url)
        if pair is None:
            print("no recorded change for this URL")
            return 0
        older, newer = pair
        summary = diff_texts(older["text"], newer["text"])
        print(summary.unified_diff)
        return 0
    finally:
        store.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="driftwatch",
        description="Watch public web pages for content changes.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run = subparsers.add_parser("run", help="check every watch in a config file")
    run.add_argument("config", help="TOML config with [[watch]] entries")
    run.add_argument("--db", default=DEFAULT_DB, help=f"SQLite state file (default {DEFAULT_DB})")
    run.add_argument("--json", action="store_true", help="emit JSON results")
    run.add_argument("--show-diff", action="store_true", help="print unified diffs for changed pages")
    run.set_defaults(func=_cmd_run)

    check = subparsers.add_parser("check", help="check a single URL once")
    check.add_argument("url")
    check.add_argument("--db", default=DEFAULT_DB, help=f"SQLite state file (default {DEFAULT_DB})")
    check.add_argument("--json", action="store_true", help="emit JSON results")
    check.add_argument("--show-diff", action="store_true", help="print unified diffs for changed pages")
    check.set_defaults(func=_cmd_check)

    history = subparsers.add_parser("history", help="show past checks")
    history.add_argument("--db", default=DEFAULT_DB)
    history.add_argument("--url", default=None, help="only checks for this URL")
    history.add_argument("--limit", type=int, default=50)
    history.add_argument("--json", action="store_true")
    history.set_defaults(func=_cmd_history)

    show = subparsers.add_parser("show", help="show the latest recorded change for a URL")
    show.add_argument("--db", default=DEFAULT_DB)
    show.add_argument("url")
    show.set_defaults(func=_cmd_show)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
