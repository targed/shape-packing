# Community Submissions & Source-Agnostic Attribution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a zero-friction `/submit` community packing upload flow with multi-format parsing, live SVG preview, missing-geometry backfill, and external attribution, while replacing source-exclusive "Friedman Bound" / adversarial wording across the site and docs with collaborative "Previous Best" terminology and respectful Acknowledgments links.

**Architecture:** Extend SQLite `solutions` (`source_note`, `source_url`) and FastAPI `submit_solution` (allow all supported problem statuses + verified geometry backfill) in `src/shape_packing/server/`. Implement a pure TypeScript parser/converter module (`site/src/lib/submission_parser.ts`), a client UI controller (`site/src/lib/ui/submit_page.ts`), and `/submit` Astro page (`site/src/pages/submit.astro`) sharing `render_packing.ts` SVG preview and `localStorage` zero-friction `"web"` worker registration. Update all UI components, pages, docs, and tests to source-agnostic terminology with proper credits.

**Tech Stack:** Python (FastAPI, SQLite, Pydantic v2), TypeScript, Astro, Tailwind CSS, Node `node:test`, `pytest`.

---

### Task 1: Backend Attribution Schema, Backfill Logic & API Updates

**Files:**
- Modify: `src/shape_packing/server/database.py`
- Modify: `src/shape_packing/server/app.py`
- Create: `tests/test_community_submissions.py`

- [ ] **Step 1: Write failing backend tests in `tests/test_community_submissions.py`**
  - Cover via ASGI calls (no `httpx2` dependency needed, matching `tests/test_security_api.py`):
    1. Registering `client_type: "web"` succeeds and returns `worker_id` + `worker_secret`.
    2. Submitting strictly better packing on a `proved_optimal` problem succeeds when SAT-verified (while `unsupported` remains rejected with 400).
    3. Submitting verified coordinates matching `best_s` (`|s - best_s| <= 1e-4`) when `solutions` has NO `is_current_record = 1` row backfills geometry (`status == "accepted"`, `is_new_record is False`, `backfilled_geometry is True`, `records_broken` unchanged, `coordinates_json` saved, `get_problem_detail` returns `coordinates` + `source_note` + `source_url`).
    4. Submitting a second matching `s` AFTER geometry already exists is rejected pre-SAT as `duplicate` (`verified is False`).
    5. Submitting `source_note` and valid `https://` `source_url` stores them cleanly; invalid `source_url` (`javascript:alert(1)`, `ftp://...`, embedded credentials) returns 422 validation error.

- [ ] **Step 2: Run pytest on `tests/test_community_submissions.py` to confirm red baseline**
  - Run: `.venv\Scripts\python.exe -m pytest tests/test_community_submissions.py -p no:cacheprovider -q`

- [ ] **Step 3: Implement `database.py` schema migration & backfill helpers**
  - Add `BACKFILL_METRIC_TOLERANCE = 1e-4`.
  - Add `source_note TEXT` and `source_url TEXT` to `SCHEMA` `solutions` table and idempotent `PRAGMA table_info(solutions)` `ALTER TABLE` migration in `init_db()`.
  - Add `has_active_solution_geometry(conn, problem_id) -> bool`.
  - Extend `update_solution_record(..., source_note=None, source_url=None)` to save `source_note`/`source_url` on `solutions` and populate empty `problems.source_attribution`.
  - Add `commit_backfill_solution(conn, problem_id, worker_id, username, metric_s, coordinates, source_note=None, source_url=None) -> bool` with atomic `BEGIN IMMEDIATE` verification that `best_s` matches within tolerance and no `is_current_record = 1` row exists yet.

- [ ] **Step 4: Implement `app.py` request validation, backfill & attribution serialization**
  - Expand `WorkerRegisterRequest.client_type` to `Literal["native", "wasm", "python", "web"]`.
  - Add validated optional `source_note` & `source_url` to `SolutionSubmitRequest`.
  - Update `submit_solution`: allow all supported statuses except `"unsupported"`, support backfill classification pre-SAT & post-SAT, return `backfilled_geometry` + attribution fields, clear `read_cache` on commit.
  - Include `source_note` and `source_url` in `/api/v1/recent_solutions` and `/api/v1/problems/{problem_id}`.

