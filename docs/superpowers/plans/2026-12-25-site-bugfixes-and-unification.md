# Site Bugfixes, Data Unification & Palette Refresh Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (or superpowers:subagent-driven-development) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix all verified functional, data-semantic, live-sync, contrast, and UX bugs across the coordinator API, `build_site_data.py`, and every Astro site page, and replace the beige/tan palette with the user-approved palette.

**Architecture:** Fix root causes once in shared layers (canonical token normalization + `1e-5` record threshold + separated `benchmark_type` vs `solver_status` + `has_coords` + working `priority_targets`), then consume them consistently across Results, Home, Families, Leaderboard, Problem, Submit, Contribute, and Docs. Keep zero new npm dependencies and eliminate the duplicated `api.js` module.

**Tech Stack:** Python 3 / FastAPI / SQLite, Astro 4, Tailwind CSS 3, TypeScript, Node `--test`, `pytest`.

**Spec:** `docs/superpowers/specs/2026-12-25-site-audit-and-redesign-design.md`

## Global Constraints

- Do NOT modify or delete rows in `shape_packing.db` without explicit user approval (read-only audit for `CIRCLE_in_8` first).
- Zero new npm dependencies; use native `node --test` and existing repo tooling.
- Preserve zero-emoji, zero-em-dash, and 3-tier radius rules (`rounded-md`, `rounded-lg`, `rounded-xl`) enforced by existing `site/tests/*.test.mjs`.
- Use `ASTRO_TELEMETRY_DISABLED=1 XDG_CONFIG_HOME=/tmp npm --prefix site run build` for Astro builds.
- Single source of truth for record improvement threshold: `RECORD_MIN_IMPROVEMENT = 1e-5` (`src/shape_packing/server/database.py:35`).
- Palette values in Tasks 2/6 use **Option A (Cool Slate-White "Blueprint Lab")** by default; swap the exact hex table if user chooses Option B or C at approval gate.
- `git commit` / `git push` require explicit user confirmation (unless approved during execution).

---

### Task 1: Backend Token Normalization, Stats & Results Live API Unification

**Files:**
- Modify: `src/shape_packing/server/app.py:550-795`
- Modify: `src/shape_packing/server/database.py:420-430` (keep `problems.status` strictly as benchmark type; do NOT conflate with solver state — add doc comment if needed)
- Test: `tests/test_server_results_api.py` (create — avoids the pre-existing `test_server_api.py` 401 auth drift)

**Interfaces:**
- Produces:
  - `_normalize_shape_token(token: str) -> str` in `app.py` (maps `CIR` -> `CIRCLE`, `OCTAGON` -> `8`, `PENTAGON` -> `5`, `HEXAGON` -> `6`, `HEPTAGON` -> `7`, `NONAGON` -> `9`, `DECAGON` -> `10`, `TRIANGLE` -> `3`, `SQUARE` -> `4`, `TRIANGLE (ARBITRARY)` -> `ARBITRARY_TRIANGLE`).
  - `GET /api/v1/stats` adds `first_solves: int`, `with_coords: int`, `tighter_bounds` using `1e-5`.
  - `GET /api/v1/results/live` returns:
    - `summary`: `{total_problems, total_attempted, tighter_bounds, matches_best_known, first_solves, with_coords, proved_optimal, verified_solutions, records_broken}`
    - `updates[]`: adds `has_coords: bool` (via `EXISTS (SELECT 1 FROM solutions s WHERE s.problem_id = p.id AND s.is_current_record = 1 AND s.coordinates_json IS NOT NULL AND s.coordinates_json != '')`) and `canonical_id` normalized via `_normalize_shape_token`.
    - `priority_targets[]`: non-trivial (`n >= 4`), `LOWER(COALESCE(status,'')) NOT IN ('proved_optimal','trivial','unsupported')`, `reference_s IS NOT NULL`, NOT already beaten (`NOT (best_s IS NOT NULL AND best_s < reference_s - 1e-5)`), NOT already backed by a verified coordinate solution (`NOT EXISTS (...)`), ordered by `total_attempts ASC, COALESCE(density_rank, 1.0) ASC, n ASC LIMIT 25` — falls back to open `reference_s IS NULL AND best_s IS NULL` if fewer than 25.
  - `GET /api/v1/problems` normalizes `inner` and `container` query params and SQL comparison via `_normalize_shape_token`.
  - `GET /api/v1/leaderboard` filters out `username IS NULL OR TRIM(username) IN ('', 'None')`, adds `client_types: list[str]`, `worker_count: int`, `last_seen_at: str | None`, `is_active: bool` (`last_seen_at >= -10 minutes`), `tighter_bounds` count per user, deterministic tie-breaker `username ASC`, default `limit=100, le=500`.

