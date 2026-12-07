# Full Site & Worker Resiliency Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix all 15 remaining findings (`F1`–`F15`) from the post-overhaul `/impeccable critique`, resolve live data sync & missing families (`10_in_6`) across `/results` and `/family/[slug]`, and eliminate the Raspberry Pi worker silent hang while adding rotating file logging.

**Architecture:** Pre-build all 19,755 catalog/DB problems into cacheable static Astro JSON endpoints (`/results-index.json`, `/submit-catalog.json`), hydrate live deltas from a single RAM-cached `GET /api/v1/results/live` endpoint + fixed `payload.items` parsing in `family_live.ts`, and harden `shape-packing-worker` with a self-rotating `~/.shape_packing_worker.log` logger and overall HTTP timeouts.

**Tech Stack:** Python 3 / FastAPI / SQLite (`src/shape_packing/`, `scripts/`), Rust (`packer_rs/`), Astro 5 + Tailwind CSS 3 (`site/`), GitHub Actions (`.github/workflows/`).

**Spec:** [2026-12-06-live-results-worker-debugging-research.md](file:///home/targed/Documents/Git/shape-packing/docs/superpowers/specs/2026-12-06-live-results-worker-debugging-research.md) & [PRODUCT.md](file:///home/targed/Documents/Git/shape-packing/PRODUCT.md)

## Global Constraints

- **Zero emojis and zero em dashes (`—` / `&mdash;`)** in all `.astro`, `.ts`, `.js`, `.mjs` files under `site/src/`.
- **3-tier border radius scale (`rounded-md`, `rounded-lg`, `rounded-xl`, small tags `rounded-sm`)**: zero `rounded-2xl`, `shadow-xl`, `shadow-2xl`, or `text-transparent bg-clip-text`.
- **DOM XSS safety**: never assign `.innerHTML` from API/user input; use `createElement` + `textContent` + `replaceChildren`.
- **Strict CSP**: preserve `<meta http-equiv="Content-Security-Policy">` in `BaseLayout.astro` (no `is:inline` scripts).
- **Preserve existing test assertions** unless explicitly updating tests for an intended UI/API improvement (notably `BenchmarkCurve.astro` strokes `#64748b`, `#0284c7`, `#f59e0b` and `BaseLayout.astro` Google Fonts links).

---

### Task 1: Add `tighter_bounds` to `/api/v1/stats` & Add Cached `GET /api/v1/results/live` (`server`)

**Files:**
- Modify: `src/shape_packing/server/app.py` (lines ~575-640)
- Modify: `tests/test_security_api.py` (or `tests/test_server_scheduler.py`)

- [ ] **Step 1: Write failing pytest test for `/api/v1/stats` (`tighter_bounds`) and `/api/v1/results/live`**

Add test in `tests/test_security_api.py` verifying:
- `GET /api/v1/stats` includes `tighter_bounds` (strictly counting `best_s < reference_s - 1e-6`), distinct from `records_broken`.
- `GET /api/v1/results/live` returns HTTP 200 with `{ summary: { total_problems, total_attempted, records_broken, tighter_bounds, matches_best_known, verified_solutions, proved_optimal }, priority_targets: [...], updates: [...] }`, including a newly submitted `3_10_in_6` or improved benchmark row with `id`, `inner_token`, `container_token`, `n`, `best_s`, `reference_s`, `status`, `tier`, `total_attempts`.

- [ ] **Step 2: Run pytest to verify failure**

Run: `PYTHONPATH=src pytest tests/test_security_api.py -k "results_live or stats"`
Expected: FAIL (`404` on `/api/v1/results/live` and missing `tighter_bounds`).

- [ ] **Step 3: Implement `tighter_bounds` in `/api/v1/stats` and `GET /api/v1/results/live` in `src/shape_packing/server/app.py`**

1. In `get_stats`: query `COALESCE(SUM(CASE WHEN best_s IS NOT NULL AND reference_s IS NOT NULL AND best_s < reference_s - 1e-6 THEN 1 ELSE 0 END), 0)` for `tighter_bounds` and include `"tighter_bounds": tighter_bounds` in payload.
2. Add `@app.get("/api/v1/results/live", status_code=status.HTTP_200_OK)` rate-limited with `read_ip_limiter` and cached in `read_cache` (`results_live`, 15s TTL):
   - Query summary counts (`total_problems`, `total_attempted`, `records_broken`, `tighter_bounds`, `matches_best_known`, `verified_solutions`, `proved_optimal`).
   - Query `updates`: `SELECT id, inner_token, container_token, n, best_s, reference_s, status, tier, total_attempts FROM problems WHERE total_attempts > 0 OR best_s IS NOT NULL ORDER BY tier ASC, inner_token ASC, container_token ASC, n ASC`.
   - Query `priority_targets`: top 25 unattempted/open benchmark problems ordered dynamically (`WHERE best_s IS NULL AND reference_s IS NOT NULL ORDER BY total_attempts ASC, n ASC LIMIT 25`).

- [ ] **Step 4: Run pytest**

Run: `PYTHONPATH=src pytest tests/test_security_api.py tests/test_server_scheduler.py`
Expected: PASS cleanly (`0` failures).

---

### Task 2: Fix Full-Catalog Generation (`build_site_data.py`), Regenerate `site_data.json`, & Wire Auto-Rebuild Trigger (`deploy-astro.yml`)

**Files:**
- Modify: `scripts/build_site_data.py`
- Modify: `.github/workflows/deploy-astro.yml`
- Regenerate: `site/src/data/site_data.json` & `site/src/data/family_slugs.json`
- Test: `tests/test_site_data_generation.py` (new focused test verifying `10_in_6` has 100 problems and `total_problems >= 19700`)

- [ ] **Step 1: Write failing test for `10_in_6` and full catalog coverage**

Create `tests/test_site_data_generation.py` asserting that `scripts/build_site_data.py` emits all 19,700+ catalog problems into `problems`, that `10_in_6` exists in `families` with `total_problems == 100`, and `3_10_in_6` reflects `shape_packing.db` `best_s` (`attempted: True`).

- [ ] **Step 2: Run test to verify failure**

Run: `PYTHONPATH=src pytest tests/test_site_data_generation.py`
Expected: FAIL (`total_problems == 0` for `10_in_6`).

- [ ] **Step 3: Update `scripts/build_site_data.py` & `.github/workflows/deploy-astro.yml`**

1. In `scripts/build_site_data.py`:
   - In `load_db_solutions()` / new `load_db_problems()`: read ALL `problems` rows (`id, inner_token, container_token, n, best_s, reference_s, status, tier, total_attempts`) from `shape_packing.db` into `db_problems_by_key` so live attempt counts (`total_attempts > 0`) and `best_s` (even without a row in `solutions` yet, e.g. `3_10_in_6` or attempted frontier problems) are preserved!
   - Update `attempted = (sol_data is not None) or (l_stat.get("starts", 0) > 0) or (db_attempts > 0)`.
   - Replace lines 714–738 (`if c_n != 1: continue`) so for **every `(c_id, c_inner, c_container, c_n, c_tier)` in `iter_catalog_problems()`**, any `(f_slug, c_n)` not yet in `seen_ids` is added to `problems_list` AND increments `fam["total_problems"]` (merging `db_problems_by_key` + `solutions` metrics!).
   - Dynamically fill `priority_targets[:25]` from open unattempted problems if static `pq_dict` has fewer than 25 unsolved entries.
   - Keep `family_slugs.json` in sync via `python3 scripts/build_family_slugs.py`.
2. In `.github/workflows/deploy-astro.yml`:
   - Add `schedule: - cron: '30 6 * * *'` and `workflow_run: workflows: ["Sync Azure Coordinator DB to Git"] types: [completed]` (conditional `github.event.workflow_run.conclusion == 'success'` on `jobs.build` `if` so failed syncs don't redeploy) alongside `push: branches: [main]`.

- [ ] **Step 4: Regenerate data and run tests**

Run:
```bash
PYTHONPATH=src python3 scripts/build_site_data.py && PYTHONPATH=src python3 scripts/build_family_slugs.py
PYTHONPATH=src pytest tests/test_site_data_generation.py
```
Expected: Outputs ~19,755 problems across 199 families, `10_in_6` has 100 problems, test passes!

---

### Task 3: Harden Raspberry Pi Worker Logging, Timeouts & Self-Healing Auth (`packer_rs`)

**Files:**
- Modify: `packer_rs/src/bin/worker.rs`
- Modify: `packer_rs/src/worker/client.rs`
- Modify: `packer_rs/src/worker/autostart.rs`
- Modify: `packer_rs/src/worker/config.rs` (helper for `log_file_path()` -> `~/.shape_packing_worker.log`)

- [ ] **Step 1: Write failing Rust unit tests**

In `packer_rs/src/bin/worker.rs` (`mod tests`) and `packer_rs/src/worker/autostart.rs` (`mod tests`):
- Test rotating log writer (`append_log_line_rotating`) appends timestamped lines and rotates `~/.shape_packing_worker.log` -> `.log.1` when exceeding `max_bytes`.
- Test `run_worker_cycle_with_options` triggers `is_auth_error` detection / re-registration signal on HTTP 401/403 instead of silently retrying invalid credentials forever.
- Test `autostart::linux_enable_in` / status notes `~/.shape_packing_worker.log` path.

- [ ] **Step 2: Run `cargo test` to observe failure**

Run: `cargo test --locked --bin shape-packing-worker --no-default-features --manifest-path packer_rs/Cargo.toml`
Expected: FAIL on missing `log_file_path` / `append_log_line_rotating`.

- [ ] **Step 3: Implement rotating worker logger, overall HTTP timeout & 401/403 re-registration**

1. Add `log_file_path()` (`~/.shape_packing_worker.log`) in `config.rs` and a thread-safe (`Mutex`) `worker_log(level, msg)` helper in `worker.rs` that:
   - Appends UTC/Unix-timestamped lines directly to `~/.shape_packing_worker.log`, rotating to `.shape_packing_worker.log.1` above 2 MB (keeps Pi SD card bounded at <= 4 MB total).
   - Writes to stdout/stderr via `let _ = std::io::Write::write_all(...)` ignoring `ErrorKind::BrokenPipe` and **never blocking/panicking on desktop autostart pipes** (even if launched with `Terminal=false`, optional `--quiet` or `SHAPE_PACKING_AUTOLOG=1` sets file logging unconditionally on every run!).
   - Print log file path on `[STARTUP]` and inside `autostart status`!
2. In `packer_rs/src/worker/client.rs:168-172`: add `.timeout(Duration::from_secs(30))` to `ureq::AgentBuilder` so slow-trickle TLS/socket stalls cannot hang past 30s.
3. In `worker.rs`: if `run_worker_cycle_with_options` returns HTTP 401 / 403 (`"HTTP 401"` or `"HTTP 403"`), attempt one fresh `client.register(&config.username, config.worker_id.as_deref(), config.cores)` + save updated `worker_secret` cleanly, logging the recovery.

- [ ] **Step 4: Run Rust tests**

Run: `cargo test --locked --no-default-features --manifest-path packer_rs/Cargo.toml`
Expected: All Rust unit tests pass with 0 failures.

---

### Task 4: Fix `/results` Payload (`results-index.json`), `/submit` Payload (`submit-catalog.json`), Live Hydration, URL State & Tab/Dropdown Cleanup (`F2`, `F4`, `F8`, Bug A/B)

**Files:**
- Create: `site/src/pages/results-index.json.ts`
- Create: `site/src/pages/submit-catalog.json.ts`
- Modify: `site/src/components/ResultsTable.astro`
- Modify: `site/src/pages/results.astro`
- Modify: `site/src/lib/ui/results_filters.ts`
- Modify: `site/src/pages/submit.astro` & `site/src/lib/ui/submit_page.ts`
- Modify: `site/src/components/RecentlyUpdated.astro` & `site/src/components/LiveClusterStats.astro`
- Modify/Test: `site/tests/results_table.test.mjs`, `site/tests/submit_page.test.mjs`

- [ ] **Step 1: Update `results_table.test.mjs` & `submit_page.test.mjs` for static JSON endpoints, URL sync, and `aria-pressed` / deduplicated filters**

Assert:
- `results-index.json.ts` & `submit-catalog.json.ts` exist and serve compact JSON; `ResultsTable.astro` no longer embeds 19,755 problems in `#results-compact-index` inline in HTML.
- `results_filters.ts` syncs filter/sort/page to `URLSearchParams` via `history.replaceState` AND hydrates live updates from `/api/v1/results/live`.
- `results.astro` uses `aria-pressed` filter pills without contradictory dropdown options or polling while `#recent-live-drawer` is collapsed.

- [ ] **Step 2: Run tests to verify failure**

Run: `node --test site/tests/results_table.test.mjs site/tests/submit_page.test.mjs`
Expected: FAIL.

- [ ] **Step 3: Implement static JSON endpoints, live `/results` delta merge, URL sync & polling pause**

1. Create `site/src/pages/results-index.json.ts` emitting the compact `problems` index for all 19,755 problems (omitting heavy `coordinates` and `svg` strings) so `dist/results/index.html` SSRs only 50 initial rows (<60 KB!).
2. Create `site/src/pages/submit-catalog.json.ts` emitting the compact family catalog list, and have `submit_page.ts` fetch `${base}/submit-catalog.json` cleanly instead of embedding 200+ KB `catalogJson` inline in `submit/index.html`.
3. Update `site/src/lib/ui/results_filters.ts`:
   - Lazily fetch `${base}/results-index.json` + `${coordinatorUrl}/api/v1/results/live` in parallel, merge live `updates` + `summary` (`tighter_bounds`, `matches_best_known`, `total_attempted`, `priority_targets`) into the active problem array, update the header KPI badges & tab counts (`tighter_bounds`, `proved_optimal`, `priority_targets`, `frontier`), and show `#results-live-status` (`"Live coordinator synced"` vs `"Static snapshot"`).
   - Serialize active `tab`, `family`, `attempted`, `status`, `q`, `sort`, `dir`, `page`, `size` to URL via `history.replaceState` and hydrate on init.
4. In `results.astro`: remove duplicate `NEW_BEST` / `proved_optimal` options from secondary dropdowns (or keep dropdowns focused strictly on *Attempt State* [`Attempted`, `Unattempted`, `Matches`, `With Gap`] & *Benchmark Status* while tabs handle presets), switch quick-filter tabs from incomplete `role="tab"` to `role="group"` + `aria-pressed`, and add `aria-label` on all 4 filter inputs (`F3` partial).
5. In `RecentlyUpdated.astro`: if inside `<details id="recent-live-drawer">` when closed (`!details.open`), skip polling until opened (`toggle` listener triggers immediate fetch when expanded)!
6. In `LiveClusterStats.astro`: clarify `"Records Broken"` subtitle (`"New coordinator bests (incl. first solves)"`) and display live `tighter_bounds` when present (`F7` / Bug A metric clarity!).

- [ ] **Step 4: Run tests and Astro build**

Run: `npm test --prefix site && npm run build --prefix site && ls -lh site/dist/results/index.html site/dist/submit/index.html`
Expected: All tests pass, `results/index.html` < 100 KB, `submit/index.html` < 60 KB!

---

### Task 5: Fix `/family/[slug]` Live Hydration (`payload.items` + Formatted Badges + Bounded Gallery), `/problem` Picker & Naming (`F6`, `F7`, `F12`, `F13`, `F14`, Bug B)

**Files:**
- Modify: `site/src/lib/ui/family_live.ts`
- Modify: `site/src/pages/family/[slug].astro`
- Modify: `site/src/components/ResultsTable.astro`
- Modify: `site/src/pages/problem.astro` & `site/src/lib/ui/problem_viewer.ts`
- Test: `site/tests/family_pages.test.mjs`, `site/tests/results_table.test.mjs`

- [ ] **Step 1: Write/update tests for `family_live.ts` (`payload.items`), bounded gallery, and `/problem` picker**

Assert:
- `family_live.ts` parses `payload.items || payload.problems || []`, formats statuses (`proved_optimal` -> `Proved Optimal`, `matches_best_known` -> `Matches Previous Best`, etc.), and preserves delta/closeness context (`reference_s` vs `best_s`).
- `family/[slug].astro` caps initial `PackingVisual` cards (`<= 8` featured plates) with a `#toggle-all-plates` button when `solvedProblems.length > 8`.
- `problem.astro` labels `Previous Best (s)` (not `Friedman Ref (s)`) and provides a quick picker / sample links (`#pv-picker`) when `?id=` is absent.

- [ ] **Step 2: Run tests to verify failure**

Run: `node --test site/tests/family_pages.test.mjs`
Expected: FAIL.

- [ ] **Step 3: Implement fixes**

1. Update `family_live.ts`: parse `payload.items || payload.problems || []`, paginate/fetch up to 200 items, format human-readable status badges (`Proved Optimal`, `Best Known`, `Tighter Bound` / `NEW BEST`, `Matches Record`, `Attempted`), compute delta (`best_s - reference_s`) safely via `createElement` + `textContent`, and update `tr[data-problem-id]` cells cleanly.
2. Update `family/[slug].astro`: render up to 8 featured `PackingVisual` cards initially (`data-extra-plate="true"` hidden by default) with `<button id="toggle-all-plates" type="button">Show all {solvedProblems.length} plates</button>`, and format `reqData.content` cleanly in a readable spec container (splitting paragraphs/headings cleanly instead of raw unstyled dump, removing unnecessary wrapping glitches).
3. Update `problem.astro` & `problem_viewer.ts`: rename `Friedman Ref (s)` -> `Previous Best (s)`, add `<div id="pv-picker">` with a clean quick-jump form (`problem_id` input + Go button + 4 featured problem links like `3_in_3_6`, `4_in_6_9`, `3_10_in_6`, `3_in_circle_3`) visible only when `?id=` is empty!

- [ ] **Step 4: Run tests**

Run: `npm test --prefix site`
Expected: All tests pass.

---

### Task 6: Harden `/contribute` (`#btn-start` Lock, Clarity, Canvas ARIA) & `/submit` Inline Alerts / Progressive Disclosure (`F1`, `F7`, `F9`, `F10`, `F12`)

**Files:**
- Modify: `site/src/pages/contribute.astro`
- Modify: `site/src/components/LivePackingCanvas.astro`
- Modify: `site/src/components/LiveClusterStats.astro`
- Modify: `site/src/pages/submit.astro`
- Modify: `site/src/lib/ui/submit_page.ts`
- Modify: `site/src/layouts/BaseLayout.astro` (standardize nav label `Contribute` across desktop & mobile drawer)
- Test: `site/tests/contribute_cockpit.test.mjs`, `site/tests/submit_page.test.mjs`, `site/tests/design_system.test.mjs`

- [ ] **Step 1: Update tests for `startCrunching` immediate disable/aria-busy, standardized naming, canvas ARIA, and inline submit alert**

- [ ] **Step 2: Run affected tests to observe expected failures**

- [ ] **Step 3: Implement fixes**

1. **`contribute.astro`**:
   - Disable `startBtn` + set `startBtn.setAttribute('aria-busy', 'true')` + `"Starting workers..."` at the very top of `startCrunching()`, restoring in `catch`/`finally` if URL validation fails or 0 threads register (`F1`).
   - Standardize page eyebrow/title/nav naming (`Contribute` in desktop + mobile nav, clean `Browser Cruncher & Volunteer Worker` subtitle), replace `Bandit Default` -> `Auto Priority (Best Gap First)`, `500 att.` -> `500 attempts`, clarify `Display Pacing` helper note (`"Controls canvas redraw speed only; solver throughput runs at full speed"`), and add `aria-live="polite"` on `#worker-log` (`F7`, `F10`).
2. **`LivePackingCanvas.astro` & `LiveClusterStats.astro`**:
   - Add `role="img" aria-label="Live packing geometry oscilloscope"` on `<canvas id="live-canvas">` (`F10`), lighten `#64748b` placeholder text to `#94a3b8` (`F10`), and add `aria-live="polite"` on `#cluster-status-text`.
3. **`submit.astro` & `submit_page.ts`**:
   - Add `<div id="submit-inline-alert" role="alert" class="hidden ..."></div>` near `#submit-dropzone` / submit actions (`F9`) so oversized files (`>256 KB`), parse failures, and invalid URLs surface inline immediately in addition to the log!
   - Label `Stored Geometry` with `(offline snapshot)` when `fetchLiveProblemState` falls back offline (`F9`).
   - Group secondary conversion overrides (`Filter Families`, `Angle Unit`, `Coordinate Convention`) inside a clean collapsed `<details id="submit-format-overrides">` (`Auto-detected: Radians, Unit Inner Shape — Edit conversion rules`) while keeping `Shape Family`, `N`, `Container Metric (s)` + `Fit` directly accessible (`F12`).

- [ ] **Step 4: Run tests**

Run: `npm test --prefix site`
Expected: All tests pass.

---

### Task 7: Final Accessibility, Theme & Hygiene Polish + Headless Chromium Verification (`F3`, `F5`, `F10`, `F11`, `F13`, `F14`, `F15`)

**Files:**
- Create: `site/public/favicon.svg`
- Modify: `site/src/layouts/BaseLayout.astro` (favicon link, `--blueprint-light` CSS custom property in `:focus-visible`, remove/link static `v2.4` badge, align mobile drawer items cleanly)
- Modify: `site/src/components/ResultsTable.astro` (`Tab`/`Shift+Tab` focus trap in `#solution-preview-modal`, `inline-flex items-center min-h-[24px]` on plain `<a>` links)
- Modify: `site/src/components/LiveClusterStats.astro` (`min-h-[24px]` on `<a>` links)
- Modify: `site/src/components/LeaderboardTable.astro` & `site/src/components/RecentlyUpdated.astro` (`scope="col"` on all `<th>`)
- Modify: `site/src/pages/index.astro` (`aria-controls` + `role="tabpanel"` wiring on hero `Geometry Plate`)
- Modify: `site/src/components/BenchmarkCurve.astro` (visible `.curve-hit-target:focus-visible` ring, merge coincident ref+solver `(N, s)` hit targets so ties don't occlude ref info, switch `amber-*` badge to `cadmium`, preserve `#64748b`/`#0284c7`/`#f59e0b` strokes)
- Modify: `site/src/pages/docs/[...slug].astro` (add compact sibling-doc pill strip navigation across all docs)

- [ ] **Step 1: Implement all remaining Task 7 polish items cleanly**

- [ ] **Step 2: Run full test suites (Python + Rust + Astro) and production build**

Run:
```bash
PYTHONPATH=src pytest tests/test_security_api.py tests/test_server_scheduler.py tests/test_site_data_generation.py
cargo test --locked --no-default-features --manifest-path packer_rs/Cargo.toml
npm test --prefix site && npm run build --prefix site
```
Expected: All suites exit 0, `site/dist/results/index.html` < 100 KB, `site/dist/submit/index.html` < 60 KB.

- [ ] **Step 3: Headless Chromium verification (`1440x900` & `390x844`)**

Start `astro preview` on `127.0.0.1:4321` with `trap` cleanup, verify HTTP 200, check `0` console 404s (favicon fixed!), `0` horizontal overflow on `/`, `/results`, `/family/10_in_6`, `/leaderboard`, `/contribute`, `/submit`, and inspect fresh screenshots via `read_file`!