- [ ] **Step 5: Run backend test suites**
  - Run: `.venv\Scripts\python.exe -m pytest tests/test_community_submissions.py tests/test_security_api.py tests/test_server_database.py tests/test_solution_tools.py -p no:cacheprovider -q`

---

### Task 2: Site-Wide Source-Agnostic Terminology & Respectful Acknowledgments

**Files:**
- Modify: `site/src/layouts/BaseLayout.astro`
- Modify: `site/src/pages/index.astro`
- Modify: `site/src/pages/results.astro`
- Modify: `site/src/pages/about.astro`
- Modify: `site/src/pages/contribute.astro`
- Modify: `site/src/components/ResultsTable.astro`
- Modify: `site/src/components/LiveClusterStats.astro`
- Modify: `site/src/components/RecentlyUpdated.astro`
- Modify: `site/src/components/BenchmarkCurve.astro`
- Modify: `site/src/content/docs/overview.mdx`
- Modify: `README.md`
- Modify: `site/tests/family_pages.test.mjs`
- Modify: `site/tests/results_table.test.mjs`
- Modify: `site/tests/leaderboard_docs_about.test.mjs`

- [ ] **Step 1: Update site navigation and global copy**
  - `BaseLayout.astro`: add `Submit Packing` link in navbar, update meta description to source-agnostic wording, replace footer link with respectful Acknowledgments links (`Erich Friedman's Packing Center` at `https://erich-friedman.github.io/packing/` and `Packomania` at `https://www.packomania.com/`).
  - `index.astro`: replace `80 shape families` with `{summary.total_families} shape families`, replace `Erich Friedman reference records` and `Record-Beating Results` with `Previous Best` / `Newly Improved Bounds`.
  - `results.astro` & `ResultsTable.astro`: replace `Erich Friedman Known` / `Known Ref Metric` with `Previous Best`, `Our Best Metric` / `Our Solver Best` with `Verified Best`, `NEW_BEST Records Beat` with `Improved Bounds`, `Matches Known Record` / `Matches Record` with `Matches Previous Best`; add a compact link to `/submit`.
  - `LiveClusterStats.astro`, `RecentlyUpdated.astro`, `BenchmarkCurve.astro`: rename `Friedman Bound` / `Friedman Bound Entries` / `Erich Friedman Reference` to `Previous Best` / `Reference Bound Entries`.
  - `about.astro`: remove `"internal workbench"` and `"Browse 80 Families"`, frame platform as open collaborative archive, and include structured **References & Acknowledgments** citations to Erich Friedman (`https://erich-friedman.github.io/packing/`), Eckard Specht's Packomania (`https://www.packomania.com/`), and community contributors.
  - `contribute.astro`, `overview.mdx`, `README.md`: align wording and cross-link `/submit`.

- [ ] **Step 2: Update existing frontend tests (`site/tests/`)**
  - Update assertions in `family_pages.test.mjs`, `results_table.test.mjs`, and `leaderboard_docs_about.test.mjs` to match the new `Previous Best` / `Verified Best` / Acknowledgments copy while preserving all design-system, radius, zero-emoji, and zero-em-dash checks.

- [ ] **Step 3: Run `node --test site/tests/*.test.*` to confirm green**

---

### Task 3: Multi-Format Submission Parser, Scale Estimator & Unit Tests

**Files:**
- Create: `site/src/lib/submission_parser.ts`
- Create: `site/tests/submission_parser.test.mjs`

- [ ] **Step 1: Write unit tests in `site/tests/submission_parser.test.mjs`**
  - Test parsing:
    1. Repo values-style JSON (with `S`, `final_metric`, `inner_token`, `container_token`, `values`)
    2. Repo positions-style JSON (`positions: [{cx, cy, a}, ...]`)
    3. Nested tuple JSON arrays (`[[x, y, a], ...]`) and `[{x, y, angle}]`
    4. Plain-text/CSV/whitespace 2-col (`x y`), 3-col (`x y theta`), 4-col (`idx x y theta`), and 1-based Packomania 3-col (`idx x y`) with comments + degree-to-radian conversion
    5. Unit-container rescaling (`scaleMode: 'unit_container'` with inner scale/radius)
    6. Minimal enclosing container scale `s` estimation (`estimateMinimalEnclosingScale`) when `s` is omitted for `CIRCLE` and `SQUARE` (`4`) containers
    7. Problem inference from filenames & metadata (`3_in_4`, `10_CIR_in_CIRCLE.json`, `cno5.txt` -> `5_CIRCLE_in_9`)

