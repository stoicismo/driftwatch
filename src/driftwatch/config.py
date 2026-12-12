from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from .models import Watch

DEFAULT_USER_AGENT = "driftwatch/0.1 (+https://espone.dev)"

_ALLOWED_SETTINGS = {
    "user_agent",
    "timeout_seconds",
    "min_interval_per_host_seconds",
    "max_redirects",
    "max_retries",
    "retry_base_delay_seconds",
    "retry_max_delay_seconds",
    "max_workers",
    "max_text_chars",
}
_ALLOWED_WATCH_KEYS = {"url", "name"}


class ConfigError(ValueError):
    """Raised when a configuration file is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    user_agent: str = DEFAULT_USER_AGENT
    timeout_seconds: float = 10.0
    min_interval_per_host_seconds: float = 1.0
    max_redirects: int = 5
    max_retries: int = 2
    retry_base_delay_seconds: float = 0.5
    retry_max_delay_seconds: float = 30.0
    max_workers: int = 4
    max_text_chars: int = 200_000

    def validate(self) -> None:
        if not self.user_agent.strip():
            raise ConfigError("user_agent must not be empty")
        if self.timeout_seconds <= 0:
            raise ConfigError("timeout_seconds must be positive")
        if self.min_interval_per_host_seconds < 0:
            raise ConfigError("min_interval_per_host_seconds must not be negative")
        if self.max_redirects < 0:
            raise ConfigError("max_redirects must not be negative")
        if self.max_retries < 0:
            raise ConfigError("max_retries must not be negative")
        if self.retry_base_delay_seconds < 0 or self.retry_max_delay_seconds < 0:
            raise ConfigError("retry delays must not be negative")
        if self.max_workers < 1:
            raise ConfigError("max_workers must be at least 1")
        if self.max_text_chars < 1:
            raise ConfigError("max_text_chars must be at least 1")


@dataclass(frozen=True)
class WatchConfig:
    settings: Settings
    watches: tuple[Watch, ...]


def _validate_url(url: object, where: str) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ConfigError(f"{where}: url must be a non-empty string")
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise ConfigError(f"{where}: url must use http or https: {url!r}")
    if not parsed.netloc:
        raise ConfigError(f"{where}: url has no host: {url!r}")
    return url.strip()


def load_config(path: str | Path) -> WatchConfig:
    config_path = Path(path)
    if not config_path.is_file():
        raise ConfigError(f"config file not found: {config_path}")
    try:
        raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"cannot read config {config_path}: {exc}") from exc

    unknown_top = set(raw) - {"settings", "watch"}
    if unknown_top:
        raise ConfigError(f"unknown top-level key(s): {sorted(unknown_top)}")

    settings_raw = raw.get("settings", {})
    if not isinstance(settings_raw, dict):
        raise ConfigError("[settings] must be a table")
    unknown_settings = set(settings_raw) - _ALLOWED_SETTINGS
    if unknown_settings:
        raise ConfigError(f"unknown settings key(s): {sorted(unknown_settings)}")
    try:
        settings = Settings(**settings_raw)
    except TypeError as exc:
        raise ConfigError(f"invalid settings: {exc}") from exc
    settings.validate()

    watch_entries = raw.get("watch", [])
    if not isinstance(watch_entries, list):
        raise ConfigError("[[watch]] entries must be a list of tables")
    watches: list[Watch] = []
    seen_urls: set[str] = set()
    for index, entry in enumerate(watch_entries, start=1):
        where = f"watch #{index}"
        if not isinstance(entry, dict):
            raise ConfigError(f"{where}: must be a table with at least url =")
        unknown = set(entry) - _ALLOWED_WATCH_KEYS
        if unknown:
            raise ConfigError(f"{where}: unknown key(s) {sorted(unknown)}")
        url = _validate_url(entry.get("url"), where)
        if url in seen_urls:
            raise ConfigError(f"{where}: duplicate url {url!r}")
        seen_urls.add(url)
        name = entry.get("name", "")
        if not isinstance(name, str):
            raise ConfigError(f"{where}: name must be a string")
        watches.append(Watch(url=url, name=name.strip()))

    if not watches:
        raise ConfigError("config defines no [[watch]] entries")
    return WatchConfig(settings=settings, watches=tuple(watches))
