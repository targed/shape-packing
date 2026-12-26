# Agentic Shape Packing Research Harness — Master Plan & Feasibility Verdict

> **Status:** Planning only (no implementation started).  
> **Revision:** v2 — incorporates all findings from 3 independent critic reviews (Architecture/Ponytail, Security/Math Red-Team, Consistency/QA).  
> **Baseline Commit:** `847b447ba` (`chore(db): sync live coordinator snapshot`, 2026-12-26).  
> **Skills Applied:** `/brainstorming` (Architectural path), `/research` (primary-source repo + literature audit), `/writing-plans` (TDD task specs with exact paths/signatures), `/ponytail` (minimum complete architecture).  
> **Primary Inputs Evaluated:**
> - Google Doc 1: *Shape Packing MCP Server Feasibility* (`1gzbx0rAtQmGOvL8D7QS7cy1ikud7gVLGe2RtGaQwd1Q`)
> - Google Doc 2: *Agentic Shape Packing Research Harness* (`1YU20rya5MfDRY8XcU3PGsaKM9-u1_7CBbmB4N6Mke3A`)

---

## 1. Executive Feasibility Verdict

**VERDICT: FEASIBLE — proceed to phased execution with the four guardrails below.**

This project is not starting from zero. Both input Google Docs could not reach `targed/shape-packing` or the live Azure API. Our primary-source repository and database audit proved that **core pieces are already live and attracting autonomous AI agents today**:

