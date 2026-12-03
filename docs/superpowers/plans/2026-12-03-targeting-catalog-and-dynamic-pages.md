# Tier/Family Targeting, Full 197-Family Catalog, and Dynamic Problem Pages Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add optional `tier` and `family` targeting to the coordinator, Rust worker, and browser worker; populate all 197 enabled shape families in `site_data.json` (`/submit`, `/family/`); add a dynamic `/problem?id=...` viewer and live `/family/[slug]` hydration; and document how the priority queue / scheduler works.

**Architecture:** Keep `assign_work()`'s existing bandit/priority-queue ordering unchanged while adding an optional `family_filter` alongside `tier_filter`. Seed all 197 catalog pairs into `site_data.json` families, add a single static `/problem` Astro route backed by `GET /api/v1/problems/{id}` + `render_packing.ts`, and hydrate `/family/[slug]` from `GET /api/v1/problems`.

**Tech Stack:** Python (`FastAPI`, `pytest`, `catalog.py`), Rust (`packer_rs`, `ureq`, `clap`, `serde`), TypeScript/Astro (`site/`), Markdown.

---

### Task 1: Add `family_filter` to Coordinator (`scheduler.py` & `app.py`)
- Add `parse_family_filter()` helper using `catalog.normalize_token` (e.g., `8_in_9` -> `("8", "9")`).
- Add `family_filter: Optional[str] = None` to `assign_work()` in `src/shape_packing/server/scheduler.py`.
- Expose `family: Optional[str] = Query(None, max_length=64)` on `GET /api/v1/work` in `src/shape_packing/server/app.py`.
- Add unit/API tests in `tests/test_server_scheduler.py` and `tests/test_security_api.py`.

### Task 2: Add `tier` and `family` Targeting to Rust Worker & Browser Worker
- Add `tier: Option<String>` and `family: Option<String>` to `WorkerConfig` (`packer_rs/src/worker/config.rs`), `--tier` and `--family` flags to `packer_rs/src/bin/worker.rs`, and pass them in `CoordinatorClient::lease_work` (`packer_rs/src/worker/client.rs`).
- Add Tier & Family selectors to `site/src/pages/contribute.astro` and pass them to `site/src/lib/workers/wasm_packer_worker.ts` for `/api/v1/work`.
- Add Rust and Node unit tests.

### Task 3: Populate All 197 Families in `build_site_data.py` & Re-build `site_data.json`
- Update `scripts/build_site_data.py` to include every enabled family from `shape_catalog.json` (so `8_in_9` and the other 64 unverified pairs appear in `site_data.json`, `/submit`, and `/family/<slug>`).
- Re-run `python3 scripts/build_site_data.py` and `python3 scripts/build_family_slugs.py` if needed.

### Task 4: Dynamic `/problem?id=...` Viewer & Live `/family/[slug]` Hydration
- Create `site/src/lib/ui/problem_viewer.ts` and `site/src/pages/problem.astro` to fetch `GET /api/v1/problems/{id}`, render the packing SVG with `render_packing.ts`, and support Export SVG / Export JSON.
- Create `site/src/lib/ui/family_live.ts` and wire it into `site/src/pages/family/[slug].astro` to fetch live `N=1..100` instances from `GET /api/v1/problems?inner=...&container=...&limit=100` and link rows to `/problem?id=...`.
- Update `RecentlyUpdated.astro` and `ResultsTable.astro` links to point to `/problem?id=...`.

### Task 5: Document Priority Queue / Scheduler & New Options (`/documentation-writer` + `/humanizer`)
- Document the two-stage `assign_work()` scheduler (10% exploration, 90% exploitation tiers 0–5, how to weight/modify it) in `docs/03_benchmarks_and_ranking.md` and `docs/08_distributed_system.md`.
- Document `--tier`, `--family`, and `tier`/`family` config fields in `docs/08_distributed_system.md` and `docs/07_cli_and_commands.md`.

### Task 6: Verification (`verification-before-completion`)
- Run `pytest tests/test_security_api.py tests/test_server_database.py tests/test_server_scheduler.py -v`.
- Run `cargo test --offline --manifest-path packer_rs/Cargo.toml --no-default-features`.
- Run `node --test` on all Astro site unit/quality test suites.
