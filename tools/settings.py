"""Application settings — dotenv-loaded keys only.

Replaces backend/config.py (which carried FastAPI-era fields like SQLITE_PATH,
PORT_BACKEND, MAX_CONCURRENT_AGENTS). The new architecture is in-process inside
Claude Code; no server, no DB, no concurrency primitives.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parent.parent

# Load .env into os.environ with override=False so that values already present
# in os.environ (e.g. set by tests via monkeypatch) are preserved.  We mark
# the sentinel _DOTENV_LOADED in os.environ so that importlib.reload() skips
# the load_dotenv call — this ensures monkeypatch.delenv() is respected across
# reloads without the file re-populating the deleted key.
if not os.environ.get("_TOOLS_SETTINGS_LOADED"):
    load_dotenv(_REPO_ROOT / ".env", override=False)
    os.environ["_TOOLS_SETTINGS_LOADED"] = "1"


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"{name} is required. Set it in .env at the repo root. "
            f"See .env.example for the template."
        )
    return value


def _optional(name: str) -> str:
    return os.environ.get(name, "")


# FMP is optional at import time: the SEC-first accountant and the yfinance
# fallback run fine without it. Code that actually needs FMP must call
# require_fmp_key() at the point of use so the failure lands on the FMP call,
# not on importing this module (or on an unrelated EDGAR/yfinance run).
FMP_API_KEY: str = _optional("FMP_API_KEY")


def require_fmp_key() -> str:
    """Return the FMP API key, raising only when an FMP call needs it."""
    if not FMP_API_KEY:
        raise RuntimeError(
            "FMP_API_KEY is required for this call. Set it in .env at the "
            "repo root. See .env.example for the template."
        )
    return FMP_API_KEY


FRED_API_KEY: str = os.environ.get("FRED_API_KEY", "")
SEC_EDGAR_USER_AGENT: str = _required("SEC_EDGAR_USER_AGENT")
ANTHROPIC_API_KEY: str = os.environ.get("ANTHROPIC_API_KEY", "")  # optional, unused in skill arch

RESEARCH_DIR: Path = Path(
    os.environ.get("RESEARCH_DIR", str(Path.home() / "Documents" / "equity-research"))
).expanduser()
CACHE_DIR: Path = RESEARCH_DIR / "_cache"

# FMP classifies companies with its own sector taxonomy; the research library
# is organised by GICS sector (the folder names under RESEARCH_DIR, e.g. the
# "Stock Reports" Google Drive library). Map FMP's sector strings onto the
# GICS folder names so every ticker lands in one canonical sector folder.
FMP_SECTOR_TO_GICS: dict[str, str] = {
    "Technology": "Information Technology",
    "Healthcare": "Health Care",
    "Financial Services": "Financials",
    "Consumer Cyclical": "Consumer Discretionary",
    "Consumer Defensive": "Consumer Staples",
    "Basic Materials": "Materials",
    "Industrials": "Industrials",
    "Energy": "Energy",
    "Real Estate": "Real Estate",
    "Utilities": "Utilities",
    "Communication Services": "Communication Services",
}


def gics_sector(fmp_sector: str) -> str:
    """Return the GICS folder name for an FMP sector string.

    Unknown sectors pass through unchanged so a new FMP label still produces
    a stable, predictable folder instead of failing the run.
    """
    return FMP_SECTOR_TO_GICS.get(fmp_sector.strip(), fmp_sector.strip())


def ticker_dir(ticker: str, fmp_sector: str) -> Path:
    """Directory holding every artifact for one ticker:
    RESEARCH_DIR / <GICS sector> / <TICKER>.
    """
    return RESEARCH_DIR / gics_sector(fmp_sector) / ticker.upper()
