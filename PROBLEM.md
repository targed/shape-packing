---
spec: problem.md/v1
name: 2D Geometric Shape Packing Benchmark
tagline: Open-source, dual-verified coordinate archive and benchmark across 199 2D shape families (19,755 problems).
status: active
domain: formal-methods
tags: [geometry, packing, optimization, rust, non-convex]
compute: cpu
compute_details: Multi-core CPU (Rust solver or browser WASM); external GPU/MINLP/AI solvers welcome.
deadline: rolling
prizes: recognition only
license: GPL-3.0
repository: https://github.com/targed/shape-packing
homepage: https://targed.github.io/shape-packing/
organizer:
  name: targed (Luke Kaiser)
  url: https://github.com/targed/shape-packing
submit:
  path: submissions/
  format: SUBMISSION.md
  verification: Every submission must pass `python scripts/verify_exact.py path/to/solution.json` (60-digit Decimal <= 1e-12 + exact Fraction u = tan(theta/2) SAT).
tracks:
  - id: non-convex
    name: Non-Convex Polyforms (L-Tromino, Tan, Domino)
    metric: container_side_s
    direction: minimize
  - id: exotic-polygons
    name: Regular 7-, 9-, and 10-Gons
    metric: container_side_s
    direction: minimize
  - id: circles-and-curved
    name: Circles in Polygons, L-Shapes, Semicircles, and Quadrants
    metric: container_side_s
    direction: minimize
  - id: frontier-quads
    name: Canonical Frontier Quadrilaterals (Rhombus, Parallelogram, Trapezoid)
    metric: container_side_s
    direction: minimize
---

# 2D Geometric Shape Packing Challenge

An open-source, machine-verified coordinate archive and dual-engine benchmark covering **199 shape families** (**19,755 problems**, $N = 1 \dots 100$) across [Erich Friedman's Packing Center](https://erich-friedman.github.io/packing/) and open frontier quadrilaterals.

## Why This Benchmark Exists

Most existing 2026 packing platforms focus on unit squares in a square (`The Squares Project`, `Kaggle`), circles (`Packomania`), or convex polytopes (`PolyPack`, `Polyhedra in Polyhedra`). **Non-convex 2D shapes** (`L`-trominoes, `TAN` right isosceles triangles, `DOMINO` rectangles) and **9-/10-gons** lack an open, machine-verified coordinate archive.

## Verification Standard (Required for All Submissions)

Every submission MUST pass the standalone zero-dependency dual verifier before opening a PR or submitting via [the web uploader](https://targed.github.io/shape-packing/submit):

```bash
python scripts/verify_exact.py path/to/solution.json
```

- **Engine A (`strict-mp60`):** 60-digit `Decimal` arithmetic (`<= 1e-12` overlap/containment clearance), exact analytic curves (`CIRCLE`, `SEMICIRCLE`, `QUADRANT`), and 2-rectangle convex decomposition for concave `L`-shapes.
- **Engine B (`exact-rational`):** Exact `fractions.Fraction` verification via half-angle substitution $u = \tan(\theta / 2)$ ($\cos\theta = \frac{1-u^2}{1+u^2}, \sin\theta = \frac{2u}{1+u^2}$) with zero floating-point rounding.

## Canonical Coordinate JSON Format

```json
{
  "N": 21,
  "inner_token": "L",
  "container_token": "5",
  "S": 6.894012345678,
  "final_metric": 6.894012345678,
  "values": [
    0.123456789012, -0.456789012345, 1.570796326795
  ]
}
```

- `values`: Flat array `[cx0, cy0, rad0, cx1, cy1, rad1, ...]` of length `3 * N` (angles in radians). `positions: [{"cx", "cy", "a"}, ...]` is also accepted.
- **Scale `S` vs Friedman Metric `s`:** See [docs/02_research_and_geometry.md](docs/02_research_and_geometry.md) (note: `4_in_L` and `CIRCLE_in_L` publish outer side `2 * S`).
- **Web Uploader Auto-Conversion:** [https://targed.github.io/shape-packing/submit](https://targed.github.io/shape-packing/submit) accepts `values`-style JSON, `positions`-style JSON, `[[x, y, a], ...]` arrays, CSV/TSV, and Packomania `index x y` tables (with degree-to-radian and unit-container `S=1` auto-scaling).

## External Solver Interoperability Guide

Contributors using external 2026 solvers are first-class citizens:

| Solver / Approach | Recommended Workflow |
|---|---|
| **Global MINLP (`SCIP`, `FICO Xpress`)** (`DominikKamp/Packing`) | Export problem specs from `data/packingVerification/*.json` or `src/shape_packing/shape_catalog.json`, solve Farkas/S-lemma formulations externally, export `[cx, cy, rad]` JSON, verify with `scripts/verify_exact.py`. |
| **GPU Simulated Annealing / Custom L-BFGS / IPOPT** | Generate candidate JSON or CSV/TSV tables, verify locally with `scripts/verify_exact.py`, and submit via `/submit` or a `submissions/<handle>_<problem>/SUBMISSION.md` PR. |
| **Soft-to-Rigid Continuation** (`yoheinakajima/soft-to-rigid`) | Run continuation externally and submit tightened coordinates; credit both layout discoverer and precision refiner in `SUBMISSION.md`. |
| **Autonomous AI Agents / Discovery Loops** | Connect to the live MCP server at `https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/mcp` (or `GET /api/v1/open-problems` and `GET /api/v1/targets/{id}`), read `AGENTS.md` and `notes/README.md`, evolve local optimization code, verify locally with `python3 scripts/verify_exact.py`, and submit via PR or MCP `submit_packing` (`Authorization: Bearer <worker_secret>` header only). Record `ai_model` and `ai_harness`. |

## Attribution Policy

Credit is separated cleanly between **Layout Discoverer**, **Precision Refiner** (for `1e-9`-level boundary polishing), and **AI Model / Harness** when applicable. Trivial perturbations that do not improve `s` by at least `1e-5` (`RECORD_MIN_IMPROVEMENT`) do not overwrite existing discoverer credit.