- [ ] **Step 1: Write failing tests in `tests/test_server_results_api.py`**
  Test:
  - `test_stats_uses_1e5_threshold_and_splits_first_solves`: seed DB with one `1e-6` rounding diff, one `1e-4` real tighter bound, one `reference_s IS NULL` first solve with coords, one seeded `best_s == reference_s` with no coords; assert `tighter_bounds == 1`, `first_solves == 1`, `with_coords == 1` (or 2 if real tighter bound has coords).
  - `test_results_live_returns_non_empty_priority_targets_and_has_coords`: seed benchmark rows with `best_s == reference_s` (no solution), verify `priority_targets` returns them (not `[]`), and verify `updates[i]["has_coords"]` is `False` for seeded-only rows and `True` for rows with active `solutions`.
  - `test_problems_filter_normalizes_word_and_alias_tokens`: query `GET /api/v1/problems?inner=CIR&container=OCTAGON` matches DB row `CIRCLE` / `8`; `container=ARBITRARY_TRIANGLE` matches `TRIANGLE (ARBITRARY)`.
  - `test_leaderboard_excludes_none_adds_metadata_and_ties_deterministically`: verify `'None'` excluded, `is_active`, `worker_count`, `client_types`, and alphabetical tie-break.

- [ ] **Step 2: Run pytest to verify failure**
  Run: `pytest tests/test_server_results_api.py -v`
  Expected: FAIL (`tighter_bounds`, `first_solves`, `priority_targets == []`, token filter returns 0, leaderboard missing fields).

- [ ] **Step 3: Implement minimal changes in `src/shape_packing/server/app.py`**
  Import `RECORD_MIN_IMPROVEMENT` from `database.py`, add `_normalize_shape_token()`, update `/stats`, `/results/live`, `/problems`, `/leaderboard` per interface above. Also include `Cache-Control: public, max-age=5` on public cached read endpoints.

- [ ] **Step 4: Run pytest to verify pass**
  Run: `pytest tests/test_server_results_api.py tests/test_server_scheduler.py -v`
  Expected: PASS.

---

### Task 2: `build_site_data.py` Parity & Snapshot Hygiene

**Files:**
- Modify: `scripts/build_site_data.py:300-315, 625-650, 710-764, 810-945`
- Test: `tests/test_build_site_data.py` (create focused unit tests for classification, `priority_targets` clearing, `has_coords`, `1e-5` threshold, Pass 2 DB merge)

**Interfaces:**
- Produces in `site_data.json`:
  - `summary`: adds `first_solves`, `with_coords`, `attempted_with_coords_or_runs` (unified with `app.py` definition `total_attempts > 0 OR best_s IS NOT NULL`), fixes `total_visualizations` to count unique solved problems (not 3x alias dict keys).
  - `problems[]`: consistent keys across all 3 passes; `has_coords: bool`; `priority_rank` cleared to `None` on all non-selected rows so `count(priority_rank <= 25) == len(priority_targets) == 25`; `NEW_BEST` threshold aligned to `RECORD_MIN_IMPROVEMENT = 1e-5`; Pass 2 reads `db_problems` for frontier `N=1..20`.
  - `new_bests[]`: sorted by `diff ASC` (biggest genuine improvement first) or diversified by family for Home showcase.

