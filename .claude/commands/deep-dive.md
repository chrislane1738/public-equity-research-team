---
description: Run the full deep-dive workflow on a ticker, with a mandatory peer-list pause before research dispatches (accountant findings are reported, not gated)
argument-hint: <TICKER>
---

Run a deep-dive on `$1`. This pipeline has **one mandatory pause point** (the peer list) plus a deliverables choice at the end. The accountant's findings are reported, not adjudicated — its base is SEC filings, the single source of truth, so there is nothing for the user to resolve before research dispatches.

> **Note:** the accountant runs first as the ground-truth step; its findings are summarized for the user, who then provides a peer list; only then do the research agents fire. The `model` skill runs twice — phase build after the 5 pods (feeding the DCF), and phase scenarios after the synthesis.

## Pipeline

1. **Validate ticker and resolve the output directory.** Confirm `MarketData.get_profile($1)` returns non-empty. If empty, halt and report. Resolve `<TICKER_DIR>` from the profile's sector via `tools.settings.ticker_dir` (see CLAUDE.md "Output convention") and create it.

2. **Dispatch `accountant` skill as a subagent (Agent tool, single call).** This pulls SEC filings (most recent FY 10-K + most recent 10-Qs), builds the ground-truth financial base from EDGAR XBRL, runs the anomaly pass (abnormal metrics rechecked against the filing, then investigated with sources; unexplained ones labeled UNEXPLAINED), extracts the earnings deck's company-specific KPIs, and audits for red flags. Wait for the accountant to return one of three signals: `CLEAN`, `FINDINGS`, or `FMP_ONLY_FALLBACK`.

3. **REPORT CHECKPOINT A — present accountant findings to the user (no pause).** Read `accountant/section.md`, `accountant/financial-base.json`, `accountant/anomalies.json`, and the top items in `accountant/red-flags.md`. Present:

   - **If `CLEAN`:** a one-paragraph summary ("Accountant pass clean — SEC base built, no anomalies, K Medium/High-severity red flags.").
   - **If `FINDINGS`:** the same summary plus the findings that matter: each UNEXPLAINED anomaly named explicitly, EXPLAINED anomalies in one line each, High-severity red flags, and any NEGATIVE-flagged deck KPIs.
   - **If `FMP_ONLY_FALLBACK`:** note that no SEC base exists (foreign listing or no XBRL), so figures would rest on FMP data alone. **This is the only accountant outcome that pauses:** ask the user whether to proceed on FMP data alone or abort, and wait for the answer.

   On `CLEAN` or `FINDINGS`, continue to Checkpoint B in the same turn — do not wait for confirmation.

4. **PAUSE CHECKPOINT B — request the peer list for comps.** Ask the user: *"Provide the peer ticker list for comps (3–12 tickers, comma-separated). Example: AMD, NVDA, AVGO, ARM."* The peer list is **mandatory** — do not fall back to FMP-curated peers or LLM-picked peers. Wait for the user's response.

5. **Dispatch `fundamentals` skill as a subagent.** Pass the accountant's findings (anomalies + red flags) so fundamentals carries the UNEXPLAINED labels into its data-quality notes. Fundamentals reads `accountant/financial-base.json`, `accountant/kpis.json` and the earnings deck for KPI grounding, and `accountant/extracted_sections/mda.txt` (canonical MD&A). Wait for it to return.

6. **Dispatch the 5 research pods in parallel** (single message, multiple Agent tool calls): `industry-moat`, `comps`, `macro`, `risk-upside`, `technicals`. Pass the user-supplied peer list to `comps` explicitly. Pass the accountant's red flags and anomalies to `risk-upside` so they are referenced in its bull/bear case.

7. **Dispatch `model` (phase: build) as a subagent.** Once all 5 research pods
   have returned, dispatch the `model` skill with `phase: build`. It reads
   `fundamentals/financials.json`, `accountant/financial-base.json`, and
   `industry/section.md`, builds the linked three-statement model on the Base
   case, and writes `model/<TICKER> model.xlsx`, `model/projection.json`, and
   `model/section.md`. Pass the accountant's findings (anomalies + red flags). Wait for
   it to return.

8. **Dispatch `dcf`** as a subagent once `model/projection.json` and
   `comps/peer-multiples.json` both exist on disk. DCF reads the base-case
   unlevered-FCF path from `model/projection.json` (it no longer self-projects)
   and the peer multiples from `comps/peer-multiples.json`.

9. **Invoke `md-synthesis` skill in-context (not a subagent).** Read all section.md files (canonical order: accountant, fundamentals, industry, dcf, comps, macro, risk, technicals) plus `_synthesis.md` inputs. Write `synthesis/_synthesis.md`. The synthesis surfaces any High-severity red flags in the executive summary.

10. **Dispatch `model` (phase: scenarios) as a subagent.** After the synthesis
    is written, dispatch the `model` skill with `phase: scenarios`. It reads
    `synthesis/_synthesis.md`, `risk/section.md`, and `macro/section.md`,
    quantifies the top 3-5 catalyst events into the Bull/Bear columns of
    `model/<TICKER> model.xlsx`, and writes `model/scenarios.md`. Wait for it
    to return before Checkpoint C.

11. **PAUSE CHECKPOINT C — which deliverables?** Synthesis is complete. Before dispatching the production agents, ask the user which deliverables to produce:

   > *"Synthesis complete (rating: <X>, PT: <Y>). Which deliverables would you like?*
   > *— memo (.docx, ~50K tokens)*
   > *— deck (.pptx, ~70K tokens)*
   > *— html (report.html, in-context — cheap)*
   >
   > *Reply with any combination, e.g. 'all', 'just html', 'memo and html', 'deck only', 'none' (synthesis already on disk)."*

   Parse the user's response into a set of {memo, deck, html}. Default if response is ambiguous: ask for clarification, do not guess. Wait for explicit confirmation.

12. **Dispatch the selected production agents.** Based on Checkpoint C:
    - If memo + deck both selected: dispatch `memo-builder` and `deck-builder` as two parallel subagents (one Agent message).
    - If only memo: single `memo-builder` dispatch.
    - If only deck: single `deck-builder` dispatch.
    - If neither memo nor deck: skip this step entirely.

13. **If html was selected:** invoke `synthesize-html` skill in-context. Assemble `<TICKER>/report.html`. The HTML auto-includes whichever companion files (memo.docx, pitch.pptx) actually exist — missing companions are silently skipped.

14. Report the final paths to the user (only the artifacts you actually produced; do not list synthesis if it was already on disk pre-checkpoint).

## Failure handling

- Pod fails (one of the 5 parallel): note in synthesis, continue with the rest.
- Accountant returns `FMP_ONLY_FALLBACK` and user declines to proceed: halt cleanly with no artifacts beyond accountant outputs.
- User does not respond to Checkpoint B or C within the session: stop; do not auto-proceed. (Checkpoint A is a report, not a gate — except on `FMP_ONLY_FALLBACK`, where the user's answer decides.)
- Reference `docs/superpowers/specs/2026-05-13-skill-based-migration-design.md` §16 for stage-level failure rules.
