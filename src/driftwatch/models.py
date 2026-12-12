from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Watch:
    url: str
    name: str = ""

    @property
    def display_name(self) -> str:
        return self.name or self.url


@dataclass(frozen=True)
class Validators:
    etag: str | None = None
    last_modified: str | None = None


# Check outcomes: "new", "changed", "unchanged", "not_modified",
# "blocked", "error". not_modified means the server answered 304 to a
# conditional request; unchanged means a 200 whose extracted text matched
# the previous snapshot hash exactly.
@dataclass(frozen=True)
class CheckResult:
    watch: Watch
    outcome: str
    detail: str = ""
    added_lines: int = 0
    removed_lines: int = 0
    classification: str = ""
    snapshot_id: int | None = None
    unified_diff: str = ""

    @property
    def is_error(self) -> bool:
        return self.outcome in {"error", "blocked"}
