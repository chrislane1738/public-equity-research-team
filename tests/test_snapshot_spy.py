"""Cron entrypoint tests — fully mocked, no network."""
import datetime as dt
from pathlib import Path
from unittest import mock

import pandas as pd
import pytest

from tools.marketdata import snapshot_spy


def test_idempotent_when_snapshot_already_exists(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("tools.settings.RESEARCH_DIR", tmp_path)
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    p = tmp_path / "_options_snapshots" / "SPY" / f"{today}.parquet"
    p.parent.mkdir(parents=True)
    p.write_bytes(b"existing")

    rc = snapshot_spy.main()

    out = capsys.readouterr().out
    assert rc == 0
    assert "snapshot already captured" in out
    assert p.read_bytes() == b"existing"  # untouched


def test_market_closed_guard_exits_clean(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("tools.settings.RESEARCH_DIR", tmp_path)
    stale_bar = pd.DataFrame({
        "Date": [pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=3)],
        "Close": [543.0],
    })
    with mock.patch.object(snapshot_spy, "_latest_spy_candle", return_value=stale_bar):
        rc = snapshot_spy.main()
    out = capsys.readouterr().out
    assert rc == 0
    assert "market closed" in out


def test_happy_path_invokes_snapshot(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("tools.settings.RESEARCH_DIR", tmp_path)
    fresh_bar = pd.DataFrame({
        "Date": [pd.Timestamp.now(tz="UTC")],
        "Close": [543.0],
    })
    called = {}
    def fake_snapshot(self, ticker):
        called["ticker"] = ticker
        return tmp_path / f"_options_snapshots/SPY/{dt.date.today()}.parquet"
    with mock.patch.object(snapshot_spy, "_latest_spy_candle", return_value=fresh_bar), \
         mock.patch("tools.marketdata.snapshot_spy.YFinanceClient.snapshot_option_chain",
                    new=fake_snapshot):
        rc = snapshot_spy.main()
    out = capsys.readouterr().out
    assert rc == 0
    assert called["ticker"] == "SPY"
    assert "snapshot written" in out