- [ ] **Step 1: Write failing tests in `tests/test_build_site_data.py`** covering `1e-5` threshold, clearing stale `priority_rank`, Pass 2 reading `db_problems`, `has_coords`, and unique visualization count.
- [ ] **Step 2: Run pytest to verify failure**: `pytest tests/test_build_site_data.py -v`.
- [ ] **Step 3: Apply minimal edits in `scripts/build_site_data.py`**.
- [ ] **Step 4: Run pytest to verify pass**: `pytest tests/test_build_site_data.py -v`.
- [ ] **Step 5: Note stale `site_data.json` + read-only `CIRCLE_in_8` audit**: run a read-only python check listing the 47 inverted `CIRCLE_in_8` rows + `3_CIRCLE_in_8`, `6_CIRCLE_in_8`, `30_DOMINO_in_6`, `42_3_in_4` for user sign-off; rebuild `site_data.json` locally only after confirming with user whether to touch `site_data.json` (CI rebuilds it on deploy).

---

### Task 3: Single `api.ts` Source & Palette Token Foundation (Option A Default)

**Files:**
- Modify: `site/tailwind.config.mjs:9-36`
- Modify: `site/src/layouts/BaseLayout.astro:34-65` (add CSS custom properties `--canvas`, `--surface`, `--surface-elevated`, `--ink`, `--ink-secondary`, `--ink-muted`, `--blueprint`, `--cadmium`, `--verify`, `--frontier`, `--hairline`; fix double `<title>` suffix when title already includes `Shape Packing`)
- Modify: `site/src/pages/docs/[...slug].astro:128-310` (replace 19 duplicated hardcoded hexes + Mermaid themeVariables with CSS vars; fix `cadmium-light` error contrast)
- Modify: `site/public/favicon.svg` (light-friendly or transparent blueprint mark matching new palette)
- Modify: `site/src/content/docs/methodology.mdx:33-39` (replace dark Mermaid node fills with light palette)
- Modify: `site/src/lib/visualization/shape_badge.ts:4,111,192,201` (replace neon `#38bdf8`/`#f59e0b` with blueprint/cadmium; handle `arbitrary_triangle` and `ellipse`)
- Modify: `site/src/lib/visualization/packing_export.ts:13-21,37,52` (fix `btn.textContent` wiping `<svg>` icon; fix `#0b0f17` black export background -> `#ffffff`)
- Modify: `site/src/lib/visualization/render_packing.ts:79-94,112-172,306,433` (add `class="... packing-svg"` on `<svg>`; add `ELLIPSE` and `ARBITRARY_TRIANGLE` handling + stride guard)
- Delete: `site/src/lib/api.js` (update `site/tests/api.test.js` to import `../src/lib/api.ts` via Node 22 strip-types or add `node --experimental-strip-types` — verify Node version first!)
- Modify: `site/tests/design_system.test.mjs`, `site/tests/shape_badge.test.mjs`, `site/tests/packing_visual.test.mjs` (update asserted hexes to match chosen palette)

- [ ] **Step 1: Check Node version** (`node -v`) to confirm native TS import support for `api.test.js`. If `<22.6`, keep a thin `build`/re-export check instead of deleting `api.js` prematurely.
- [ ] **Step 2: Write/update failing tests** for `api.ts` (`tighter_bounds`, `source_note`, `source_url`), `packing_export.ts` (`#ffffff` bg, preserves icon, matches `packing-svg`), `render_packing.ts` (`packing-svg` class, `ELLIPSE` shape), and `design_system.test.mjs` (new palette tokens + no double title suffix).
- [ ] **Step 3: Run `npm --prefix site test` to verify failure**.
- [ ] **Step 4: Apply minimal edits across the files above**.
- [ ] **Step 5: Run `npm --prefix site test` to verify pass**.

---

### Task 4: Results & Problem Pages Unification

**Files:**
- Modify: `site/src/pages/results.astro:13-146`
- Modify: `site/src/components/ResultsTable.astro:40-510`
- Modify: `site/src/lib/ui/results_filters.ts:1-890`
- Modify: `site/src/pages/results-index.json.ts` (emit `has_coords`, `benchmark_type` / `status`, `first_solve` awareness, family display name)
- Modify: `site/src/pages/static-problems.json.ts` (preserve `benchmark_type` separately from `comparison_status`)
- Modify: `site/src/pages/problem.astro` & `site/src/lib/ui/problem_viewer.ts`
- Test: `site/tests/results_behavior.test.mjs` (create behavioral unit tests for `results_filters` helpers & `canonicalId` & `priority_targets` merge & `has_coords` gating & `?page=N` restore)

