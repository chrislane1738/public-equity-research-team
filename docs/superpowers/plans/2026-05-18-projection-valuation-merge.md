# Projection & Valuation Engine Merge — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Merge the `dcf` skill into the `model` skill to form one holistic two-phase projection-and-valuation engine, renamed `valuation`. One agent authors one 9-sheet workbook spanning the segmented revenue build, the three-statement model, WACC, the DCF, and sensitivity — so every valuation lever (revenue growth, WACC, exit multiple) is a live formula in one file, and phase 2 produces real Bull/Base/Bear DCF price targets.

**Architecture:** This is an **agent-layer consolidation**. The Python engines — `tools/model_engine.py` (projection math) and `tools/dcf_engine.py` (WACC/terminal/discount/sensitivity) — are reused **unchanged**. The `model`+`dcf` skill pair is replaced by a single `valuation` skill that still runs twice in `/deep-dive` (phase `build` after the research pods, phase `scenarios` after `md-synthesis`). The `model/projection.json` cross-skill contract is removed: the DCF discounting references the workbook's live unlevered-FCF row directly. `comps` stays a separate skill and a separate pod — it is an input (the exit multiple), not part of the engine.

**Tech Stack:** Claude Code skills (Markdown, `<name>/SKILL.md` directory format), `openpyxl` (formula-driven workbooks, agent-side), `tools/html_writer.py` (deterministic report assembler), `pytest`.

**Spec:** `docs/superpowers/specs/2026-05-18-projection-valuation-merge-design.md`

**Do NOT touch (out of scope):** `tools/model_engine.py` and `tools/dcf_engine.py` — the design's Non-Goals fix the Python engines as-is; the merge is entirely at the skill/command/assembler layer. Also leave the pre-existing latent inconsistency where `memo-builder` / `deck-builder` reference `industry-moat/` and `risk-upside/` (real dirs are `industry/`, `risk/`) — unrelated to this plan.

---

## File Structure

**New files:**
- `.claude/skills/valuation/SKILL.md` — the merged two-phase projection-and-valuation skill.

**Removed files:**
- `.claude/skills/model/SKILL.md` (and the `model/` directory).
- `.claude/skills/dcf/SKILL.md` (and the `dcf/` directory).

**Modified files:**
- `.claude/skills/md-synthesis/SKILL.md` — canonical section order: drop `dcf`, rename `model` → `valuation`; section count 9 → 8.
- `.claude/skills/synthesize-html/SKILL.md` — section list 9 → 8; merged section name.
- `.claude/skills/memo-builder/SKILL.md` — section inputs: `model`+`dcf` → `valuation`.
- `.claude/skills/deck-builder/SKILL.md` — section inputs: `model`+`dcf` → `valuation`.
- `tools/html_writer.py` — `SECTION_ORDER` + `COMPANION_LINKS` + the section/scenarios rendering.
- `tests/test_html_writer.py` — coverage for the merged section and companion link.
- `.claude/commands/deep-dive.md` — remove Stage 8 (`dcf`); renumber; repoint `model` → `valuation`.
- `.claude/commands/earnings.md` — repoint `dcf` → `valuation`.
- `.claude/commands/update.md` — repoint `dcf` → `valuation`.
- `CLAUDE.md` — skill table 14 → 13; output convention; concurrency note; command table.

