from __future__ import annotations

import difflib
from dataclasses import dataclass

# Below this similarity a change is called "minor". The threshold is a
# reporting convenience, not a semantic judgement about the page.
MINOR_SIMILARITY = 0.98


@dataclass(frozen=True)
class DiffSummary:
    added_lines: int
    removed_lines: int
    similarity: float
    classification: str  # "unchanged", "minor", "substantial"
    unified_diff: str


def diff_texts(old: str, new: str) -> DiffSummary:
    if old == new:
        return DiffSummary(0, 0, 1.0, "unchanged", "")
    old_lines = old.splitlines()
    new_lines = new.splitlines()
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    similarity = matcher.ratio()
    added = removed = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in {"replace", "insert"}:
            added += j2 - j1
        if tag in {"replace", "delete"}:
            removed += i2 - i1
    unified = "\n".join(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile="previous",
            tofile="current",
            lineterm="",
        )
    )
    classification = "minor" if similarity >= MINOR_SIMILARITY else "substantial"
    return DiffSummary(
        added_lines=added,
        removed_lines=removed,
        similarity=similarity,
        classification=classification,
        unified_diff=unified,
    )
