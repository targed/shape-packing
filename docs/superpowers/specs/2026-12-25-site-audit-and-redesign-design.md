# Site Full Audit, Data Unification & Palette Refresh — Design Spec

**Date:** 2026-12-25  
**Baseline HEAD:** `5d38c2f01` (clean `main...origin/main`, `site` tests `75/75` passing)  
**Scope:** Backend stats/results/leaderboard/problems API (`src/shape_packing/server/`), static exporter (`scripts/build_site_data.py`), and every page/component/lib in `site/`.

---

## 1. Executive Summary of Verified Root Causes

All findings below are backed by direct source reads and read-only queries against `shape_packing.db` (synced `2026-12-24 12:56:17 UTC`) and `site/src/data/site_data.json` (stale snapshot from `2026-12-12 23:28:54`).

### A. User-Reported Symptoms — Exact Root Causes

1. **`126 Tighter Bounds` vs thousands of verified records (`definition mismatch + 47 metric-inversion bugs`)**
   - `app.py:583-592, 627` and `results_filters.ts:386-389` count only `best_s < reference_s - 1e-6` (problems beating an Erich Friedman published bound).
   - **47 of those 126** (and 45 of 137 in stale `site_data.json`) are false-positive `CIRCLE_in_8` rows (`N=2..48`) with **no active `solutions` row** where `best_s * reference_s = 0.7653668647301796` (`= 2 * sin(pi/8)`) to 12 decimal places.
   - Real DB tighter bounds with active coordinate rows: **79** (`70 best_known + 9 trivial`).
   - Meanwhile, **4,406** active verified solutions (`is_current_record = 1`) have `reference_s IS NULL` ("first-time solves" with no published literature bound to beat), and `5,737` total `solutions` rows include superseded history.
   - `workers.records_broken` (`5,731`) increments on *every* accepted solution commit (`database.py:434-439`), including first solves and repeat improvements — not just world records beating literature.
   - Tolerance drift: `database.py:35` uses `RECORD_MIN_IMPROVEMENT = 1e-5`, while `app.py:586`, `build_site_data.py:641`, `family_live.ts:56`, and `results_filters.ts:387` use `1e-6` (creating 12–16 rounding artifacts, including hero tabs `4_in_6_9` and `5_in_5_7`).

2. **`Priority Targets` tab shows `0` + Home `Promising Open Targets` never updates**
   - `app.py:662-670` filters `WHERE best_s IS NULL AND reference_s IS NOT NULL`, which matches **0 rows** because `seed_problems_from_verification()` (`database.py:620`) seeds `best_s = best_val` alongside `reference_s = best_val`.
   - `results_filters.ts:350-366` checks `Array.isArray(live.priority_targets)` (true for `[]`!), wiping all 25 static `priority_rank` values to `null` and turning `#tab-count-priority` to `0`.
   - Offline `site_data.json` also has rank collisions: `build_site_data.py:881-911` assigns `1..25` to top 25 without clearing old `pq_dict` ranks, leaving **1,976** non-null ranks and **47** rows matching `priority_rank <= 25`.
   - Home `index.astro:178-213` reads static `priority_targets.slice(0, 4)` with zero live sync; `ranker.py:136-151` naive area-ratio gap puts already-searched small-N pairs (`4_in_3_4`, `3_in_circle_4`, `5_in_3_4`, `4_in_3_7`) on top (25k–2.1M attempts, `0.0001–0.007` above `known_value`). `"Explore Queue"` links to `/results` instead of `/results?tab=priority`.

3. **Filtering `Attempted Only` still displays `BENCHMARK STATUS = unattempted` on solved rows**
   - `problems.status` in DB stores whether a problem has a **published Friedman benchmark**, not solver state. `update_solution_record()` (`database.py:421-430`) never updates `status`.
   - So all 100 `10_in_10` rows (29 solved) and 4,406 solved unreferenced problems remain `status = 'unattempted'`.
   - `results_filters.ts:371-373` also overwrites static `status = 'frontier'` with DB `'unattempted'`.
   - `ResultsTable.astro:146-150` / `results_filters.ts:178-181` has no branch for `'unattempted'`/`'unsupported'`, so it falls through to the cadmium-gold alert badge reading `unattempted` next to blue `Solved`.