**Naming (settled in the spec's Resolved Decisions):** skill `valuation`, output directory `valuation/`, workbook `<TICKER> valuation.xlsx`, narratives `valuation/section.md` + `valuation/scenarios.md`.

---

## Task 1: Create the `valuation` skill; retire `model` and `dcf`

The core task. Author the merged skill, then remove the two it replaces. **Read `.claude/skills/model/SKILL.md` and `.claude/skills/dcf/SKILL.md` in full before removing them** — the merged skill's prose is drawn from both.

**Files:**
- Create: `.claude/skills/valuation/SKILL.md`
- Remove: `.claude/skills/model/SKILL.md`, `.claude/skills/dcf/SKILL.md`

- [ ] **Step 1: Author `.claude/skills/valuation/SKILL.md`.**

  Frontmatter: `name: valuation`; a `description` covering that this is the desk's single forward-looking engine — builds the segmented revenue projection and three-statement model, computes WACC, runs the DCF, and produces the price target — runs twice (`phase: build`, `phase: scenarios`), wraps `financial-analysis:3-statement-model` and `financial-analysis:dcf-model`.

  Body structure:

  1. **Prompt-injection hardening** — carried verbatim from the existing skills.
  2. **Tools** — union of the `model` and `dcf` tool lists: `openpyxl`, `tools.model_engine`, `tools.dcf_engine`, `tools.fred.FredClient`, `MarketData.default()`, `tools.charts`, `formulas`, `financial-analysis:audit-xls`, `financial-analysis:3-statement-model`, `financial-analysis:dcf-model`, `Read`/`Write`.
  3. **Phase 1 — `phase: build`.** Reads `fundamentals/financials.json`, `accountant/reconciliation.json`, `industry/section.md`, `comps/peer-multiples.json`, and the Checkpoint-A reconciliation overrides from the dispatch prompt. Workflow: the existing `model` build steps (segment-driven revenue build → driver set → three-statement model) **followed by** the existing `dcf` valuation steps (WACC build with the dual-beta protocol, dual terminal methods, EV→equity bridge, sensitivity grids). Produces a **complete base-case price target** — GGM, exit-multiple, blended. Writes the 9-sheet workbook (see Task spec below), `valuation/section.md`, `valuation/football-field.png`, `valuation/sensitivity.png`.
  4. **Phase 2 — `phase: scenarios`.** Reads `valuation/<TICKER> valuation.xlsx`, `synthesis/_synthesis.md`, `risk/section.md`, `macro/section.md`. Quantifies the top 3–5 catalysts into the Bull/Bear driver columns **and re-runs the full DCF discounting on the bull/bear unlevered-FCF paths** → real Bull/Base/Bear price targets. Fills the Scenario Summary sheet, refreshes `valuation/football-field.png` with the Bull/Bear range, writes `valuation/scenarios.md`.
  5. **Workbook spec — 9 content sheets + Checks tab**, per design §2: Drivers (operating drivers + valuation inputs — terminal growth, exit multiple, blend weight — all with Base/Bull/Bear columns), Revenue Build, Income Statement, Balance Sheet, Cash Flow (carries the live unlevered-FCF block), WACC (no Base/Bull/Bear columns — held constant across scenarios), DCF (discounting references the Cash Flow uFCF row directly — **there is no `Projection` sheet**), Sensitivity, Scenario Summary. Formula-driven mandate: only genuine inputs hardcoded; one concern per sheet — WACC / DCF / Sensitivity are not folded together.
  6. **Verification** — one pass over all 9 sheets in phase 1 (reference-integrity walk + tie-out checks via the `formulas` library + one `financial-analysis:audit-xls` run); phase 2 re-verifies the Bull/Bear columns and confirms the Bull > Base > Bear hierarchy on revenue, EBITDA, net income, unlevered FCF, and price target.
  7. **Output paths** — table: `valuation/<TICKER> valuation.xlsx`, `valuation/section.md`, `valuation/scenarios.md`, `valuation/football-field.png`, `valuation/sensitivity.png`.
  8. **Stop conditions** — carried from both skills, adjusted: halt if `fundamentals/financials.json` lacks `ttm.*`; phase scenarios halts if the workbook is absent.

  **Explicit deltas from a naive concatenation of the two skills** — bake these in:
  - No `Projection` sheet; no `model/projection.json` written or read.
  - No DCF "inline-projection fallback path" — the engine always builds then values.
  - Valuation inputs (terminal growth, exit multiple, blend weight) live on the **Drivers** sheet with Base/Bull/Bear columns.
  - Phase 1 must be valuation-complete (a real PT), because `md-synthesis` consumes it.

- [ ] **Step 2: Remove the superseded skills.** `git rm -r .claude/skills/model .claude/skills/dcf`.

- [ ] **Step 3: Verify.** Run: `test -f .claude/skills/valuation/SKILL.md && ! test -e .claude/skills/model && ! test -e .claude/skills/dcf && grep -c '^name: valuation' .claude/skills/valuation/SKILL.md` — expect the file present, the two old dirs gone, and `name: valuation` in the frontmatter.

- [ ] **Step 4: Commit.** `git add .claude/skills/valuation/SKILL.md && git add -A .claude/skills/model .claude/skills/dcf` then commit: `feat(valuation): merge model + dcf into one projection-valuation skill`.

---

## Task 2: Update `md-synthesis` — canonical section order

**Files:**
- Modify: `.claude/skills/md-synthesis/SKILL.md`

- [ ] **Step 1:** In the `## Tools you will use` `Read` bullet, the canonical section order currently ends `... technicals, model, dcf`. Replace the trailing `model`, `dcf` with a single `valuation` — final order: `accountant`, `fundamentals`, `industry`, `comps`, `macro`, `risk`, `technicals`, `valuation`.
- [ ] **Step 2:** Update every "9 sections" reference to "8 sections", including the stop condition ("fewer than 3 of the 9 section files" → "8"). The valuation triangulation table instructions are unchanged (DCF GGM / Exit / Blend rows still come from the `valuation` section).
- [ ] **Step 3: Verify.** Run: `grep -n 'dcf\|model/section\|9 ' .claude/skills/md-synthesis/SKILL.md` — expect no stale `dcf`/`model` section references and no stray "9".
- [ ] **Step 4: Commit** — `refactor(md-synthesis): canonical order folds model+dcf into valuation`.

---

## Task 3: Update `tools/html_writer.py` + `synthesize-html` + tests

**Files:**
- Modify: `tools/html_writer.py`
- Modify: `tests/test_html_writer.py`
- Modify: `.claude/skills/synthesize-html/SKILL.md`

- [ ] **Step 1:** In `tools/html_writer.py`, update `SECTION_ORDER` — remove the `dcf` entry, rename `model` → `valuation` (keep it last before any synthesis-only handling). Update `COMPANION_LINKS` — remove the `<TICKER> dcf.xlsx` companion, rename the `<TICKER> model.xlsx` companion to `<TICKER> valuation.xlsx`. The section that renders `model/section.md` followed by `model/scenarios.md` is repointed to `valuation/section.md` + `valuation/scenarios.md`.
- [ ] **Step 2:** In `tests/test_html_writer.py`, update fixtures/assertions for the merged section name and the renamed companion; drop any `dcf`-section assertions.
- [ ] **Step 3:** In `.claude/skills/synthesize-html/SKILL.md`, update the `## Report design` and `## Notes` text — "nine sections" → "eight sections"; the model-section note is repointed to `valuation/section.md` + `valuation/scenarios.md`.
- [ ] **Step 4: Verify.** Run: `python3 -m pytest tests/test_html_writer.py -q` — expect green.
- [ ] **Step 5: Commit** — `refactor(html): render the merged valuation section, 8-section report`.

---

## Task 4: Update `memo-builder` and `deck-builder` section inputs

**Files:**
- Modify: `.claude/skills/memo-builder/SKILL.md`
- Modify: `.claude/skills/deck-builder/SKILL.md`

- [ ] **Step 1:** In each skill's "gather section inputs" step, the list currently includes `model/section.md`, `model/scenarios.md`, and `dcf/section.md`. Replace those three lines with `valuation/section.md` and `valuation/scenarios.md`, keeping the same position in the canonical order (after `technicals`).
- [ ] **Step 2: Verify.** Run: `grep -n 'dcf/\|model/' .claude/skills/memo-builder/SKILL.md .claude/skills/deck-builder/SKILL.md` — expect no `dcf/` or `model/` section paths (the pre-existing `industry-moat/`/`risk-upside/` inconsistency is out of scope — leave it).
- [ ] **Step 3: Commit** — `refactor(memo,deck): read the merged valuation section`.

---

## Task 5: Update the `/deep-dive` command

**Files:**
- Modify: `.claude/commands/deep-dive.md`

- [ ] **Step 1:** Remove Stage 8 (`Dispatch dcf`). Fold its intent into Stage 7: Stage 7 becomes "Dispatch `valuation` (phase: build)" — builds the three-statement model **and** the complete base-case DCF, writing `valuation/<TICKER> valuation.xlsx`, `valuation/section.md`, `valuation/football-field.png`, `valuation/sensitivity.png`. It still depends on `comps/peer-multiples.json` and `fundamentals/financials.json`.
- [ ] **Step 2:** Renumber the remaining stages: old Stage 9 (`md-synthesis`) → 8; old Stage 10 (`model` scenarios) → 9, now "Dispatch `valuation` (phase: scenarios)"; Checkpoint C and the production/HTML/report stages renumber accordingly.
- [ ] **Step 3:** Update the intro note and any prose referencing "the `model` skill runs twice" → "the `valuation` skill runs twice (phase build before synthesis, phase scenarios after)". Remove references to `model/projection.json` as a DCF input.
- [ ] **Step 4: Verify.** Run: `grep -n 'dcf\|projection.json\|model' .claude/commands/deep-dive.md` — expect only `valuation` references; no `dcf`, no `projection.json`, no bare `model` skill dispatch.
- [ ] **Step 5: Commit** — `refactor(deep-dive): single valuation stage replaces model+dcf`.

---

## Task 6: Update the `/earnings` and `/update` commands

**Files:**
- Modify: `.claude/commands/earnings.md`
- Modify: `.claude/commands/update.md`

- [ ] **Step 1:** In both commands, repoint every `dcf` skill dispatch to `valuation`. These workflows relied on the DCF's inline-projection fallback (no upstream `model`); the merged `valuation` skill always builds then values, so remove any language about the DCF self-projecting or `projection.json` being absent.
- [ ] **Step 2: Repo-wide sweep.** Run: `grep -rn '\bdcf\b\|projection\.json\|skills/model\b' .claude/ CLAUDE.md` — repoint or remove any remaining stragglers in other commands (`morning`, `thesis`, `sector`, `catalysts`, `screen`). Historical `docs/superpowers/` files are records — do not edit them.
- [ ] **Step 3: Verify.** Re-run the Step 2 grep — expect no live `dcf` / `projection.json` / `skills/model` references outside `docs/`.
- [ ] **Step 4: Commit** — `refactor(commands): repoint earnings/update to the valuation skill`.

---

## Task 7: Update `CLAUDE.md`

**Files:**
- Modify: `CLAUDE.md`

- [ ] **Step 1:** Skill table — remove the `dcf` row, rename the `model` row to `valuation`, and rewrite its role description as the projection-and-valuation engine (linked 5-yr 3-statement model + DCF + Bull/Base/Bear). Update the header count "14 skills" → "13 skills".
- [ ] **Step 2:** Concurrency section — the note "The `model` skill runs sequentially in two places" becomes "The `valuation` skill runs sequentially in two places — phase build after the 5 Stage-3 pods, and phase scenarios after md-synthesis". Remove the separate DCF mention.
- [ ] **Step 3:** Output convention tree — replace the `model/` and `dcf/` directories with a single `valuation/` directory.
- [ ] **Step 4:** Command wall-clock table — refresh `/deep-dive` if its stage count/timing line referenced model+dcf separately.
- [ ] **Step 5: Verify.** Run: `grep -n 'dcf\|projection.json' CLAUDE.md` — expect none; `grep -c 'valuation' CLAUDE.md` — expect the new references present.
- [ ] **Step 6: Commit** — `docs(CLAUDE): valuation skill replaces model+dcf (13 skills)`.

---

## Task 8: End-to-end validation

**Files:** none modified — this task validates the merged pipeline.

- [ ] **Step 1:** Run a fresh `/deep-dive` on a liquid US ticker (suggest one not yet covered, to avoid stale artifacts). Proceed through Checkpoints A/B/C.
- [ ] **Step 2: Workbook check.** Confirm `~/Desktop/Agentic_Equity_Reports/<TICKER>/valuation/<TICKER> valuation.xlsx` exists with exactly 9 content sheets + a Checks tab; confirm `audit-xls` returned clean and the balance sheet ties every period; confirm there is **no** `Projection` sheet and no `model/`/`dcf/` directories.
- [ ] **Step 3: Valuation check.** Confirm phase 1 produced a complete base-case PT (GGM / exit / blend in `valuation/section.md`) and phase 2 produced distinct Bull/Base/Bear price targets in `valuation/scenarios.md`, with Bull > Base > Bear holding.
- [ ] **Step 4: Report check.** Confirm `report.html` renders **8** sections (the quicklinks rail), the masthead is intact, and the `<TICKER> valuation.xlsx` companion link resolves.
- [ ] **Step 5: Regression.** Run: `python3 -m pytest -q` — expect the full suite green.
- [ ] **Step 6:** Record the validation ticker and outcome in the PR description. No commit (no files changed); if Steps 2–5 surface a defect, fix it under the relevant task above and re-validate.

---

## Sequencing notes

- Tasks 1–7 each land as an independent commit; Task 1 is the keystone and must land first (everything else references the `valuation` name/paths it establishes).
- Tasks 2–4 (skills) and 5–7 (commands + `CLAUDE.md`) have no ordering dependency among themselves once Task 1 is done — they may be done in any order or in parallel.
- Task 8 runs last and gates the PR.
- The whole change set is one PR — a half-migrated state (e.g. `/deep-dive` updated but `md-synthesis` not) produces a broken pipeline.