**Key changes:**
1. Separate **Benchmark Type** (`Published Ref` / `Proved Optimal` / `Trivial` / `Frontier` / `No Published Ref` / `Unsupported`) from **Solver Result** (`Tighter Bound` / `Matches Ref` / `First Solve` / `Searched` / `Not Searched`). Stop displaying `unattempted` cadmium badge on solved rows!
2. Clarify hero summary pills & tabs: `Tighter Than Ref` (`1e-5` threshold), `First Solves`, `Matches Ref`, `With Coords`, `Proved Optimal`, `Priority Targets`, `Frontier`.
3. Add `id`s + `.toLocaleString()` to all dropdown `<option>`s and update them inside `refreshCountsUi()` using one unified calculation (also run when offline).
4. Stop wiping `priority_rank` when `live.priority_targets` is empty unless server explicitly signals an authoritative non-null update; normalize `TRIANGLE (ARBITRARY)` -> `ARBITRARY_TRIANGLE` in `canonicalId()`.
5. Only show `Plate` button when `p.has_coords === true`; fetch `/api/v1/problems/{id}` inside Plate modal with request-token cancellation (avoiding stale race and 16 MB download for live records).
6. Fix `?page=N` clamping until `compactData` loads; add inline error banner if `results-index.json` fails; debounce search (150ms) and index `p.id`, family name, `source_note`; add `unattempted`/`frontier`/`unsupported` to `#status-filter`.
7. Fix `text-violet-300` & `text-slate-400` dark-mode leftovers; unify SSR/JS badge classes; add `isSafeHttpUrl` + `encodeURIComponent` in SSR `ResultsTable.astro`; replace `.innerHTML` with `DOMParser`+`importNode`.
8. Enrich `/problem`: render `source_note` + `source_url`, `comparison_status`, `closeness_pct`, `density`, `lower_bound_s`, `worker_username`, `verified_at`; remove hardcoded `+` on proved optimal; append `&n=` to Browser Cruncher link; reset `'Copy Failed'`; clear timeout in `finally`; fix fallback error stage; avoid unconditionally calling `initProblemViewer()` on import.

- [ ] **Step 1: Write failing behavioral tests in `site/tests/results_behavior.test.mjs`** (and update `results_table.test.mjs` regex assertions where labels changed).
- [ ] **Step 2: Run `npm --prefix site test` to verify failure**.
- [ ] **Step 3: Implement minimal edits cleanly**.
- [ ] **Step 4: Run `npm --prefix site test` to verify pass**.

---

### Task 5: Home, Families & Leaderboard Overhaul

**Files:**
- Modify: `site/src/pages/index.astro`
- Modify: `site/src/components/LiveClusterStats.astro`
- Modify: `site/src/components/RecentlyUpdated.astro`
- Modify: `site/src/components/LivePackingCanvas.astro`
- Modify: `site/src/pages/leaderboard.astro`
- Modify: `site/src/components/LeaderboardTable.astro`
- Modify: `site/src/pages/family/index.astro`
- Modify: `site/src/pages/family/[slug].astro`
- Modify: `site/src/lib/ui/family_live.ts`
- Modify: `site/src/lib/ui/family_search.ts`
- Modify: `site/src/components/BenchmarkCurve.astro`
- Modify: `site/src/components/PackingVisual.astro`
- Test: update `site/tests/family_pages.test.mjs`, `site/tests/leaderboard_docs_about.test.mjs`, `site/tests/design_system.test.mjs`

