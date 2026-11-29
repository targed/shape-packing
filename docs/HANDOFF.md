# Shape Packing: Project Handoff

## 1. Current State

The distributed 2D shape-packing platform is live across three components:

- **Coordinator Server (Azure App Service, Linux Free F1):** `https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net`, deployed from `main` via [.github/workflows/main_shape-packing.yml](.github/workflows/main_shape-packing.yml) and backed up hourly to `shape_packing.db` via [.github/workflows/sync-azure-db.yml](.github/workflows/sync-azure-db.yml).
- **Web Dashboard & Browser WASM Worker (GitHub Pages):** `https://targed.github.io/shape-packing/`, built from `site/` via [.github/workflows/deploy-astro.yml](.github/workflows/deploy-astro.yml).
- **Standalone Rust Volunteer Binary (`shape-packing-worker`):** Built for Windows, Linux, and macOS via [.github/workflows/release.yml](.github/workflows/release.yml) when a `v*` tag is pushed (or `workflow_dispatch`).

---

## 2. Architecture and Recent Changes

### Declarative Shape Catalog and `N=1..100` Selector
- Canonical problem IDs use `{N}_{INNER}_in_{CONTAINER}` across regular polygons (`3` through `10`), `CIRCLE`, `TAN`, `DOMINO`, `L`, curved circle containers (`SEMICIRCLE`, `QUADRANT`), and frontier convex quadrilaterals (`RHOMBUS`, `PARALLELOGRAM`, `TRAPEZOID`).
- `src/shape_packing/shape_catalog.json` is the single source of truth for aliases, `pair_rules`, `disabled_pairs`, `disabled_problems`, and `problem_ranges` (`default_max_n: 100` for both `benchmark` and `frontier`, plus `pair_max_n` overrides).
- `src/shape_packing/catalog.py` provides `get_pair_max_n()` and `iter_catalog_problems()`; `src/shape_packing/server/database.py` (`seed_catalog_problems()` inside `sync_problem_catalog()`) seeds all enabled pairs up to `N=100` in the coordinator DB without overwriting existing `proved_optimal` or `best_s` rows.
- Static site data (`scripts/build_site_data.py` -> `site/src/data/site_data.json`) intentionally keeps only verification benchmarks, solved plates, and frontier `N=1..20` (`3,443` entries) to avoid multi-megabyte HTML bloat; `/results` also paginates client-side (`50` rows/page default via `site/src/lib/ui/results_filters.ts`).

### Security Hardening
Detailed threat model, findings, and implementation plan live in:
- [docs/security/shape-packing-threat-model.md](security/shape-packing-threat-model.md)
- [docs/security/security_best_practices_report.md](security/security_best_practices_report.md)
- [docs/superpowers/plans/2026-11-25-security-hardening.md](superpowers/plans/2026-11-25-security-hardening.md)

Key controls implemented:
1. **Per-worker Bearer auth:** `POST /api/v1/workers/register` returns `worker_secret` and stores `SHA-256(worker_secret)` in `workers.secret_hash`. `/api/v1/work`, `/api/v1/heartbeat`, `/api/v1/solutions`, and `/api/v1/workers/deregister` require `Authorization: Bearer <worker_secret>`.
2. **Donor-friendly rate limits, body caps, and fail-closed DB export:** `src/shape_packing/server/security.py` enforces bounded token buckets, 64 KB JSON caps on `/solutions` (8 KB on auth routes), security headers, tightened CORS, and 10s `TTLCache` on `/stats`, `/leaderboard`, and `/recent_solutions`. `/api/v1/export/db` requires `SHAPE_PACKING_BACKUP_TOKEN` (returns `503` if unset).
3. **Frontend & CI hardening:** DOM rendering uses `textContent` instead of `innerHTML` on live telemetry, `?coordinator=` query overrides are restricted to official Azure/localhost origins, `BaseLayout.astro` enforces a strict CSP (`script-src 'self' 'wasm-unsafe-eval'`), and GitHub Actions workflows scope job permissions.

