# Options-Flow Skill — Design Spec

**Date:** 2026-05-20
**Status:** Brainstormed — ready for implementation plan
**Author:** Managing Director (desk)
**Related:** [`2026-05-12-public-equity-research-team-design.md`](2026-05-12-public-equity-research-team-design.md), [`2026-05-13-skill-based-migration-design.md`](2026-05-13-skill-based-migration-design.md)

## 1. Summary

Add a new **14th skill**, `options-flow`, to the public-equity research desk. The
skill is a **sidecar** in the posture of `technicals` — it produces a section
that informs *trade timing, position sizing, and risk*, never the rating. It
gets no row in the valuation triangulation and no vote on Buy/Hold/Sell.

The skill produces two distinct outputs in every section.md:

1. **Market-regime block (SPY)** — universal context. SPY $GEX, VIX term
   structure, SPY 25-delta skew, regime call. Applies to every report.
2. **Single-name positioning (target ticker)** — $GEX per strike with flip
   point, IV richness (IV vs RV proxy / true 252-day IV rank), term + 25-delta
   skew, max-pain + top-3 OI clusters.

Data source: **yfinance only**. FMP `/stable` was probed end-to-end with the
project's API key — it has zero options endpoints. Legacy `/api/v3/options-chain`
exists but returns HTTP 403 with a "Legacy Endpoint — only available for users
who subscribed prior August 31, 2025" gate. The skill reaches yfinance only
through new **normalized `MarketData` methods**, per the existing data-layer
preference.

A `launchd` cron snapshots SPY end-of-day each business day (Mon-Fri 16:30
local), with idempotency so missed runs don't duplicate and a market-closed
guard so non-trading days exit cleanly. The cron is real infrastructure but is
**not load-bearing**: the skill always pulls SPY fresh on any workflow run, so
the cron only densifies history on days the desk isn't otherwise active.

## 2. Goals

- Surface dealer-positioning and IV regime signals that fundamentals and
  valuation cannot see.
- Read in under 90 seconds (sidecar weight, ~60-70 numbered lines + 5 PNGs).
- Adopt the existing skill conventions: directory-style `SKILL.md`, parallel
  dispatch in Stage 3, writes to `<TICKER>/options-flow/`, html_writer renders
  inline.
- Day-1 working without external paid data; densifies (IV rank) automatically
  over weeks of snapshot accumulation.
- Provide structured `metrics.json` for downstream skills (md-synthesis,
  memo-builder, deck-builder) so no markdown re-parsing.

## 3. Non-Goals

- Setting the rating. The skill never enters the triangulation.
- Single-name historical IV depth from day one. That requires Polygon
  (~$200/mo) and is Phase-2 — see Section 10.
- Options for non-US listings or non-equity tickers.
- Trade execution / order routing. Pure analysis.
- Daily index research (the skill runs only when a covered name is touched
  via `/deep-dive`, `/earnings`, or `/update` — see Section 7).

## 4. Architecture

### 4.1 Where the skill sits in the workflow

```
Stage 1: accountant                                  (sequential — always first)
Stage 2: Checkpoint A → Checkpoint B
Stage 3: fundamentals                                (sequential, after checkpoints)
Stage 4: 6 research pods dispatched in ONE message (parallel) — was 5:
         industry-moat, comps, macro, risk-upside,
         technicals, options-flow                  ← NEW (sibling sidecar to technicals)
Stage 5: valuation (build phase)
Stage 6: md-synthesis
Stage 7: valuation (scenarios phase)
Stage 8: Checkpoint C
Stage 9: deliverables (memo + deck + html, parallel)
```

Wall-clock impact on `/deep-dive`: ~+30-60s (mostly yfinance chain walks across
expiries — the rate-limited bit). Total moves from ~10-11 min → ~11-12 min.

### 4.2 Dependencies

- **Reads from:** nothing in the workflow. Self-sufficient — pulls SPY + target
  chain itself.
- **Writes to:** `<TICKER>/options-flow/section.md`, 5 PNG charts,
  `<TICKER>/options-flow/metrics.json`.
- **Side-effects:** appends to the centralized snapshot store
  (`_options_snapshots/<TICKER>/<date>.parquet`).
- **Downstream readers:**
  - `md-synthesis` reads `metrics.json` and references the regime + pin
    proximity in "Application Logic" — never in the triangulation table.
  - `memo-builder` adds an "Options Positioning" bullet to the Risk section.
  - `deck-builder` adds an "Options Flow" slide after the Technicals slide.