4. **Three different Attempted counts on `/results` at the same time**
   - Dropdown `<option value="yes">Attempted Only (7167)</option>` (`results.astro:135`): frozen build-time count with no `id`; `refreshCountsUi()` never updates `<option>` labels. Misses 61 DB rows (`49 proved_optimal + 12 unsupported`) where `best_s IS NOT NULL, total_attempts = 0`.
   - Hero badge `#results-summary-attempted` (`7,229` live / `7,222` local merge): counts client union `p.attempted || u.total_attempts > 0 || bestS !== null`, never reads `live.summary.total_attempted`, and drops **31** `CIRCLE_in_TRIANGLE (ARBITRARY)` live rows due to `TRIANGLE (ARBITRARY)` vs `ARBITRARY_TRIANGLE` canonical ID mismatch (`results_filters.ts:61-63`).
   - Showing counter (`7,241`): diverges from dropdown (`7,167`) and hero badge (`7,229`) across live updates vs static union + ID drops.

5. **"Partial number of solutions"**
   - Catalog is NOT truncated (`19,755` problems in both DB and `site_data.json`).
   - Actual causes of partial/missing solutions:
     - `ResultsTable.astro:40-42` renders only first 50 rows SSR; if 7.7 MB `results-index.json` fails/loads slowly, filters silently run on 50 rows with no error banner.
     - `results_filters.ts:384` sets `p.has_solution = bestS !== null`, showing `Plate` buttons on **2,458** DB rows without coordinate rows (`best_s` seeded from literature only).
     - Plate preview modal (`ResultsTable.astro:364-379, 482-498`) only reads static 16 MB `static-problems.json`, never fetches live `/api/v1/problems/{id}`.
     - 31 `CIRCLE_in_TRIANGLE (ARBITRARY)` rows never merge live updates.
     - `build_site_data.py` Pass 2 (`725-733`) ignores `db_problems` for frontier `N=1..20` (missing 12 solved frontier rows in local snapshot).
     - `build_site_data.py:311-313` inserts 3 alias keys per DB solution, inflating `total_visualizations` (`6,627` vs `4,786` actual problems with solutions).
     - Checked-in `site_data.json` is 12 days behind `shape_packing.db` (`2,078` newer DB solutions).

### B. Other Verified Bugs Across Every Page

#### Home (`index.astro`, `LiveClusterStats.astro`, `RecentlyUpdated.astro`, `LivePackingCanvas.astro`)
- `Compute Attempts` drops **92.7%** on live connect (`1,106,535,499` Slurm static vs `80,785,000` DB live; `workers.total_attempts` is `80,908,000`).
- `LiveClusterStats.astro:10-11` stale default props (`80` families / `2,242` problems instead of `199` / `19,755`).
- `LiveClusterStats.astro:111-116, 156-179`: no backoff on cold-start retry (24s lock), no `document.hidden` pause, no in-flight guard, mislabels stale live data as offline static data.
- `RecentlyUpdated.astro:93, 142`: strips date and UTC timezone (old rows look like today); does not clear stale SSR rows when live returns `[]`; ignores `source_url`; no `is_current_record` badge; asymmetric delta formatting.
- `index.astro:18-23, 133-168`: hero showcase includes rounding-artifact tabs (`4_in_6_9`, `5_in_5_7`) with unexplained `*`; `Newly Improved Bounds` shows 4 `L_in_5` rows in a row and links without `?tab=NEW_BEST`; unguarded `fs.readFileSync`; duplicate `astro:page-load` listener.
- `LivePackingCanvas.astro:154-166, 323`: low-contrast `#94a3b8` text and neon `#38bdf8` stroke; no resize/DPR observer; missing `ELLIPSE`/`ARBITRARY_TRIANGLE`/`SEMICIRCLE`/`QUADRANT` vertex fallback.

