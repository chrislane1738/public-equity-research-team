# Options Flow — NVDA

*This section informs trade timing and risk only; the rating is set by the
fundamentals + valuation analysis.* Options-flow is a sidecar — it cannot set
the rating, only the positioning overlay.

Spot $545.20 as of 2026-05-20. Snapshot history: 7 days (proxy mode). SPY
sits in positive-gamma above its flip; NVDA dealers are short-gamma below
$542 with the front-expiry max-pain magnet at $540, arguing for letting
price come to the $538-540 shelf rather than chasing strength here.

> ⚠️ **IV-history proxy mode** — 7 of 252 snapshot days accumulated.
> Reporting IV/RV ratio percentile, not true IV rank.

## Market Regime (SPY)

- SPY dealer GEX: $1.24B (positive); flip point SPY $547.20 (spot SPY $543.10)
- VIX front: 16.4; VIX3M: 17.8; term in contango (+140 bps)
- SPY 25d skew: +6.4 pts (30-day percentile 32%)
- Regime: positive-gamma above flip — suppressed vol, mean-reverting tape

![SPY GEX by strike](market-regime-gex.png)

## Dealer Positioning — NVDA

- Total $GEX: $4.2M (short, 1.2% of float)
- Gamma flip point: $542.00 (spot $545.20) — above flip means stabilizing
- Largest gamma strike: $550.00 (18% of total dealer gamma)
- Convention: SpotGamma (dealers short calls, long puts)

![NVDA gamma profile by strike](gamma-profile.png)

## IV Rich / Cheap

- ATM 30-day IV: 42.1%
- ATM 30-day RV: 43.8%
- IV/RV ratio: 0.96 — fair (252-day percentile of ratio: 28%)
- Proxy mode — 7 of 252 snapshots accumulated

![IV vs RV (30d trailing)](iv-vs-rv.png)

## Term Structure & Skew

- Front-month ATM IV: 38.5%
- 30/60/90-day ATM IV: 42.1% / 44.6% / 46.2%
- Term slope: contango, +770 bps over 60d
- 25-delta skew: +7.2 pts (30-day percentile 38%)
- Earnings bump: captured at 2026-08-21, +4.8 pts vs local trend

![Term structure curve](term-structure.png)

## Pin Levels & OI Clusters

- Front-expiry max pain: $540.00 (current spot $545.20, +1.0%)
- Next-monthly max pain: $545.00
- Top OI clusters (front two expiries):
  - $540.00: 24,500 OI (54% calls / 46% puts)
  - $550.00: 18,200 OI (61% calls / 39% puts)
  - $530.00: 14,800 OI (39% calls / 61% puts)

![OI concentration by strike](oi-clusters.png)

## Read — Trade Timing & Risk

Above-flip + fair IV + first OI cluster at $540 puts a near-term support
shelf at $538-540, two ATR below spot. Wait for price to come to that band
rather than chase a stretched move; if NVDA breaks below $540 it falls into
the dealer-short-gamma zone with the $530 cluster as the next magnet.

## Data Gaps

- Snapshot history depth: 7 days
- IV mode: proxy
- 0DTE expiry rolled forward to 2026-05-29; no data issues this run