### 4.3 Snapshot store layout — centralized

```
~/Desktop/Agentic_Equity_Reports/
├── _options_snapshots/                 ← cross-ticker, hidden by leading underscore
│   ├── SPY/
│   │   ├── 2026-05-20.parquet
│   │   ├── 2026-05-19.parquet
│   │   └── ...
│   ├── DUOL/
│   │   ├── 2026-05-19.parquet
│   │   └── ...
│   └── HOOD/...
├── DUOL/
│   ├── options-flow/                   ← per-report artifacts only
│   │   ├── section.md
│   │   ├── metrics.json
│   │   ├── market-regime-gex.png
│   │   ├── gamma-profile.png
│   │   ├── iv-vs-rv.png
│   │   ├── term-structure.png
│   │   └── oi-clusters.png
│   └── ...other pods...
└── HOOD/...
```

Decoupling the snapshot store from per-ticker report dirs means: (a) SPY
snapshots have a natural home (not orphaned under some random ticker), (b)
cross-ticker scans are trivial (`ls _options_snapshots/*/`), (c) wiping or
rebuilding a single report doesn't touch history.

Parquet over JSON for the snapshot files — chains are tabular, repetitive
across days, and parquet's columnar compression keeps the store small even
after a year of accumulation.

### 4.4 MarketData additions (the data-layer-preference normalized methods)

```python
# tools/marketdata/interface.py — abstract additions
def get_option_expiries(self, ticker: str) -> list[str]: ...
def get_option_chain(self, ticker: str, expiry: str) -> dict: ...
    # → {"calls": DataFrame, "puts": DataFrame, "spot": float, "as_of": datetime}
def snapshot_option_chain(self, ticker: str) -> Path: ...
    # walks all expiries; persists to _options_snapshots; idempotent (returns existing path if today's snapshot present)
def read_option_snapshots(self, ticker: str, lookback_days: int = 252) -> list[dict]: ...
    # chronological list for IV-rank computation
```

- yfinance implementation (`tools/marketdata/yfinance.py`): wraps
  `yf.Ticker(ticker).options` and `yf.Ticker(ticker).option_chain(expiry)`, with
  the existing politeness layer (sleep between calls, retry/backoff on
  rate-limit response).
- FMP adapter (`tools/marketdata/fmp.py`): all four methods raise
  `NotImplementedError("FMP /stable does not provide options data")` — single-
  file swap when/if Polygon is added.

### 4.5 html_writer integration

`tools/html_writer.py` `SECTION_ORDER` gains one entry **appended at the end**,
after `technicals` (which is currently the last section):

```python
SECTION_ORDER = [
    ("synthesis",    "Executive Summary",        "_synthesis.md"),
    ("fundamentals", "Fundamentals",             "section.md"),
    ("industry",     "Industry & Moat",          "section.md"),
    ("valuation",    "Projection & Valuation",   "section.md"),
    ("comps",        "Trading Comps",            "section.md"),
    ("macro",        "Macro & Catalysts",        "section.md"),
    ("risk",         "Risks & Upside",           "section.md"),
    ("technicals",   "Technicals",               "section.md"),
    ("options-flow", "Options Flow",             "section.md"),   # NEW — appended
]
```

(Valuation is *third* in the current render order, not last — the two tactical
sidecars `technicals` and `options-flow` close the report.)

`COMPANION_LINKS` is unchanged (the skill has no .xlsx companion).

## 5. Cron — SPY end-of-day snapshot

### 5.1 launchd plist

Per-user `LaunchAgent` at
`~/Library/LaunchAgents/com.equity-research.options-snapshot.plist`.

Key fields:

