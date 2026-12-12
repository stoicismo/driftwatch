# driftwatch

Watch public web pages for meaningful content changes. driftwatch polls a
list of URLs politely — robots.txt checked, requests spaced per host,
conditional GETs so unchanged pages cost a 304 — extracts the visible text,
and stores dated snapshots in SQLite. When a page actually changes you get
a unified diff, classified as minor or substantial.

It exists because "scrape a page to CSV" tools answer the wrong question:
for a watch list you mostly need to know *whether anything changed since
last time*, cheaply and without hammering the server. So the pipeline is
built around not downloading bodies you already have.

## Quick start

Requires Python 3.11+. The only runtime dependency is `httpx`.

```bash
pip install -e .

driftwatch check https://example.com/                 # first snapshot
driftwatch check https://example.com/                 # 304 / unchanged
driftwatch history                                    # past checks
driftwatch show https://example.com/                  # latest change, as a diff
```

For a list of pages, write a TOML config (see `examples/watches.toml`):

```toml
[settings]
min_interval_per_host_seconds = 2.0
max_retries = 2

[[watch]]
url = "https://example.com/"
name = "Example domain"
```

```bash
driftwatch run watches.toml --db driftwatch.sqlite3 --show-diff
driftwatch run watches.toml --json
```

Exit codes: `0` when every watch was checked without error (changes are
not errors), `1` when at least one watch errored or was blocked by
robots.txt, `2` for config/usage problems.

An offline demo with a mocked transport — new, unchanged, changed — is in
`examples/demo.py`:

```bash
python examples/demo.py
```

## Outcomes

| Outcome | Meaning |
| --- | --- |
| `new` | First successful fetch; snapshot stored |
| `not_modified` | Server answered `304` to the conditional request |
| `unchanged` | Fetched `200`, extracted text identical to the last snapshot |
| `changed` | Extracted text differs; snapshot stored, diff available |
| `blocked` | robots.txt disallows this URL for our user agent |
| `error` | Transport failure, retries exhausted, or non-retryable HTTP status |

## How it works

```
config.toml ──► Monitor ──► Fetcher ──► robots.txt ──► rate limiter ──► page GET
                   │            │                                      │
                   │            └─ conditional headers (ETag/Last-Modified)
                   │            └─ retries on 429/5xx + transport errors,
                   │               honouring Retry-After
                   ▼
              extractor ──► normalized text ──► SHA-256 ──► differ ──► Store (SQLite)
```

- **Fetcher** (`fetcher.py`): plain GETs only, identifiable
  `User-Agent` (`driftwatch/0.1 (+https://espone.dev)` by default).
  Retries are bounded (`max_retries`), apply only to transport errors and
  `429/500/502/503/504`, and honour `Retry-After` (capped). A `404` is
  reported once, immediately. Timeouts, redirect limits, and errors all
  come back as structured outcomes instead of exceptions escaping.
- **Robots** (`robots.py`): `robots.txt` is fetched once per origin per
  run and cached. Disallowed URLs are `blocked` without fetching the page.
  A `Crawl-delay` raises the per-host interval. If robots.txt cannot be
  retrieved at all, the origin is treated as allowing fetches — the usual
  crawler fallback, documented here because it is a choice.
- **Rate limiting** (`ratelimit.py`): request slots per host are reserved
  under a lock and slept for outside it, so parallel workers queue instead
  of bursting a host.
- **Extraction** (`extract.py`): visible block-level text in document
  order via the standard library HTML parser; scripts, styles, and
  templates are dropped, whitespace is collapsed. No headless browser —
  pages that render their content with JavaScript will extract as
  (nearly) empty, and driftwatch will say so via the stored text rather
  than guessing.
- **Diffing** (`differ.py`): line-based unified diff plus an
  added/removed count. `minor` vs `substantial` is a similarity threshold
  (`0.98`) for triage, not a semantic judgement.
- **Storage** (`store.py`): one SQLite file holding watches (with current
  validators), snapshots (only when content changed), and a check log
  (every outcome, including errors and blocks). Stored text is capped at
  `max_text_chars` and flagged when truncated.

## Using it responsibly

driftwatch is for pages you have a legitimate reason to monitor
publicly: your own sites, public documentation, status pages. It honours
robots.txt, identifies itself, spaces requests, and never authenticates,
bypasses access controls, or touches anything behind a login. Respect
site terms for the pages you list, and keep intervals sane for small
servers. It does not collect personal data — only the visible text of the
pages you configure.

## Design decisions

- **Conditional requests first.** ETag/Last-Modified are stored per watch
  and sent on the next run; a `304` skips download, extraction, and
  snapshot logic entirely.
- **Text, not HTML, is the snapshot.** Hashing raw HTML makes every
  analytics-script tweak look like a content change. Extracted text is
  what a reader sees, so that is what gets diffed.
- **Errors are data.** Blocked and failed checks are written to the check
  log with the same care as successes, so `history` explains gaps.
- **Bounded everything.** Retries, redirect hops, workers, stored text:
  each has a setting with a conservative default.
- **Stdlib where it suffices.** HTML parsing, SQLite, and TOML all come
  from the standard library; `httpx` is the only dependency because HTTP
  timeouts, redirects, and mockable transports are exactly its job.

## Limitations

- Static HTML only: JavaScript-rendered content is not executed.
- Extraction is heuristic. Heavy template churn (CSRF tokens in visible
  text, rotating banners) can register as changes; minor/substantial
  classification helps triage but cannot read intent.
- One snapshot per actual content change; identical re-checks appear in
  the check log, not as snapshots.
- Robots handling follows `urllib.robotparser` semantics, including its
  single-agent matching; exotic robots.txt extensions are ignored.
- State is a single SQLite file. Fine for personal watch lists, not a
  multi-user service.

## Project structure

```
src/driftwatch/
  models.py     Watch, Validators, CheckResult
  config.py     TOML loading + validation (Settings, WatchConfig)
  fetcher.py    robots-aware HTTP fetching with retries
  robots.py     robots.txt policy wrapper
  ratelimit.py  per-host request spacing
  extract.py    visible-text extraction
  differ.py     line diff + classification
  store.py      SQLite watches/snapshots/checks
  monitor.py    per-watch check orchestration + parallel runs
  cli.py        run / check / history / show commands
examples/           watches.toml and an offline demo
tests/              unittest suite (mocked transports + a localhost server)
```

## Tests

```bash
pip install -e .
python -m unittest discover -s tests -v
```

The suite uses `httpx.MockTransport` for deterministic HTTP behaviour
(retries, `Retry-After`, robots blocking, conditional requests) and one
integration test against a throwaway HTTP server on localhost. The
fetcher was also smoke-checked live against `https://example.com/`
(first check `new`, second check `304 Not Modified`); that result is a
manual observation, not part of the automated suite.

## License

MIT — see [LICENSE](LICENSE).