- `PROBLEM.md` (`spec: problem.md/v1`), `scripts/verify_exact.py` (zero-dependency 60-digit `Decimal` + exact `Fraction` dual verifier), `notes/README.md`, `submissions/TEMPLATE/SUBMISSION.md`, and an active Open Challenge List listing (`targed-shape-packing-9540c1baf8daa134`) **already exist**.
- **Four external PR submissions** (including PR #6 `submissions/yevmarusenko_75_RHOMBUS_in_6/` merged 2026-12-26) and live coordinator credits (`zcqsaz-Codex`: **913** records, `QuantAlgo`: **214**, `lyjlcbhtq`: **112**, `yevmarusenko`: **5**, `xgbtxy`: **1**) confirm real external and agentic demand already exists.
- **Most `SEC-01`–`SEC-10` hardening items are already landed** in `src/shape_packing/server/` and `site/` (bearer `worker_secret` auth, fail-closed `/api/v1/export/db`, body size caps, rate limits, DOM XSS fix, strict `?coordinator=` origin allowlist, CSP header).
- Running `python3 scripts/verify_exact.py --audit-db shape_packing.db --only-records` empirically returned **`102 exact-rational / 3 strict-mp60 / 0 invalid`** across all **105** real record-beating solutions (excluding the 47 unbacked `CIRCLE_in_8` metric-inversion anomalies) in **< 10 seconds**.

### Four Mandatory Guardrails (Go / No-Go Conditions)

| # | Guardrail | Why It Is Mandatory | Enforced In |
|---|---|---|---|
| **G1** | **Agents evolve solvers/formulations and verify locally — never guess `(x, y, θ)` over MCP or burn Azure CPU searching.** | LLMs remain weak at direct metric spatial geometry; Azure App Service Free F1 caps compute at **60 CPU-min/day** and **1 GB RAM**. Public `verify_packing` runs **`f64`-only** (or `strict-mp60` only when `N <= 40` under a shared `Semaphore(1)` + hourly CPU cap). | [Doc 02](02_architecture_and_build_vs_reuse.md), [Doc 04](04_phase0_discovery_and_agent_skills.md), [Doc 05](05_phase1_mcp_server_design_and_plan.md) |
| **G2** | **Close verifier, security, packaging, and DB-backup-cap gaps BEFORE inviting open agent swarms.** | Live bugs verified empirically: `verify_exact.py` `mp_pi()` precision poisoning (28 digits!), `PARALLELOGRAM` area wrong by `√2/2`, `N=100` takes **1.5–2.1 s** (`mp60` + `rat`), `"CIRC"`/`"0"` bypass exact circle checks to a 32-gon, `L` aliases skip 2-rect decomposition, `proved_optimal`/`trivial` are not rejected on `/api/v1/solutions` or `commit_backfill_solution`, `requirements.txt` installs dev/desktop bloat onto Azure Free F1, and `shape_packing.db` is **30.7 MiB** (`32.2 MB`) against a **50.0 MiB** (`52.4 MB`) `sync-azure-db.yml` cap. | [Doc 03](03_phase0_verifier_and_security_hardening.md), [Doc 06](06_phase1_api_leases_auth_and_graveyard.md), [Doc 09](09_security_threat_model_and_abuse_mitigation.md) |
| **G3** | **Do NOT use Azure App Service Built-in MCP, a separate Node.js `tokens-for-good` server, Azure Functions, or APIM.** | Built-in MCP requires **Basic+** SKU and **OpenAPI 3.0.x** (we run Free F1 + FastAPI OpenAPI 3.1.0 with `/openapi.json` disabled, and it lacks Resources/Apps/Tasks). Embedding `mcp` Python SDK v2 `MCPServer` directly on `/mcp` in existing FastAPI costs **\$0 extra infra**. | [Doc 01](01_context_validation_and_fact_check.md), [Doc 02](02_architecture_and_build_vs_reuse.md), [Doc 05](05_phase1_mcp_server_design_and_plan.md) |
| **G4** | **Isolate Lean 4 formalization in a separate `targed/shape-packing-lean` repository and scope it to Tiers 1–2 first.** | Free rotation triggers `∃ℝ`-completeness (`PMC6394747` proved unit squares in a circle only up to **`n = 3`**, *not* `n = 34` as misstated in Google Doc 2 prose). Separate repo keeps multi-GB `.lake/`/Mathlib caches out of this repo and volunteer clones. | [Doc 01](01_context_validation_and_fact_check.md), [Doc 08](08_phase3_lean4_formalization_plan.md) |

---

## 2. Document Suite Index

| Doc | Title | Status / Format | Key Output |
|---|---|---|---|
| **00** | [Master Plan & Feasibility Verdict](00_README_and_executive_verdict.md) | Overview | Verdict, guardrails, dependency DAG, lean cut list, open decisions |
| **01** | [Context Validation & Primary-Source Fact Check](01_context_validation_and_fact_check.md) | Audit | Line-by-line check of both Google Docs vs repo HEAD, live DB, MCP spec, and peer-reviewed papers |
| **02** | [Architecture & Build-vs-Reuse Analysis](02_architecture_and_build_vs_reuse.md) | Architecture | 3 approaches, SDK decision matrix, component boundaries, Free F1 CPU/RAM/DB budget model |
| **03** | [Phase 0: Verifier, Solver, CI & Security Hardening Plan](03_phase0_verifier_and_security_hardening.md) | Impl Plan (TDD) | Exact fixes for `verify_exact.py` (+ `mp_pi`, AABB/normal cache, `run_rational`), `geometry.py`, `solution_tools.py`, `packer_rs`, `cli.py`, `farkas_polish.py --polish-only`, `verify-submissions.yml`, `requirements-server.txt`, residual `SEC-05..10`, backend `strict-mp60` gate |
| **04** | [Phase 0: Discovery Files, `AGENTS.md` & Agent Skills Plan](04_phase0_discovery_and_agent_skills.md) | Impl Plan (TDD) | `llms.txt`, `join.txt`, `robots.txt`, `AGENTS.md`, `skills/*/SKILL.md`, `CONTRIBUTING.md`, link/supply-chain test |
| **05** | [Phase 1: Embedded MCP Server (`2026-07-28`) Plan](05_phase1_mcp_server_design_and_plan.md) | Impl Plan (TDD) | `mcp` v2 spike, `TransportSecuritySettings`, hardened `McpGuardMiddleware`, exact `POST /mcp` route, 6 Phase-1 tools + 1 resource, `f64`-only public verify, editor configs |
| **06** | [Phase 1 Minimal API + Phase 2 Leases & Graveyard Plan](06_phase1_api_leases_auth_and_graveyard.md) | Impl Plan (P1) + Blueprint (P2) | Phase 1 minimal DB migration + `service.py` + `ranker.py` helper + REST discovery + site data-flow fix; Phase 2 `lease_kind='agent'` + `graveyard_entries` + 50 MiB DB growth plan |
| **07** | [Phase 2: Solver Templates & Multi-Agent Roles Blueprint](07_phase2_solver_templates_and_multi_agent_roles.md) | Blueprint + Tasks | Contact-graph CLI, sandboxed OpenEvolve/ShinkaEvolve template, full Farkas/S-lemma NLP guide, Explorer/Polisher/Critic roles, dry-run swarm test |
| **08** | [Phase 3: Lean 4 Formalization Repo (`shape-packing-lean`) Blueprint](08_phase3_lean4_formalization_plan.md) | Blueprint + Tasks | Non-vacuous frozen `Spec/`, frozen `Targets.json`, rational cert exporter, Tier 1–2 roadmap, `lean-lsp-mcp`, sandboxed anti-cheat CI (`lean4checker`) + 11 red-team tests |
| **09** | [Security, Threat Model & Abuse Mitigation](09_security_threat_model_and_abuse_mitigation.md) | Security | `AG-01`..`AG-16` threat table, prompt-injection & supply-chain defenses, F1 rate-limit budget math, kill switches, incident runbook |
| **10** | [Testing, Benchmarks, Observability & Rollout Runbook](10_testing_benchmarks_and_rollout_runbook.md) | Operations | Pre-launch RSS/CPU/Host/token benchmarks, 9-layer test matrix, phase gates, rollback runbook (incl. `revoked_at` + `secret_hash` NULL), 50 MiB DB-sync monitoring |
| **11** | [Deferred Roadmap & Open Decisions Log](11_future_roadmap_and_open_decisions.md) | Roadmap | Explicit trigger criteria for MCP Apps, SEP-2640, OAuth 2.1/CIMD, MCP Registry, WebMCP, stdio wrapper, hosting upgrade, and user decision log |

---

## 3. End-to-End Architecture & Phase Dependency Graph

```mermaid
flowchart TD
    subgraph P0["Phase 0: Foundation (Zero Azure Risk, Immediate Value)"]
        D03["Doc 03: verify_exact (+mp_pi, AABB, run_rational), geometry/Rust/CLI, farkas_polish --polish-only, verify-submissions.yml, requirements-server.txt, SEC-05..10 + strict-mp60 gate"]
        D04["Doc 04: llms.txt, join.txt, robots.txt, AGENTS.md, SKILL.md, CONTRIBUTING.md"]
    end

    subgraph G0["Gate 0: Fuzz + PR CI + Baseline Latency + 15-min mcp v2 Spike"]
        GATE0{"105 records valid; 0 fuzz bypasses; N=100 mp60 profiled; mcp v2 Host/ContextVar verified"}
    end

    subgraph P1["Phase 1: Lean Live MCP Bridge (Azure App Service + SQLite)"]
        D06P1["Doc 06 P1: ranker helper, minimal DB migration (revoked_at, ai_model, ai_harness, verification_tier, idx_secret_hash), service.py, REST discovery, site badges"]
        D05["Doc 05: Embedded /mcp (TransportSecuritySettings, hardened McpGuardMiddleware, 6 tools + 1 resource, f64 public verify, lazy DB bootstrap + lifespan)"]
    end

    subgraph G1["Gate 1: MCP Inspector + RSS <= 250 MiB + Concurrent Auth Smoke"]
        GATE1{"Host/421 ok; 403/405/400/413/415 verified; DB < 40 MiB or streaming gzip active"}
    end

    subgraph P2["Phase 2: Trigger-Gated Multi-Agent Swarm (>5 concurrent agents / PR contention)"]
        D06P2["Doc 06 P2: lease_kind='agent' + claim_target, graveyard_entries + log_graveyard_attempt"]
        D07["Doc 07: Contact-Graph CLI, Sandboxed OpenEvolve + Farkas NLP Templates, Critic Role, 8-Agent Simulation"]
    end

    subgraph P3["Phase 3: Independent Separate Repo (anytime after Phase 0!)"]
        D08["Doc 08: targed/shape-packing-lean (frozen Spec/ + Targets, lean4checker, 11 red-team tests, 20 Tier-1 certs, Tier-2 Blueprint)"]
    end

    D03 --> GATE0
    D04 --> GATE0
    GATE0 --> D06P1
    D06P1 --> D05
    D05 --> GATE1
    GATE1 -.->|"Trigger: >5 active agents"| D06P2
    D06P2 --> D07
    GATE0 -.->|"Independent track!"| D08
```

**Why this ordering works:** Every phase delivers independently usable, testable value with zero circular dependencies. **Phase 0** gives agents a bug-free fast verifier, zero-dep scaling polisher, automated PR CI, `llms.txt`, `join.txt`, `AGENTS.md`, and `SKILL.md`. **Phase 1** adds the thinnest possible stateless MCP `2026-07-28` endpoint. **Phase 2** stays deferred until real multi-agent traffic justifies lease isolation and a DB-backed Graveyard (PR-based `notes/<family>.md` works first!). **Phase 3** (`shape-packing-lean`) is completely independent after Gate 0.

---

## 4. `/ponytail` Cut List (Intentionally Skipped / Deferred)

| Proposed in Input Docs / v1 Draft | Decision | Why (Trigger to Revisit in [Doc 11](11_future_roadmap_and_open_decisions.md)) |
|---|---|---|
| Azure App Service Built-in MCP (Preview) | **Skip** | Requires Basic+ SKU & OpenAPI 3.0.x; lacks Resources/Apps/Tasks; documented enum bug. |
| Separate Node.js `tokens-for-good` MCP server / CLI (`npx`) | **Skip** | Adds a second language/service/registry surface; copy its **frozen-local-instruction security pattern** instead. |
| Rust `rmcp` HTTP MCP service | **Skip** | Coordinator, DB, scheduler, and `verify_exact.py` are already Python; avoid splitting state. |
| Azure Functions MCP / Azure API Management | **Skip** | Extra Azure billing & ops overhead for a single-app community benchmark. |
| `graveyard_entries` SQLite table in Phase 1 | **Defer to Phase 2** | Zero `notes/<family>.md` files exist today; ship git-PR `notes/` first (zero DB bloat, zero live prompt-injection surface). |
| `lease_kind='agent'` + `claim_target` in Phase 1 | **Defer to Phase 2** | Dead code in Phase 1 before multi-agent contention exists; keep `active_leases` untouched until Phase 2. |
| `discoverer_credit` / `refiner_credit` / `verifier_version` columns in Phase 1 | **Defer to Phase 2** | Free-text submitter-supplied credit cannot stop `1e-5` dithering (`AG-13`); ship only `ai_model`, `ai_harness`, `verification_tier`, and `workers.revoked_at` in Phase 1. |
| Unbounded `strict-mp60` on public `verify_packing` | **Cut → `f64`-only (or `N <= 40`)** | `N=100` takes `656–733 ms` `mp60` (`1.5–2.1 s` with `rat`) on a *fast* dev CPU — Free F1 would burn out fast. Agents verify locally with `verify_exact.py`. |
| Local `stdio` MCP / `uvx` / `npx` verifier wrapper | **Defer** | `python3 scripts/verify_exact.py` is already zero-dep stdlib Python. |
| OAuth 2.1 + RFC 9728 + CIMD | **Defer** | Existing 256-bit `worker_secret` Bearer auth (`SHA-256` hashed) + `revoked_at` covers Phase 1–2. |
| MCP Apps `ui://` interactive 2D viewer (`SEP-1865`) | **Defer** | High visual polish, zero solver discovery lift; revisit after Phase 1 chat-host usage. |
| Skills over MCP (`SEP-2640`) & Tasks (`SEP-2663`) | **Defer / Skip** | Local `SKILL.md` works across all IDEs today; no remote solves run on Azure. |
| WebMCP (`document.modelContext`) & MCP Registries | **Defer** | WebMCP is Draft/Origin Trial; register only after Gate 1 stability proof. |
| Lean 4 Tier 3 (interval B&B optimality) | **Defer** | Research frontier (`n = 3` squares in circle); revisit after Tiers 1–2 pass anti-cheat CI. |
| `shape_packing.db` → Postgres migration | **Defer** | First switch to streaming `.db.gz` / rolling Release asset before crossing `40 MiB`. |

---

## 5. Key Questions Requiring Your Sign-Off Before Execution

See full rationale and defaults in [Doc 11 §8](11_future_roadmap_and_open_decisions.md#8-consolidated-open-decisions-log-sign-off-before-starting-execution). Five decisions that change code before Phase 1 starts:

1. **Azure App Service SKU & DB mount:** Confirm whether `shape-packing` is currently on **Free F1** (60 CPU-min/day, 1 GB RAM) and whether `SHAPE_PACKING_DB_PATH` sits on `/home/data/` (Azure Files SMB/CIFS — WAL `-shm` hazard!). Confirm if upgrading to **Basic B1 (~\$13/mo)** or **OCI Always Free** is acceptable if F1 headroom is tight.
2. **Backend verification strictness on `/api/v1/solutions`:** Default plan enforces `strict-mp60` (`1e-12`, **`run_rational=False`**) on *new record-breaking and backfill submissions* (verified `0/105` current records fail!). Confirm hard rejection vs lower `"float-sat"` tier.
3. **Agent write auth model:** Default plan is **hybrid** — zero-auth GitHub PRs (`submissions/` with new automated `verify-submissions.yml`!) **+** Bearer `worker_secret` (`client_type="agent"`) for live API/`/mcp`. Confirm vs PR-only Phase 1.
4. **Canonical catalog & data cleanup:** Decide how to handle the **47 unbacked `CIRCLE_in_8` anomalies** (via `python3 scripts/fix_circle_in_8_inversions.py --db <copy.db>`, omitting `--apply` for dry-run!) and the **2 legacy families** (`CIRCLE_in_ELLIPSE`, `CIRCLE_in_TRIANGLE (ARBITRARY)` — 55 rows).
5. **First Lean 4 target families (Phase 3):** Default plan recommends exact-rational catalog shapes (`4`, `DOMINO`, `L`) for Tier 1 certificates and Friedman's `4_in_4` (`n = 2, 3, 5, 7, 8`) + `DOMINO`/`L`/`RHOMBUS` small-`N` for Tier 2.

---

## 6. Quick Baseline Facts Snapshot (Measured at `HEAD 847b447ba`)

- **Problem families:** **197** enabled in `src/shape_packing/shape_catalog.json` (`146` benchmark + `51` frontier → **19,700** rows, `N = 1..100`) + **2** legacy DB families (`CIRCLE_in_ELLIPSE`: 24, `CIRCLE_in_TRIANGLE (ARBITRARY)`: 31) = **199** families / **19,755** DB rows (`site_data.json` reports `benchmark_families: 148`, `frontier_families: 51`).
- **Live DB (`shape_packing.db`):** `32,161,792 B` (**30.7 MiB / 32.2 MB**) vs `sync-azure-db.yml:26` limit `52,428,800 B` (**50.0 MiB / 52.4 MB**; headroom **19.3 MiB / 20.3 MB**). Header bytes 18–19 = **`(2, 2)` (`WAL` mode)**; `shape_packing.db-{wal,shm}` exist on disk. `6,700` solutions (`4,625` active, `2,075` superseded = **`7.22 MiB` / `7.57 MB`**; total `coordinates_json` = **`21.23 MiB` / `22.26 MB`**, max single payload `6,152 B` for `100_TAN_in_10`, median `3,365.5 B`); `596` workers (`371` with `secret_hash`, `225` legacy `NULL`); `1` expired lease.
- **Current `tighter_than_ref`:** `152` raw (`105` real + `47` unbacked `CIRCLE_in_8` inversions).
- **Exact verifier baseline:** `python3 scripts/verify_exact.py --audit-db shape_packing.db --only-records` → **`102 exact-rational`, `3 strict-mp60`, `0 invalid`**. Measured single-file latencies on dev CPU: `30_DOMINO_in_5` `59 ms`; `22_CIRCLE_in_6` `340 ms`; **`100_L_in_8` `657 ms` `mp60` + `1,434 ms` `rat` = `2.09 s`**; **`100_L_in_5` `733 ms` `mp60` + `886 ms` `rat` = `1.62 s`**; **`99_10_in_10` `385 ms` `mp60` + `1,164 ms` `rat` = `1.55 s`**.
- **Prebuilt Rust/WASM artifacts:** `packer_rs` (Dec 13), `packer_rs/target/wasm32-unknown-unknown/release/packer_rs.wasm` (Dec 13, `667,821 B` = `652 KiB`), `site/public/wasm/packer_rs_bg.wasm` (`223,751 B` = `218.5 KiB`), `libpacker_rs.so` (Nov 21 — **stale**), `shape-packing-worker` (not built locally).
- **Local Python env caveat:** `fastapi`, `pydantic`, `uvicorn`, `numpy`, and `mcp` are not installed in the current host's Python environments, and `uv.lock` (Nov 20) is **missing** `fastapi`/`pydantic`/`uvicorn`/`starlette`. Note Azure `.github/workflows/main_shape-packing.yml` installs `requirements.txt` (not `uv.lock`).
