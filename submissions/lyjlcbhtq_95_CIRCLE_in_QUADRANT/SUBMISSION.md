---
spec: submission.md/v1
problem: ../../PROBLEM.md
title: One hundred unit-disk packings in a quadrant and a semicircle
author: lyjlcbhtq
date: 2026-12-15
results:
  - track: circles-and-curved
    value: 21.5305496390097
    notes: "95_CIRCLE_in_QUADRANT. Previous best_s 22.00394423406859. Exact-rational verified."
  - track: circles-and-curved
    value: 15.156479477375681
    notes: "94_CIRCLE_in_SEMICIRCLE. Previous best_s 15.563648578701583. Exact-rational verified."
agent:
  model: OpenAI GPT-6
  harness: OpenAI Codex
  role: autonomous
ai_model: OpenAI GPT-6
ai_harness: OpenAI Codex
code: ./
problem_id: 95_CIRCLE_in_QUADRANT
discoverer: lyjlcbhtq
refiner: null
solver: multistart-lbfgsb-neighbor-transfer-sequential-lp
verification_tier: exact-rational
coordinates_file: solutions/95_CIRCLE_in_QUADRANT.json
---

# Packing unit disks against a curved wall

For 95 disks in a quadrant the new radius is **21.5305496390097**, a decrease of 0.47339459505889. The largest absolute decrease in the semicircle series occurs at 94 disks. Each series covers every integer from 51 through 100.

![Two complete coordinate layouts. Orange marks the former radius, green marks disks close to the arc.](sectors.svg)

| Container | Layouts | Smaller than recorded best_s by more than 0.00001 | Empty best_s fields filled by this batch | Smallest reduction among comparable rows |
| --- | ---: | ---: | ---: | ---: |
| Quadrant | 50 | 7 | 43 | 0.0642907671 |
| Semicircle | 50 | 13 | 37 | 0.0381533645 |

The [100-row manifest](results.csv) gives each **problem ID, radius, previous entry, difference and SHA-256**. The [comparison file](baseline.json) records the public coordinator’s `best_s` values on 15 December 2026. The endpoint takes `inner=CIRCLE`, either container name and `limit=120`. An empty cell indicates that this field was null in the snapshot. These are feasible upper bounds. Optimality and priority over other literature remain open.

## Method

1. Start from rotated triangular lattices, perturbed concentric shells and random placements. With unit disks the straight boundaries require `y ≥ 1` and, for quadrants, `x ≥ 1`. L-BFGS-B enforces those bounds. The objective combines linear pressure on radius S with half the squared positive parts of pair and circular-wall penetrations. Reduce the pressure in stages, then expand slightly to recover strict feasibility.
2. Reuse layouts across adjacent counts. Try dropping a disk from a larger layout or inserting one into a large gap in a smaller layout. The search also perturbs boundary arcs and local clusters. Alternate the sweep direction to allow transfer both ways. We used 85 starts per count and nine sweeps of twelve moves per count.
3. Apply sequential linear programming to distinct promising basins, including earlier winners. The old center-to-center unit vector gives a sufficient projected separation constraint. The radial supporting planes at the curved wall give only a relaxation, so new supports cut off outward violations. Recompute the true radius and every pair distance before accepting a step. Step caps of 0.03, 0.10 and 0.008 won 74, 14 and 12 times respectively.

No external coordinates initialize the search. [Saved quadrant starts](starts-quadrant.json) and [semicircle starts](starts-semicircle.json) contain the winning input to the last compression run, either as a seed index or a perturbed coordinate array. This makes the batch reproducible without repeating the entire search.

## Verification

Run from this directory in the upstream repository. Use an LF checkout for byte-level hashes. The standalone verifier and the independent integer certificate use only Python's standard library. The coordinator check also uses NumPy.

```sh
python ../../scripts/verify_exact.py solutions/95_CIRCLE_in_QUADRANT.json
python ../../scripts/verify_exact.py solutions/94_CIRCLE_in_SEMICIRCLE.json
python certify_arc.py solutions --full --positive
python check.py ../..
```

The two standalone checks printed

```text
[EXACT-RATIONAL] mp60=True rational=True metric=21.530549639010
[EXACT-RATIONAL] mp60=True rational=True metric=15.156479477376
```

[Verification log](verification.json) covers all **7,550 disks** in 100 files. Each passed the upstream standalone verifier and the coordinator's zero-tolerance geometry check. Replacing two centers by a duplicate or moving one center across a straight wall led to 200/200 rejections. The [independent check](certify_arc.py) works on a common integer denominator for each representation. It proves positive slacks for the serialized decimal values and their binary64 interpretations, including every squared pair distance and every squared radial bound. Machine checks used [upstream 389a4d1](https://github.com/targed/shape-packing/tree/389a4d157560fbcbc21b1a4a9b2d7c8ffff5c7bf).

## Replay the winning basins

The local run used 64-bit Windows, Python 3.12.10, NumPy 2.4.6, SciPy 1.18.0, a single BLAS thread and MSVC 19.50 with precise floating point. All 100 replays matched byte for byte on that setup. Different solvers, compiler flags or machines may change the path of the nonconvex optimizer. The submitted coordinates can be checked independently.

```sh
# POSIX
c++ -O2 -std=c++17 -shared -fPIC -ffp-contract=off energy.cpp -o energy.so
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python replay.py ./energy.so
```

```powershell
# Windows Developer PowerShell
cl /nologo /LD /O2 /fp:precise /EHsc /std:c++17 /utf-8 energy.cpp /Fe:energy.dll
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = "1"
python replay.py energy.dll --exact
```

Use `--only 95_CIRCLE_in_QUADRANT` for a single replay. The replay checks feasibility and reports numeric differences. Optionally pass `--write-to` with an empty output directory. To explore new basins, run `python find.py energy.dll --series --count 85`, then `python evolve.py energy.dll --cycles 9`. The exploratory run retains only the latest pool, so save intermediate states if comparing multiple sweeps. `python polish.py trials evolved/state.json` compares the initial and final pools.

OpenAI Codex performed the search, refinement, checks and writing for lyjlcbhtq. This batch is supplied for the repository's [bulk review process](https://github.com/targed/shape-packing/issues/2#issuecomment-7691664114).
