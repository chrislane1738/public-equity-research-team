"""MarketData facade — option method delegation tests.

Verifies that the four option methods on the MarketData facade correctly
route to the yfinance client (FMP has no options endpoint).
"""
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from tools.marketdata import MarketData


def _facade(yf_mock=None) -> MarketData:
    """Build a MarketData instance with an optional yfinance mock."""
    return MarketData(fmp_client=MagicMock(), yfinance_client=yf_mock)


# ---------------------------------------------------------------------------
# get_option_expiries
# ---------------------------------------------------------------------------


def test_get_option_expiries_delegates_to_yfinance():
    yf = MagicMock()
    yf.get_option_expiries.return_value = ["2026-06-20", "2026-07-18"]

    md = _facade(yf_mock=yf)
    result = md.get_option_expiries("SPY")

    yf.get_option_expiries.assert_called_once_with("SPY")
    assert result == ["2026-06-20", "2026-07-18"]


# ---------------------------------------------------------------------------
# snapshot_option_chain
# ---------------------------------------------------------------------------


def test_snapshot_option_chain_delegates_to_yfinance_and_returns_path():
    yf = MagicMock()
    expected_path = Path("/tmp/_options_snapshots/SPY/2026-05-22.parquet")
    yf.snapshot_option_chain.return_value = expected_path

    md = _facade(yf_mock=yf)
    result = md.snapshot_option_chain("SPY")

    yf.snapshot_option_chain.assert_called_once_with("SPY")
    assert result == expected_path


# ---------------------------------------------------------------------------
# get_option_chain
# ---------------------------------------------------------------------------


def test_get_option_chain_delegates_to_yfinance():
    yf = MagicMock()
    chain = {
        "underlying": "SPY",
        "expiry": "2026-06-20",
        "spot": 530.0,
        "as_of": "2026-05-22T18:00:00Z",
        "calls": [{"strike": 530.0, "option_type": "call", "open_interest": 1000}],
        "puts": [],
    }
    yf.get_option_chain.return_value = chain

    md = _facade(yf_mock=yf)
    result = md.get_option_chain("SPY", "2026-06-20")

    yf.get_option_chain.assert_called_once_with("SPY", "2026-06-20")
    assert result["underlying"] == "SPY"
    assert result["spot"] == 530.0
    assert len(result["calls"]) == 1


# ---------------------------------------------------------------------------
# read_option_snapshots
# ---------------------------------------------------------------------------


def test_read_option_snapshots_delegates_to_yfinance_with_lookback():
    yf = MagicMock()
    snapshots = [
        {"as_of": "2026-05-22T18:00:00Z", "spot": 530.0, "contracts": []},
    ]
    yf.read_option_snapshots.return_value = snapshots

    md = _facade(yf_mock=yf)
    result = md.read_option_snapshots("SPY", lookback_days=90)

    yf.read_option_snapshots.assert_called_once_with("SPY", lookback_days=90)
    assert result == snapshots


def test_read_option_snapshots_default_lookback_is_252():
    yf = MagicMock()
    yf.read_option_snapshots.return_value = []

    md = _facade(yf_mock=yf)
    md.read_option_snapshots("AAPL")

    yf.read_option_snapshots.assert_called_once_with("AAPL", lookback_days=252)


# ---------------------------------------------------------------------------
# RuntimeError when yfinance client is absent
# ---------------------------------------------------------------------------


def test_option_methods_raise_when_no_yfinance_client():
    md = MarketData(fmp_client=MagicMock(), yfinance_client=None)

    with pytest.raises(RuntimeError, match="yfinance client"):
        md.get_option_expiries("SPY")

    with pytest.raises(RuntimeError, match="yfinance client"):
        md.get_option_chain("SPY", "2026-06-20")

    with pytest.raises(RuntimeError, match="yfinance client"):
        md.snapshot_option_chain("SPY")

    with pytest.raises(RuntimeError, match="yfinance client"):
        md.read_option_snapshots("SPY")
