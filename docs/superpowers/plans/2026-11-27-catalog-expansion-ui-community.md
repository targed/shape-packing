# Universal Problem Selector, UI Copy, Community Templates & README Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Expand coordinator problem coverage to `N=1..100` via a declarative selector in `shape_catalog.json`, soften website "Records Broken" copy to "Tighter Bounds Found" / "Improved Bounds", add GitHub issue/PR templates + `CONTRIBUTING.md`, and rewrite `README.md`.

**Architecture:** `shape_catalog.json` remains the single source of truth for shapes, pair rules, and `problem_ranges`. `catalog.py` exposes `get_pair_max_n` and `iter_catalog_problems`, and `database.py` seeds all enabled pairs cleanly on startup without touching existing solutions or bloating static site HTML.

---

### Task 1: Universal Problem Selector & `N=1..100` Seeding
- **Modify:** `src/shape_packing/shape_catalog.json`, `src/shape_packing/catalog.py`, `src/shape_packing/server/database.py`
- **Test:** `tests/test_package_imports.py`, `tests/test_server_database.py`, `tests/test_server_scheduler.py`
- Add `problem_ranges` (`default_max_n` = 100 for `benchmark` and `frontier`, `pair_max_n`) in `shape_catalog.json`.
- Implement `get_pair_max_n` and `iter_catalog_problems` in `catalog.py` (with `clear_catalog_caches` helper for tests).
- Implement `seed_catalog_problems` in `database.py` and invoke from `sync_problem_catalog`.
- Add unit tests verifying `N=100` seeding, `pair_max_n` overrides, `disabled_pairs`/`disabled_problems` enforcement, preservation of `proved_optimal` / `best_s`, and `assign_work` compatibility.

### Task 2: Website Copy Updates & Site Tests
- **Modify:** `site/src/components/LiveClusterStats.astro`, `site/src/components/LeaderboardTable.astro`, `site/src/components/BenchmarkCurve.astro`, `site/src/pages/results.astro`, `site/src/pages/family/index.astro`, `site/src/pages/family/[slug].astro`, `site/tests/results_table.test.mjs`, `site/tests/family_pages.test.mjs`, `site/tests/leaderboard_docs_about.test.mjs`
- Replace "Records Broken" / "New Best Records Beat" / "New Bests" UI labels with "Tighter Bounds Found" / "Improved Bounds" / "Newly Improved Bounds" while keeping API keys intact.
- Rebuild `site/dist` and run `npm test --prefix site`.

### Task 3: GitHub Issue/PR Templates & `CONTRIBUTING.md`
- **Create:** `.github/ISSUE_TEMPLATE/config.yml`, `.github/ISSUE_TEMPLATE/bug_report.yml`, `.github/ISSUE_TEMPLATE/feature_request.yml`, `.github/ISSUE_TEMPLATE/problem_catalog.yml`, `.github/PULL_REQUEST_TEMPLATE.md`, `CONTRIBUTING.md`.

### Task 4: Root `README.md` Rewrite & Full Verification
- **Modify:** `README.md`
- Rewrite `README.md` following `/documentation-writer` and `/humanizer`.
- Run full `pytest`, `cargo test`, `npm test --prefix site`, and `npm run build --prefix site`.
