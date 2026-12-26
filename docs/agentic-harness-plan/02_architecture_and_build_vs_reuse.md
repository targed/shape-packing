# System Architecture & Build-vs-Reuse Analysis

This document locks the target architecture, evaluates three competing approaches, documents module boundaries, and models the Azure App Service Free F1 resource envelope using **measured** latencies and payload sizes.

---

## 1. Core Architectural Principle: Local Compute, Thin Remote Authority

```mermaid
flowchart LR
    subgraph Static["GitHub Pages (Zero Cost Static)"]
        LLMS["/llms.txt + /join.txt + /robots.txt"]
        SITE["Astro Dashboard + /submit + /contribute (WASM)"]
        DATA["Static JSON (results-index, submit-catalog)"]
    end

    subgraph AgentEnv["Contributor Local Machine (Heavy Compute)"]
        AGENT["Coding Agent (Claude Code, Codex, Cursor, OpenCode, Local LLM)"]
        SKILL["AGENTS.md + skills/*/SKILL.md (Frozen Local Instructions)"]
        SOLVER["Evolved Solver / OpenEvolve / Farkas NLP / packer_rs"]
        VER_LOC["python3 scripts/verify_exact.py (Zero-Dep, 59-2,090 ms)"]
    end

    subgraph Repo["GitHub Repo (targed/shape-packing)"]
        PR["submissions/<handle>_<prob>/SUBMISSION.md"]
        PRCI["verify-submissions.yml (Auto-Verify JSON Only)"]
        NOTES["notes/<family>.md (Curated Graveyard Mirror)"]
        CI["GitHub Actions (sync-azure-db, deploy-astro, main_shape-packing)"]
    end

    subgraph Azure["Azure App Service (Thin Stateless Coordinator)"]
        MCP["POST /mcp (mcp v2 MCPServer, stateless_http=True)"]
        REST["Existing /api/v1/* + /open-problems + /targets/{id}"]
        AUTH["Bearer worker_secret (SHA-256, revoked_at) + Origin + Host + Rate Limits"]
        VER_SRV["Fast f64 SAT -> strict-mp60 (run_rational=False, records only)"]
        DB[("SQLite shape_packing.db (< 40 MiB target)")]
    end

    subgraph LeanRepo["Separate Repo: targed/shape-packing-lean (Phase 3)"]
        SPEC["Frozen Spec/ + Targets (Human-Owned, CODEOWNERS)"]
        LSP["lean-lsp-mcp (Local Agent Proving)"]
        LCI["Sandboxed Anti-Cheat CI (lean4checker + Lexer Scan)"]
    end

    LLMS --> AGENT
    SKILL --> AGENT
    AGENT --> SOLVER --> VER_LOC
    VER_LOC -->|"PR Path (zero server auth)"| PR --> PRCI
    VER_LOC -->|"API/MCP Path (Bearer secret)"| MCP
    AGENT <-->|"JSON-only typed data (NO remote prompt prose)"| MCP
    AGENT <--> REST
    MCP --> AUTH --> VER_SRV --> DB
    REST --> AUTH
    DB -->|"Daily /api/v1/export/db (< 50 MiB)"| CI --> DATA
    PR --> NOTES
    DB -.->|"Phase 3: Export 20 exact-rational records"| SPEC
    LSP --> SPEC --> LCI
```

**Three invariants that never change across phases:**
1. **No remote prompt prose:** At runtime, `/mcp` and `/api/v1/*` return **typed structured data only**. Agent methodology lives locally in versioned `SKILL.md` / `AGENTS.md` / `join.txt` (`tokens-for-good` frozen-local-instruction pattern). Every user-contributed text field (`worker_username`, `source_note`, `source_url`, `ai_model`, `ai_harness`, and Phase 2 `graveyard` notes) is explicitly marked untrusted and Unicode-sanitized.
2. **No remote optimization:** Azure never runs L-BFGS/SLSQP/evolutionary loops. It serves specs, verifies candidate improvements (`f64` fast-fail → `strict-mp60`, `run_rational=False`), and commits winning records.
3. **One authoritative verifier definition:** `scripts/verify_exact.py` (`strict-mp60` + `exact-rational`) is the canonical truth for local agent checks, PR CI (`verify-submissions.yml`), and Azure record acceptance (`run_rational=False` for CPU safety).

---

## 2. Three Brainstormed Approaches Compared

