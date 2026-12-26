# Phase 1 Minimal API & Service Layer + Phase 2 Trigger-Gated Leases & Graveyard

> **Status:** **Phase 1 section** is a concrete implementation plan (`/writing-plans`). **Phase 2 section** (`lease_kind='agent'`, `graveyard_entries`) is **trigger-gated** (only start when > 5 concurrent agents or PR contention on `notes/` warrants it!) and written as a task blueprint to expand right before execution.

**Goal:**
- **Phase 1 (Lean):** Extract `compute_lower_bound_and_gap()` from `ranker.py`; apply minimal additive SQLite migration (`workers.revoked_at`, partial unique `idx_workers_secret_hash`, `solutions.{ai_model,ai_harness,verification_tier}`); consolidate token normalization on `catalog.normalize_token()`; build `src/shape_packing/server/service.py` shared by REST + `/mcp`; add `GET /api/v1/open-problems` and `GET /api/v1/targets/{problem_id}`; wire `"agent"` badges accurately through `api.ts` + `LeaderboardTable.astro` + `build_site_data.py` + `results-index.json.ts`.
- **Phase 2 (Deferred):** Add isolated `lease_kind='agent'` leasing (`claim_target`), validated non-squattable `graveyard_entries` (`log_graveyard_attempt`), and optional `discoverer_credit`/`refiner_credit`/`verifier_version` columns.

**Tech Stack:** Python 3.12, SQLite 3, FastAPI, Pydantic v2, Astro/TypeScript (`site/`), `pytest`.

**Spec:** [00_README_and_executive_verdict.md](00_README_and_executive_verdict.md), [02_architecture_and_build_vs_reuse.md](02_architecture_and_build_vs_reuse.md), [09_security_threat_model_and_abuse_mitigation.md](09_security_threat_model_and_abuse_mitigation.md).

## Global Constraints

- Backward-compatible with all `19,755` `problems`, `6,700` `solutions`, `596` `workers` (`225` legacy `secret_hash IS NULL` stay unauthenticated).
- **No transport rate limiters inside `service.py` DB helpers** — enforce shared limiters in REST/`/mcp` wrappers.
- **Every user-supplied text field** (`worker_username`, `source_note`, `source_url`, `ai_model`, `ai_harness`) uses `sanitize_untrusted_text()` with strict length caps + SQLite `CHECK(length(...) <= N)` and is marked `untrusted: true` in API/MCP output.
- **Never mutate `shape_packing.db` in git during tests** — use `tmp_path` DB copies.

---

# Phase 1: Minimal Implementation Plan

## Minimal Phase 1 SQLite Migration (`database.py`)

```sql
-- Added via idempotent ALTER TABLE checks inside init_db()
ALTER TABLE workers ADD COLUMN revoked_at TIMESTAMP;
CREATE UNIQUE INDEX IF NOT EXISTS idx_workers_secret_hash
    ON workers(secret_hash) WHERE secret_hash IS NOT NULL;

ALTER TABLE solutions ADD COLUMN ai_model TEXT CHECK (ai_model IS NULL OR length(ai_model) <= 80);
ALTER TABLE solutions ADD COLUMN ai_harness TEXT CHECK (ai_harness IS NULL OR length(ai_harness) <= 80);
ALTER TABLE solutions ADD COLUMN verification_tier TEXT CHECK (
    verification_tier IS NULL OR verification_tier IN ('exact-rational', 'strict-mp60', 'float-sat')
);
```

*(Note: `SQLite` `ALTER TABLE ADD COLUMN` supports `CHECK` constraints cleanly when the column default is `NULL`. All 6,700 existing rows get `NULL` and pass instantly.)*

### Why SHA-256 `worker_secret` Is Safe Here
`worker_secret` is `secrets.token_urlsafe(32)` (**256 bits of CSPRNG entropy**), not a human password. SHA-256 + `hmac.compare_digest` is immune to brute-force/rainbow tables and avoids CPU DoS on Azure Free F1. **CRITICAL:** Revoking a compromised key MUST set **both** `revoked_at = CURRENT_TIMESTAMP` **and** `secret_hash = NULL` so a rollback to older code (which ignores `revoked_at`) cannot re-enable the key!

---

## Phase 1 Tasks

### Task 1: Extract `compute_lower_bound_and_gap()` in `src/shape_packing/ranker.py`

**Files:**
- Modify: `src/shape_packing/ranker.py:134-151`
- Test: `tests/test_server_service_phase1.py`

