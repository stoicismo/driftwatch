"""driftwatch: watch public web pages for meaningful content changes."""

from .config import Settings, WatchConfig, load_config
from .differ import diff_texts
from .extract import extract_text
from .fetcher import FetchOutcome, Fetcher
from .models import CheckResult, Watch
from .monitor import Monitor
from .store import Store

__version__ = "0.1.0"

__all__ = [
    "CheckResult",
    "FetchOutcome",
    "Fetcher",
    "Monitor",
    "Settings",
    "Store",
    "Watch",
    "WatchConfig",
    "__version__",
    "diff_texts",
    "extract_text",
    "load_config",
]