#### Results & Problem (`results.astro`, `ResultsTable.astro`, `results_filters.ts`, `problem.astro`, `problem_viewer.ts`)
- **Broken Export SVG on `/problem`:** `packing_export.ts:37` queries `svg.packing-svg`, but `render_packing.ts:433` omits class `packing-svg`.
- **Broken `?page=N` restore:** `results_filters.ts:842-848` clamps `currentPage` to `1` while only 50 SSR rows exist, before `results-index.json` finishes loading.
- **Plate preview modal race:** `ResultsTable.astro:430-508` has no request token; clicking row A then row B lets A overwrite B's SVG.
- **Search misses `p.id`, family name, `source_note`** and has no debounce (`results_filters.ts:599-601, 785`).
- **`/problem` inconsistent `status` (online vs offline)**, missing `source_note`/`source_url`/`density`/`closeness_pct`/`worker_username`/`verified_at`, hardcoded `+` on proved optimal, `&n=` missing on Browser Cruncher link, 16 MB `static-problems.json` fallback on every 404/error.
- **Safety & escaping gaps:** SSR `ResultsTable.astro:248-257` lacks `isSafeHttpUrl(p.source_url)`; `ResultsTable.astro:104` lacks `encodeURIComponent`; direct `.innerHTML` in `ResultsTable.astro:453, 496` and `problem_viewer.ts:173`.
- **Unreachable filter / missing options:** `worse_than_best_known` is always 0 live; `#status-filter` lacks `unattempted`, `frontier`, `unsupported`.
- **Dark-mode leftovers & contrast:** `text-violet-300` on light bg (`results_filters.ts:176, 729`), `text-slate-400` and `-light` badges on white (`ResultsTable.astro:458-504`).
- **Duplicate `<title>` suffix** on `results`, `contribute`, `submit`, `about`, `404`.

#### Families & Visualizations (`family/index.astro`, `family/[slug].astro`, `family_live.ts`, `family_search.ts`, `BenchmarkCurve.astro`, `PackingVisual.astro`)
- **61 / 199 (30.7%) family pages silently fail live coordinator sync:** `[slug].astro:257-258` passes raw word tokens (`OCTAGON`, `PENTAGON`, `CIR`, `ARBITRARY_TRIANGLE`) without `parseShapeToken()`, and `app.py:731-736` compares exact `UPPER(...)`.
- **All 4 sort buttons on `/family/[slug]` are dead:** `initResultsFilters()` is only imported on `results.astro`.
- **51 frontier families (25.6%) render blank `BenchmarkCurve`** with fake axes `N ∈ [1, 1]`, `s ∈ [0.00, 1.00]`; vertical grid lines (`rgba(255,255,255,0.05)`) are invisible on light bg; `fill-slate-400` low-contrast labels; no `mouseleave` reset.
- **`packing_export.ts:16-20` destroys button `<svg>` icon** after first click (`btn.textContent = ...`).
- **`packing_export.ts:52` & `submit_page.ts:1140` export SVGs with `#0b0f17` black background.**
- **`family_search.ts:18` switches inactive pills to invisible `text-slate-300 hover:text-white`** on `#efede7`; `family/index.astro:115` & `[slug].astro:125` & `family_live.ts:32` use `text-violet-300` on light bg.
- **`family_live.ts`:** hardcoded `limit=200`, leaks timer if fetch throws, drops `closeness_pct`, uses `Matches Record` instead of `Matches Previous Best`, does not update header badges or chart.
- **`PackingVisual.astro`:** missing `role="img"`/`aria-label`; fixed world-unit stroke widths; `render_packing.ts` / `shape_badge.ts` missing `ELLIPSE` and `ARBITRARY_TRIANGLE`.

#### Leaderboard (`leaderboard.astro`, `LeaderboardTable.astro`)
- Titled `"Active Contributors"` with green online dots on ALL historical users (`app.py:772-784` has no `last_seen_at` filter).
- Displays `workers.records_broken` (`5,731`) under `"Improved Bounds"` right below `LiveClusterStats` `126` tighter bounds.
- Conflates `targed` (77M attempts), community PR submitters (`0` attempts), 54 merged anonymous volunteers (`web_volunteer`), `local_solver` archive import (`100,000` hardcoded), raw `wasm-worker-...` IDs, and literal `'None'` username.
- Drops `client_type`, `worker_count`, `last_seen_at`, `is_active`, `tighter_bounds` from API response.
- Silent truncation past `limit=50`, no tie-rank logic, no deterministic tie-breaker, no sort/search/filter, no offline fallback/retry.
- Layout/a11y bugs: `flex` directly on `<td>` (`LeaderboardTable.astro:100`), `1 Volunteers`, missing `type="button"` / `aria-hidden="true"`.