**Interfaces:**
- Produces: `compute_lower_bound_and_gap(inner: str, container: str, n: int, best_value: float, single_best: Optional[float] = None, prev_proved_best: Optional[float] = None) -> Tuple[float, float, float]` returning `(density, lower_bound_s, gap_ratio)`.

- [ ] **Step 1: Write failing parity test** asserting `compute_lower_bound_and_gap("4", "4", 4, 2.0) == (1.0, 2.0, 0.0)` and `compute_lower_bound_and_gap("3", "4", 4, 3.0)[2] > 0.0`, and verifying `generate_queue()` still produces identical output after calling the helper.
- [ ] **Step 2: Run test** — `pytest tests/test_server_service_phase1.py -k "ranker" -v` (Expected: `ImportError`).
- [ ] **Step 3: Extract `compute_lower_bound_and_gap()` from `ranker.py:134-151`**, keeping `generate_queue()` calling it.
- [ ] **Step 4: Re-run test** — Expected: PASS.
- [ ] **Step 5: Commit**

```bash
git add src/shape_packing/ranker.py tests/test_server_service_phase1.py
git commit -m "refactor(ranker): extract compute_lower_bound_and_gap helper for shared API/MCP use"
```

---

### Task 2: Minimal DB Migration, `revoked_at` Enforcement, `resolve_worker_id_by_secret`, & Token Consolidation

**Files:**
- Modify: `src/shape_packing/server/database.py:45-152,207-288,355-534`
- Modify: `src/shape_packing/server/scheduler.py:144-152` (check `revoked_at IS NULL` in `assign_work()`)
- Modify: `src/shape_packing/server/app.py:64-101` (delegate `_normalize_shape_token` to `catalog.normalize_token()`, preserving the single legacy `"TRIANGLE (ARBITRARY)" -> "ARBITRARY_TRIANGLE"` mapping if queried — eliminates duplicate token maps!)
- Test: `tests/test_server_service_phase1.py`

**Interfaces:**
- Produces:
  - `resolve_worker_id_by_secret(conn: sqlite3.Connection, presented_secret: Optional[str]) -> Optional[str]` (indexed lookup on `idx_workers_secret_hash`, checks `revoked_at IS NULL`, constant-time `hmac.compare_digest` confirmation).
  - `verify_worker_secret(conn, worker_id, presented_secret) -> bool` (checks `revoked_at IS NULL`).
  - `register_worker(...)`: if existing `worker_id` matches secret AND `revoked_at IS NOT NULL`, **raises `PermissionError("Worker key revoked")`** (mapped to HTTP 403 in `app.py` — cannot silently un-revoke or refresh `last_seen_at`!).
  - `update_solution_record(..., ai_model=None, ai_harness=None, verification_tier=None)` and `commit_backfill_solution(..., ai_model=None, ai_harness=None, verification_tier=None)` (also refuse commit if worker has `revoked_at IS NOT NULL`!).

- [ ] **Step 1: Write failing tests** in `tests/test_server_service_phase1.py`:
  - Calling `init_db()` twice on a legacy schema succeeds idempotently and adds all 4 columns + `idx_workers_secret_hash`.
  - Worker with `revoked_at IS NOT NULL` fails `verify_worker_secret`, fails `resolve_worker_id_by_secret`, fails `register_worker` with matching secret (`PermissionError`), fails `update_solution_record`, and fails `assign_work`.
  - `normalize_shape_token("CIRC") == normalize_shape_token("0") == "CIRCLE"` and `normalize_shape_token("PARALLELOGRAM_TAN") == "PARALLELOGRAM"` (via `catalog.normalize_token`).
  - `update_solution_record(..., ai_model="m1", ai_harness="h1", verification_tier="strict-mp60")` persists all 3 columns and truncates/sanitizes control/bidi chars.
- [ ] **Step 2: Run failing tests** — `pytest tests/test_server_service_phase1.py -k "migration or revoked or resolve or normalize" -v`.
- [ ] **Step 3: Implement minimal edits in `database.py`, `scheduler.py`, and `app.py`.**
- [ ] **Step 4: Re-run tests + `test_server_database.py` + `test_server_scheduler.py`.**
- [ ] **Step 5: Commit**

```bash
git add src/shape_packing/server/database.py src/shape_packing/server/scheduler.py src/shape_packing/server/app.py tests/test_server_service_phase1.py
git commit -m "feat(db): add revoked_at, secret_hash index, agent attribution cols, and catalog token norm"
```

---

