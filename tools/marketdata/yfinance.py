"""yfinance fallback — keyless Yahoo Finance scraping, normalized to FMP shapes."""
from datetime import datetime, timezone
from typing import Any

import yfinance as yf  # type: ignore[import-untyped]

from tools.marketdata.interface import HistoricalBar, Profile, Quote, ShortInterest, _to_float


def _normalize_chain_side(df, option_type: str) -> list[dict]:
    """Convert a yfinance calls/puts DataFrame to a list of interface-shaped dicts.

    Drops contracts with stale IV (0 or NaN) AND OI == 0 AND volume == 0 — pure
    noise — but keeps any contract where at least one of (IV, OI, volume) is real.
    """
    if df is None or df.empty:
        return []
    out: list[dict] = []
    for _, row in df.iterrows():
        oi = int(row.get("openInterest") or 0)
        vol = int(row.get("volume") or 0)
        iv = _to_float(row.get("impliedVolatility")) or 0.0
        # Drop pure-zero rows (no position, no trade, no IV).
        if oi == 0 and vol == 0 and iv == 0.0:
            continue
        out.append({
            "strike": _to_float(row.get("strike")) or 0.0,
            "option_type": option_type,
            "bid": _to_float(row.get("bid")) or 0.0,
            "ask": _to_float(row.get("ask")) or 0.0,
            "last": _to_float(row.get("lastPrice")) or 0.0,
            "volume": vol,
            "open_interest": oi,
            "implied_volatility": iv,
            "in_the_money": bool(row.get("inTheMoney", False)),
        })
    return out


def _yf_date(value) -> str:
    """Coerce a yfinance date field to ISO yyyy-mm-dd.

    yfinance reports short-interest dates as a Unix epoch (seconds, UTC), but
    occasionally as an ISO string already — handle both, return "" otherwise.
    """
    if value in (None, ""):
        return ""
    if isinstance(value, str):
        return value[:10]
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


