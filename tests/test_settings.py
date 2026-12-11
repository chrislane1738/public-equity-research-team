"""Settings load FMP/FRED/EDGAR keys from .env without requiring FastAPI-era fields."""
import importlib
import os

import pytest


def test_settings_loads_required_keys(monkeypatch, tmp_path):
    # Pre-set the load sentinel so settings.py skips load_dotenv entirely —
    # this isolates the test from whatever the real .env file contains.
    monkeypatch.setenv("_TOOLS_SETTINGS_LOADED", "1")
    monkeypatch.setenv("FMP_API_KEY", "test-fmp")
    monkeypatch.setenv("FRED_API_KEY", "test-fred")
    monkeypatch.setenv("SEC_EDGAR_USER_AGENT", "Test User test@example.com")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("RESEARCH_DIR", raising=False)

    from tools import settings as s
    importlib.reload(s)

    assert s.FMP_API_KEY == "test-fmp"
    assert s.FRED_API_KEY == "test-fred"
    assert s.SEC_EDGAR_USER_AGENT == "Test User test@example.com"
    assert s.RESEARCH_DIR.name == "equity-research"  # code default when RESEARCH_DIR unset


def test_settings_research_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("FMP_API_KEY", "x")
    monkeypatch.setenv("SEC_EDGAR_USER_AGENT", "x")
    monkeypatch.setenv("RESEARCH_DIR", str(tmp_path / "custom"))

    from tools import settings as s
    importlib.reload(s)

    assert s.RESEARCH_DIR == tmp_path / "custom"


def test_settings_missing_fmp_key_does_not_raise(monkeypatch):
    # FMP is optional at import: keyless EDGAR/yfinance runs must not fail
    # here. The failure belongs at the FMP call, via require_fmp_key().
    monkeypatch.setenv("_TOOLS_SETTINGS_LOADED", "1")
    monkeypatch.delenv("FMP_API_KEY", raising=False)
    monkeypatch.setenv("SEC_EDGAR_USER_AGENT", "x")
    from tools import settings as s
    importlib.reload(s)
    assert s.FMP_API_KEY == ""
    with pytest.raises(RuntimeError, match="FMP_API_KEY"):
        s.require_fmp_key()


def test_settings_require_fmp_key_returns_key_when_set(monkeypatch):
    monkeypatch.setenv("_TOOLS_SETTINGS_LOADED", "1")
    monkeypatch.setenv("FMP_API_KEY", "test-fmp")
    monkeypatch.setenv("SEC_EDGAR_USER_AGENT", "x")
    from tools import settings as s
    importlib.reload(s)
    assert s.require_fmp_key() == "test-fmp"


def _reload_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("_TOOLS_SETTINGS_LOADED", "1")
    monkeypatch.setenv("FMP_API_KEY", "test-fmp")
    monkeypatch.setenv("SEC_EDGAR_USER_AGENT", "Test User test@example.com")
    monkeypatch.setenv("RESEARCH_DIR", str(tmp_path / "Stock Reports"))
    from tools import settings as s
    importlib.reload(s)
    return s


def test_gics_sector_maps_fmp_taxonomy(monkeypatch, tmp_path):
    s = _reload_settings(monkeypatch, tmp_path)
    assert s.gics_sector("Technology") == "Information Technology"
    assert s.gics_sector("Healthcare") == "Health Care"
    assert s.gics_sector("Financial Services") == "Financials"
    assert s.gics_sector("Consumer Cyclical") == "Consumer Discretionary"
    assert s.gics_sector("Consumer Defensive") == "Consumer Staples"
    assert s.gics_sector("Energy") == "Energy"


def test_gics_sector_unknown_passes_through(monkeypatch, tmp_path):
    s = _reload_settings(monkeypatch, tmp_path)
    assert s.gics_sector("Conglomerates") == "Conglomerates"


def test_ticker_dir_is_sector_then_ticker(monkeypatch, tmp_path):
    s = _reload_settings(monkeypatch, tmp_path)
    assert s.ticker_dir("duol", "Technology") == (
        tmp_path / "Stock Reports" / "Information Technology" / "DUOL"
    )
    assert s.ticker_dir("JPM", "Financial Services") == (
        tmp_path / "Stock Reports" / "Financials" / "JPM"
    )