### Task 3: Extract `src/shape_packing/server/service.py` & Add Discovery REST Routes

**Files:**
- Create: `src/shape_packing/server/service.py`
- Modify: `src/shape_packing/server/app.py:131,147-180,413-570,956-1023` (add `"agent"` to `WorkerRegisterRequest.client_type`; add optional `ai_model`/`ai_harness` to `SolutionSubmitRequest`; delegate `submit_solution` to `service.submit_candidate_payload()`; add `GET /api/v1/open-problems` and `GET /api/v1/targets/{problem_id}`; return `PermissionError` → HTTP 403 in `/register`)
- Test: `tests/test_server_service_phase1.py`

**Exact REST/Service Response Schemas:**
- `GET /api/v1/open-problems` (JSON default; `Accept: text/markdown` returns compact Markdown table!):
  ```json
  {
    "gap_basis": "area_lower_bound",
    "active_catalog_only": true,
    "count": 10,
    "items": [
      {
        "problem": "4_6_in_5",
        "inner_token": "6",
        "container_token": "5",
        "n": 4,
        "tier": "benchmark",
        "status": "best_known",
        "best_s": 3.0152,
        "reference_s": 3.0152,
        "lower_bound_s": 2.41,
        "gap_pct": 20.07,
        "has_coords": false,
        "total_attempts": 32000
      }
    ]
  }
  ```
- `GET /api/v1/targets/{problem_id}` (`get_problem_spec_payload`, uses `problem_cache`):
  ```json
  {
    "problem": "30_DOMINO_in_5",
    "inner_token": "DOMINO",
    "container_token": "5",
    "n": 30,
    "tier": "benchmark",
    "status": "best_known",
    "S_to_s_factor": 1.1755705045849463,
    "two_s_L_rule": false,
    "inner_vertices": [[-1.0, -0.5], [1.0, -0.5], [1.0, 0.5], [-1.0, 0.5]],
    "container_vertices": [[1.0, 0.0], "..."],
    "best_s": 0.0,
    "reference_s": 0.0,
    "lower_bound_s": 0.0,
    "gap_basis": "area_lower_bound",
    "coordinates": [0.0, 0.0, 0.0],
    "attribution_untrusted": {
      "untrusted": true,
      "worker_username": "...",
      "source_note": null,
      "source_url": null,
      "ai_model": null,
      "ai_harness": null
    }
  }
  ```
  *(Every user-supplied text field is isolated inside `attribution_untrusted` with `"untrusted": true`!)*

- [ ] **Step 1: Write failing tests** covering `query_open_targets` (excludes closed statuses & unbacked `CIRCLE_in_8`), `query_families` (`active_catalog_only=True` → 197), `GET /api/v1/open-problems` (JSON & `Accept: text/markdown`), `GET /api/v1/targets/{id}` (incl. `two_s_L_rule=True` on `4_4_in_L`), `client_type="agent"` registration, and `submit_candidate_payload` persisting `verification_tier="strict-mp60"` + `ai_model`/`ai_harness` (server-computed `verification_tier`, self-reported `ai_model`/`ai_harness`!).
- [ ] **Step 2: Run failing tests** — `pytest tests/test_server_service_phase1.py -v`.
- [ ] **Step 3: Implement `service.py` and wire routes in `app.py`.**
- [ ] **Step 4: Re-run tests + existing server/security tests.**
- [ ] **Step 5: Commit**

```bash
git add src/shape_packing/server/service.py src/shape_packing/server/app.py tests/test_server_service_phase1.py
git commit -m "feat(api): add shared service layer, open-problems, and targets spec endpoints"
```

---

### Task 4: Frontend `"agent"` & `verification_tier` Badges (Corrected Data Flows!)

**Two distinct data pipelines exist in `site/` (do NOT confuse them!):**
1. **`LeaderboardTable.astro:284`** fetches **live** `${getDefaultCoordinatorUrl()}/api/v1/leaderboard?limit=100` (`app.py:956-1023`, which **already returns `client_types`**!).
   - Modify: `site/src/lib/api.ts` (add `'agent'` union member / optional `verification_tiers` if desired; note `ai_model`/`ai_harness` belong per-solution, not per-user leaderboard row!).
   - Modify: `site/src/components/LeaderboardTable.astro` (render `AGENT` badge when `client_types.includes('agent')` + minimal filter pill `All` / `Grid` / `AI Agent`).