#### Submit, Contribute, Docs, About, API Client
- **`submit_page.ts:539-540` batch race:** `renderQueue()` re-enables `Submit All Ready` and `Clear Queue` mid-batch.
- **`submit_page.ts:774` wrong receipt SVG:** captures `lastRenderedSvg` (selected preview row) instead of submitted `item`.
- **`contribute.astro:684` false `[RECORD]` logs:** flags every feasible solve (`data.success`) as `[RECORD]` instead of `data.type === 'record_beaten'`.
- **`contribute.astro:764-767`:** `postMessage('stop')` immediately followed by `terminate()`.
- **`contribute.astro:604/629`:** `workerSecrets` key mismatch (`threadId` vs `assignedWorkerId`), unvalidated `localStorage` coordinator URL (`line 379-380`), running button drops flex classes (`line 744-745`).
- **`api.ts` vs `api.js` active drift:** production imports `api.ts`, tests import `api.js`; `api.js` lacks `tighter_bounds`, `source_note`, `source_url`.
- **Unreadable contrast:** `rose-300` on light paper (`submit_page.ts:140, 469, 609`), `cadmium-light` on light bg (`docs/[...slug].astro:305`), `ink-muted` `#6b7280` on `#efede7` (~4.1:1, below WCAG AA 4.5:1).
- **Docs factual errors:** `problem-families.mdx:23` calls `TAN` a "7-iamond" (false — it is a 3-vertex isosceles right triangle); `architecture.mdx:31` claims `10^-5` vs `1e-7`; raw unrendered LaTeX `$10^{-5}$`, `$k_i$`, `$k_c$`; `how-to-run.mdx:136` omits `/shape-packing` base path; `"benchmark suit"` typo; `methodology.mdx:33-39` dark-mode Mermaid colors.
- **Grid divider bugs:** `docs.astro:28-32` & `about.astro:72-104` use `divide-x` on 2-column multi-row grids, causing stray left borders and doubled bottom borders.
- **Dark-mode `favicon.svg` & `shape_badge.ts` neon `#38bdf8`/`#f59e0b`.**

---

## 2. Color Palette Options (Replacing Beige/Tan `#f7f6f2`)

| Option | Canvas / Surface / Elevated / Hover | Ink / Secondary / Muted | Accents (Primary / Verified / Notice / Frontier) | Trade-off |
|---|---|---|---|---|
| **A. Cool Slate-White — "Blueprint Lab" (Recommended)** | `#f6f8fb` / `#ffffff` / `#edf1f7` / `#e2e8f0` | `#0f172a` / `#475569` / `#5b6678` (AA 4.5:1+) | `#1d4ed8` / `#047857` / `#a16207` / `#4338ca` | Crisp scientific-tool feel, zero beige/tan, high contrast, smallest diff from current light tokens |
| **B. Dark Obsidian Lab — "CAD / Oscilloscope"** | `#0b1017` / `#111827` / `#1a2332` / `#243044` | `#f1f5f9` / `#cbd5e1` / `#94a3b8` | `#38bdf8` / `#34d399` / `#fbbf24` / `#a78bfa` | High-contrast compute aesthetic; more visual QA needed after Dec 17 light conversion |
| **C. Pure Gallery White — "Neutral Academic"** | `#fafafa` / `#ffffff` / `#f4f4f5` / `#e4e4e7` | `#18181b` / `#52525b` / `#63636c` | `#0f766e` (or `#1e40af`) / `#047857` / `#a16207` / `#6d28d9` | Zero color cast so geometry SVGs pop most; slightly more minimal/stark |

Palette tokens will live in `tailwind.config.mjs` + CSS custom properties in `BaseLayout.astro` (consumed by `docs/[...slug].astro` inline styles & Mermaid config), eliminating duplicated hexes.

---

## 3. Unified Data & Status Semantics (Minimum Complete Design)

Separate **Benchmark Type** (published literature baseline) from **Solver Outcome** (our verified status):

