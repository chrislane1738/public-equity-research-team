---
description: Run an earnings-update workflow on a ticker (delta vs prior quarter); accountant findings are reported, not paused on (except the FMP-only fallback)
argument-hint: <TICKER>
---

Run an earnings-update on `$1`. Unlike `/deep-dive`, this skips comps + the full 6-pod batch, and the accountant step no longer pauses the run — its findings are reported inline. The only pause points are the FMP-only fallback decision (rare) and the deliverables choice.

1. **Validate ticker.** Confirm `MarketData.get_profile($1)` returns non-empty. If empty, halt and report.

2. **Dispatch `accountant` skill as a subagent with `mode="earnings-update"`.** The accountant skill body has explicit short-circuits for this mode:
   - Step 2: pull most recent 8-K only.
   - Step 3: XBRL pull narrows to the most recent quarter + its YoY baseline (skip the annual pull).
   - Step 4: the latest quarter is appended to the existing financial base on disk.
   - Step 5: segment extraction skipped (no 10-K pulled).
   - Step 6: anomaly pass runs on latest-quarter metrics only.
   - Step 7: download latest 8-K + earnings deck only (skip 10-K, 10-Q, DEF 14A).
   - Step 8: full earnings-presentation hunt + KPI extraction (unchanged — this is the priority artifact).
   - Step 9: skip 10-K section extracts entirely.
   - Step 10: reduced red-flag set — RF-01 (revenue rec), RF-02 (OCF/NI), RF-06 (segment reorg), RF-14 (inventory write-downs).
   - Returns `CLEAN` / `FINDINGS` / `FMP_ONLY_FALLBACK` per the standard signal contract.

   Save ~30-50% of the accountant's wall-clock + tokens vs the deep-dive variant.

3. **REPORT — present accountant findings.** Same pattern as `/deep-dive` Checkpoint A:
   - `CLEAN` or `FINDINGS`: brief summary (UNEXPLAINED anomalies and NEGATIVE deck KPIs named explicitly), then continue without waiting.
   - `FMP_ONLY_FALLBACK`: note the base is not SEC ground truth; ask whether to continue on FMP alone and wait for the answer.

4. **Dispatch `fundamentals` skill as a subagent.** Pass `mode=earnings-update` so it focuses on the latest reported quarter delta vs. prior. Pass the accountant's findings (anomalies + red flags). Fundamentals reads accountant's downloaded earnings deck and `accountant/kpis.json` for KPI grounding.

5. **Dispatch `valuation` (phase: build), `risk-upside`, and `options-flow` in parallel** (three Agent calls in one message). The `valuation` skill builds the projection and the DCF; with comps absent in this workflow it uses the default 12× EV/EBITDA exit-multiple fallback. Risk-upside references any red flags the accountant surfaced. Options-flow produces the IV-regime and dealer-positioning sidecar.

6. **PAUSE CHECKPOINT — which deliverables?** Synthesis (a brief one via md-synthesis) is implicit in the earnings flow via the memo prompt, but the explicit deliverables are: memo, html. Ask:

   > *"Earnings update synthesized. Which deliverables would you like?*
   > *— memo (.docx, ~30K tokens — wraps `equity-research:earnings-analysis`)*
   > *— html (report.html, cheap)*
   >
   > *Reply with any combination, e.g. 'both', 'just html', 'just memo'."*

   Wait for explicit confirmation.

7. **If memo selected:** dispatch `memo-builder` with `variant=earnings` so it wraps `equity-research:earnings-analysis`. The memo carries an "Accounting & Filings Audit" mini-section even in earnings mode.

8. **If html selected:** invoke `synthesize-html` skill in-context to assemble `<TICKER>/report.html`.

Output: only the artifacts produced per the deliverable selection. `<TICKER_DIR>/{reports/memo.docx, report.html}` depending on Checkpoint.