class YFinanceClient:
    """Keyless Yahoo Finance fallback. All methods return interface-shaped dicts."""

    def get_profile(self, ticker: str) -> Profile:
        info = yf.Ticker(ticker).info or {}
        if not info or not info.get("symbol"):
            return {}
        return {
            "symbol": info.get("symbol", ticker),
            "company_name": info.get("longName") or info.get("shortName") or "",
            "industry": info.get("industry", ""),
            "sector": info.get("sector", ""),
            "sic_code": "",  # yfinance doesn't expose SIC
            "market_cap": float(info.get("marketCap", 0) or 0),
            "beta": float(info.get("beta", 0) or 0),
            "description": info.get("longBusinessSummary", ""),
            "exchange": info.get("exchange", ""),
        }

    def get_quote(self, ticker: str) -> Quote:
        info = yf.Ticker(ticker).info or {}
        if not info:
            return {}
        price = info.get("currentPrice") or info.get("regularMarketPrice") or 0
        return {
            "symbol": info.get("symbol", ticker),
            "price": float(price),
            "shares_outstanding": float(info.get("sharesOutstanding", 0) or 0),
            "fifty_two_week_high": float(info.get("fiftyTwoWeekHigh", 0) or 0),
            "fifty_two_week_low": float(info.get("fiftyTwoWeekLow", 0) or 0),
        }

    def get_short_interest(self, ticker: str) -> ShortInterest:
        """Short interest from ``yf.Ticker(ticker).info``.

        Yahoo exposes ``sharesShort``, ``shortRatio`` (days-to-cover),
        ``shortPercentOfFloat``, ``sharesShortPriorMonth`` and the corresponding
        dates. days-to-cover falls back to ``sharesShort / averageVolume`` when
        ``shortRatio`` is absent.

        ``prior_short_percent_of_float`` is ``None`` in the yfinance path:
        Yahoo does not publish a float figure as of the prior settlement date,
        so any derivation (prior shares / current float) would be inconsistent
        with the prior-period observation it claims to represent. Callers that
        want a trend signal should compare ``shares_short`` vs
        ``prior_shares_short`` instead.

        Returns ``{}`` when Yahoo carries no short-interest signal at all.
        """
        info = yf.Ticker(ticker).info or {}
        shares_short = info.get("sharesShort")
        pct_float = info.get("shortPercentOfFloat")
        if shares_short in (None, "") and pct_float in (None, ""):
            return {}

        shares_short_f = _to_float(shares_short)
        days_to_cover_f = _to_float(info.get("shortRatio"))
        if days_to_cover_f is None:
            avg_vol = _to_float(info.get("averageVolume"))
            if shares_short_f is not None and avg_vol:
                days_to_cover_f = shares_short_f / avg_vol

        prior_shares_f = _to_float(info.get("sharesShortPriorMonth"))

        return {
            "symbol": info.get("symbol", ticker),
            "shares_short": shares_short_f,
            "short_percent_of_float": _to_float(pct_float),
            "days_to_cover": days_to_cover_f,
            "as_of_date": _yf_date(info.get("dateShortInterest")),
            "prior_shares_short": prior_shares_f,
            # yfinance does not supply the float as of the prior settlement
            # date, so no genuine prior % of float can be computed here.
            "prior_short_percent_of_float": None,
            "prior_as_of_date": _yf_date(info.get("sharesShortPreviousMonthDate")),
            "source": "yfinance",
        }

    def get_historical_prices(self, ticker: str, period: str = "1y") -> list[HistoricalBar]:
        # yfinance history(period=) accepts only 1d/5d/1mo/3mo/6mo/1y/2y/5y/10y/ytd/max —
        # map any unsupported value (e.g. "3y") up to the next valid window.
        yf_period = {"3y": "5y"}.get(period, period)
        df = yf.Ticker(ticker).history(period=yf_period)
        if df is None or df.empty:
            return []
        bars: list[HistoricalBar] = []
        for idx, row in df.iterrows():
            bars.append(
                {
                    "date": idx.strftime("%Y-%m-%d"),
                    "open": float(row["Open"]),
                    "high": float(row["High"]),
                    "low": float(row["Low"]),
                    "close": float(row["Close"]),
                    "volume": float(row["Volume"]),
                }
            )
        return bars

    # ---------- options ------------------------------------------------------

    def get_option_expiries(self, ticker: str) -> list[str]:
        """Return the chain's expiry dates, ascending, as ISO strings.

        Returns an empty list if the ticker has no listed options.
        """
        expiries = yf.Ticker(ticker).options or ()
        return list(expiries)

    def get_option_chain(self, ticker: str, expiry: str) -> dict:
        """Return one expiry of an option chain, normalized to interface shape.

        Empty calls/puts lists if the ticker has no chain or the expiry is invalid.
        """
        t = yf.Ticker(ticker)
        try:
            raw = t.option_chain(expiry)
        except Exception:
            return {
                "underlying": ticker,
                "expiry": expiry,
                "spot": _to_float((t.fast_info or {}).get("last_price")) or 0.0,
                "as_of": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "calls": [],
                "puts": [],
            }
        spot = _to_float((t.fast_info or {}).get("last_price")) or 0.0
        return {
            "underlying": ticker,
            "expiry": expiry,
            "spot": spot,
            "as_of": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "calls": _normalize_chain_side(raw.calls, "call"),
            "puts": _normalize_chain_side(raw.puts, "put"),
        }

    def snapshot_option_chain(self, ticker: str) -> "Path":
        """Pull every listed expiry for *ticker* and persist the chain as parquet.

        Idempotent: if today's snapshot already exists, return its path without
        re-pulling. Returns the path of the written/existing file.
        """
        from pathlib import Path
        import pandas as pd

        from tools import settings

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        store = Path(settings.RESEARCH_DIR) / "_options_snapshots" / ticker.upper()
        store.mkdir(parents=True, exist_ok=True)
        path = store / f"{today}.parquet"
        if path.exists():
            return path

        rows: list[dict] = []
        for expiry in self.get_option_expiries(ticker):
            chain = self.get_option_chain(ticker, expiry)
            for side in ("calls", "puts"):
                for c in chain[side]:
                    rows.append({
                        **c,
                        "expiry": expiry,
                        "as_of": chain["as_of"],
                        "spot": chain["spot"],
                        "underlying": ticker.upper(),
                    })
        df = pd.DataFrame(rows)
        df.to_parquet(path, engine="pyarrow", compression="snappy")
        return path

    def read_option_snapshots(self, ticker: str, lookback_days: int = 252) -> list[dict]:
        """Read up to *lookback_days* of historical snapshots, chronologically."""
        from pathlib import Path
        import pandas as pd

        from tools import settings

        store = Path(settings.RESEARCH_DIR) / "_options_snapshots" / ticker.upper()
        if not store.exists():
            return []
        files = sorted(store.glob("*.parquet"))[-lookback_days:]
        return [
            {
                "as_of": str(df["as_of"].iloc[0]) if len(df) else "",
                "spot": float(df["spot"].iloc[0]) if len(df) else 0.0,
                "contracts": df.to_dict("records"),
            }
            for df in (pd.read_parquet(f) for f in files)
        ]