**Key changes:**
1. **Home (`index.astro`):** fetch `/api/v1/results/live` on load to refresh `Promising Open Targets` live (with graceful static fallback + `"Updated"` status); diversify `Newly Improved Bounds` across families (exclude `< 1e-5` rounding artifacts, remove unexplained `*`); fix `"Explore Queue"` -> `?tab=priority` and `"View All Bounds"` -> `?tab=NEW_BEST`; guard `fs.readFileSync`; fix `!= null` checks and duplicate `astro:page-load` listener.
2. **`LiveClusterStats.astro`:** update defaults (`199` / `19,755`); clarify `Compute Attempts` source (`Coordinator Live` vs `Historical Slurm`); add `First Solves` alongside `Tighter Than Ref`; pause polling on `document.hidden`, add in-flight guard + retry backoff + `pagehide`; preserve live-stale label on disconnect; add `aria-hidden="true"` on status dot.
3. **`RecentlyUpdated.astro`:** display full UTC `YYYY-MM-DD HH:MM UTC` (never strip date); clear stale SSR rows on live `[]`; add `is_current_record` badge, `source_url` link, in-flight guard, symmetric delta formatting, `!= null` checks, `aria-live`.
4. **`LivePackingCanvas.astro`:** replace low-contrast `#94a3b8` & neon `#38bdf8` with theme tokens; add `null` guard on custom event, stride guard, resize/DPR observer.
5. **Families (`family/index.astro`, `family_search.ts`, `family/[slug].astro`, `family_live.ts`):**
   - Pass normalized `parseShapeToken()` values into `data-inner` / `data-container` -> **fixes 61/199 (30.7%) broken family live syncs!**
   - Initialize sort-column buttons on `/family/[slug]` (reuse `initResultsFilters` or lightweight table sorter).
   - Fix `text-slate-300 hover:text-white` in `family_search.ts:18` and `text-violet-300` Frontier badges.
   - Add `?q=&tier=` URL sync, multi-token search, `attempted/solved` counts on cards, `aria-live` on `#visible-count`, `Matches Previous Best` parity, `closeness_pct`, `finally { clearTimeout }`, pagination/`limit=1000` in `family_live.ts`.
6. **`BenchmarkCurve.astro` & `PackingVisual.astro`:**
   - Render clean empty state for the 51 frontier families (no fake `[1,1]` / `[0,1]` axes).
   - Fix invisible vertical grid lines (`rgba(255,255,255,0.05)` -> dark hairline) and `fill-slate-400` labels; add `mouseleave`/`blur` reset, `isFinite` guard, duplicate listener guard.
   - Scale `PackingVisual` stroke width with `maxSpan`; add `role="img"` + `aria-label`; link gallery plates to `/problem?id=...`.
7. **Leaderboard (`leaderboard.astro`, `LeaderboardTable.astro`):**
   - Rename `"Active Contributors"` -> `"Contributors"` with honest online dot (only green when `is_active === true`).
   - Show separate columns: `Tighter Bounds`, `Total Verified` (`records_broken` relabeled honestly), `Attempts`, `Type` (`web`/`native`/`community`/`archive`), `Status`.
   - Add competition tie-ranking (`#1, #1, #3`), client-side sort & search & type filter, offline fallback message + `/contribute` + `/submit` CTA, retry button; fix `flex` on `<td>`, `1 Volunteers`, `type="button"`, `aria-hidden="true"`, dead `rankLabels`.

- [ ] **Step 1: Update/add failing tests** covering `parseShapeToken` on all 199 family slugs (no `OCTAGON`/`CIR`/`PENTAGON`), `BenchmarkCurve` empty state, `family_search.ts` contrast tokens, `LeaderboardTable` tie-ranks & honest labels, `RecentlyUpdated` UTC timestamps.
- [ ] **Step 2: Run `npm --prefix site test` to verify failure**.
- [ ] **Step 3: Implement minimal edits across the files above**.
- [ ] **Step 4: Run `npm --prefix site test` to verify pass**.

---

### Task 6: Submit, Contribute, Docs & Grid Layout Fixes

**Files:**
- Modify: `site/src/lib/ui/submit_page.ts:140,469,539-540,609,774,1068,1140`
- Modify: `site/src/pages/submit.astro:8,105,272,348`
- Modify: `site/src/lib/submission_parser.ts:171-180` (flat cut-edge checks for `SEMICIRCLE`/`QUADRANT`)
- Modify: `site/src/pages/contribute.astro:15,379-380,604,629,684,744-745,764-767`
- Modify: `site/src/pages/docs.astro:28-32` & `site/src/pages/about.astro:6,72-104` (fix `divide-x` 2-col multi-row border bug)
- Modify: `site/src/pages/404.astro:7`
- Modify: `site/src/content/docs/architecture.mdx:31`, `problem-families.mdx:9,13-32`, `how-to-run.mdx:136`, `overview.mdx:9`