### UI, Export, and Community Updates
- `site/src/components/PackingVisual.astro` and `site/src/lib/visualization/packing_export.ts` provide **Export SVG** and **Export JSON** buttons on every solved plate.
- User-facing website labels use **"Tighter Bounds Found"**, **"Improved Bounds"**, and **"Newly Improved Bounds"** (preserving internal `records_broken` and `NEW_BEST` API keys).
- Added GitHub issue templates (`.github/ISSUE_TEMPLATE/`), `.github/PULL_REQUEST_TEMPLATE.md`, `CONTRIBUTING.md`, and an updated root `README.md`.

---

## 3. Issues Resolved and Watchouts

1. **Web WASM heartbeat 401 (`wasm_packer_worker.ts`):** `POST /api/v1/heartbeat` originally omitted `authHeaders`, so browser attempts incremented locally while Azure returned `401`. Fixed by attaching `...authHeaders` and checking `if (!hbRes.ok)`.
2. **Fast worker hitting 4-lease cap (`scheduler.py`):** `MAX_ACTIVE_LEASES_PER_WORKER = 4` caused fast workers finishing 4 batches within 5 minutes to receive `204 No Content`. Fixed by adding `completed: bool = False` to `HeartbeatRequest` / `record_heartbeat()`, deleting the completed lease immediately when `completed=True`, and updating Rust, Python, and WASM clients to send `completed: true` on batch completion.
3. **Astro inlining small scripts under strict CSP (`astro.config.mjs`):** Astro inlines scripts smaller than 4 KB unless `vite.build.assetsInlineLimit: 0` is set, which caused CSP to block `PackingVisual.astro` export buttons and `/results` filters. Fixed via `assetsInlineLimit: 0` and externalized modules under `site/src/lib/`.
4. **Legacy `TestClient` suites and `httpx`:** `.venv` does not include `httpx`, and older `TestClient` suites (`test_server_api.py`, `test_server_api_adversarial.py`, `test_distributed_e2e.py`, etc.) have not been updated to pass `Authorization: Bearer <worker_secret>`. Security and E2E tests live in `tests/test_security_api.py` and `tests/test_package_imports.py` using ASGI directly.
5. **Dual Cargo target directories:** `release.yml` sets `CARGO_TARGET_DIR: target` (`target/release/`), whereas running `cargo build --manifest-path packer_rs/Cargo.toml` without `--target-dir target` outputs to `packer_rs/target/release/`.

---

## 4. Verification Baseline

Last verified commands and results prior to this handoff update:
- **Python (`pytest` across 10 non-`httpx` suites):** `214 passed`
- **Rust (`cargo test --manifest-path packer_rs/Cargo.toml`):** `58 passed` (`43` lib, `15` bin)
- **Astro (`npm test --prefix site` & `npm run build --prefix site`):** `51 passed` across 9 suites; `145` static pages built with `0` inline scripts.

---

## 5. Pending Operational / Next Tasks

1. **Tag a new worker release** (e.g. `v0.2.0`) and push the tag so `.github/workflows/release.yml` publishes updated `shape-packing-worker` binaries with Bearer auth and `completed: true` lease release.
2. **Update legacy `TestClient` suites** (`tests/test_server_api*.py`, `tests/test_distributed*.py`) to pass `Authorization: Bearer <worker_secret>` if `httpx` is added to dev dependencies.
3. **Optional `--tier` flag:** `GET /api/v1/work?tier=frontier|benchmark` is supported on the coordinator API, but not yet exposed as a CLI flag in `packer_rs/src/bin/worker.rs` or UI selector in `site/src/pages/contribute.astro`.

---

## 6. Suggested Skills for Next Session

- `verification-before-completion`: Re-run `pytest`, `cargo test`, `npm test --prefix site`, and `npm run build --prefix site` after any edits.
- `ponytail`: Keep changes minimal and avoid over-engineering.
- `test-driven-development`: Use when updating legacy `TestClient` suites or adding new solver/scheduler features.
- `humanizer` / `documentation-writer`: Use when updating `docs/` or user-facing guides.
