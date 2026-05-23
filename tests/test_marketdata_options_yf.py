"""Unit tests for the yfinance options surface — fully mocked, no network."""
import datetime as dt
from pathlib import Path
from unittest import mock

import pandas as pd
import pytest

from tools.marketdata.yfinance import YFinanceClient


def _fake_chain_df(strikes, oi, iv, side="call"):
    """Build a yfinance-shaped option-chain DataFrame."""
    n = len(strikes)
    return pd.DataFrame({
        "contractSymbol": [f"FAKE-{s}-{side}" for s in strikes],
        "lastTradeDate": [pd.Timestamp("2026-05-20T15:30:00Z")] * n,
        "strike": strikes,
        "lastPrice": [1.0] * n,
        "bid": [0.95] * n,
        "ask": [1.05] * n,
        "change": [0.0] * n,
        "percentChange": [0.0] * n,
        "volume": [100] * n,
        "openInterest": oi,
        "impliedVolatility": iv,
        "inTheMoney": [False] * n,
        "contractSize": ["REGULAR"] * n,
        "currency": ["USD"] * n,
    })


def test_get_option_expiries_returns_list_of_iso_dates():
    with mock.patch("tools.marketdata.yfinance.yf") as fake_yf:
        fake_yf.Ticker.return_value.options = ("2026-05-29", "2026-06-19", "2026-09-18")
        c = YFinanceClient()
        result = c.get_option_expiries("AAPL")
        assert result == ["2026-05-29", "2026-06-19", "2026-09-18"]


def test_get_option_chain_normalizes_to_interface_shape():
    fake_calls = _fake_chain_df([95.0, 100.0, 105.0], [100, 500, 300], [0.30, 0.28, 0.32], side="call")
    fake_puts = _fake_chain_df([95.0, 100.0, 105.0], [200, 600, 250], [0.35, 0.33, 0.30], side="put")

    with mock.patch("tools.marketdata.yfinance.yf") as fake_yf:
        opt = mock.MagicMock()
        opt.calls = fake_calls
        opt.puts = fake_puts
        fake_yf.Ticker.return_value.option_chain.return_value = opt
        fake_yf.Ticker.return_value.fast_info = {"last_price": 101.50}

        c = YFinanceClient()
        chain = c.get_option_chain("AAPL", "2026-05-29")

    assert chain["underlying"] == "AAPL"
    assert chain["expiry"] == "2026-05-29"
    assert chain["spot"] == 101.50
    assert "as_of" in chain
    assert len(chain["calls"]) == 3
    assert chain["calls"][0]["strike"] == 95.0
    assert chain["calls"][0]["option_type"] == "call"
    assert chain["calls"][0]["open_interest"] == 100
    assert chain["calls"][0]["implied_volatility"] == pytest.approx(0.30)
    assert len(chain["puts"]) == 3
    assert chain["puts"][0]["option_type"] == "put"


def test_get_option_chain_empty_when_no_options():
    with mock.patch("tools.marketdata.yfinance.yf") as fake_yf:
        opt = mock.MagicMock()
        opt.calls = pd.DataFrame()
        opt.puts = pd.DataFrame()
        fake_yf.Ticker.return_value.option_chain.return_value = opt
        fake_yf.Ticker.return_value.fast_info = {"last_price": 50.0}

        c = YFinanceClient()
        chain = c.get_option_chain("NOOPT", "2026-05-29")

    assert chain["calls"] == []
    assert chain["puts"] == []


def test_get_option_chain_drops_pure_noise_rows():
    """Rows with OI=0 AND volume=0 AND IV=0 are dropped; rows with any non-zero
    value survive."""
    import numpy as np

    # Three rows: pure-noise (dropped), IV-only (kept), all-real (kept)
    calls_df = pd.DataFrame({
        "contractSymbol": ["FAKE-95", "FAKE-100", "FAKE-105"],
        "lastTradeDate": [pd.Timestamp("2026-05-20T15:30:00Z")] * 3,
        "strike": [95.0, 100.0, 105.0],
        "lastPrice": [0.0, 1.00, 1.50],
        "bid": [0.0, 0.95, 1.45],
        "ask": [0.0, 1.05, 1.55],
        "change": [0.0, 0.0, 0.0],
        "percentChange": [0.0, 0.0, 0.0],
        "volume": [0, 0, 250],
        "openInterest": [0, 0, 500],
        "impliedVolatility": [0.0, 0.30, 0.32],
        "inTheMoney": [False, False, False],
        "contractSize": ["REGULAR"] * 3,
        "currency": ["USD"] * 3,
    })
    puts_df = calls_df.copy()

    with mock.patch("tools.marketdata.yfinance.yf") as fake_yf:
        opt = mock.MagicMock()
        opt.calls = calls_df
        opt.puts = puts_df
        fake_yf.Ticker.return_value.option_chain.return_value = opt
        fake_yf.Ticker.return_value.fast_info = {"last_price": 100.0}

        c = YFinanceClient()
        chain = c.get_option_chain("AAPL", "2026-05-29")

    # Row 0 (pure noise) dropped; rows 1 (IV-only) and 2 (all-real) kept.
    assert len(chain["calls"]) == 2
    assert chain["calls"][0]["strike"] == 100.0
    assert chain["calls"][1]["strike"] == 105.0