**Key changes:**
1. `submit_page.ts`: add `isBatchSubmitting` flag so `renderQueue()` keeps `submitAllBtn` and `clearQueueBtn` disabled mid-batch; build SVG specifically for `item` in `showReceipt(item)`; replace `#0b0f17` export bg with `#ffffff`; replace unreadable `rose-300` with `rose-700`/`red-700`.
2. `submit.astro`: align `maxN` (`100` vs `200`), fix `http(s)://` copy, add `aria-live="polite"` on `#submit-status-log`.
3. `submission_parser.ts`: check `y >= 0` on `SEMICIRCLE` and `x >= 0 && y >= 0` on `QUADRANT`.
4. `contribute.astro`: fix `isRecord` check to `data.type === 'record_beaten'`; validate `localStorage` coordinator URL via `validateCoordinatorUrl`; store/lookup `workerSecrets` consistently by `threadId` (and `assignedWorkerId`); preserve `flex items-center justify-center gap-2` when running; give worker `stop` message a short grace before `terminate()`.
5. Fix `docs.astro` and `about.astro` 2-col grid borders (clean `border-r`/`border-b` rules instead of `divide-x`).
6. Fix Docs factual errors: `TAN` = 3-vertex isosceles right triangle (not 7-iamond); tolerance `1e-7` SAT / `1e-6` metric / `1e-5` record; remove raw LaTeX `$...$`; fix `http://localhost:4321/shape-packing`; fix `"benchmark suit"` typo; update shape list in `overview.mdx`.

- [ ] **Step 1: Add failing tests** in `site/tests/submit_page.test.mjs`, `contribute_cockpit.test.mjs`, `submission_parser.test.mjs` for batch-disable guard, `isRecord`, `SEMICIRCLE`/`QUADRANT` flat-edge check, no `rose-300` or `#0b0f17`.
- [ ] **Step 2: Run `npm --prefix site test` to verify failure**.
- [ ] **Step 3: Implement minimal edits across the files above**.
- [ ] **Step 4: Run `npm --prefix site test` to verify pass**.

---

### Task 7: Final Full Verification & Live Browser QA

- [ ] **Step 1:** Run backend test suite: `pytest tests/test_server_results_api.py tests/test_build_site_data.py tests/test_server_scheduler.py tests/test_server_scheduler_concurrency.py -v`.
- [ ] **Step 2:** Run site tests: `npm --prefix site test`.
- [ ] **Step 3:** Run full Astro production build: `ASTRO_TELEMETRY_DISABLED=1 XDG_CONFIG_HOME=/tmp npm --prefix site run build`.
- [ ] **Step 4:** Serve `site/dist` briefly and visually inspect screenshots of `/`, `/results`, `/results?tab=priority`, `/family`, `/family/circle_in_8`, `/leaderboard`, `/problem?id=4_3_in_3`, `/submit`, `/contribute`, `/docs/methodology` via browser subagent (confirming zero console errors, readable contrast, new palette, fixed borders, fixed SVG export).
- [ ] **Step 5:** Summarize exact diffs, test counts, and remaining DB-data decisions (`CIRCLE_in_8`) before asking whether to commit/push.

---

## Self-Review Check

- **Spec coverage:** Every user-reported issue (`126` vs thousands, `Priority Targets: 0`, `Promising Open Targets`, `unattempted` when filtered Attempted, 3 mismatched attempted counts, partial solutions, color palette) and every audit finding maps to Tasks 1–6.
- **No placeholders:** Every task names exact files, line ranges, interfaces, and verification commands.
- **Type consistency:** `has_coords`, `first_solves`, `with_coords`, `tighter_bounds`, `RECORD_MIN_IMPROVEMENT = 1e-5`, and `_normalize_shape_token` match across Tasks 1, 2, 4, 5.
