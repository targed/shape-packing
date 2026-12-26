# Testing, Benchmarks, Observability & Rollout Runbook

Operational gatebook ensuring every phase ships with measured numbers, reproducible tests, monitoring, and fast rollback.

---

## 1. Pre-Launch Benchmark Protocol (Measure Before Enabling Traffic)

| Metric | Target / Gate Threshold | Exact Command / Method | Action If Exceeded |
|---|---|---|---|
| **Idle RSS (no MCP, `requirements-server.txt`)** | Baseline (`<= 90 MiB`) | `python3 -c "import resource; from src.shape_packing.server.app import create_app; create_app('/tmp/b.db', auto_seed=False); print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 'MiB')"` | Profile imports; drop unused heavy packages |
| **Idle RSS (with `/mcp`)** | **`<= 250 MiB`** (of `1,024 MiB` F1) | Same command with `SHAPE_PACKING_MCP_ENABLED=1` | Evaluate B1 (~\$13/mo) or OCI Always Free upgrade |
| **`verify_exact` latency (`N=10, 30, 60, 100`, pre- vs post-AABB cache)** | Record p50/p95/max for `{4, DOMINO, L, CIRCLE, 5, 10, RHOMBUS}` (`run_rational=False` AND `True`) | Run benchmark script against real `shape_packing.db` records (pre-cache `100_L_in_8` baseline: **`657 ms mp60 + 1,434 ms rat = 2.09 s`**!) | Keep public `verify_packing` `f64`-only (`strict_exact` max `N=40`) and server commits `run_rational=False` |
| **MCP `tools/list` size** | **`<= 2,000 tokens`** (`<= 8,000` chars, P1: 6 tools) / **`<= 2,500 tokens`** (`<= 10,000` chars, P2: 8 tools) | Serialize `tools/list` JSON and assert `len(text)` | Trim verbose descriptions / optional fields |
| **Azure `WAL` mount check** | Confirm journal mode safety | Check live `SHAPE_PACKING_DB_PATH` filesystem (`df -T` via Kudu/SSH) | If Azure Files SMB/CIFS, evaluate `DELETE` journal mode (`busy_timeout=5000`) |
| **SQLite query plans** | No full scan on hot uncached paths | `EXPLAIN QUERY PLAN` on `open-problems`, `resolve_worker_id_by_secret`, (P2) `claim_agent_lease` & `graveyard` | Add covering index |
| **DB file size** | **`< 40.0 MiB`** warning / **`50.0 MiB`** (`52,428,800 B`, `sync-azure-db.yml:26`) hard limit! | `stat -c%s shape_packing.db` (nightly CI check) | Trigger streaming `.db.gz` or rolling Release asset ([Doc 06](06_phase1_api_leases_auth_and_graveyard.md#database-growth-and-500-mib-sync-mitigation)) |

---

## 2. 9-Layer Test Matrix

| Layer | Suite / File | Phase | Automated in CI? |
|---|---|---|---|
| **1. Adversarial Geometry, `mp_pi`, DoS & Alias Fuzz** | `tests/test_verify_exact_adversarial.py` (`mp_pi` precision, `PARALLELOGRAM` area, 14 aliases, `N=0`, `1e6`-gon, `Overflow`, `1e-5000` `Fraction`, `verify_rational` guards, `ROUND_UP`/`ROUND_DOWN`, `L` normal, 32-gon square bypass, `bool`, tolerance forwarding, `farkas_polish --polish-only`) | Phase 0 | Yes (`pytest`) |
| **2. Existing Record Regression Audit** | `python3 scripts/verify_exact.py --audit-db shape_packing.db --only-records` (expect `invalid: 0` across 105+ records) | Phase 0+ | Yes |
| **3. PR Auto-Verification (JSON Only)** | `.github/workflows/verify-submissions.yml` (runs `verify_exact.py` on changed `submissions/**/*.json`, never executes PR Python!) | Phase 0 | Yes (`pull_request`) |
| **4. Discovery & Supply-Chain Hygiene** | `tests/test_agent_discovery_files.py` (scans ALL discovery/skill Markdown files for unpinned installs/`curl\|sh`/`n=34`, checks ALL repo-relative paths incl. `packer_rs`/`site`/`templates`) | Phase 0 | Yes |
| **5. Server Security & Residual `SEC-05..10`** | `tests/test_server_hardening_phase0.py` + `tests/test_security_api.py` + `tests/test_server_database.py` + `tests/test_server_scheduler.py` + `tests/test_community_submissions.py` (incl. `cwd=tmp_path` loader test & `problem_cache` isolation) | Phase 0–1 | Yes |
| **6. Phase 1 Service, `revoked_at` & Site Badges** | `tests/test_server_service_phase1.py` + `npm test --prefix site && npm run build --prefix site` | Phase 1 | Yes |
| **7. MCP Transport, Security & Concurrency** | `tests/test_mcp_server.py` (exact `/mcp` `200`, Azure `Host` `200` not `421`, Origin `403`, non-POST/OPTIONS `405`, dup headers `400`, batch `400`, gzip/non-JSON `415`, `64 KiB` `413`, header-only auth, concurrent 2-client isolation, `tools/list` size) + **MCP Inspector** | Phase 1 | Pytest in CI; Inspector at Gate 1 |
| **8. Phase 2 Templates & 8-Agent Simulation** | `tests/test_contact_graph_and_templates.py` + `scripts/simulate_agent_swarm.py --agents 8` | Phase 2 | Templates in CI; sim at Gate 2 |
| **9. Lean 4 Red-Team Anti-Cheat Suite** | `shape-packing-lean/tests/redteam/01..11*.lean` (incl. `#eval`, `@[init]`, `s!"{by exact sorry}"`, `lakefile.lean`) + `lean4checker` | Phase 3 (independent after Gate 0) | Yes (separate repo) |

---

## 3. Minimal Observability

Emit **one structured JSON log line per `/mcp` tool call** (**never log `Authorization`, `worker_secret`, or raw coordinates**):

```json
{
  "event": "mcp_tool_call",
  "tool": "verify_packing",
  "worker_id": null,
  "client_ip_hash": "a1b2c3d4",
  "problem": "30_DOMINO_in_5",
  "strict_exact": false,
  "status": "ok",
  "verification_tier": "float-sat",
  "duration_ms": 4.2,
  "hourly_cpu_used_s": 0.0
}
```

- Salt `client_ip` with an ephemeral startup random value (`sha256[:8]`) to detect loops without logging raw IPs.
- Nightly DB size check in `.github/workflows/sync-azure-db.yml`:
  ```bash
  DB_BYTES=$(stat -c%s shape_packing.db)
  echo "shape_packing.db size: ${DB_BYTES} bytes"
  if [ "$DB_BYTES" -gt 41943040 ]; then
    echo "::warning::shape_packing.db exceeds 40.0 MiB (50.0 MiB sync-azure-db limit approaching)!"
  fi
  ```

---

## 4. Stage-Gated Rollout & Rollback Plan

| Stage | Exit Gate (Must Pass All) | Rollback Procedure (< 2 Minutes) |
|---|---|---|
| **Phase 0** ([Doc 03](03_phase0_verifier_and_security_hardening.md) + [Doc 04](04_phase0_discovery_and_agent_skills.md)) | Gate 0: `pytest`, `cargo test`, `npm test && npm run build`, `verify-submissions.yml`, `verify_exact --only-records` = `invalid: 0`, post-AABB latency recorded, `llms.txt`/`join.txt`/`robots.txt` live, 15-min `mcp` v2 spike done. | `git revert` commit(s) and redeploy (zero DB schema change!). |
| **Phase 1** ([Doc 06 P1](06_phase1_api_leases_auth_and_graveyard.md#phase-1-minimal-implementation-plan) + [Doc 05](05_phase1_mcp_server_design_and_plan.md)) | Gate 1: RSS `<= 250 MiB`, `tools/list <= 2,000 tokens`, Azure `WAL` mount checked, MCP Inspector clean, live smoke test (`Host` `200`, `Origin` `403`, `GET` `405`, auth required, concurrent isolation, `/api/v1/*` intact), `shape_packing.db < 40.0 MiB` (or streaming gzip active). **Only then** add `/mcp` to `llms.txt`/`join.txt`! | Set `SHAPE_PACKING_MCP_ENABLED=0` in Azure settings & restart. **Important rollback caveat:** If any compromised key was revoked via `revoked_at`, confirm its `secret_hash` was **also set to `NULL`** (`UPDATE workers SET revoked_at=..., secret_hash=NULL`) so older code (which ignores `revoked_at`) cannot re-enable the token! |
| **Phase 2** *(trigger-gated)* ([Doc 06 P2](06_phase1_api_leases_auth_and_graveyard.md#phase-2-trigger-gated-blueprint-agent-leases--graveyard) + [Doc 07](07_phase2_solver_templates_and_multi_agent_roles.md)) | Gate 2: `simulate_agent_swarm.py --agents 8` green (`duplicate_claims: 0`, `invalid_accepted: 0`, `graveyard_roundtrip: true`); `tools/list <= 2,500 tokens`. | Set `SHAPE_PACKING_AGENT_CLAIMS_ENABLED=0` and/or `SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED=0`; revert template PRs. |
| **Phase 3** *(independent anytime after Gate 0!)* ([Doc 08](08_phase3_lean4_formalization_plan.md)) | Gate 3: 11/11 red-team cheat PRs rejected by `shape-packing-lean` CI; 20 Tier-1 records + 5+ Tier-2 proofs green under `lean4checker` + axiom whitelist. | Separate repo — archive/disable badge sync without touching `shape-packing`. |
