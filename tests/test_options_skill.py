"""End-to-end deterministic test for the options-flow Python helpers.

Skills are LLM-driven, so we don't call the model here. We verify the
deterministic chain → metrics + charts pipeline against synthetic
fixtures, matching the canonical-helpers approach used elsewhere.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from tools import charts, options_engine

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "options_chains"


def _build_synthetic_chain(ticker: str, spot: float, n_strikes: int = 30):
    """Generate one synthetic single-expiry chain rows (calls + puts) as a list[dict]."""
    rows = []
    width = spot * 0.20 / max(n_strikes - 1, 1)
    expiry = "2026-06-19"
    as_of = "2026-05-20T20:30:00Z"
    for i in range(n_strikes):
        K = round(spot * 0.90 + i * width, 2)
        for side in ("call", "put"):
            oi = max(50, int(2000 * (1 - abs(K - spot) / (0.30 * spot))))
            iv = 0.30 + 0.10 * abs(K - spot) / spot  # smile
            rows.append({
                "strike": float(K),
                "option_type": side,
                "bid": 0.95,
                "ask": 1.05,
                "last": 1.00,
                "volume": 100,
                "open_interest": oi,
                "implied_volatility": iv,
                "in_the_money": (side == "call" and K < spot) or (side == "put" and K > spot),
                "expiry": expiry,
                "as_of": as_of,
                "spot": float(spot),
                "underlying": ticker,
            })
    return rows


@pytest.fixture(scope="module", autouse=True)
def _build_fixtures():
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    for ticker, spot, name in [
        ("AAPL", 100.0, "AAPL_2026-05-20.parquet"),
        ("SPY", 540.0, "SPY_2026-05-20.parquet"),
    ]:
        path = FIXTURE_DIR / name
        df = pd.DataFrame(_build_synthetic_chain(ticker, spot))
        df.to_parquet(path, engine="pyarrow", compression="snappy")
    # No-options fixture: empty DataFrame with the schema columns.
    empty = pd.DataFrame(columns=[
        "strike", "option_type", "bid", "ask", "last", "volume",
        "open_interest", "implied_volatility", "in_the_money",
        "expiry", "as_of", "spot", "underlying",
    ])
    empty.to_parquet(FIXTURE_DIR / "NOOPTIONS_empty.parquet", engine="pyarrow", compression="snappy")
    yield


def test_engine_produces_metrics_from_synthetic_chain():
    df = pd.read_parquet(FIXTURE_DIR / "AAPL_2026-05-20.parquet")
    spot = float(df["spot"].iloc[0])
    r = 0.045
    T = (pd.Timestamp("2026-06-19") - pd.Timestamp("2026-05-20")).days / 365

    # Compute per-strike $GEX.
    strikes = sorted(df["strike"].unique())
    call_gex = []
    put_gex = []
    for K in strikes:
        cmask = (df["strike"] == K) & (df["option_type"] == "call")
        pmask = (df["strike"] == K) & (df["option_type"] == "put")
        c_oi = int(df.loc[cmask, "open_interest"].sum())
        p_oi = int(df.loc[pmask, "open_interest"].sum())
        c_iv = float(df.loc[cmask, "implied_volatility"].iloc[0])
        p_iv = float(df.loc[pmask, "implied_volatility"].iloc[0])
        c_g = options_engine.bs_gamma(spot, K, c_iv, T, r) * c_oi * 100 * spot * spot
        p_g = options_engine.bs_gamma(spot, K, p_iv, T, r) * p_oi * 100 * spot * spot
        call_gex.append(c_g)
        put_gex.append(p_g)

    net = [c - p for c, p in zip(call_gex, put_gex)]
    flip = options_engine.gamma_flip_point(strikes, net)
    total_gex = sum(net)
    mp = options_engine.max_pain(
        strikes,
        [int(df[(df["strike"] == K) & (df["option_type"] == "call")]["open_interest"].sum()) for K in strikes],
        [int(df[(df["strike"] == K) & (df["option_type"] == "put")]["open_interest"].sum()) for K in strikes],
    )
    assert flip is not None
    assert 0.80 * spot <= flip <= 1.20 * spot
    assert mp is not None
    assert isinstance(total_gex, float)


def test_charts_render_from_synthetic_chain(tmp_path):
    df = pd.read_parquet(FIXTURE_DIR / "SPY_2026-05-20.parquet")
    strikes = sorted(df["strike"].unique())
    call_oi = [int(df[(df["strike"] == K) & (df["option_type"] == "call")]["open_interest"].sum()) for K in strikes]
    put_oi = [int(df[(df["strike"] == K) & (df["option_type"] == "put")]["open_interest"].sum()) for K in strikes]
    charts.oi_cluster_chart(
        strikes=strikes, call_oi=call_oi, put_oi=put_oi,
        max_pain=540.0, spot=540.0,
        path=tmp_path / "oi.png", title="SPY OI smoke",
    )
    assert (tmp_path / "oi.png").stat().st_size > 1000


def test_no_options_fixture_loads_empty():
    df = pd.read_parquet(FIXTURE_DIR / "NOOPTIONS_empty.parquet")
    assert df.empty
