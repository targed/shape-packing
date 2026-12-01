# Community Packing Submissions & Source-Agnostic Attribution Design

**Date:** 2026-11-30
**Status:** Approved by user during collaborative brainstorming

## 1. Goals

1. Provide a zero-friction `/submit` web page where external researchers and contributors can upload or paste packings discovered outside this project's distributed workers (for example from Erich Friedman's Packing Center, Packomania, Mathematica, C++, or standalone scripts) with instant visual SVG preview, format auto-detection, unit/scale conversion, batch queue support, and server-side SAT verification.
2. Keep every submitted packing subject to the coordinator's existing in-process Separating Axis Theorem (SAT) geometric verifier (`verify_solution_obj`), bearer worker authentication, and payload/rate limits.
3. Open `/api/v1/solutions` to all supported problems (`proved_optimal` included if a valid tighter bound or missing geometry is verified; only `unsupported` remains blocked) and allow verified geometry backfill when a benchmark problem has `best_s` seeded without stored `coordinates_json` in `solutions`.
4. Replace source-exclusive or adversarial wording (`Friedman Bound`, `Erich Friedman Known`, `Record-Beating Results`, `NEW_BEST Records Beat`, `break Erich Friedman benchmark bounds`, `internal workbench`, stale `80 families`) across the site and documentation with collaborative, source-agnostic labels (`Previous Best`, `Verified Best`, `Newly Improved Bounds`, `Matches Previous Best`) while keeping respectful References & Acknowledgments links to Erich Friedman's Packing Center (`https://erich-friedman.github.io/packing/`) and Packomania (`https://www.packomania.com/`).

## 2. Backend Design (`src/shape_packing/server/`)

### 2.1 Schema Migration (`database.py`)
- Extend `solutions` with two nullable columns via idempotent `PRAGMA table_info(solutions)` checks in `init_db()`:
  - `source_note TEXT` (up to 240 chars, attribution note / author credit)
  - `source_url TEXT` (up to 500 chars, optional `http://` or `https://` reference link)
- Add helper `has_active_solution_geometry(conn, problem_id) -> bool` and `commit_backfill_solution(...) -> bool` in `database.py` using `BEGIN IMMEDIATE` atomic transactions:
  - Inserts into `solutions(..., is_current_record = 1, source_note, source_url)` when no `is_current_record = 1` row exists for `problem_id` and `abs(metric_s - current_best) <= BACKFILL_METRIC_TOLERANCE` (`1e-4`), without changing `problems.best_s` and without incrementing `workers.records_broken` (preventing score inflation on archived known packings).
  - If `problems.source_attribution` is currently null/empty and `source_note` is provided, populates `problems.source_attribution`.
- Extend `update_solution_record(...)` with optional `source_note: Optional[str] = None` and `source_url: Optional[str] = None` persisted into `solutions` (and `problems.source_attribution` via `COALESCE(NULLIF(trim(source_attribution), ''), ?)`).

### 2.2 API Contract (`app.py`)
- `WorkerRegisterRequest.client_type`: expand from `Literal["native", "wasm", "python"]` to `Literal["native", "wasm", "python", "web"]` so existing web-uploader registrations succeed cleanly.
- `SolutionSubmitRequest`: add optional validated fields:
  - `source_note: Optional[str] = Field(default=None, max_length=240)` (control characters stripped)
  - `source_url: Optional[str] = Field(default=None, max_length=500)` (must parse as `http://` or `https://` URL without embedded credentials; invalid schemes raise `ValueError`)
- `submit_solution`:
  - Only block `prob_status == "unsupported"` (allow `proved_optimal`, `best_known`, `frontier`, `trivial`, `unattempted`).
  - Pre-SAT check:
    - If `current_best is None` or `req.s < float(current_best) - RECORD_MIN_IMPROVEMENT`: candidate is a **record improvement**.
    - Else if `abs(req.s - float(current_best)) <= BACKFILL_METRIC_TOLERANCE` and `not has_active_solution_geometry(conn, req.problem)`: candidate is a **geometry backfill**.
    - Otherwise: fast pre-SAT `duplicate` response (`verified: False`, `is_new_record: False`) without burning CPU on SAT.
  - Run `verify_solution_obj` in-process as before.
  - Re-check post-SAT `res.metric`:
    - If improving (`current_best is None` or `res.metric < float(current_best) - RECORD_MIN_IMPROVEMENT`): commit via `update_solution_record(...)` (`status: "accepted"`, `is_new_record: True`, `backfilled_geometry: False`).
    - Else if backfilling (`current_best is not None` and `abs(res.metric - float(current_best)) <= BACKFILL_METRIC_TOLERANCE` and `not has_active_solution_geometry(conn, req.problem)`): commit via `commit_backfill_solution(...)` (`status: "accepted"`, `is_new_record: False`, `backfilled_geometry: True`, `verified: True`).
    - Else: return `duplicate` (`verified: True`, `is_new_record: False`).
  - Both `"accepted"` branches clear `read_cache`.
- `get_recent_solutions` & `get_problem_detail`: include `source_note` and `source_url` from the active `solutions` row when present.

