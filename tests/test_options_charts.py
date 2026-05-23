"""Smoke tests for the four new options charts — just verify the PNG is written."""
from pathlib import Path

from tools.charts import (
    gex_profile_chart,
    iv_vs_rv_chart,
    oi_cluster_chart,
    term_structure_chart,
)


def test_gex_profile_chart_writes_png(tmp_path: Path):
    path = tmp_path / "gex.png"
    gex_profile_chart(
        strikes=[90, 95, 100, 105, 110],
        call_gex=[1.0, 2.0, 3.0, 2.0, 1.0],
        put_gex=[0.5, 1.0, 2.0, 1.5, 1.0],
        flip_point=100.0,
        spot=102.0,
        path=path,
        title="Test GEX profile",
    )
    assert path.exists()
    assert path.stat().st_size > 1000  # real PNG, not empty


def test_iv_vs_rv_chart_writes_png(tmp_path: Path):
    path = tmp_path / "iv.png"
    iv_vs_rv_chart(
        dates=["2026-05-15", "2026-05-16", "2026-05-17", "2026-05-18", "2026-05-19"],
        iv_series=[0.60, 0.61, 0.62, 0.61, 0.60],
        rv_series=[0.58, 0.59, 0.60, 0.59, 0.58],
        path=path,
        title="Test IV vs RV",
    )
    assert path.exists()
    assert path.stat().st_size > 1000


def test_term_structure_chart_writes_png(tmp_path: Path):
    path = tmp_path / "term.png"
    term_structure_chart(
        dtes=[10, 30, 60, 90],
        atm_ivs=[0.62, 0.60, 0.58, 0.56],
        earnings_dte=33,
        path=path,
        title="Test term structure",
    )
    assert path.exists()
    assert path.stat().st_size > 1000


def test_oi_cluster_chart_writes_png(tmp_path: Path):
    path = tmp_path / "oi.png"
    oi_cluster_chart(
        strikes=[90, 95, 100, 105, 110],
        call_oi=[100, 500, 2000, 1500, 300],
        put_oi=[400, 800, 1500, 700, 200],
        max_pain=100.0,
        spot=102.0,
        path=path,
        title="Test OI clusters",
    )
    assert path.exists()
    assert path.stat().st_size > 1000
