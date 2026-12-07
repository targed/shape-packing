# Live Results, Family Sync & Raspberry Pi Worker Debugging Report

Date: 2026-12-06

## 1. Systematic Debugging Findings

### Bug A: Why `/results` stayed frozen at `85 Tighter Bounds` and `25 Priority Targets`
**Intended behavior?** **No — architectural drift between the live Azure SQLite database and the static GitHub Pages build.**

1. **`sync-azure-db.yml` pushes with `GITHUB_TOKEN`, which never triggers `deploy-astro.yml`:**
   `.github/workflows/sync-azure-db.yml` pulls `shape_packing.db` daily at `06:00 UTC` and pushes a commit as `github-actions[bot]`. GitHub Actions suppresses downstream `on: push` workflows (`deploy-astro.yml`) for commits created with the default `GITHUB_TOKEN`, so `site_data.json` on GitHub Pages stays frozen until a manual/developer push occurs.
2. **Static `priority_targets[:25]`:**
   `scripts/build_site_data.py:405-421,776` reads `data/priority_queue.json` and slices `[:25]` statically; it is not recomputed from live SQLite problem state.
3. **`/results` does no live coordinator hydration:**
   `results.astro` + `results_filters.ts` read only build-time static data, while `LiveClusterStats.astro` polls `/api/v1/stats` live (`records_broken: 3478`, `verified_solutions: 3484`).
4. **Metric definition mismatch (`records_broken` vs `tighter_bounds`):**
   `LiveClusterStats.astro:62` labels `SUM(workers.records_broken)` as *"Tighter Bounds Found — Tighter than previous best"*. In `src/shape_packing/server/database.py:370-439`, `records_broken` increments whenever a worker beats `problems.best_s` (including first-time solves where `best_s IS NULL` and `reference_s IS NULL`), whereas `/results`'s `Tighter Bounds` strictly counts `best_s < reference_s - 1e-6`.

### Bug B: Why `Decagons in Hexagon (10_in_6)` shows 0 rows on `/results` and `"Unattempted"` on `/family/10_in_6`
1. **Missing catalog problems in `scripts/build_site_data.py:714-738`:**
   `build_site_data.py` builds `problems_list` exclusively from `ref_entries` (Erich Friedman JSONs, ~2,543 problems) and `list_frontier_families()` (`N=1..20`, 1,020 problems -> `3,563` total). The trailing `iter_catalog_problems()` loop filters `if c_n != 1: continue` and only inserts shell objects into `family_stats` with `"total_problems": 0`—zero rows enter `problems_list`. Meanwhile `shape_packing.db` and Azure contain all `19,755` problems (including `10_in_6` `N=1..100`, where `3_10_in_6` already has `best_s = 3.635019` and `total_attempts = 1000`).
2. **API response key mismatch in `site/src/lib/ui/family_live.ts:36`:**
   `GET /api/v1/problems` returns `{ total, limit, offset, items: [...] }` (`src/shape_packing/server/app.py:637`), but `family_live.ts:36` reads `payload.problems`. Consequently, `rows` is always `[]` (`"Live coordinator synced (no live rows)"`), so `/family/[slug]` never hydrated live attempts or scores from Azure.

### Bug C: Why Raspberry Pi `shape-packing-worker` (`autostart`) stopped pinging after 1–2 days while still running
1. **No log file exists today:**
   `packer_rs/src/worker/autostart.rs:155-220` creates `~/.config/autostart/shape-packing-worker.desktop` with `Terminal=false` and no output redirection. `worker.rs` only calls `println!`/`eprintln!`. On Raspberry Pi OS, stdout/stderr either goes to `~/.xsession-errors`, `journalctl --user -b`, or an un-drained desktop session pipe—there is no worker-owned log file to inspect.
2. **Root causes for silent hang while process stays alive:**
   - **64 KB stdout/stderr pipe fill deadlock (`Terminal=false`):** Once headless desktop autostart fills the kernel pipe buffer (~1–2 days of `[WORK]`/`[IDLE]`/`[NETWORK WARNING]` lines), `println!()` blocks indefinitely inside `write(1, ...)` (`S` state, 0% CPU, process still visible in `ps`, zero heartbeats sent).
   - **Missing total HTTP request timeout in `packer_rs/src/worker/client.rs:168-172`:** `ureq::AgentBuilder` configures phase timeouts (`timeout_connect`, `timeout_read`, `timeout_write`) without an overall `.timeout(Duration)` cap, leaving stalled slow-trickle TLS reads or zombie keep-alives vulnerable to hanging.
   - **Missing auth-failure self-recovery (`worker.rs:746-760`):** If `lease_work_filtered` encounters `401`/`403` (e.g. after coordinator credential rotation), the loop backs off indefinitely with the stale `worker_secret` instead of re-registering.

---

## 2. Architecture Convergence (`/adhd` + `/ponytail`)

Five isolated cognitive frames (`hardware engineer`, `logistics`, `remove assumption`, `3am on-call`, `ant colony`) generated 30 divergent options across 4 clusters:
1. **Static Sharded Catalog + Tiny Cached Live Delta** *(Winner)*
2. Full Server-Side HTML on Azure F1 *(Rejected trap: overloads F1 1 GB RAM / 60 CPU-min quota)*
3. Browser `sqlite-wasm` HTTP Range Queries *(Rejected trap: large WASM + fragile range caching)*
4. Edge Worker / Git Trees Auto-Committing JSON from Azure *(Rejected trap: unnecessary infra & Git API rate limits)*

**Selected Minimal Design:**
- Expand `scripts/build_site_data.py` to include all `19,755` catalog/DB problems across all `199` families (`N=1..100`), reading `best_s`, `total_attempts`, `status`, and dynamic `priority_targets` directly from `shape_packing.db`.
- Serve static catalog indexes as Astro `.json.ts` endpoints (`/results-index.json`, `/submit-catalog.json`) instead of inline HTML blobs (shrinking `results/index.html` from 1.9 MB to `<60 KB`).
- Add one RAM-cached FastAPI delta endpoint (`GET /api/v1/results/live`, 15s TTL) returning summary counts (`tighter_bounds` + `records_broken`), attempted/solved problem deltas, and top open priority targets, merged live into `/results` on load.
- Add `workflow_run` + daily cron on `.github/workflows/deploy-astro.yml` so DB syncs rebuild static baseline snapshots automatically.
- Add rotating file logging (`~/.shape_packing_worker.log`, 2 MB cap + `.1` backup), non-panicking/non-blocking console behavior, total `30s` `ureq` request `.timeout(...)`, and `401/403` re-registration recovery in `shape-packing-worker`.