## 3. Frontend & Copy Overhaul (`site/`)

### 3.1 Multi-Format Parser & Geometry Preflight (`site/src/lib/submission_parser.ts`)
Pure TypeScript module reusable in UI and unit-tested directly with `node --test`:
- **Supported Input Formats:**
  1. Repo values-style JSON (`{ N?, S?, final_metric?, inner_token/inner_sides/nsi?, container_token/container_sides/nsc?, values: [...] }`)
  2. Repo positions-style JSON (`{ ..., positions: [{cx, cy, a}, ...] }` or `{x, y, angle/theta}`)
  3. Raw JSON coordinate arrays (`[[x, y, a], ...]`, `[[x, y], ...]`, `[{x, y, angle?}, ...]`, flat `[x0, y0, a0, ...]`)
  4. Plain-text / CSV / TSV / whitespace coordinate tables:
     - Ignores `#` / `//` comments and extracts optional header directives (`s = ...`, `metric = ...`, `N = ...`, `problem = ...`)
     - Supports `x y` (2 columns -> angle `0`), `x y theta` (3 columns), `index x y` (3 columns when col 1 is sequential integer `1..N` or `0..N-1` — classic Packomania `.txt`), and `index x y theta` (4 columns)
- **Conversions & Auto-Inference:**
  - `angleUnit: 'rad' | 'deg'` (converts degrees to radians)
  - `scaleMode: 'native' | 'unit_container'` (for external unit-container dumps like Packomania where shapes lie inside a container of scale `S = 1.0` and an inner radius/scale `r` is given or inferred; scales coordinates `(x / r, y / r)`)
  - Minimal enclosing container scale `S` & `final_metric` estimator (`estimateMinimalEnclosingScale`) when user omits `s` or requests auto-fit: computes tightest `S` over all placed inner vertices/circles against `CIRCLE`, `SEMICIRCLE`, `QUADRANT`, `L`, and convex container half-planes/symmetry offsets matching `render_packing.ts`.
  - Filename/problem slug inference helper (`inferProblemFromFilename`, e.g. `3_in_4_n10.json`, `12_CIRCLE_in_CIRCLE.txt`, `cno5.txt` -> `5_CIRCLE_in_9`).

### 3.2 Zero-Friction Community Submission Page (`site/src/pages/submit.astro` + `site/src/lib/ui/submit_page.ts`)
- Accessible directly from header nav (`Submit Packing`), `/contribute`, `/results`, and `/family/[slug]`.
- Zero CLI requirement: auto-registers (or reuses cached `localStorage` `shape_packing_worker_id` + `shape_packing_worker_secrets`) as a `"web"` worker behind the scenes using the contributor's chosen handle (prefilled from `localStorage`, defaulting to `community_contributor`).
- Single paste box + multi-file drag-and-drop dropzone (`.json`, `.txt`, `.csv`, `.tsv`).
- Searchable problem picker backed by `site_data.json` summary index (compact family + max-N / existing reference bounds lookup without bloating HTML).
- Format & conversion toolbar: format badge, angle unit (`rad` / `deg`), coordinate convention (`Native inner=1` / `Unit container S=1`), optional `r` or manual `s` override, Source Credit / Note, and Source URL.
- **Batch Queue + Live SVG Preview Plate:** clicking any queued item renders the live vector SVG preview (`renderSolutionSvgHtml`), compares inferred `s` against `Previous Best`, and flags likely angle/scale mistakes visually before network submission.
- Sequential paced uploader honors `429 Retry-After` and outputs a **Verification Receipt** card with Download SVG, Download Normalized JSON, and Copy `cx cy theta` table buttons.

### 3.3 Source-Agnostic Terminology & Acknowledgments Audit
- Update wording across `BaseLayout.astro`, `index.astro`, `results.astro`, `ResultsTable.astro`, `LiveClusterStats.astro`, `RecentlyUpdated.astro`, `BenchmarkCurve.astro`, `about.astro`, `contribute.astro`, `overview.mdx`, and `README.md`:
  - `Friedman Bound` / `Erich Friedman Known` / `Known Ref Metric` / `Erich Friedman Reference` -> `Previous Best`
  - `Our Best Metric` / `Our Solver Best` -> `Verified Best`
  - `Record-Beating Results` / `NEW_BEST Records Beat` -> `Newly Improved Bounds`
  - `Matches Known Record` / `Matches Record` -> `Matches Previous Best`
  - `Friedman Bound Entries` -> `Reference Bound Entries`
  - Replace hardcoded `80 shape families` / `Browse 80 Families` with dynamic `{summary.total_families}` / `Browse All Shape Families`.
  - Reframe `about.astro` from `internal workbench` to an open collaborative archive while preserving clear credit & external links in `about.astro` and `BaseLayout.astro` footer to Erich Friedman's Packing Center (`https://erich-friedman.github.io/packing/`) and Packomania (`https://www.packomania.com/`).
  - Keep strict zero-emoji, zero-em-dash, 3-tier radius, and DOM XSS safety rules verified by updated `site/tests/` and Python `pytest` suites.
