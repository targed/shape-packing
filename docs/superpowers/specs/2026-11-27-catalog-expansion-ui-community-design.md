# Universal Problem Selector, N=100 Expansion, UI Copy, Community Templates & README Design

**Date:** 2026-11-27
**Status:** Proposed

## 1. Universal Problem Selector & N=1..100 Expansion

### Current State
- Literature benchmarks (`data/packingVerification/*.json`) stop around `N=20..30` for most Erich Friedman families and `max_n=50` for Packomania (`scripts/import_packomania.py`).
- `seed_frontier_problems(conn, max_n=20)` in `src/shape_packing/server/database.py` hardcodes `N=1..20` for frontier quads (`900` problems).
- Solver and API caps (`n <= 200`, `coordinates: max_length=600` in `app.py`, `packer_rs/src/bin/worker.rs`, `wasm.rs`) already support `N=100`.

### Design
- Add a declarative `problem_ranges` block inside `src/shape_packing/shape_catalog.json`:
  ```json
  "problem_ranges": {
    "default_max_n": {
      "benchmark": 100,
      "frontier": 100
    },
    "pair_max_n": {}
  }
  ```
- Add helper functions in `src/shape_packing/catalog.py`:
  - `get_pair_max_n(inner_token, container_token)` returning per-pair override from `pair_max_n` or `default_max_n[tier]` (fallback `100`).
  - `iter_catalog_problems()` yielding `(problem_id, inner, container, n, tier)` for every enabled `(inner, container)` pair in `_pair_tier_map()` and `1 <= n <= max_n` where `is_problem_enabled(...)` is true.
- Add `seed_catalog_problems(conn)` in `src/shape_packing/server/database.py` and call it inside `sync_problem_catalog(conn)` after `seed_problems_from_verification(conn)`. Existing `best_s`, `reference_s`, and `proved_optimal` statuses from verification JSONs are preserved; newly added `N` entries are inserted as `unattempted` with `tier` from `shape_catalog.json`.
- Keep `seed_frontier_problems(conn, max_n=20)` backward-compatible for existing tests, and keep static `scripts/build_site_data.py` focused on verification/benchmark-ref + solved problems + frontier `N=1..20` so static site HTML does not bloat.

## 2. Website Copy: "Tighter Bounds Found" / "Improved Bounds"

- Preserve internal JSON/DB identifiers (`records_broken`, `NEW_BEST`, `is_current_record`) so API clients and coordinator stats remain compatible.
- Replace user-facing labels across `site/src/components/` and `site/src/pages/`:
  - `LiveClusterStats.astro`: `Tighter Bounds Found`
  - `LeaderboardTable.astro`: `Improved Bounds`
  - `BenchmarkCurve.astro`: `Improved Bounds`
  - `results.astro`: `Improved Bounds`, `Newly Improved Bounds`, `Tighter Bounds`
  - `family/index.astro` & `family/[slug].astro`: `Improved Bounds`
- Update corresponding Astro assertions in `site/tests/`.

## 3. GitHub Issue Templates, PR Template & CONTRIBUTING.md

- `.github/ISSUE_TEMPLATE/config.yml` (links to web dashboard, docs, disables blank issues)
- `.github/ISSUE_TEMPLATE/bug_report.yml`
- `.github/ISSUE_TEMPLATE/feature_request.yml`
- `.github/ISSUE_TEMPLATE/problem_catalog.yml` (requesting new shape pairs, `N` ranges, or reporting benchmark reference discrepancies)
- `.github/PULL_REQUEST_TEMPLATE.md`
- `CONTRIBUTING.md`

## 4. Root README.md Rewrite

- Rewrite `README.md` using Diataxis structure and `/humanizer` rules (zero emojis, zero AI filler, direct prose) covering:
  1. Project overview and live web dashboard / coordinator links
  2. Contributing compute (Browser WASM & standalone `shape-packing-worker`)
  3. Local solver, coordinator, and test setup
  4. Declarative problem catalog (`shape_catalog.json`)
  5. Repository layout and documentation links
