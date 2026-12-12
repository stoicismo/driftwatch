from __future__ import annotations

import urllib.robotparser


class RobotsPolicy:
    """Parsed robots.txt rules for one origin."""

    def __init__(self, parser: urllib.robotparser.RobotFileParser | None) -> None:
        self._parser = parser

    @classmethod
    def allow_all(cls) -> "RobotsPolicy":
        return cls(None)

    @classmethod
    def from_text(cls, text: str) -> "RobotsPolicy":
        parser = urllib.robotparser.RobotFileParser()
        parser.parse(text.splitlines())
        return cls(parser)

    def can_fetch(self, user_agent: str, url: str) -> bool:
        if self._parser is None:
            return True
        return self._parser.can_fetch(user_agent, url)

    def crawl_delay(self, user_agent: str) -> float | None:
        if self._parser is None:
            return None
        delay = self._parser.crawl_delay(user_agent)
        return float(delay) if delay is not None else None