def test_get_option_chain_handles_nan_open_interest():
    """yfinance returns float64 NaN for missing OI on partial-data contracts —
    must not crash."""
    import numpy as np

    df = pd.DataFrame({
        "contractSymbol": ["FAKE-100"],
        "lastTradeDate": [pd.Timestamp("2026-05-20T15:30:00Z")],
        "strike": [100.0],
        "lastPrice": [1.00], "bid": [0.95], "ask": [1.05],
        "change": [0.0], "percentChange": [0.0],
        "volume": [np.nan],          # NaN — partial data
        "openInterest": [np.nan],    # NaN
        "impliedVolatility": [0.30], # IV is real → row survives noise filter
        "inTheMoney": [False],
        "contractSize": ["REGULAR"], "currency": ["USD"],
    })

    with mock.patch("tools.marketdata.yfinance.yf") as fake_yf:
        opt = mock.MagicMock()
        opt.calls = df
        opt.puts = pd.DataFrame()
        fake_yf.Ticker.return_value.option_chain.return_value = opt
        fake_yf.Ticker.return_value.fast_info = {"last_price": 100.0}

        c = YFinanceClient()
        chain = c.get_option_chain("AAPL", "2026-05-29")

    assert len(chain["calls"]) == 1
    assert chain["calls"][0]["open_interest"] == 0   # NaN → 0
    assert chain["calls"][0]["volume"] == 0          # NaN → 0
    assert chain["calls"][0]["implied_volatility"] == pytest.approx(0.30)


def test_snapshot_option_chain_idempotent(tmp_path, monkeypatch):
    """Writing twice on the same day returns the same path; only one file on disk."""
    monkeypatch.setattr("tools.settings.RESEARCH_DIR", tmp_path)

    with mock.patch("tools.marketdata.yfinance.yf") as fake_yf:
        fake_yf.Ticker.return_value.options = ("2026-05-29",)
        opt = mock.MagicMock()
        opt.calls = _fake_chain_df([100.0], [500], [0.30], side="call")
        opt.puts = _fake_chain_df([100.0], [400], [0.32], side="put")
        fake_yf.Ticker.return_value.option_chain.return_value = opt
        fake_yf.Ticker.return_value.fast_info = {"last_price": 100.0}

        c = YFinanceClient()
        p1 = c.snapshot_option_chain("AAPL")
        p2 = c.snapshot_option_chain("AAPL")

    assert p1 == p2
    assert p1.exists()
    # Only one file in the AAPL dir.
    aapl_dir = tmp_path / "_options_snapshots" / "AAPL"
    assert len(list(aapl_dir.glob("*.parquet"))) == 1


def test_read_option_snapshots_returns_chronological(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.settings.RESEARCH_DIR", tmp_path)
    aapl = tmp_path / "_options_snapshots" / "AAPL"
    aapl.mkdir(parents=True)
    for d in ("2026-05-18", "2026-05-19", "2026-05-20"):
        df = pd.DataFrame({
            "expiry": ["2026-05-29"],
            "option_type": ["call"],
            "strike": [100.0],
            "implied_volatility": [0.30],
            "open_interest": [500],
            "volume": [10],
            "bid": [1.0], "ask": [1.1], "last": [1.05], "in_the_money": [False],
            "as_of": [f"{d}T20:30:00Z"],
            "spot": [100.0],
            "underlying": ["AAPL"],
        })
        df.to_parquet(aapl / f"{d}.parquet", engine="pyarrow", compression="snappy")

    c = YFinanceClient()
    snaps = c.read_option_snapshots("AAPL", lookback_days=10)

    assert len(snaps) == 3
    dates = [s["as_of"][:10] for s in snaps]
    assert dates == sorted(dates)  # chronological
