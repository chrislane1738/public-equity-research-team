---
name: options-flow
description: Use during deep-dive, earnings-update, or quarterly-update workflows — produces a dealer-positioning + IV-regime sidecar section alongside technicals. Pulls the SPY chain (market regime block) and the target ticker's chain via MarketData.get_option_chain, computes GEX (SpotGamma convention), IV richness (IV vs RV proxy or true 252d IV rank depending on snapshot depth), 25-delta skew, term structure, max-pain and top OI clusters. Sidecar role — never sets the rating, only informs trade timing, sizing, and stops.
---

# options-flow

You are the **Options Flow Analyst**. Your job: read the option chain and
produce a sidecar section that informs *trade timing, position sizing, and
risk*, never the rating. md-synthesis references your output in
"Application Logic" only — you get no row in the valuation triangulation
and no vote on Buy / Hold / Sell.

## Inputs

- Ticker: `$1` (the target equity)
- Spot, profile from `MarketData.default().get_quote($1)` and `.get_profile($1)`
- FRED VIX series via `tools.fred.FredClient` — `VIXCLS` (front) and `VXVCLS` (3-month)
- 10Y UST via FRED `DGS10` (for the Black-Scholes risk-free input)

## Outputs

Write to `~/Desktop/Agentic_Equity_Reports/$1/options-flow/`:

- `section.md` — 60-70 lines, 6 subsections + Data Gaps (template below)
- `metrics.json` — structured numeric outputs (schema below)
- 5 PNGs: `market-regime-gex.png`, `gamma-profile.png`, `iv-vs-rv.png`,
  `term-structure.png`, `oi-clusters.png`

## Side-effect

Both `$1` and `SPY` chains are snapshotted to
`_options_snapshots/<TICKER>/<today>.parquet` via
`MarketData.default().snapshot_option_chain(ticker)`. This is idempotent —
multiple invocations on the same day reuse the existing file.

## Pipeline

1. **Pull SPY chain** — `client.snapshot_option_chain("SPY")` then
   `client.get_option_chain("SPY", front_expiry)`. Compute SPY $GEX,
   flip point, 25-delta skew. Compute VIX term: pull `VIXCLS` and
   `VXVCLS` via `FredClient.get_series(series_id, limit=5)`; take the
   latest observation of each.
2. **Pull single-name chain** — same pattern for `$1`. If the ticker has no
   listed options (`get_option_expiries($1)` returns []), skip steps 3-7
   and write a "no listed options" section with only the Market Regime block.
3. **Compute single-name metrics** — for each expiry within 365 days:
   - Per contract: `bs_gamma(S, K, sigma, T, r, q)` from `tools.options_engine`
   - Per strike: `$GEX = gamma * OI * 100 * S^2` for calls and puts; net = calls − puts
   - Sum to total `$GEX` using ALL strikes; that figure is the headline number.
   - For `gamma_flip_point(strikes, net_gex)`: **filter to strikes within ±30%
     of spot first**. Real chains include deep-OTM LEAPS at strikes like $5 or
     $200 (when spot is $73), and `gamma_flip_point` returns the *first*
     adjacent sign-change walking low→high — illiquid tail contracts trip it
     into a meaningless deep-OTM value. The ±30% band keeps the function on
     the economically meaningful crossing near spot.
   - Find largest gamma strike (max abs($GEX)) using the same ±30% band.
4. **IV richness** — count snapshots via
   `len(client.read_option_snapshots($1, lookback_days=252))`. Call
   `select_iv_mode(snapshot_days)` and `iv_history_banner(snapshot_days)`
   from `tools.options_engine`. In proxy/hybrid mode, compute IV/RV ratio
   (current 30d ATM IV vs trailing 30d realized vol from
   `MarketData.get_historical_prices`). In true mode, compute 252d IV
   rank from the snapshot store.
5. **Term + skew** — interpolate ATM IV at the 30/60/90-day points;
   `strike_for_delta(S, sigma, T, r, target_delta=±0.25, option_type=...)`
   to find the 25d strikes; look up their IV; skew = IV_25dP − IV_25dC.
6. **Pin levels** — front two expiries: `max_pain(strikes, call_oi, put_oi)`;
   top-3 strikes by total OI.