- [ ] **Step 2: Run `node --test site/tests/submission_parser.test.mjs` to confirm red baseline**

- [ ] **Step 3: Implement `site/src/lib/submission_parser.ts`**
  - Export clean types and helpers reusing `parseShapeToken`, `getUnitShapeVertices`, `getContainerRotationOffset`, `inverseFriedmanMetric`, and `transformPoint` from `site/src/lib/visualization/render_packing.ts` (zero duplicate polygon definitions!).
  - Implement `computeMetricFromContainerS(S, innerToken, containerToken)` as the exact inverse of `inverseFriedmanMetric` plus `estimateMinimalEnclosingScale(values, innerToken, containerToken)`.

- [ ] **Step 4: Run `node --test site/tests/submission_parser.test.mjs` to confirm green**

---

### Task 4: `/submit` Astro Page, Client Controller & End-to-End Verification

**Files:**
- Create: `site/src/lib/ui/submit_page.ts`
- Create: `site/src/pages/submit.astro`
- Create: `site/tests/submit_page.test.mjs`

- [ ] **Step 1: Build `site/src/lib/ui/submit_page.ts`**
  - Compact client index loaded from embedded `<script type="application/json" id="submit-problem-catalog">` (or `/submit` build props mapping each `(problem_id, family, N, previous_best, status, has_solution)` cleanly, excluding only `"unsupported"` or marking them unavailable).
  - Parse paste input and multi-file drag-and-drop (`.json`, `.txt`, `.csv`, `.tsv`) into a batch queue.
  - Render live SVG preview using `renderSolutionSvgHtml` + bounding box & `Previous Best` delta comparison when selecting any queued item.
  - Zero-friction authentication helper: automatically ensures a `"web"` worker ID + secret is registered at `/api/v1/workers/register` (reusing `localStorage` keys `shape_packing_username`, `shape_packing_worker_id`, `shape_packing_worker_secrets`) before submitting `/api/v1/solutions`.
  - Paced queue submission respecting HTTP `429 Retry-After` and safe DOM construction (`textContent` / `createElement` only; `validateCoordinatorUrl` + `https://`/`http://` check on `source_url`; strict CSP compatibility with zero inline event handlers).
  - Receipt export controls: Download SVG, Download Normalized JSON, and Copy `cx cy theta` text.

- [ ] **Step 2: Build `site/src/pages/submit.astro`**
  - Architectural blueprint plate layout (`bg-surface border border-hairline rounded-lg`, 3-tier radius scale, zero emojis, zero em dashes, accessible labels).
  - Top summary bar explaining community philosophy (import or contribute verified packings alongside existing references without replacing any archive).
  - Left column: Format/Paste input, Multi-file dropzone, Problem selector, Unit/Scale & Attribution controls, Advanced Coordinator settings accordion.
  - Right column: Live SVG Packing Preview Plate, Preflight comparison badge (`Improved Bound`, `Geometry Backfill`, `Matches/Higher than Previous Best`), Batch Queue table, and Verification Receipt card.

- [ ] **Step 3: Write static/unit checks in `site/tests/submit_page.test.mjs`**
  - Verify `submit.astro` structure, CSP compliance, zero `innerHTML` sinks in `submit_page.ts`, zero emojis/em dashes/banned styles, and presence of required controls & attribution fields.

- [ ] **Step 4: Run Full Verification Suite**
  - Backend: `.venv\Scripts\python.exe -m pytest tests/test_community_submissions.py tests/test_security_api.py tests/test_server_database.py tests/test_solution_tools.py tests/test_build_site_data.py -p no:cacheprovider -q`
  - Frontend tests: `node --test site/tests/*.test.*`
  - Astro production build: `npm --prefix site run build`
  - Confirm git diff is clean of unrelated changes, emojis, and em dashes.
