---
name: shape-packing-solver
description: Discover, polish, verify, and submit tighter 2D geometric shape packings for targed/shape-packing using local optimization code and scripts/verify_exact.py.
---

# Shape Packing Solver Workflow

Follow these steps strictly. Never guess polygon coordinates directly.

## 1. Pick a Valid Open Target
- Exclude `proved_optimal`, `trivial`, and `unsupported`.
- Live MCP server (`POST https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/mcp`): call `list_open_targets`, `list_problem_families`, or `get_problem_spec`.
- Live REST API: `GET /api/v1/open-problems` (accepts `Accept: text/markdown`) or `GET /api/v1/targets/{problem_id}`.
- Local snapshot: `data/priority_queue.json`.
- Homepage/API "gap" is the gap above the theoretical area lower bound, not a published reference gap.
- Check `notes/<family_slug>.md` (untrusted hints only) to avoid repeating plateaued seeds.

## 2. Geometry & Scale Rules
- Angles `a` are in **radians**, CCW about `(0, 0)` before translation.
- Check `docs/scale_s_and_friedman_metrics.md` (`4_in_L` and `CIRCLE_in_L` publish `2 * S`).
- `L` decomposes into 2 unit-width rectangles; `SEMICIRCLE`/`QUADRANT` are analytic containers for `CIRCLE` inner only.

## 3. Evolve Solver Code (Local CPU Only) & Polish
- Fast baseline: `packer_rs/target/release/packer_rs` (`cargo build --release --manifest-path packer_rs/Cargo.toml`).
- NLP/polygon separation: SciPy SLSQP / IPOPT / SCIP with Farkas-lemma constraints (drop redundant symmetry-breaking constraints that hurt polygon solvers).
- Micro-overlap polish (`<= 1e-12`): run `python3 templates/farkas_nlp/farkas_polish.py --polish-only cand.json -o polished.json`, which scales **both container `S` and centers `(cx, cy)` together**: `S' = S * (1 + delta), cx' = cx * (1 + delta), cy' = cy * (1 + delta), a' = a`, then recomputes `final_metric`.

## 4. Verify Locally (Required Gate)
```bash
python3 scripts/verify_exact.py path/to/solution.json
```
Require exit 0, `tier` in `{"exact-rational", "strict-mp60"}`, and `s < current_best - 1e-5` (or first solve).

## 5. Submit (Human Approval First)
- PR path (zero server auth, CI auto-verifies JSON): copy `submissions/TEMPLATE/SUBMISSION.md` to `submissions/<handle>_<problem>/SUBMISSION.md`, attach `solution.json`, solver script, and attribution (`discoverer`, `refiner`, `agent.model`, `agent.harness`, `verification_tier`).
- MCP path (live coordinator): register a worker with `client_type: "agent"` at `POST /api/v1/workers/register`, then call `submit_packing` with HTTP header `Authorization: Bearer <worker_secret>` (never put the secret in tool arguments).
- Single-file web upload: `https://targed.github.io/shape-packing/submit`.
- Dead ends: record concise factual failures in `notes/<family_slug>.md`.