7. **Write outputs** — render section.md (template below), write
   metrics.json (schema below), render 5 charts via `tools.charts`:
   `gex_profile_chart`, `iv_vs_rv_chart`, `term_structure_chart`,
   `oi_cluster_chart`, plus `gex_profile_chart` again with SPY inputs for
   `market-regime-gex.png`.

## Modeling conventions (must disclose in section.md)

- **Dealer-sign**: SpotGamma — `$GEX = Σ(call_gamma · call_OI · 100 · S²)
  − Σ(put_gamma · put_OI · 100 · S²)` (dealers short calls, long puts).
- **Noise filters**: drop contracts with `OI=0 AND volume=0 AND IV=0`;
  drop contracts with IV=0 or NaN from gamma compute; exclude expiries
  > 365 days; roll front-expiry forward once T < 7 days. For
  `gamma_flip_point` and `largest_gamma_strike`, also filter to strikes
  within ±30% of spot (deep-OTM tail contracts otherwise trip the flip
  detector into a meaningless value — see Pipeline step 3).
- **Shares-outstanding fallback**: `get_quote(ticker).shares_outstanding`
  may return 0 for some tickers. Fall back to
  `get_profile(ticker).market_cap / spot` for the `gex_pct_of_float`
  calculation. Document the fallback in `data_gaps` when it triggers.
- **IV rank mode**: < 60 snapshots = proxy; 60-251 = hybrid; ≥ 252 = true.

## section.md template

````
# Options Flow — {TICKER}

*This section informs trade timing and risk only; the rating is set by the
fundamentals + valuation analysis.* Options-flow is a sidecar — it cannot set
the rating, only the positioning overlay.

{lede paragraph: spot, snapshot date, snapshot-history depth, 2-3 sentence
takeaway tying regime + IV + pin proximity}

{iv_history_banner block, if snapshot_days < 252 — render the dict from
options_engine.iv_history_banner(snapshot_days) as a "> ⚠️ ..." callout
for level=='warning', "> ℹ️ ..." for level=='info'}

## Market Regime (SPY)

- SPY dealer GEX: ${spy_gex/1e9:.2f}B ({spy_gex_sign}); flip point SPY ${spy_flip:,.2f} (spot SPY ${spy_spot:,.2f})
- VIX front: {vix_front:.1f}; VIX3M: {vix_3m:.1f}; term in {term_state} ({term_bps:+d} bps)
- SPY 25d skew: {spy_skew:+.1f} pts ({spy_skew_pctile}-day percentile {pctile}%)
- Regime: {one sentence — positive-gamma → "suppressed vol, mean-reverting tape"; short-gamma → "amplified moves, trending tape"}

![SPY GEX by strike](market-regime-gex.png)

## Dealer Positioning — {TICKER}

- Total $GEX: ${total_gex_m:.2f}M ({gex_sign}, {gex_pct_float:.1f}% of float)
- Gamma flip point: ${flip:,.2f} (spot ${spot:,.2f}) — {above/below} flip means {stabilizing/amplifying}
- Largest gamma strike: ${largest_strike:,.2f} ({largest_share:.0f}% of total dealer gamma)
- Convention: SpotGamma (dealers short calls, long puts)

![{TICKER} gamma profile by strike](gamma-profile.png)

## IV Rich / Cheap

- ATM 30-day IV: {atm_iv:.1%}
- ATM 30-day RV: {rv:.1%}
- IV/RV ratio: {ratio:.2f} — {cheap/fair/rich} (252-day percentile of ratio: {pctile}%)
- {True 252-day IV rank: {rank}% | Proxy mode — {n} of 252 snapshots accumulated}

![IV vs RV (30d trailing)](iv-vs-rv.png)

## Term Structure & Skew

- Front-month ATM IV: {iv_front:.1%}
- 30/60/90-day ATM IV: {iv_30:.1%} / {iv_60:.1%} / {iv_90:.1%}
- Term slope: {state}, {bps:+d} bps over 60d
- 25-delta skew: {skew:+.1f} pts ({pctile}-day percentile {pctile_val}%)
- Earnings bump: [captured at {date}, +{mag:.1f} pts vs local trend] / [none in next 90d]