```xml
<key>Label</key>
<string>com.equity-research.options-snapshot</string>

<key>ProgramArguments</key>
<array>
  <string>/usr/bin/env</string>
  <string>python3</string>
  <string>-m</string>
  <string>tools.marketdata.snapshot_spy</string>
</array>

<key>WorkingDirectory</key>
<string>/Users/chrislane/Desktop/Claude_Code/public-equity-research-team</string>

<!-- 13:30 PT = 16:30 ET, ~30 min after US equity close, Mon-Fri. -->
<key>StartCalendarInterval</key>
<array>
  <dict><key>Weekday</key><integer>1</integer><key>Hour</key><integer>13</integer><key>Minute</key><integer>30</integer></dict>
  <dict><key>Weekday</key><integer>2</integer><key>Hour</key><integer>13</integer><key>Minute</key><integer>30</integer></dict>
  <dict><key>Weekday</key><integer>3</integer><key>Hour</key><integer>13</integer><key>Minute</key><integer>30</integer></dict>
  <dict><key>Weekday</key><integer>4</integer><key>Hour</key><integer>13</integer><key>Minute</key><integer>30</integer></dict>
  <dict><key>Weekday</key><integer>5</integer><key>Hour</key><integer>13</integer><key>Minute</key><integer>30</integer></dict>
</array>

<key>RunAtLoad</key>
<true/>

<key>StandardOutPath</key>
<string>/Users/chrislane/Library/Logs/options-snapshot.out.log</string>
<key>StandardErrorPath</key>
<string>/Users/chrislane/Library/Logs/options-snapshot.err.log</string>
```