| Criterion | Approach A: Zero-MCP (PRs + `verify-submissions.yml` + `SKILL.md` + `llms.txt`) | **Approach B (RECOMMENDED): Lean Embedded `mcp` v2 + Local `verify_exact.py` + Separate Lean Repo** | Approach C: Separate Node.js (`tokens-for-good`) or Rust `rmcp` Server + APIM + OAuth 2.1 |
|---|---|---|---|
| **Extra hosting cost** | \$0 | **\$0** (mounts inside existing FastAPI on Azure) | \$15–\$100+/mo (extra App Service / Functions / APIM) |
| **New runtime/language** | None | **1 Python package (`mcp` v2)** | Node.js runtime or Rust async HTTP server duplicating SQLite/catalog/verifier |
| **Agent UX** | Strong for terminal coding agents; weak for live queue/telemetry | **Strong for both** terminal coding agents (local speed + `SKILL.md`) AND live MCP clients | Strong, same capability as B with 3× moving parts |
| **Duplicate-work prevention** | Manual PR check | `notes/<family>.md` first (Phase 0–1), exclusive DB leases in **Phase 2** (trigger-gated) | Requires IPC/HTTP proxy back to FastAPI DB |
| **Failure blast radius** | Minimal | **Low** (kill switch `SHAPE_PACKING_MCP_ENABLED=0`; REST routes untouched) | High (distributed auth, CORS, drift across two codebases) |
| **Verdict** | **Ship this as Phase 0 first** (100% reused in B!) | **Adopt** | Reject (violates `/ponytail`) |

---

## 3. MCP Integration / SDK Decision Matrix

| Option | Protocol Currency | Extra Cost | Fits Existing FastAPI + Free F1? | Decision |
|---|---|---|---|---|
| **Official `mcp` Python SDK v2 (`MCPServer`)** | `2026-07-28` + `2025-11-25` | \$0 | **YES** — mounts at exact `/mcp` route with `stateless_http=True`, `json_response=True`, and `TransportSecuritySettings` | **SELECT** |
| `fastmcp` 4 (built on `mcp` v2) | `2026-07-28` + `2025-11-25` | \$0 | Yes, but pulls extra middleware/OAuth/Tasks/proxy deps we don't need yet | Defer |
| `rmcp` v3 (Rust) | `2026-07-28` + `2025-11-25` | \$0 or extra container | **NO** — `packer_rs` has no SQLite, catalog, scheduler, or `verify_exact.py` logic | Reject |
| Azure App Service Built-in MCP (Preview) | Tools-only Streamable HTTP | **Requires Basic+ (\$13+/mo)** | **NO** — requires OpenAPI 3.0.x (we emit 3.1.0, disabled in prod), 15 KB upload limit, no Resources/Apps/Tasks, enum bug | Reject |
| FastAPI OpenAPI-to-MCP auto-wrapper | Varies | \$0 | **NO** — dumps CRUD routes (incl. `/export/db`, `/workers/register` hazards!), inflates token cost, loses safety hints, historical header-forwarding CVEs | Reject |

---

## 4. Deep-Module Boundaries (Design for Isolation)

