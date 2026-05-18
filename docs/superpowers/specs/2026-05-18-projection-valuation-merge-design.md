# Projection & Valuation Engine Merge — Design

**Date:** 2026-05-18
**Status:** Approved — ready for implementation planning
**Topic:** Merge the `dcf` skill into the `model` skill to form a single holistic projection-and-valuation engine

## Context

The `2026-05-17-3-statement-model-agent` refactor split forward projection from
valuation: the `model` skill builds a linked five-year three-statement model and
writes `model/projection.json`; the `dcf` skill reads that JSON and discounts the
base-case unlevered-FCF path. The two skills bridge through the `projection.json`
contract.

That split made sense while the `dcf` workbook was a pure *snapshot consumer* —
its first sheet, `Projection`, holds the FCF path as static input values stamped
"Sourced from model/projection.json". But the desk now wants the DCF workbook to
carry a **live, formula-driven segmented revenue build**, so an analyst can hand-
adjust any growth assumption and watch it ripple through to the price target in
one file. Once the DCF workbook contains the revenue build, it and the `model`
workbook are ~80% the same file — and maintaining two agents that each author
overlapping workbooks, plus a JSON contract to keep them synced, is *more*
complication than one agent authoring one workbook.

The `projection.json` hand-off was justified when the DCF only consumed FCF
output; it stops being justified the moment the DCF needs the *drivers*. This
design collapses the two skill wrappers into one. It does **not** reverse the
prior refactor's real win — `tools.model_engine` as the shared projection engine
and `tools.dcf_engine` as the valuation engine both remain unchanged. The merge
is an agent-layer consolidation, not a tools-layer change.

`comps` stays a separate skill: it is a present-tense, market-relative exercise
with different epistemics, and it is an *input* to the valuation engine (the
exit multiple), not part of it.

## Goals

1. Replace the `model` + `dcf` skill pair with **one skill** — the desk's single
   forward-looking engine: drivers → segmented revenue build → three-statement
   model → unlevered FCF → WACC → terminal value → price target → sensitivity →
   football field, all live in **one workbook**.
2. Make every valuation lever — revenue growth, WACC, exit multiple — a live
   formula in that one workbook, so a manual change to any of them ripples
   through the full model and the valuation.
3. Deliver **real Bull / Base / Bear DCF price targets** by re-running the
   actual discounting on the bull/bear FCF paths (replacing today's perpetuity-
   proxy "implied value impact").
4. Remove the now-unnecessary machinery: the `projection.json` cross-skill
   contract, the DCF `Projection` snapshot sheet, and the `dcf` skill's inline-
   projection fallback path.

## Non-Goals

- No change to `comps` — it stays a separate skill and a separate pod.
- No change to `tools.model_engine` or `tools.dcf_engine` — the Python engines
  are reused as-is.
- No change to the historical-multiple feature (tracked separately) — though the
  two are complementary: a history-grounded exit multiple feeds this engine.
- No change to research-pod skills (accountant, fundamentals, industry, macro,
  risk, technicals).

## Design

### 1. The merged skill — a two-phase projection-and-valuation engine

The merged skill keeps the existing `model` two-phase structure (selected by a
`phase` dispatch parameter), now with valuation folded into each phase:

- **`phase: build`** — runs after `comps` and the other research pods, before
  `md-synthesis`. Builds the segmented revenue projection and the three-statement
  model, computes WACC, runs the dual terminal methods, and produces a
  **complete base-case valuation** (GGM, exit-multiple, and blended price
  target). `md-synthesis` at the synthesis stage consumes a real DCF price
  target — so phase 1 must be valuation-complete, not preliminary.
- **`phase: scenarios`** — runs after `md-synthesis`. Quantifies the top 3–5
  catalysts into the Bull/Bear driver columns **and re-runs the full valuation
  on the bull/bear FCF paths**, yielding genuine Bull / Base / Bear price
  targets. This is what closes the long-standing gap where bull/bear only ever
  produced a perpetuity-capitalized sensitivity proxy.

Scenarios stays a separate phase because it legitimately depends on the
synthesis (it reads the rating/PT and the named catalysts). The two-phase shape
is unchanged from today's `model` skill; only the per-phase scope grows.

### 2. Workbook structure — 9 content sheets + Checks tab

