"""Cron entrypoint — pull today's SPY option chain and write a parquet snapshot.

Invoked by launchd Mon-Fri at 13:30 PT (16:30 ET). Three short-circuits:

1. Idempotency — if today's snapshot already exists at
   `RESEARCH_DIR/_options_snapshots/SPY/<YYYY-MM-DD>.parquet`, exit clean.
2. Market-closed guard — if the latest SPY 1d candle is older than today − 1d,
   the market hasn't traded (weekend/holiday); exit clean.
3. Happy path — call YFinanceClient.snapshot_option_chain("SPY").

Exit code is always 0 unless the snapshot call itself raises (then 1).
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

from tools import settings
from tools.marketdata.yfinance import YFinanceClient


def _latest_spy_candle() -> pd.DataFrame:
    """Most recent SPY daily candle from yfinance (1d period)."""
    return yf.Ticker("SPY").history(period="5d", interval="1d", auto_adjust=False)


def _today_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


def _snapshot_path() -> Path:
    return Path(settings.RESEARCH_DIR) / "_options_snapshots" / "SPY" / f"{_today_iso()}.parquet"


def main() -> int:
    # 1. Idempotency.
    path = _snapshot_path()
    if path.exists():
        print(f"snapshot already captured for {_today_iso()}, skipping ({path})")
        return 0

    # 2. Market-closed guard.
    bars = _latest_spy_candle()
    if bars is None or bars.empty:
        print("no SPY candle available — exiting (assume market closed)")
        return 0
    last_bar = pd.to_datetime(bars["Date"].iloc[-1] if "Date" in bars.columns else bars.index[-1])
    today_utc = pd.Timestamp.now(tz="UTC")
    if (today_utc - last_bar).days > 1:
        print(f"market closed today, no snapshot (last SPY bar: {last_bar.date()})")
        return 0

    # 3. Happy path.
    client = YFinanceClient()
    try:
        written = client.snapshot_option_chain("SPY")
    except Exception as e:
        print(f"ERROR snapshotting SPY: {e}", file=sys.stderr)
        return 1
    print(f"snapshot written: {written}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