| Module | Single Responsibility | Public Interface (Clean Seam) | Depends On |
|---|---|---|---|
| `scripts/verify_exact.py` (hardened) | Zero-dep dual exact verifier (`strict-mp60` + `exact-rational`), with `run_rational` switch + AABB/normal cache | `verify_exact_payload(data, tol, *, require_final_metric=False, run_rational=True) -> ExactVerifyResult` (loaded in server via `importlib.util.spec_from_file_location`) | Python stdlib only |
| `src/shape_packing/ranker.py` *(small extract)* | Single lower-bound / gap-ratio formula | `compute_lower_bound_and_gap(inner, container, n, best_value, single_best=None, prev_proved_best=None) -> tuple[float, float, float]` *(extracted from `ranker.py:134-151`)* | `catalog.py`, `geometry.py` |
| `src/shape_packing/server/service.py` *(new, thin)* | Shared domain operations called by **both** REST routes and `/mcp` tools (no transport rate limiters inside!) | `query_open_targets`, `query_families`, `get_problem_spec_payload`, `get_recent_activity_payload`, `verify_candidate_payload`, `submit_candidate_payload`, `format_spec_markdown` | `database.py`, `catalog.py`, `ranker.py`, `solution_tools.py`, `verify_exact` loader |
| `src/shape_packing/server/mcp_server.py` *(new)* | Thin MCP `2026-07-28` adapter wrapping `service.py` into 6 curated tools + 1 resource + `McpGuardMiddleware` + `TransportSecuritySettings` | `build_mcp_app(...) -> tuple[MCPServer, ASGIApp]` | `mcp` v2 SDK, `service.py`, `security.py` |
| `src/shape_packing/server/app.py` *(minimal edit)* | FastAPI factory, lazy-once `_bootstrap_db()` + `lifespan` `session_manager.run()`, shared `Semaphore(1)` and limiters, exact `/mcp` route | `create_app(db_path, auto_seed, enable_mcp=...) -> FastAPI` | `service.py`, `mcp_server.py`, `security.py` |
| `requirements-server.txt` *(new)* | Lean production deps for Azure Free F1 (no `pytest`/`hypothesis`/`pystray`!) | Installed by `.github/workflows/main_shape-packing.yml` | — |
| `.github/workflows/verify-submissions.yml` *(new)* | Zero-auth PR auto-verification of changed `submissions/**/*.json` | GitHub Actions `pull_request` (`permissions: contents: read`) | `scripts/verify_exact.py` only |
| `site/public/{llms.txt,join.txt,robots.txt}` | Static coding-agent discovery & safe bootstrap | Static HTTPS GETs on GitHub Pages | Zero runtime deps |
| `AGENTS.md` + `skills/*/SKILL.md` | Frozen local agent instructions | Local Markdown reads | `verify_exact.py`, `/mcp` or PRs |
| `templates/farkas_nlp/farkas_polish.py` | Zero-dep Decimal uniform scaling polisher (`--polish-only` in Phase 0!) + optional SciPy Farkas NLP guide (Phase 2) | `python3 templates/farkas_nlp/farkas_polish.py --polish-only sol.json` | `verify_exact.py` (stdlib) |
| `targed/shape-packing-lean/` *(Phase 3 repo)* | Frozen `Spec/`, `Targets`, Tier 1–2 proofs, sandboxed `lean4checker` CI | `lake build` + `lean4checker` + `verify_lean_submission.py` | Pinned Lean 4 + Mathlib |

> **Why `importlib.util.spec_from_file_location` instead of `import scripts.verify_exact`?** `scripts/__init__.py` does not exist and `pyproject.toml:31-32` packages only `where = ["src"]`. Anchoring at `Path(__file__).resolve().parents[3] / "scripts" / "verify_exact.py"` works under any `cwd`, editable install, and Azure Oryx app root while keeping `scripts/verify_exact.py` a standalone zero-dependency CLI. *(Verify `cwd=tmp_path` in Phase 0 tests.)*

---

## 5. Build-vs-Reuse Summary

| Layer | Reuse Directly | Thin Custom Glue |
|---|---|---|
| Discovery | Open Challenge List (`PROBLEM.md` already live!), `llms.txt` format | `site/public/llms.txt`, `join.txt`, `robots.txt` |
| PR Verification | `scripts/verify_exact.py` | `.github/workflows/verify-submissions.yml` |
| Security Pattern | `tokens-for-good` frozen local instructions + OCL untrusted-data framing | `AGENTS.md`, `skills/*/SKILL.md` |
| MCP Transport | Official `mcp` Python SDK v2 (`MCPServer`, `stateless_http=True`) | `mcp_server.py` + `McpGuardMiddleware` + `TransportSecuritySettings` |
| Verifier & Polish | Existing `scripts/verify_exact.py` + `solution_tools.py` | Bugfixes + AABB/normal cache + `run_rational` switch + `farkas_polish.py --polish-only` |
| Evolutionary Search *(P2)* | `OpenEvolve` / `ShinkaEvolve` (optional local install) | Sandboxed evaluator calling `verify_exact.py` |
| Swarm Memory *(P2)* | `notes/README.md` (P0–P1) → `graveyard_entries` (P2 trigger-gated) | Validated scope, per-IP rate cap, non-squattable dedup |
| Lean 4 Tooling *(P3)* | `lean-lsp-mcp`, Lean Blueprint, `lean4checker` | Non-vacuous `Spec/`, `Targets`, `export_lean_cert.py`, 11 red-team cheat tests |

---

## 6. Azure Free F1 Resource Budget Model (Measured Reality)

Azure App Service Free F1 limits (documented in `docs/security/shape-packing-threat-model.md`): **60 CPU-min/day (= 3,600 CPU-s/day)**, **1 GB RAM**, **1 GB disk**, no custom-domain TLS, idle sleep resets **all in-memory rate-limit/CPU-budget buckets**.

