---
name: shape-packing-verifier
description: Independently verify 2D packing candidate JSON files for targed/shape-packing using strict-mp60 and exact-rational checks, catching alias loopholes, scale mismatches, and micro-overlaps.
---

# Shape Packing Verifier Workflow

1. Run `python3 scripts/verify_exact.py path/to/solution.json`:
   - `exact-rational`: passed 60-digit Decimal (`<= 1e-12`) AND exact `Fraction` half-angle SAT (`u = tan(theta/2)`).
   - `strict-mp60`: passed 60-digit Decimal (`<= 1e-12`) only (tangent `CIRCLE` inner packs legitimately land here because Engine B encloses circles with a circumscribed 64-gon).
   - `invalid`: reject immediately.
2. Audit sneaky failures:
   - Recompute `s` from `S` (`4_in_L`/`CIRCLE_in_L` publish `2 * S`).
   - Catch `1e-6`/`1e-7` micro-overlaps; fix via uniform scaling `S' = S*(1+delta), cx' = cx*(1+delta), cy' = cy*(1+delta), a' = a` (`templates/farkas_nlp/farkas_polish.py --polish-only`).
   - Require canonical tokens, finite non-bool floats, `len(values) == 3 * N`, `N > 0`, and open status (not `proved_optimal`/`trivial`/`unsupported`).
3. Remote MCP pre-check: `verify_packing` at `https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/mcp` runs `float-sat` by default. Passing `strict_exact: true` runs `strict-mp60` only for `N <= 40` under a rolling hourly CPU budget. For `N > 40` or `exact-rational`, run `python3 scripts/verify_exact.py` locally.
4. Batch DB audit (read-only): `python3 scripts/verify_exact.py --audit-db shape_packing.db --only-records` (expect `invalid: 0`).