2. **`ResultsTable.astro:93`** reads **`results-index.json`** built from `site_data.json`:
   - Modify: `scripts/build_site_data.py` (export `verification_tier`, `ai_model`, `ai_harness` on problem rows from active `solutions`).
   - Modify: `site/src/pages/results-index.json.ts:37-60` (explicitly forward `verification_tier`, `ai_model`, `ai_harness` so they aren't silently dropped!).
   - Modify: `site/src/components/ResultsTable.astro` (compact `exact-rational`/`strict-mp60` badge matching Blueprint Lab palette `BaseLayout.astro:43-57`).

- [ ] **Step 1: Add/update unit tests** in `site/tests/` for `LeaderboardTable` / `api.ts` `'agent'` client type + `results-index.json` field forwarding.
- [ ] **Step 2: Apply minimal edits** across the 5 files above.
- [ ] **Step 3: Run `npm test --prefix site && npm run build --prefix site`** — Expected: PASS.
- [ ] **Step 4: Commit**

```bash
git add scripts/build_site_data.py site/src/lib/api.ts site/src/pages/results-index.json.ts site/src/components/LeaderboardTable.astro site/src/components/ResultsTable.astro site/tests/
git commit -m "feat(site): surface agent badge, filter pill, and verification_tier on tables"
```

---

## Known Data Integrity & Runtime Verification Tasks (Operator-Run, Dry-Run First)

1. **47 unbacked `CIRCLE_in_8` inversions:** Run **on a copy first** (note: **NO `--dry-run` flag exists** — omitting `--apply` runs read-only dry-run!):
   ```bash
   cp shape_packing.db /tmp/sp_check.db
   python3 scripts/fix_circle_in_8_inversions.py --db /tmp/sp_check.db
   # Only after reviewing output & user approval (OD-4):
   python3 scripts/fix_circle_in_8_inversions.py --db <live_db_path> --apply
   ```
   Verify `tighter_than_ref` drops from `152` raw to `105` real (`0` anomalies).
2. **`workers` drift audit:** Document the `123,000` attempt delta (`81,625,000` vs `81,502,000`) and `6` record delta (`6,694` vs `6,700`) in `docs/06_project_history.md` (do not rewrite historical counts).
3. **Live Azure `WAL` mount check:** Local `shape_packing.db` header bytes 18–19 are **`(2, 2)` (`WAL` mode)** with `shape_packing.db-{wal,shm}` on disk. Confirm whether Azure `SHAPE_PACKING_DB_PATH` sits on `/home/data/` (**Azure Files SMB/CIFS**, where WAL `-shm` mmap locking can corrupt across remounts!). If SMB-backed, evaluate switching production to `PRAGMA journal_mode = DELETE;` + `busy_timeout = 5000` (safe for single-worker low-write workloads).

---

# Phase 2: Trigger-Gated Blueprint (Agent Leases & Graveyard)

> **Do NOT build until triggered:** Trigger when `> 5` active external agents routinely collide on the same targets OR git PR `notes/<family>.md` hits merge contention. Expand this blueprint into full TDD `/writing-plans` code before executing!

## A. Exclusive Agent Leases (`lease_kind='agent'` + `claim_target`)

- **Migration:** `ALTER TABLE active_leases ADD COLUMN lease_kind TEXT NOT NULL DEFAULT 'worker';`
- **Scoping fixes (mandatory so worker & agent leases never bleed!):**
  - `scheduler.py:155,190,209,242`: scope `assign_work()` active count & `LEFT JOIN` to `lease_kind = 'worker'` (while keeping `MAX_ACTIVE_LEASES_PER_WORKER = 4`).
  - `app.py:368` (`deregister`): delete `WHERE worker_id = ? AND lease_kind = 'worker'` (don't accidentally wipe a worker's active agent claim!).
- **New `claim_agent_lease()` contract (`scheduler.py`):**
  - Signature: `claim_agent_lease(conn, worker_id, client_ip_hash, problem_id=None, family_filter=None, tier_filter=None, lease_seconds=1800) -> Dict[str, Any]`
  - Clamps `lease_seconds` to `[300, 3600]`, enforces `MAX_ACTIVE_LEASES_PER_AGENT = 2`, **`MAX_AGENT_LEASES_PER_IP = 4`** (Sybil defense!), `MAX_GLOBAL_AGENT_LEASES = 100`.
  - Stores `expires_at` using UTC `strftime("%Y-%m-%d %H:%M:%S")` (matching `scheduler.py:292` so `expires_at > CURRENT_TIMESTAMP` compares correctly!).
  - Returns `{"status": "claimed", "lease": {"work_id", "problem", "inner_token", "container_token", "n", "target_s", "expires_at", "lease_seconds"}}` OR `{"status": "conflict"|"limit_reached"|"not_found"|"closed"|"empty", "reason": str}` (NO shared-lease fallback!).
- **MCP tool #7:** `claim_target(worker_id, problem_id=None, family=None, tier=None, lease_seconds=1800)` (maps `family` → `family_filter`, `tier` → `tier_filter`; Bearer auth; kill switch `SHAPE_PACKING_AGENT_CLAIMS_ENABLED`).

## B. Structured Graveyard (`graveyard_entries` + `log_graveyard_attempt`)

- **Hardened schema:**
  ```sql
  CREATE TABLE IF NOT EXISTS graveyard_entries (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      scope_type TEXT NOT NULL CHECK (scope_type IN ('problem', 'family')),
      scope_id TEXT NOT NULL CHECK (length(scope_id) BETWEEN 1 AND 80),
      status TEXT NOT NULL CHECK (status IN ('dead_end', 'plateaued', 'superseded')),
      approach_name TEXT NOT NULL CHECK (length(approach_name) BETWEEN 1 AND 100),
      summary TEXT NOT NULL CHECK (length(summary) BETWEEN 1 AND 400),
      evidence_s REAL CHECK (evidence_s IS NULL OR (evidence_s > 0 AND evidence_s < 1e999)),
      attempt_count INTEGER CHECK (attempt_count IS NULL OR (attempt_count >= 0 AND attempt_count <= 1000000000)),
      worker_id TEXT NOT NULL REFERENCES workers(id),
      ai_model TEXT CHECK (ai_model IS NULL OR length(ai_model) <= 80),
      ai_harness TEXT CHECK (ai_harness IS NULL OR length(ai_harness) <= 80),
      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
      UNIQUE (worker_id, scope_type, scope_id, approach_name) -- prevents canonical-name squatting!
  );
  ```
- **Defenses:** Validate `scope_id` exists in `problems` (for `'problem'`) or active catalog family slugs (for `'family'`); **shared transport-layer** rate limits (`5/min worker`, **`10/hr IP`** so Sybil registrations can't wipe the table!); cap `50` rows per `worker_id` and `5,000` rows total (evicting oldest `superseded` rows first, then oldest rows from top-volume `worker_id` — NOT blind FIFO!); sanitize all text with `sanitize_untrusted_text()`; return `untrusted: true` on every read; kill switch `SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED`.
- **Optional Phase 2 credit columns** (only if community requests them, explicitly labeled self-reported): `discoverer_credit` (`<= 80`), `refiner_credit` (`<= 80`), `verifier_version` (`<= 40`).
- **MCP tool #8:** `log_graveyard_attempt(...)` — total MCP surface **8 tools, `<= 2,500 tokens` (`<= 10,000` bytes)**!

---

# Database Growth and `50.0 MiB` Sync Mitigation

**Measured baseline:** `shape_packing.db` = **`32,161,792 B` (`30.7 MiB` / `32.2 MB`)**; `.github/workflows/sync-azure-db.yml:26` hard limit = **`52,428,800 B` (`50.0 MiB` / `52.4 MB`)**; headroom = **`19.3 MiB` (`20.3 MB`)**. `solutions.coordinates_json` = **`22,261,833 B` (`21.23 MiB` / `22.26 MB`)**; `2,075` superseded rows = **`7,571,243 B` (`7.22 MiB` / `7.57 MB`)**.

| Threshold | Action | Effort |
|---|---|---|
| **Now (`30.7 MiB`)** | Phase 0 adds `40.0 MiB` (`41,943,040 B`) warning annotation in `sync-azure-db.yml`. Avoid committing large blobs into SQLite. | Done in Phase 0 |
| **At `40.0 MiB` (or earlier to stop daily binary git bloat!)** | Add **chunked streaming gzip** (`zlib.compressobj`, 64 KiB chunks — never buffer 40 MiB in RAM!) on `/api/v1/export/db?compress=1` (`~8–12 MiB` `.db.gz`), update `sync-azure-db.yml` to decompress before `integrity_check`. **Recommended:** publish nightly snapshots to a rolling GitHub Release asset instead of committing binary `shape_packing.db` to `main` daily. **Never truncate coordinate precision.** | 2–4 hours |
| **Alternative if git-only preferred** | Archive superseded `is_current_record = 0` coordinate blobs (`7.22 MiB` today) to a release asset, retaining metadata rows in SQLite. | 2 hours |
