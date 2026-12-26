# Phase 2: Solver Templates, Contact-Graph Analyzer & Multi-Agent Roles Blueprint

> **Status:** **Trigger-gated Phase 2 blueprint + task specifications.** Do not start until Phase 1 passes Gate 1 and multi-agent usage justifies maintaining solver templates (note `templates/farkas_nlp/farkas_polish.py --polish-only` was promoted to [Doc 03 Task 5](03_phase0_verifier_and_security_hardening.md#task-5-ship-zero-dep-uniform-scaling-polisher-templatesfarkas_nlpfarkas_polishpy---polish-only)!). Expand concrete external-library configs (`openevolve` version pin) when Task 2 begins.

**Goal:** Equip volunteer AI agents with proven algorithmic discovery templates (contact-graph analyzer, sandboxed OpenEvolve/ShinkaEvolve evaluator, full Farkas/S-lemma NLP guide) and an **Explorer / Polisher / Critic** role protocol—validated by an 8-agent dry-run simulation.

**Architecture:** All templates execute **100% locally** on contributor machines using `scripts/verify_exact.py` as the deterministic fitness oracle. Zero third-party solver packages are added to Azure `requirements-server.txt`.

**Tech Stack:** Python 3.10+ (`stdlib`, optional local `scipy`/`numpy`/`openevolve`), existing `packer_rs` binary, `pytest`.

**Spec:** [00_README_and_executive_verdict.md](00_README_and_executive_verdict.md), [01_context_validation_and_fact_check.md](01_context_validation_and_fact_check.md), [06_phase1_api_leases_auth_and_graveyard.md](06_phase1_api_leases_auth_and_graveyard.md).

## Global Constraints

- **Empirical bar:** Raw LLM coordinate guessing fails; OpenEvolve/ShinkaEvolve evolve *Python solver code*, and Berthold et al. (`arXiv:2605.04850`) + `blankline.org` show global NLP + model-free LP/scaling polish set the competitive frontier.
- **Zero coordinator/CI execution:** Evolved solver scripts run strictly on the contributor's machine in an **isolated venv/container** with scrubbed env vars, POSIX `setrlimit`, `cwd=tmpdir`, and `timeout=60s` — **never** on Azure or GitHub Actions!
- **Exactness:** Every template scores solutions through `scripts/verify_exact.py` (`strict-mp60` `<= 1e-12`), with the evaluator injecting authoritative `(N, inner_token, container_token)` and `require_final_metric=True`.

---

## File Structure

- Create: `scripts/analyze_contact_graph.py` (stdlib-only contact-graph & degree-sequence CLI)
- Create: `templates/openevolve_packing/{README.md,evaluator.py,initial_program.py,config.yaml}`
- Modify: `templates/farkas_nlp/farkas_polish.py` (created in Phase 0 `--polish-only`; add optional SciPy Farkas NLP mode) + Create `templates/farkas_nlp/{README.md,requirements.txt}`
- Create: `skills/shape-packing-critic/SKILL.md` (`<= 150` lines)
- Modify: `src/shape_packing/server/mcp_server.py` (register tools #7 `claim_target` & #8 `log_graveyard_attempt`)
- Modify: `tests/test_mcp_server.py` (update 6 → 8 tools, `8_000` → `10_000` chars!)
- Modify: `tests/test_agent_discovery_files.py` (add `skills/shape-packing-critic/SKILL.md` check, `<= 150` lines!)
- Create: `scripts/simulate_agent_swarm.py` (8-agent staging dry-run harness)
- Create: `tests/test_contact_graph_and_templates.py`

---

### Task 1: Label-Invariant Contact-Graph & Basin Analyzer

**Files:**
- Create: `scripts/analyze_contact_graph.py`
- Test: `tests/test_contact_graph_and_templates.py`

**Interfaces:**
- Consumes: Canonical `solution.json` (`values` or `positions`) + `scripts/verify_exact.py` geometry (`mp_polygon_parts`, `mp_full_vertices`, `normalize_token`, `_mp_transform`).
- Produces: `analyze_contacts(data: dict, contact_tol: float = 1e-5) -> dict` and CLI `python3 scripts/analyze_contact_graph.py solution.json [--tol 1e-5] [--json]` returning:
  `{problem, n, metric_s, contact_tol, edge_count, wall_contact_count, degree_sequence_sorted, rattler_indices, connected_components, min_clearance, summary_hint}`.

- [ ] **Step 1: Write failing tests** on `data/records/dominpen/30_DOMINO_in_5/solution.json` and `data/records/cirinhex/22_CIRCLE_in_6/solution.json`:
  - Assert `len(degree_sequence_sorted) == n` and sorted ascending.
  - Assert permuting piece order in `values` yields identical `degree_sequence_sorted` and `edge_count` (label invariance!).
  - Assert 2 distant unit squares yield `edge_count == 0`, `rattler_indices == [0, 1]`, `connected_components == 2`.
- [ ] **Step 2: Run failing tests** — `python3 -m pytest tests/test_contact_graph_and_templates.py -k "contact_graph" -v`.
- [ ] **Step 3: Implement `scripts/analyze_contact_graph.py`** (analytic `CIRCLE`/`SEMICIRCLE`/`QUADRANT` contacts + 2-rect `L` min distance).
- [ ] **Step 4: Re-run tests** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(tools): add label-invariant contact-graph analyzer`.

---

### Task 2: Sandboxed OpenEvolve / ShinkaEvolve Starter Template

**Files:**
- Create: `templates/openevolve_packing/{README.md,evaluator.py,initial_program.py,config.yaml}`
- Test: `tests/test_contact_graph_and_templates.py`

**Interfaces:**
- Consumes: Target `(inner_token, container_token, n, lower_bound_s)` + `scripts/verify_exact.py`.
- Produces: `evaluate(program_path: str, *, inner_token: str, container_token: str, n: int, lower_bound_s: float) -> dict` returning `{"combined_score": float}` strictly in `[0.0, 1.0]`.

**Mandatory Sandbox Controls in `evaluator.py`:**
1. Spawn candidate script in a fresh temp directory (`cwd=tmpdir`) with **scrubbed env**: `env={"PATH": os.environ.get("PATH", ""), "PYTHONNOUSERSITE": "1"}` (never leaks `SHAPE_PACKING_WORKER_SECRET`, `GITHUB_TOKEN`, or LLM API keys!).
2. Apply POSIX `preexec_fn` limits (`RLIMIT_CPU=60`, `RLIMIT_AS=2 GiB`, `RLIMIT_FSIZE=10 MiB`; note avoid hard `RLIMIT_NPROC=32` on host Linux because it counts all UID processes/threads — enforce process isolation inside Docker `--pids-limit 32` instead!), plus `subprocess.run(..., timeout=65)`.
3. **Never trust candidate metadata!** Overwrite/inject authoritative `N`, `inner_token`, `container_token` before calling `verify_exact_payload(..., tol=Decimal("1e-12"), require_final_metric=True, run_rational=False)`.
4. Reject non-finite scores or `combined_score > 1.0` (clamp invalid/timeout to `0.0`).
5. `README.md` recommends running `openevolve` inside Docker/unprivileged container and pins the tested `openevolve` version when selected.

- [ ] **Step 1: Write failing test** verifying `evaluate()` returns `(0.0, 1.0]` on `initial_program.py`, returns `0.0` on an overlapping script, and ignores spoofed `"inner_token"`/`"N"` fields returned by a malicious dummy script.
- [ ] **Step 2: Create all 4 template files** (two-phase island config: Phase 1 broad exploration → Phase 2 larger population / lower exploitation ratio).
- [ ] **Step 3: Run tests** — `python3 -m pytest tests/test_contact_graph_and_templates.py -k "openevolve" -v`.
- [ ] **Step 4: Commit** `feat(templates): add sandboxed OpenEvolve starter with exact verifier evaluator`.

---

### Task 3: Full Farkas-Lemma / S-Lemma NLP Mode & Guide

**Files:**
- Modify: `templates/farkas_nlp/farkas_polish.py` (extends Phase 0's zero-dep `--polish-only` tool!)
- Create: `templates/farkas_nlp/{README.md,requirements.txt}` (`scipy>=1.10`, `numpy>=1.24`)
- Test: `tests/test_contact_graph_and_templates.py`

**Interfaces:**
- Consumes: Optional `scipy.optimize.minimize(method="SLSQP")`; stdlib `verify_exact.py` for Stage 2 polish.
- Produces: `--solve` mode alongside `--polish-only` (keeping `--polish-only` zero-dep!).

**Exact Mathematical Rules:**
- Convex part pairs `(P_i, P_j)`: separating-line normal `(n_x, n_y)` and offset `b` (`||n||^2 = 1`, margin `>= eps = 1e-8`, or Farkas multipliers `lambda >= 0`).
- **Default `--symmetry-breaking=False`:** Berthold et al. (`arXiv:2605.04850`) noted symmetry-breaking constraints can degrade polygon solver performance.
- **Curved containers:** quadratic containment `x² + y² <= (S - 1 - eps)²`, `y >= 1 + eps` (`SEMICIRCLE`), `x >= 1 + eps` (`QUADRANT`), pairwise `d² >= (2 + eps)²`.
- **`L` container:** explicitly enforce outer box `[-5S/6, 7S/6]²` AND cutout `[S/6, 7S/6]²` non-overlap via 2-rect part decomposition!
- **Stage 2 uniform scaling polish:** **always scale `(S, cx, cy)` together** (`S' = S*(1+delta), cx' = cx*(1+delta), cy' = cy*(1+delta), a' = a`), recompute `final_metric = mp_compute_friedman_metric(S', ...)`, and verify `final_metric < current_best - 1e-5` before reporting an improvement.

- [ ] **Step 1: Write failing test** (skip gracefully if `scipy` absent in bare test env) running `--solve` on `2_4_in_4` and verifying `verify_exact_payload(..., run_rational=False).valid_mp60 is True`.
- [ ] **Step 2: Implement `--solve`, `requirements.txt`, and `README.md`** (covering external export for `SCIP` / `FICO Xpress` / `IPOPT`).
- [ ] **Step 3: Run tests** — `python3 -m pytest tests/test_contact_graph_and_templates.py -k "farkas" -v`.
- [ ] **Step 4: Commit** `feat(templates): add Farkas-lemma NLP mode and solver guide`.

---

### Task 4: Multi-Agent Roles (`skills/shape-packing-critic/SKILL.md`) & MCP Tools #7–#8

| Role | Best Model Class | Actions | Handoff Artifact |
|---|---|---|---|
| **Explorer** | Frontier coding model | Claims target (`claim_target`), reads `notes/` + Graveyard (`untrusted: true`), writes/evolves solver code | `solution.json` + script + brief note |
| **Polisher** | Low-token / local model or pure CPU | Runs `packer_rs` + `farkas_polish.py --polish-only` + `verify_exact.py` | Polished `solution.json` |
| **Critic / Consolidator** | Frontier reasoning model | Runs `scripts/analyze_contact_graph.py`; diagnoses rattlers/basins; logs dead ends (`log_graveyard_attempt`) and curates PRs to `notes/<family>.md` | Graveyard entries + `notes/<family>.md` PR |

**Files:**
- Modify: `src/shape_packing/server/mcp_server.py` (register `claim_target` + `log_graveyard_attempt` from [Doc 06 Phase 2](06_phase1_api_leases_auth_and_graveyard.md#phase-2-trigger-gated-blueprint-agent-leases--graveyard))
- Create: `skills/shape-packing-critic/SKILL.md` (`<= 150` lines; forbids debating raw coordinates; mandates `analyze_contact_graph.py` & untrusted-data framing)
- Modify: `tests/test_mcp_server.py` (**update** expected tool set 6 → **8** and `tools/list` cap `8_000` → **`10_000` chars / `<= 2,500` tokens**!)
- Modify: `tests/test_agent_discovery_files.py` (**add** `skills/shape-packing-critic/SKILL.md` with `len(lines) <= 150` and `_scan_markdown_hygiene`!)

**Interfaces:**
- Consumes: `scheduler.claim_agent_lease`, `service.add_graveyard_entry`, `SHAPE_PACKING_AGENT_CLAIMS_ENABLED`, `SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED`.
- Produces: 8-tool `/mcp` surface (`<= 2,500` tokens / `<= 10,000` bytes).

- [ ] **Step 1: Update tests first** (`tests/test_mcp_server.py` for 8 tools + conflict/limit/per-IP/non-squat/rate-limit tests; `tests/test_agent_discovery_files.py` for critic skill).
- [ ] **Step 2: Run tests to verify failure.**
- [ ] **Step 3: Implement tools #7–#8 in `mcp_server.py` and create `skills/shape-packing-critic/SKILL.md`.**
- [ ] **Step 4: Run `pytest tests/test_mcp_server.py tests/test_agent_discovery_files.py -v`** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(swarm): add claim_target, log_graveyard_attempt, and critic skill`.

---

### Task 5: 8-Agent Concurrent Dry-Run Simulation (Gate 2)

**Files:**
- Create: `scripts/simulate_agent_swarm.py` (temp SQLite + in-process `TestClient` — **never** hits production Azure!)

**Interfaces:**
- Produces CLI: `python3 scripts/simulate_agent_swarm.py --agents 8 --db shape_packing.db` returning JSON `{pass, duplicate_claims, invalid_accepted, rate_limit_caught, graveyard_roundtrip}`.

- [ ] **Step 1: Implement 8-thread simulation** (4 Explorer, 2 Polisher, 2 Critic) asserting: `duplicate_claims == 0`, expired lease re-claimable, runaway loop hits 429 without starving honest threads, Graveyard entry returns with `untrusted: true` and control/bidi chars stripped, `1e-9`-overlapping submission rejected while `farkas_polish.py --polish-only` output commits with `ai_model`/`ai_harness`.
- [ ] **Step 2: Run simulation** — `python3 scripts/simulate_agent_swarm.py --agents 8 --db shape_packing.db` (Expected: `pass: true`).
- [ ] **Step 3: Commit** `test(swarm): add local 8-agent dry-run simulation harness`.
