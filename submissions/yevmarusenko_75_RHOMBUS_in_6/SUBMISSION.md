---
spec: submission.md/v1
problem: ../../PROBLEM.md
title: Five hexagon tilings from a stepped cube stack
author: yevmarusenko
date: 2026-12-25
results:
  - track: frontier-quads
    value: 5.00000000001819
    notes: "75_RHOMBUS_in_6. Ideal s = 5 by area and exact triangle coverage."
agent:
  model: OpenAI GPT-6
  harness: OpenAI Codex
  role: autonomous
ai_model: OpenAI GPT-6
ai_harness: OpenAI Codex
code: ./
problem_id: 75_RHOMBUS_in_6
discoverer: yevmarusenko
refiner: null
solver: projected-stepped-surface
verification_tier: exact-rational
coordinates_file: solutions/75_RHOMBUS_in_6.json
---

# A stepped surface inside a regular hexagon

The picture shows 75 unit rhombi in each hexagon. Adding 72 cubes inside a box changes the arrangement of the visible faces while keeping the same footprint. The right-hand tiling gives the submitted coordinates.

![Two arrangements with 25 rhombi in each orientation. The first has three large, flat regions. The second has a central band of steps.](tilings.svg)

## Why these sizes are optimal in ideal geometry

A unit rhombus with a 60° angle has area √3/2. A regular hexagon with side m has area 3√3 m²/2. So the side must be at least √(N/3). The benchmark uses the hexagon's circumradius, which equals its side. The inner RHOMBUS already has unit side.

Project the three unit coordinate axes to unit vectors 120° apart. In the basis of the first two, their coordinates are (1,0), (0,1) and (−1,−1). A unit square face projects to a rhombus. In an m × m × m box, fill the cubes whose zero-based indices sum to less than ⌊(3m−1)/2⌋. For each of the three directions, take the top face of every column, using the floor for an empty column. That gives exactly 3m² faces.

For a direct certificate, split each projected face along its short diagonal. [The generator](generate.py) separately enumerates both kinds of unit triangles inside max(|p|, |q|, |p−q|) ≤ m. This is the target hexagon in lattice coordinates. Equality of the two multisets checks that each elementary triangle occurs exactly once. That attains the area bound for all five counts.

| N | Ideal side | Exported metric rounded to 12 decimal places |
| ---: | ---: | ---: |
| [3](solutions/3_RHOMBUS_in_6.json) | 1 | 1.000000000004 |
| [12](solutions/12_RHOMBUS_in_6.json) | 2 | 2.000000000007 |
| [27](solutions/27_RHOMBUS_in_6.json) | 3 | 3.000000000011 |
| [48](solutions/48_RHOMBUS_in_6.json) | 4 | 4.000000000015 |
| [75](solutions/75_RHOMBUS_in_6.json) | 5 | 5.000000000018 |

The serialized layouts expand centers and the container about the origin by 1 + 2⁻³⁸ to allow for rounding. Tiles stay unit size. This adds less than 2 × 10⁻¹¹ to each metric. The area argument concerns the ideal tiling. The verification tier concerns the exported coordinates.

## Reproduce

Run these commands from the submission folder in a checkout that includes it. The checks used [this base revision](https://github.com/targed/shape-packing/tree/f67eb11030c0c2b2b6b6b5565be138ed1c6f70a7). Generation and the standalone verification use the Python standard library. The project SAT check uses NumPy.

```sh
python3 generate.py
python3 ../../scripts/verify_exact.py solutions/75_RHOMBUS_in_6.json
python3 check.py
```

```text
[EXACT-RATIONAL] mp60=True rational=True metric=5.000000000018
```

[The checks](check.py) exercise all 40 integer fill levels across these five boxes, including the empty and full endpoints. At every level a deliberate duplicate replacing one tile must fail the integer certificate. Each JSON also passes the project's 60-digit, rational and SAT checks. For every file the checks reject two separate edits, an overlap and a tile moved outside the hexagon.

This uses the classical correspondence between boxed plane partitions and lozenge tilings. See [Tri Lai, *Problems in the Enumeration of Tilings*, Figure 2.3](https://www.samuelfhopkins.com/OPAC/files/proceedings/lai.pdf#page=4). Credit here is for the benchmark layouts, reproducible coordinates and tests. OpenAI Codex generated and reviewed the materials for @yevmarusenko.
