# Worker Threading Modes, Live Telemetry Connectivity, and Documentation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `per_problem` / `per_thread` threading modes to `shape-packing-worker`, fix the "Coordinator Offline" and mobile card overflow issues on the live GitHub Pages dashboard, and update `docs/` + release `README.txt` with the complete `~/.shape_packing_worker.json` schema and humanized Diátaxis documentation.

**Architecture:** Extend `WorkerConfig` (`packer_rs/src/worker/config.rs`) and the Rust worker binary (`packer_rs/src/bin/worker.rs`) with `ThreadMode` (`per_problem` using a shared Rayon pool vs. `per_thread` spawning independent worker threads with 1-thread local Rayon pools). Increase frontend API timeouts to tolerate Azure Free F1 cold starts, add missing `read_cache.set()` on `/api/v1/recent_solutions`, and document the unified config/CLI schema across `docs/`, `site/src/content/docs/`, and `.github/workflows/release.yml`.

**Tech Stack:** Rust (`packer_rs`, `rayon`, `clap`, `serde`), Python (`FastAPI`, `pytest`), TypeScript/Astro (`site/`), Markdown/MDX.

---

### Task 1: Fix "Coordinator Offline" & Mobile Overflow on Live Dashboard

**Files:**
- Modify: `site/src/lib/api.ts`
- Modify: `site/src/lib/api.js`
- Modify: `site/src/components/LiveClusterStats.astro`
- Modify: `src/shape_packing/server/app.py`
- Test: `site/tests/api.test.js`, `tests/test_security_api.py`

- [ ] **Step 1:** Update `site/src/lib/api.ts` and `site/src/lib/api.js` timeout from `3500` ms to `12000` ms, and fix `api.js` `getDefaultCoordinatorUrl()` fallback to return `DEFAULT_COORDINATOR_URL`.
- [ ] **Step 2:** Update `src/shape_packing/server/app.py` `get_recent_solutions` to call `read_cache.set(cache_key, results)` after building `results`.
- [ ] **Step 3:** Update `site/src/components/LiveClusterStats.astro` to fix mobile number overflow (`text-lg sm:text-2xl break-words`) on metric values and retry once on transient timeout before marking `OFFLINE`.
- [ ] **Step 4:** Add/update tests in `site/tests/api.test.js` and `tests/test_security_api.py`, then run `npm test --prefix site` and `pytest tests/test_security_api.py -v`.

---

### Task 2: Add `thread_mode` (`per_problem` | `per_thread`) to Desktop Rust Worker

**Files:**
- Modify: `packer_rs/src/worker/config.rs`
- Modify: `packer_rs/src/bin/worker.rs`
- Test: `packer_rs/src/worker/config.rs` (unit tests), `packer_rs/src/bin/worker.rs` (CLI/mode tests)

- [ ] **Step 1:** Write failing unit tests in `packer_rs/src/worker/config.rs` for `ThreadMode` serialization/deserialization (`"per_problem"`, `"per_thread"`, default `"per_problem"` when omitted from JSON) and `thread_credentials` preservation.
- [ ] **Step 2:** Run `cargo test --manifest-path packer_rs/Cargo.toml` to verify failure.
- [ ] **Step 3:** Implement `ThreadMode` enum, `thread_mode`, and `thread_credentials` fields in `WorkerConfig` (`config.rs`), plus interactive prompt in `resolve_interactive_custom` when `cores > 1`.
- [ ] **Step 4:** Write failing CLI test in `packer_rs/src/bin/worker.rs` for `--thread-mode per-thread` and `--thread-mode per-problem`.
- [ ] **Step 5:** Implement `--thread-mode` CLI flag and `PerThread` execution loop in `worker.rs` (spawns `config.cores` threads, each with a 1-thread local `rayon::ThreadPool` and distinct `${base}-t${i}` registration/secret).
- [ ] **Step 6:** Run `cargo test --manifest-path packer_rs/Cargo.toml` to verify all Rust tests pass.

---

### Task 3: Documentation Overhaul (`/documentation-writer` + `/humanizer`)

**Files:**
- Modify: `docs/08_distributed_system.md`
- Modify: `docs/07_cli_and_commands.md`
- Modify: `docs/README.md`
- Modify: `site/src/content/docs/how-to-run.mdx`
- Modify: `.github/workflows/release.yml`

- [ ] **Step 1:** Add complete `~/.shape_packing_worker.json` Configuration Schema reference table to `docs/08_distributed_system.md` (covering every Rust CLI field and Python Desktop GUI field, types, defaults, and mode applicability) plus `--thread-mode` usage.
- [ ] **Step 2:** Update `docs/07_cli_and_commands.md` with `--thread-mode` and current CLI flags, removing outdated references.
- [ ] **Step 3:** Update `.github/workflows/release.yml` `README.txt` blocks (Windows, Linux, macOS) with `--thread-mode` and `~/.shape_packing_worker.json` quick reference.
- [ ] **Step 4:** Update `site/src/content/docs/how-to-run.mdx` and `docs/README.md` so web `/docs` aligns with the current Azure coordinator, Bearer auth, and worker config.
- [ ] **Step 5:** Apply `/humanizer` pass across all edited documentation (plain technical prose, no AI tells, no em-dashes, no decorative emojis).

---

### Task 4: Final Verification (`verification-before-completion`)

- [ ] **Step 1:** Run `pytest tests/test_security_api.py tests/test_package_imports.py -v` (and the full non-`httpx` pytest suite).
- [ ] **Step 2:** Run `cargo test --manifest-path packer_rs/Cargo.toml`.
- [ ] **Step 3:** Run `npm test --prefix site` and `npm run build --prefix site`.
- [ ] **Step 4:** Verify zero inline scripts or broken references in `site/dist/`.