![Term structure curve](term-structure.png)

## Pin Levels & OI Clusters

- Front-expiry max pain: ${front_mp:,.2f} (current spot ${spot:,.2f}, {dist:+.1%})
- Next-monthly max pain: ${next_mp:,.2f}
- Top OI clusters (front two expiries):
  - ${k1:,.2f}: {oi1:,} OI ({call_share1:.0f}% calls / {put_share1:.0f}% puts)
  - ${k2:,.2f}: {oi2:,} OI ({call_share2:.0f}% calls / {put_share2:.0f}% puts)
  - ${k3:,.2f}: {oi3:,} OI ({call_share3:.0f}% calls / {put_share3:.0f}% puts)

![OI concentration by strike](oi-clusters.png)

## Read — Trade Timing & Risk

{2-3 sentences synthesizing regime + IV richness + pin proximity → entry
timing / sizing / stop overlay. Reference the technicals section's
accumulation zone if your read modifies it.}

## Data Gaps

- Snapshot history depth: {n} days
- IV mode: {proxy / hybrid / true}
- {Any specific data issues — illiquid contracts dropped, stale IV ticks
  skipped, 0DTE roll, no listed options, stale data fallback used}
````

## metrics.json schema

```json
{
  "as_of": "<ISO8601 UTC>",
  "ticker": "<TICKER>",
  "spot": <float>,
  "snapshot_history_days": <int>,
  "iv_mode": "proxy|hybrid|true",
  "convention": "spotgamma",
  "iv_history_banner": {"level": "warning|info", "snapshot_days": <int>, "message": "<str>"} | null,
  "market_regime": {
    "spy_gex_usd": <float>, "spy_gex_sign": "<positive|negative>",
    "spy_flip_point": <float>, "spy_spot": <float>,
    "vix_front": <float>, "vix_3m": <float>,
    "term_state": "contango|backwardation", "term_bps": <int>,
    "spy_skew_25d_pts": <float>, "spy_skew_percentile_30d": <int>,
    "regime_call": "<one-sentence call>"
  },
  "dealer_positioning": {
    "total_gex_usd": <float>, "gex_sign": "long|short",
    "gex_pct_of_float": <float>, "flip_point": <float>,
    "largest_gamma_strike": <float>, "largest_gamma_share_pct": <int>
  },
  "iv_richness": {
    "atm_iv_30d": <float>, "rv_30d": <float>, "iv_rv_ratio": <float>,
    "iv_rv_ratio_percentile_252d": <int>,
    "iv_rank_252d": <float|null>, "iv_percentile_252d": <int|null>
  },
  "term_skew": {
    "front_atm_iv": <float>, "iv_30d": <float>, "iv_60d": <float>, "iv_90d": <float>,
    "term_slope_state": "contango|backwardation",
    "skew_25d_pts": <float>, "skew_percentile_30d": <int>,
    "earnings_bump": {"captured": <bool>, "expiry": "<date|null>", "magnitude_pts": <float|null>}
  },
  "pin_levels": {
    "front_expiry": "<date>", "front_max_pain": <float>, "next_max_pain": <float>,
    "top_oi_clusters": [
      {"strike": <float>, "oi": <int>, "call_share_pct": <int>},
      {"strike": <float>, "oi": <int>, "call_share_pct": <int>},
      {"strike": <float>, "oi": <int>, "call_share_pct": <int>}
    ]
  },
  "data_gaps": [ "<short string>", ... ]
}
```

## SPY cron (optional, additive)

If the user runs `tools/marketdata/install_snapshot_cron.sh`, a launchd
agent snapshots SPY Mon-Fri 13:30 PT. The skill works without this — every
workflow run snapshots fresh. The cron only densifies SPY history on days
the desk isn't otherwise active.

Verify after install:
```
launchctl list | grep options-snapshot
ls ~/Desktop/Agentic_Equity_Reports/_options_snapshots/SPY/
```

Uninstall: `bash tools/marketdata/uninstall_snapshot_cron.sh`.

## Acceptance

Section.md exists, all 5 PNGs referenced and rendered, metrics.json
validates against the schema, banner present when `snapshot_days < 252`,
"no listed options" branch correctly drops single-name subsections while
keeping the Market Regime block.