### 6.1 Memory (RAM) Budget
| Component | Estimated RSS | Basis |
|---|---|---|
| Existing FastAPI + NumPy (minus `pytest`/`hypothesis`/`pystray` via `requirements-server.txt`!) | `~70–89 MB` | Measured `88.9 MB` in `2026-11-27-coordinator-hosting-research.md` (before trimming `requirements.txt`) |
| `mcp` v2 SDK + deps | `+25–50 MB` *(measure at Gate 0 spike!)* | Pure Python |
| `verify_exact.py` peak (1 concurrent `N=100` check, `run_rational=False`) | `+5–15 MB` *(measure at Gate 0!)* | Stdlib `Decimal` |
| SQLite online backup (`conn.backup()` streaming 64 KB chunks) | `+10–20 MB` transient | `app.py:1182` |
| **Projected steady-state total** | **`~110–175 MiB` of `1,024 MiB`** | **Single uvicorn worker mandatory!** |

### 6.2 CPU-Minute Budget (3,600 CPU-s/day!)
Measured `verify_exact.py` latencies **on a fast dev CPU** *before* Doc 03's AABB/normal caching (throttled Azure Free F1 vCPU may be **2–5× slower**!):
- `30_DOMINO_in_5`: `59 ms`
- `22_CIRCLE_in_6`: `340 ms`
- `96_7_in_9`: `241 ms mp60` + `807 ms rat` (`1.05 s`)
- `99_10_in_10`: `385 ms mp60` + `1,164 ms rat` (`1.55 s`)
- `100_L_in_5`: `733 ms mp60` + `886 ms rat` (`1.62 s`)
- `100_L_in_8`: `657 ms mp60` + `1,434 ms rat` (`2.09 s`)

**Why public `verify_packing` MUST default to `f64`-only (reversing v1 draft!):** Allowing public `strict-mp60` at `N=100` across cold-start bucket resets lets an attacker burn 60 CPU-min/day in hundreds of calls. Therefore:

| Operation | Est. CPU / Call | Rate Limit (**stacked** IP + key!) | Worst-Case Impact |
|---|---|---|---|
| `list_open_targets`, `list_problem_families`, `get_problem_spec`, `get_recent_activity` | `< 5 ms` (cached) | `60/min IP` | Negligible |
| `verify_packing` (public) | `1–5 ms` (`f64` fast-fail only; optional `strict_exact=True` **strictly `N <= 40`**!) | **`6/min IP (burst 2)` ALWAYS enforced** (never bypassed by auth key!) + shared `Semaphore(1)` + `600 CPU-s/hr` cap | Safe even under cold-start resets; `N > 40` points to local `verify_exact.py` |
| `submit_packing` / `POST /api/v1/solutions` (**shared** limiters!) | `2 ms` pre-SAT reject; `mp60` (`run_rational=False`) **only** on real record/backfill | **`10/min key (burst 5)` + `60/min IP (burst 15)`** (reusing `solution_worker_limiter` & `solution_ip_limiter`!) + shared `Semaphore(1)` | Minimal (only genuine records execute `strict-mp60`) |

### 6.3 Disk, `WAL` Mount Hazard & `50.0 MiB` Sync Ceiling
- Live `shape_packing.db`: **`32,161,792 B` (`30.7 MiB` / `32.2 MB`)**.
- `sync-azure-db.yml:26` hard limit: **`52,428,800 B` (`50.0 MiB` / `52.4 MB`)** → headroom **`19.3 MiB` (`20.3 MB`)**.
- `solutions.coordinates_json` = **`22,261,833 B` (`21.23 MiB` / `22.26 MB`)**; `2,075` superseded `is_current_record = 0` rows = **`7,571,243 B` (`7.22 MiB` / `7.57 MB`)**.
- **Critical ops check:** Confirm whether Azure `SHAPE_PACKING_DB_PATH` sits on `/home/data/` (Azure Files SMB/CIFS), where SQLite `WAL` `-shm` mmap locking is unsafe across remounts; if SMB-backed, evaluate switching to `DELETE` journal mode (`busy_timeout=5000`, single worker).
- Full mitigation plan (warning at `40.0 MiB`, streaming `zlib.compressobj` `.db.gz` or rolling GitHub Release asset): [Doc 06](06_phase1_api_leases_auth_and_graveyard.md#database-growth-and-500-mib-sync-mitigation).