| Field / Concept | Exact Canonical Values / Formula |
|---|---|
| `benchmark_type` (from `reference_s` & literature status) | `proved_optimal` · `trivial` · `best_known` (`Published Ref`) · `frontier` (`Frontier`) · `unsupported` · `no_ref` (`No Published Ref`) |
| `solver_status` (from `best_s`, `has_coords`, `total_attempts`) | `tighter_bound` (`best_s < ref - 1e-5` AND valid non-inverted scale) · `matches_ref` (`abs(best_s - ref) < 1e-4`, not tighter) · `first_solve` (`best_s != null && ref == null`) · `searched` (`total_attempts > 0 && best_s == null`) · `not_searched` (`total_attempts == 0 && best_s == null`) |
| `has_coords` | `1` iff an active `solutions` row exists with non-empty coordinates (controls `Plate` button visibility) |
| `priority_targets` (unified across DB, API, exporter, Home, Results) | Non-trivial (`N >= 4`), non-`proved_optimal`, non-`unsupported`, active `best_known` or un-solved `no_ref` targets ranked by `total_attempts ASC` then `gap_ratio DESC` (or fewest-attempted open benchmarks with `reference_s IS NOT NULL` that do NOT already have a `tighter_bound` or verified `solutions` row!) |
| `tighter_bounds` tolerance | Single constant `RECORD_MIN_IMPROVEMENT = 1e-5` shared across `database.py`, `app.py`, `build_site_data.py`, `results_filters.ts`, `family_live.ts` |
| `canonical_problem_id` | Always normalize `TRIANGLE (ARBITRARY)` -> `ARBITRARY_TRIANGLE` and `CIR` -> `CIRCLE` via one helper on backend & frontend |

### `CIRCLE_in_8` Investigation Policy
Do **not** silently delete DB rows without approval. Add a read-only audit/flag step first: confirm the exact `47` `CIRCLE_in_8` rows (`best_s * reference_s = 2*sin(pi/8)`) and `2` anomalous active rows (`3_CIRCLE_in_8`, `6_CIRCLE_in_8`), report them for user decision (re-seed `best_s = reference_s` / delete bad rows vs verify geometry), and exclude known unbacked inverted rows only after user approval.

---

## 4. Decomposition & Execution Scope (Ponytail — Smallest Complete Changes)

1. **Backend & Data Pipeline Unification** (`database.py`, `app.py`, `build_site_data.py`): fix `priority_targets` SQL, add `has_coords`, `first_solves`, `tighter_bounds` (`1e-5`), `benchmark_type` vs `solver_status`, token normalization in `/api/v1/problems` & `results/live`, richer `/api/v1/leaderboard` (exclude `'None'`, include `client_type`, `last_seen_at`, `is_active`, `worker_count`, `tighter_bounds`, deterministic tie-break), fix `build_site_data.py` Pass 2 + stale `pq_dict` clearing + `alias` key inflation + `attempted` parity.
2. **Design Palette + Dark-Mode Leftover Cleanup**: apply chosen palette tokens (Option A/B/C) + CSS vars, fix `favicon.svg`, `packing_export.ts` (`#0b0f17` + icon wipe + `packing-svg`), `shape_badge.ts`, `submit_page.ts`, `family_search.ts`, `results_filters.ts`, `BenchmarkCurve.astro`, `methodology.mdx`, `docs.astro`/`about.astro` grids, duplicate `<title>` suffixes.
3. **Results & Problem Pages**: separate `Benchmark Type` and `Solver Status` columns, unify all 3 attempted counts + dynamic `<option>` labels, add `First Solves` / `With Coords` pill + filter, fix `priority_targets` empty-array wipe, fix `?page=N` restore, add modal request token + live `/api/v1/problems/{id}` geometry fetch, fix `CIRCLE_in_8` / `ARBITRARY_TRIANGLE` ID normalization, debounce & expand search, enrich `/problem` metadata + `&n=` link, add real behavioral unit tests.
4. **Home, Families & Leaderboard Pages**: sync Home `Promising Open Targets` + `Newly Improved Bounds` live (and deduplicate families), fix `LiveClusterStats` defaults/backoff/hidden-pause/label honesty, fix `RecentlyUpdated` UTC date + empty clear + `source_url`, fix 61/199 family live sync (`parseShapeToken`), wire sort buttons on `/family/[slug]`, add `BenchmarkCurve` empty state + grid/contrast/hover fixes, overhaul `LeaderboardTable` (honest title/status, tie-ranks, sort/filter/search, separate `Tighter Bounds` vs `First Solves`, anonymous/community tags, offline fallback).
5. **Submit, Contribute, Docs & Single `api.ts`**: eliminate `api.js` drift, fix `submit_page.ts` batch race + receipt SVG snapshot + `maxN`/`https` copy, fix `contribute.astro` false `[RECORD]` + stop/terminate + secret key + button flex + URL validation, fix Docs factual errors (`TAN`, tolerance, LaTeX, base URL, typo).
6. **Fresh Verification**: pytest + Node unit/behavioral tests + `astro build` + headless Playwright screenshot inspection of Home, Results, Families, Leaderboard, Problem, Submit, Contribute, Docs.