One workbook replaces `<TICKER> model.xlsx` and `<TICKER> dcf.xlsx`. Today that
is 6 model sheets + 4 DCF sheets = 10; the merge nets **9** because the DCF
`Projection` sheet is *deleted*, not folded — it existed only as the import
surface for `projection.json`, and the merged workbook has no import.

| # | Sheet | Origin | Base/Bull/Bear cols |
|---|---|---|---|
| 1 | Drivers | model — **extended** with valuation inputs (terminal growth, exit multiple, blend weight) | Yes |
| 2 | Revenue Build | model — segmented (per revenue stream / segment) | — (formulas) |
| 3 | Income Statement | model | — (formulas) |
| 4 | Balance Sheet | model | — (formulas) |
| 5 | Cash Flow | model — its **unlevered-FCF block is the line the DCF discounts** | — (formulas) |
| 6 | WACC | dcf — β, Rf, ERP, cost of debt, D/E weights → WACC | No (held constant across scenarios) |
| 7 | DCF | dcf — discounting + dual terminal (GGM / exit) + EV→equity bridge + per-share PT | — (formulas) |
| 8 | Sensitivity | dcf — WACC × terminal-growth and exit-multiple grids | — (formulas) |
| 9 | Scenario Summary | model — Base/Bull/Bear headline outputs + per-catalyst rows; filled in phase 2 | — |
| — | Checks | `financial-analysis:audit-xls` | — |

**Key wiring decisions:**

- **No `Projection` sheet.** The DCF sheet's discounting references the Cash Flow
  sheet's live unlevered-FCF row directly. There is no static FCF copy and no
  cross-workbook link.
- **Valuation inputs live on `Drivers`.** Terminal growth, exit multiple, and
  blend weight sit on the single inputs sheet alongside the operating drivers,
  *with* Base/Bull/Bear columns. This preserves the "one inputs sheet" rule and
  lets phase 2 vary the exit multiple per scenario (e.g. a higher terminal
  multiple in the Bull column).
- **WACC is held constant across scenarios.** The WACC sheet carries no
  Base/Bull/Bear columns — scenarios vary the *business*, not the cost of
  capital.
- **Formula-driven mandate unchanged.** Only genuine inputs are hardcoded
  (per-segment base revenue + growth paths, margin/opex/WC/capex/tax/debt
  assumptions, valuation inputs, WACC components, TTM base-year financials, share
  count, net cash). Every derived cell — the revenue build, the full IS/BS/CF,
  the unlevered-FCF block, WACC, discount factors, PVs, both terminal methods,
  the EV→equity bridge, per-share value, and both sensitivity grids — is an Excel
  formula. One concern per sheet; WACC / DCF / Sensitivity are *not* folded
  together — separation is what keeps the workbook auditable.

### 3. What is removed

- **The `dcf` skill** — its content folds into the merged skill.
- **`model/projection.json`** — the cross-skill contract is dropped entirely.
  Nothing else consumed it (the memo/deck read `section.md`/`scenarios.md`; the
  synthesis reads `section.md` files). No diagnostic dump is retained; if a
  machine-readable projection is wanted later it can be re-added as a clearly
  non-load-bearing artifact.
- **The DCF `Projection` sheet** — deleted (see §2).
- **The `dcf` skill's inline-projection fallback path** — today, when
  `projection.json` is absent (the `/earnings` and `/update` workflows), the DCF
  self-builds the projection via `model_engine`. That fallback exists *only*
  because of the split. The merged engine always builds, then values, in every
  workflow — the fallback branch disappears entirely.

### 4. Verification

One verification pass covers all 9 sheets in phase 1: the reference-integrity
walk (every cross-sheet formula resolves to its correctly-labelled target cell),
the tie-out checks (balance sheet balances every period; CF ending cash ties to
BS cash; IS↔CF net-income link; retained-earnings roll-forward; IS revenue ties
to Revenue Build total; the unlevered-FCF block is internally consistent;
per-share value ties with no millions/raw unit mismatch), and one
`financial-analysis:audit-xls` run. Phase 2 re-runs the reference-integrity and
tie-out checks against the Bull/Bear columns and confirms the scenario hierarchy
(Bull > Base > Bear on revenue, EBITDA, net income, unlevered FCF, and price
target).

### 5. Pipeline and command changes

**`/deep-dive`** — Stage 8 (`dcf`) is removed; its work folds into Stage 7.
Stages renumber:

| Today | After merge |
|---|---|
| 7 — `model` (phase build) | 7 — projection-valuation (phase build): three-statement model **+ complete base-case DCF** |
| 8 — `dcf` | *(removed — folded into Stage 7)* |
| 9 — `md-synthesis` | 8 — `md-synthesis` |
| 10 — `model` (phase scenarios) | 9 — projection-valuation (phase scenarios): catalysts **+ bull/bear revalue** |

Phase 1 still depends on `comps/peer-multiples.json` (for the exit multiple) and
on `fundamentals/financials.json` + `industry/section.md` (base year and growth-
path narrative). `comps` finishes in the Stage-6 parallel batch, before Stage 7
— so the ordering is already satisfied; no parallel-batch change is needed.

**`/earnings` and `/update`** — these reference the `dcf` skill and rely on its
fallback path. They are repointed to the merged skill (phase build), which always
builds then values. The fallback complexity is gone.

### 6. Downstream ripple

- **`md-synthesis`** — the canonical section-read order drops `dcf`; the merged
  section covers projection + valuation. Section count 9 → 8. Order becomes:
  accountant, fundamentals, industry, comps, macro, risk, technicals,
  projection-valuation.
- **`synthesize-html`** — the report's section list and the left quicklinks rail
  go 9 → 8 sections. `tools/html_writer.py` section detection is updated to the
  merged section name; it already renders `model/section.md` followed by
  `model/scenarios.md` — that pairing is retained under the merged directory.
- **`memo-builder` / `deck-builder`** — both gather section inputs including the
  separate `model/section.md` and `dcf/section.md`; these collapse to one.
- **`CLAUDE.md`** — skill table 14 → 13; the merged skill's row describes
  projection + valuation; the command wall-clock table is refreshed.

### 7. Output artifacts

The merged skill is named `valuation` and writes a single artifact set into a
`valuation/` directory:

| Artifact | Path |
|---|---|
| Workbook (9 sheets) | `valuation/<TICKER> valuation.xlsx` |
| Projection + valuation narrative | `valuation/section.md` |
| Scenario narrative incl. Bull/Bear PTs | `valuation/scenarios.md` (phase 2) |
| Football field | `valuation/football-field.png` — base case in phase 1, refreshed with Bull/Bear in phase 2 |
| Sensitivity exhibit | `valuation/sensitivity.png` |

`model/projection.json` and the separate `dcf/` directory are retired.

## Resolved Decisions

1. **Skill and directory name — `valuation`.** The merged skill is renamed from
   `model` to `valuation`, the output directory to `valuation/`, and the workbook
   to `<TICKER> valuation.xlsx`. The refactor already touches every command and
   `CLAUDE.md` (because `dcf` is removed regardless), so the rename's marginal
   churn is small and buys a name that reflects scope.
2. **`section.md` carries both narratives.** The merged `valuation/section.md`
   holds the projection write-up and the full DCF prose in one file;
   `md-synthesis` reads it as a single section. No split into summary + appendix.
3. **`projection.json` is dropped.** It is no longer a contract and no diagnostic
   dump is retained — see §3.

## Risks

- **Heavier single agent.** Phase 1 authors a 9-sheet workbook and runs full
  verification — combining today's `model` build (~109K tokens, 24 tool calls)
  and `dcf` (~98K, 34) into roughly a ~200K-token, ~60-tool-call run. Mitigation:
  dispatch as a background subagent, brief it tightly, and keep the timeout in
  mind. The counter-benefit is that one agent owning one coherent workbook
  eliminates the *interface* bugs — the `projection.json` round-trip, unit
  mismatches between two workbooks — which is where this kind of pipeline
  actually breaks.
- **One-time refactor breadth.** The change touches `model`/`dcf` skills,
  `md-synthesis`, `synthesize-html`, `memo-builder`, `deck-builder`,
  `tools/html_writer.py`, `CLAUDE.md`, and the `/deep-dive` `/earnings` `/update`
  commands. It must land as one coherent change set, not piecemeal.
- **Per-agent focus.** A dedicated agent can be more careful with a narrower job;
  the merged agent holds more in one context. Accepted trade — workbook coherence
  outweighs it — but it raises the bar on the merged skill's instructions.

## Next step

An implementation plan under `docs/superpowers/plans/` once the three Open
Questions are settled — sequencing the merged skill authoring, the workbook
build/verification changes, the command/`CLAUDE.md` edits, and the
`md-synthesis` / `synthesize-html` / memo / deck downstream updates, validated
against a fresh end-to-end deep-dive.
