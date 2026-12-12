from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser

_SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "iframe"}
_BLOCK_TAGS = {
    "p", "li", "div", "section", "article", "header", "footer", "main",
    "h1", "h2", "h3", "h4", "h5", "h6", "td", "th", "blockquote", "pre",
    "tr", "dt", "dd", "figcaption", "caption",
}


def _collapse(text: str) -> str:
    return " ".join(text.split())


@dataclass(frozen=True)
class ExtractedPage:
    title: str
    lines: tuple[str, ...]

    def to_text(self) -> str:
        parts = ([self.title] if self.title else []) + list(self.lines)
        return "\n".join(parts)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self._title_parts: list[str] = []
        self._buffer: list[str] = []
        self.lines: list[str] = []

    def _flush(self) -> None:
        if self._buffer:
            line = _collapse("".join(self._buffer))
            self._buffer = []
            if line:
                self.lines.append(line)

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "title":
            self._in_title = True
            return
        if tag in _BLOCK_TAGS:
            self._flush()
        elif tag == "br":
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            if self._skip_depth:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag == "title":
            self._in_title = False
            return
        if tag in _BLOCK_TAGS:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._in_title:
            self._title_parts.append(data)
            return
        self._buffer.append(data)

    def close(self) -> None:
        super().close()
        self._flush()

    @property
    def title(self) -> str:
        return _collapse("".join(self._title_parts))


def extract_text(html: str) -> ExtractedPage:
    """Extract visible text as lines, ignoring scripts/styles/markup.

    This is intentionally simple: it reads block-level text in document
    order. It does not try to reproduce visual layout, and text inside
    elements such as ``<div>`` wrappers is still captured.
    """
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    return ExtractedPage(title=parser.title, lines=tuple(parser.lines))