**Time-zone:** Pacific Time (the user's local). `13:30 PT` = `16:30 ET` =
~30 min after US equity close. `StartCalendarInterval` uses launchd-local
time, so the plist is correct as-is on a PT-set Mac. Users in a different
local TZ would edit the Hour entries (16 for ET, 15 for CT, 14 for MT).

### 5.2 "Run when Mac turns on" — three triggers for robustness

1. `RunAtLoad: true` → fires once whenever the LaunchAgent loads (every login
   after boot).
2. `StartCalendarInterval` → launchd fires events missed while the Mac was
   asleep at next wake (documented launchd behavior).
3. **Idempotency in `tools/marketdata/snapshot_spy.py`:** before snapshotting,
   check `_options_snapshots/SPY/<YYYY-MM-DD>.parquet`. If today's file exists,
   exit cleanly with `"snapshot already captured for {date}, skipping"`. So
   the three triggers can fire freely without producing duplicates.

### 5.3 Market-closed guard

`snapshot_spy.py` pulls SPY's latest 1d candle. If its date is older than
today minus a small tolerance (1 day for weekend handling), it logs
`"market closed today, no snapshot"` and exits. Self-correcting around US
market holidays — no hardcoded holiday calendar needed.

### 5.4 Install / uninstall

- `tools/marketdata/install_snapshot_cron.sh` — copies the plist to
  `~/Library/LaunchAgents/`, runs
  `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.equity-research.options-snapshot.plist`.
- `tools/marketdata/uninstall_snapshot_cron.sh` — inverse:
  `launchctl bootout gui/$(id -u)/com.equity-research.options-snapshot`,
  removes the plist.
- Both documented in the skill's SKILL.md and the README.

## 6. Metrics — computation specs

### 6.1 Dealer-sign convention for $GEX

Industry-standard SpotGamma formulation:

```
$GEX = Σ(call_gamma · call_OI · 100 · S²) − Σ(put_gamma · put_OI · 100 · S²)
```

Treats dealers as **short customer call demand and long customer put demand** —
the dominant retail/institutional flow pattern. The skill writes this
convention as `convention: "spotgamma"` in `metrics.json` and discloses it in
the "Dealer Positioning" subsection of section.md every time, so the reader
knows what assumption the GEX number rests on.

### 6.2 Per-contract gamma — Black-Scholes

```
gamma = N'(d1) / (S · σ · √T)
d1    = [ln(S/K) + (r + σ²/2) · T] / (σ · √T)
```

| Input | Source |
|---|---|
| `S` (spot) | `MarketData.get_quote(ticker).price` |
| `K`, `σ` (IV), OI | yfinance chain |
| `r` (risk-free) | FRED `DGS10` via `tools.fred` |
| `T` | (expiry − today) / 365 |
| `q` (div yield) | 0 default; FMP profile for dividend payers |

### 6.3 Notional $GEX

```
$GEX_strike = gamma · OI · 100 · S²
```

Per-strike values plotted as the **gamma profile chart** (calls green, puts
red, net black). Cumulative-from-the-bottom net crossing zero = **gamma flip
point**, annotated on chart and stated as a sentence.

### 6.4 Universe filters (noise reduction)

- Drop strikes with `OI == 0 AND volume == 0`.
- Drop contracts with `impliedVolatility == 0` or `NaN`.
- Exclude expiries > 365 days from the GEX sum; surface only in a "long-dated
  OI" footnote in Data Gaps.
- Front-expiry definition rolls forward once `T < 7 days` (avoid 0DTE noise).

### 6.5 IV rank / IV-vs-RV — three modes

| Snapshots in store | Method |
|---|---|
| `< 60` | **Proxy:** `IV_ATM_30d / RV_30d` ratio, ranked against 252d RV distribution from existing price history |
| `60 – 251` | **Hybrid:** proxy ratio + partial-window percentile, both labeled `(N of 252 days)` |
| `≥ 252` | **True:** `(IV_today − IV_min_252) / (IV_max_252 − IV_min_252)` × 100, plus 252d percentile |

Mode is always reported in the section AND in `metrics.json` (`iv_mode` field).
No silent regime switch.

### 6.6 25-delta skew

For each ticker, interpolate IV at the put strike with δ ≈ −0.25 and the call
strike with δ ≈ +0.25 (deltas from same Black-Scholes inputs). `Skew = IV_25dP
− IV_25dC`. Positive = downside hedged harder (normal for equities, ~3-8 pts
typical). Skew > +12 flagged as elevated downside hedging.

### 6.7 Term structure

ATM IV (interpolated to spot) for: front expiry, ~30d, ~60d, ~90d. Plot as IV
vs DTE curve. Slope between front and 90d:

- `> 0` → contango (normal)
- `< 0` → backwardation (event premium / stress)

**Earnings-bump detection:** if FMP earnings calendar has a date within an
expiry's window AND that expiry's IV is > 5 pts above the local trend,
annotate the chart `"earnings IV bump captured at YYYY-MM-DD"`.

### 6.8 Max pain and OI clusters

Front two monthly expiries only (the magnets that actually matter into OPEX):

- **Max pain** = `argmin_K Σᵢ [call_OIᵢ · max(0, K − Kᵢ) + put_OIᵢ · max(0, Kᵢ − K)]`
- **Top-3 OI clusters** = top three strikes by `call_OI + put_OI`, with call/put
  share shown.

### 6.9 Market-regime block (SPY)

Same single-name computations applied to SPY (GEX, flip point, skew), plus
VIX from **FRED** — not yfinance — for the term-structure read. Two daily
series, both verified live and fresh:

| FRED series | Label | Used for |
|---|---|---|
| `VIXCLS` | CBOE Volatility Index: VIX | Front 30-day implied vol |
| `VXVCLS` | CBOE S&P 500 3-Month Volatility Index | 3-month implied vol |

`term_state` is `contango` when `VXVCLS > VIXCLS`, `backwardation` when
`VXVCLS < VIXCLS`. `term_bps = (VXVCLS − VIXCLS) × 100`. Both reach the
existing `tools.fred.FredClient`; no new MarketData methods needed for VIX.

Output: four bulleted readings + one-sentence regime call (see §7 template).

## 7. section.md template (target ~60-70 numbered lines)

```markdown
# Options Flow — {TICKER}

*This section informs trade timing and risk only; the rating is set by the
fundamentals + valuation analysis.* Options-flow is a sidecar — it cannot set
the rating, only the positioning overlay.

[Lede: spot, snapshot date, snapshot-history depth, 2-3 sentence takeaway]

{IV_HISTORY_BANNER (if snapshot_days < 252)}

## Market Regime (SPY)

- SPY dealer GEX: $X.XB ({sign}); flip point SPY $XXX (spot SPY $YYY)
- VIX front: XX.X; VIX3M: XX.X; term in {contango/backwardation} (XX bps)
- SPY 25d skew: +X.X pts (XX-day percentile XX%)
- Regime: [one sentence]

![SPY GEX by strike](market-regime-gex.png)

## Dealer Positioning — {TICKER}

- Total $GEX: $X.XM ({long/short gamma}, X.X% of float)
- Gamma flip point: ${X} (spot ${Y}) — {above/below} flip means {stabilizing/amplifying}
- Largest gamma strike: ${X} (X% of total dealer gamma)
- Convention: SpotGamma (dealers short calls, long puts)

![{TICKER} gamma profile by strike](gamma-profile.png)

## IV Rich / Cheap

- ATM 30-day IV: X.X%
- ATM 30-day RV: X.X%
- IV/RV ratio: X.XX — {cheap/fair/rich} (XX-day percentile of ratio: XX%)
- {True 252-day IV rank: XX% | Proxy mode — N of 252 snapshots accumulated}

![IV vs RV (30d trailing)](iv-vs-rv.png)

## Term Structure & Skew

- Front-month ATM IV: XX.X%
- 30/60/90-day ATM IV: XX.X / XX.X / XX.X%
- Term slope: {contango/backwardation, XX bps over 60d}
- 25-delta skew: +X.X pts (XX-day percentile XX%)
- Earnings bump: [captured at YYYY-MM-DD, +X.X pts vs local trend] / [none in next 90d]

![Term structure curve](term-structure.png)

## Pin Levels & OI Clusters

- Front-expiry max pain: ${X} (current spot ${Y}, {distance from spot}%)
- Next-monthly max pain: ${X}
- Top OI clusters (front two expiries):
  - ${X}: XXk OI (XX% calls / XX% puts)
  - ${X}: XXk OI (XX% calls / XX% puts)
  - ${X}: XXk OI (XX% calls / XX% puts)

![OI concentration by strike](oi-clusters.png)

## Read — Trade Timing & Risk

[2-3 sentences synthesizing regime + IV richness + pin proximity → entry
timing / sizing / stop overlay]

## Data Gaps

- Snapshot history depth: N days
- IV mode: {proxy / hybrid / true}
- {Any specific data issues — illiquid contracts, missing IV ticks, 0DTE roll}
```

### IV-history banner — three states

Rendered immediately after the lede paragraph when `snapshot_days < 252`:

- **Depth = 0** (strong warning, callout block):
  > ⚠️ **Day 1 of snapshot history** — IV rank unavailable today. Reporting
  > IV/RV ratio (current 30d ATM IV vs trailing 30d realized vol) as a
  > directional proxy. True 252-day IV rank activates at day 252 of snapshot
  > history.

- **Depth 1–59** (proxy warning):
  > ⚠️ **IV-history proxy mode** — N of 252 snapshot days accumulated.
  > Reporting IV/RV ratio percentile, not true IV rank.

- **Depth 60–251** (informative notice):
  > ℹ️ **IV-history hybrid mode** — N of 252 snapshot days. Reporting both
  > proxy ratio and partial-window percentile.

- **Depth ≥ 252** — no banner.

Banner state mirrors into `metrics.json` as `iv_history_banner: {level,
message, snapshot_days}` so md-synthesis can decide whether to reference IV
rank in "Application Logic" or skip it (skip when not true).

## 8. metrics.json schema

```json
{
  "as_of": "2026-05-20T16:30:00Z",
  "ticker": "DUOL",
  "spot": 113.24,
  "snapshot_history_days": 7,
  "iv_mode": "proxy",
  "convention": "spotgamma",

  "iv_history_banner": {
    "level": "warning",
    "snapshot_days": 7,
    "message": "IV-history proxy mode — 7 of 252 snapshot days accumulated."
  },

  "market_regime": {
    "spy_gex_usd": 1240000000,
    "spy_gex_sign": "negative",
    "spy_flip_point": 547.2,
    "spy_spot": 543.1,
    "vix_front": 16.4,
    "vix_3m": 17.8,
    "term_state": "contango",
    "term_bps": 140,
    "spy_skew_25d_pts": 6.4,
    "spy_skew_percentile_30d": 32,
    "regime_call": "short-gamma below flip — vol amplification likely"
  },

  "dealer_positioning": {
    "total_gex_usd": 4200000,
    "gex_sign": "short",
    "gex_pct_of_float": 1.2,
    "flip_point": 108.0,
    "largest_gamma_strike": 110.0,
    "largest_gamma_share_pct": 18
  },

  "iv_richness": {
    "atm_iv_30d": 0.61,
    "rv_30d": 0.63,
    "iv_rv_ratio": 0.97,
    "iv_rv_ratio_percentile_252d": 28,
    "iv_rank_252d": null,
    "iv_percentile_252d": null
  },

  "term_skew": {
    "front_atm_iv": 0.58,
    "iv_30d": 0.61,
    "iv_60d": 0.64,
    "iv_90d": 0.66,
    "term_slope_state": "contango",
    "skew_25d_pts": 7.2,
    "skew_percentile_30d": 38,
    "earnings_bump": {
      "captured": false,
      "expiry": null,
      "magnitude_pts": null
    }
  },

  "pin_levels": {
    "front_expiry": "2026-05-29",
    "front_max_pain": 110.0,
    "next_max_pain": 112.5,
    "top_oi_clusters": [
      {"strike": 110.0, "oi": 18420, "call_share_pct": 54},
      {"strike": 115.0, "oi": 14100, "call_share_pct": 47},
      {"strike": 105.0, "oi": 12800, "call_share_pct": 39}
    ]
  },

  "data_gaps": [
    "front_expiry has 2 strikes with stale IV ticks (excluded)"
  ]
}
```

Downstream readers (md-synthesis, memo-builder, deck-builder) consume this
file as the authoritative numeric source.

## 9. Workflow integration

| Workflow | Dispatches options-flow? | Notes |
|---|---|---|
| `/deep-dive` | **Yes** | Stage 3 parallel fan-out. Full pipeline. |
| `/earnings` | **Yes** | Full pipeline; especially relevant pre- and post-print for IV crush. |
| `/update` (quarterly) | **Yes** | Full pipeline; refreshes market-regime + single-name. |
| `/morning` | **No** | Too fast; full options pull would inflate runtime. Could expose market-regime-only later. |
| `/thesis` | **No** | Targeted; uses 2-3 relevant skills only. |
| `/sector` | **No** (Phase 1) | Multi-ticker sector sweep. Could add market-regime block at the sector synthesis layer later. |
| `/screen`, `/catalysts`, `/help` | **No** | Out of scope. |

Slash command updates:
- `.claude/commands/deep-dive.md` — append `options-flow` to Stage 3 parallel
  dispatch list, increment pod count 6→7.
- `.claude/commands/earnings.md` — add `options-flow` to the dispatch list.
- `.claude/commands/update.md` — add `options-flow` to the refresh pods.

CLAUDE.md updates:
- Skill table: 13 → **14** skills, with `options-flow` row.
- Concurrency note: Stage-3 (parallel research-pod) fan-out 5 → 6 concurrent
  (`options-flow` joins as a second sidecar alongside the existing
  `technicals`).
- Output convention tree: add `options-flow/` row.
- New section "Snapshot stores": describe `_options_snapshots/` and the cron.

## 10. Edge cases

| Case | Behavior |
|---|---|
| Ticker has no listed options (small-cap, recent IPO) | Skill writes a section with **only** the Market Regime (SPY) block + a "no listed options for {TICKER}" note. Workflow does not fail. |
| yfinance returns empty chain (rate-limit) | Retry once with 30s backoff. If still empty, fall back to most recent local snapshot and prepend a "stale data — using snapshot from {date}" warning. |
| Front expiry is today (0DTE) | Roll "front-month" definition to next expiry; document in Data Gaps. |
| Stale IV ticks (IV=0 or NaN) | Drop those strikes; count in Data Gaps. |
| Day 1 — zero historical snapshots | Banner shown; proxy mode active; reader sees state explicitly. |
| Mac off all weekend, cron fires Mon morning | Idempotency: snapshot exists for Mon → exit clean. No file for Sat/Sun → market-closed guard exits clean. |
| Earnings within 30 days | Earnings-bump detection annotates term-structure chart and surfaces in section. |
| Cron silent failure | Logs in `~/Library/Logs/options-snapshot.{out,err}.log`. The skill itself, on every workflow run, includes "snapshot history: N days; last snapshot: {date}" in Data Gaps — stale store is visible in every report. |

## 11. Testing strategy

Mirrors how the rest of the project tests.

1. **Unit — `tests/test_options_engine.py`:**
   - Black-Scholes gamma matches closed-form reference for 3 strikes × 2 expiries.
   - Max-pain returns the right strike on a hand-built 5-strike chain.
   - Gamma flip-point bisection returns zero-crossing within tolerance.
   - IV-rank mode selection returns `proxy` < 60, `hybrid` 60-251, `true` ≥ 252.
   - 25-delta strike interpolation returns expected K on a known-δ chain.
   - IV-history banner returns correct level for each depth.

2. **Integration — `tests/test_options_skill.py`:**
   - Fixtures: `tests/fixtures/AAPL_options_chain_2026-05-20.parquet` (synthetic
     50-strike chain) + `tests/fixtures/SPY_options_chain_2026-05-20.parquet`.
   - Run full pipeline; assert `metrics.json` matches recorded golden snapshot
     (float tolerance).
   - Verify all 5 PNGs are written.

3. **No-options edge case — same test file:**
   - Fixture `tests/fixtures/NOOPTIONS_chain_empty.parquet` → skill writes valid
     section with SPY block + "no listed options" note; no errors.

4. **Canonical — `tests/canonical/NVDA/options-flow/`:**
   - Add `_write_options_flow(ticker_dir, ticker)` to `tests/_canonical_helpers.py`.
   - Files: `options-flow/section.md`, `options-flow/metrics.json`, 5 PNGs.
   - `EXPECTED_FILES` in `test_canonical_eval.py` updated to include them.
   - `test_canonical_report_html_embeds_charts_as_data_uris` extends to verify
     options-flow charts render inline as data URIs.

5. **Cron install/uninstall:** not Python-tested. Documented manual smoke:
   ```bash
   bash tools/marketdata/install_snapshot_cron.sh
   launchctl list | grep options-snapshot     # → expect one line
   # Wait until next scheduled fire (or trigger manually):
   launchctl kickstart -k gui/$(id -u)/com.equity-research.options-snapshot
   ls ~/Desktop/Agentic_Equity_Reports/_options_snapshots/SPY/   # → today's parquet
   bash tools/marketdata/uninstall_snapshot_cron.sh
   ```

## 12. Phase-2 (out of scope for this spec)

Tracked for context; not built now.

- **Polygon.io adapter.** Single-file change in `tools/marketdata/polygon.py` +
  flip `MarketData.default()` to prefer Polygon for options when configured.
  Day-1 true 252d IV rank, no waiting on snapshot accumulation.
- **`/morning` market-regime-only mode.** Lightweight: skill exposes a
  `regime_only=True` argument that pulls just SPY + VIX, skips single-name
  chain, runs in ~5s.
- **`/sector` sector-regime synthesis.** Aggregate single-name positioning
  across the sector tickers; flag whether sector-wide flow is leaning long-
  or short-gamma.
- **Unusual options activity (UOA) detector.** Identify single-day OI deltas >
  3σ on a strike — needs T-1 vs T-0 snapshot diffs; possible once snapshot
  history is dense.

## 13. Open questions

*(All three opens from the original spec draft were resolved during the user
review pass.)*

### 13.1 Resolved

- **Cron time zone → Pacific Time.** Plist hours set to `13` (= 13:30 PT =
  16:30 ET). Documented in §5.1.
- **VIX data source → FRED, not yfinance.** Uses `VIXCLS` (front) +
  `VXVCLS` (3-month) via the existing `tools.fred.FredClient`. Documented in
  §6.9. Keeps the entire macro-vol series on the same provider as the rest of
  the `macro` skill, no additional yfinance pulls.
- **Chart module → extend `tools/charts.py`.** New functions appended to the
  existing module (which already houses peer-share, box-plot, football-field,
  sensitivity-heatmap, price, vwap, volume-profile, macd, bollinger), keeping
  one styling source and one matplotlib import surface. Specific additions:
  - `gex_profile_chart(strikes, call_gex, put_gex, flip_point, spot, path)`
  - `iv_vs_rv_chart(dates, iv_series, rv_series, path)`
  - `term_structure_chart(dtes, atm_ivs, earnings_dte, path)`
  - `oi_cluster_chart(strikes, call_oi, put_oi, max_pain, spot, path)`
  - (`market-regime-gex.png` reuses `gex_profile_chart` with SPY inputs.)

### 13.2 Still open

None at this time.

## 14. Acceptance criteria

The skill is "done" when a `/deep-dive {TICKER}` run on any optionable name:

1. Dispatches options-flow in the Stage 3 parallel batch.
2. Writes `<TICKER>/options-flow/section.md` (60-70 lines, 5 PNG references).
3. Writes `<TICKER>/options-flow/metrics.json` matching the schema in §8.
4. Appends `_options_snapshots/<TICKER>/<today>.parquet` and
   `_options_snapshots/SPY/<today>.parquet` (idempotent).
5. `report.html` renders the Options Flow section inline at the end of the
   report (after Technicals), with all 5 charts embedded as data URIs.
6. md-synthesis references the options-flow read in "Application Logic" but
   does NOT add a triangulation row or change the rating math.
7. Cron `launchctl list | grep options-snapshot` shows the LaunchAgent loaded;
   manual kickstart produces a fresh SPY snapshot.
8. Full pytest suite passes (existing 211 + new unit/integration/canonical).
9. Day-1 run on a never-before-covered ticker produces a section with the
   `⚠️ Day 1 of snapshot history` banner; no errors.

---

End of design spec.
