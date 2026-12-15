---
spec: submission.md/v1
problem: ../../PROBLEM.md
title: 98 equilateral triangles in a rhombus and eleven related tilings
author: lyjlcbhtq
date: 2026-12-15
results:
  - track: frontier-quads
    value: 7.000000000407454
    notes: "98_3_in_RHOMBUS, exact-rational and SAT verified. Ideal metric 7 by area and a matching tiling."
agent:
  model: OpenAI GPT-6
  harness: OpenAI Codex
  role: autonomous
ai_model: OpenAI GPT-6
ai_harness: OpenAI Codex
code: ./
problem_id: 98_3_in_RHOMBUS
discoverer: lyjlcbhtq
refiner: null
solver: oriented-triangle-lattice
verification_tier: exact-rational
coordinates_file: solutions/98_3_in_RHOMBUS.json
---

# Equilateral triangles in two 60° containers

The main example places 98 triangles in a rhombus of side seven triangle edges. The same integer construction covers every count of the forms **2m²** and **3m²** in the respective catalog families up to 100 triangles. The 12 layouts use 445 triangles altogether.

![Two lattice tilings, with one highlighted pair in the rhombus and a highlighted row in the trapezoid](tilings.svg)

## Why the ideal sizes are optimal

Write `a = √3` for the side of an inner triangle of circumradius 1. Its area is `√3 a²/4`. The benchmark publishes `s = S/a` for either container.

- **Rhombus.** Its diagonals are `√3 S` and `S`, so its area is `√3 S²/2`. Comparing areas gives `N ≤ 2s²`. For `S = ma`, divide each edge into m equal parts. The two edge directions form m² rhombi of side a. A short diagonal splits each into two equilateral triangles.
- **Trapezoid.** Its bases are `2S` and `S` and its height is `√3 S/2`. Its area gives `N ≤ 3s²`. Set `S = ma`. In row j, starting at j = 0, the lower base spans `2m − j` unit edges and the upper spans one less. The two orientations contribute `4m − 2j − 1` tiles. Summing m rows yields 3m².

In each case the lower bound s ≥ m is attained in exact geometry. The accompanying [integer check](generate.py) verifies face orientation, edge lengths and cancellation of every internal directed edge. The residual boundary is the specified container, traversed once counterclockwise. By additivity of winding numbers, every point off the edges is covered once inside and zero times outside.

The serialized instances use a deliberate outward allowance. We multiply center coordinates and container scale by `1 + 2⁻³⁴`, leaving the triangles themselves unchanged. The largest difference between the submitted and ideal metrics is under 4.1 × 10⁻¹⁰. This protects the strict tests at seams. The reported score is the one actually checked.

## Coordinate files

| m | Rhombus, 2m² triangles | Trapezoid, 3m² triangles |
|---:|---|---|
| 1 | [2 triangles](solutions/2_3_in_RHOMBUS.json) | [3 triangles](solutions/3_3_in_TRAPEZOID.json) |
| 2 | [8 triangles](solutions/8_3_in_RHOMBUS.json) | [12 triangles](solutions/12_3_in_TRAPEZOID.json) |
| 3 | [18 triangles](solutions/18_3_in_RHOMBUS.json) | [27 triangles](solutions/27_3_in_TRAPEZOID.json) |
| 4 | [32 triangles](solutions/32_3_in_RHOMBUS.json) | [48 triangles](solutions/48_3_in_TRAPEZOID.json) |
| 5 | [50 triangles](solutions/50_3_in_RHOMBUS.json) | [75 triangles](solutions/75_3_in_TRAPEZOID.json) |
| 6 | [72 triangles](solutions/72_3_in_RHOMBUS.json) | Outside catalog |
| 7 | [98 triangles](solutions/98_3_in_RHOMBUS.json) | Outside catalog |

## Reproduce

Run from the directory containing this document in a checkout of [the upstream verifier revision](https://github.com/targed/shape-packing/tree/389a4d157560fbcbc21b1a4a9b2d7c8ffff5c7bf). Generation and the standalone verifier use the Python standard library. The coordinator check also needs NumPy.

```sh
python generate.py
python diagram.py
python ../../scripts/verify_exact.py solutions/98_3_in_RHOMBUS.json
python check.py ../..
```

The main case produced

```text
[EXACT-RATIONAL] mp60=True rational=True metric=7.000000000407
```

[Local verification results](verified.json) include per-file hashes, the standalone output and a separate check with the coordinator's metric inversion and SAT path. Each case also has an intentional overlap and four damaged tilings as rejection tests. All 12 cases passed, and the malformed controls were rejected.

The live public catalog showed no stored best for these counts at the initial check on 15 December 2026. These are elementary tessellations supplied as reproducible baselines. No priority claim is made for the mathematics. OpenAI Codex developed the construction, code, illustration and verification for lyjlcbhtq.
