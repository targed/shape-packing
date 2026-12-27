#!/usr/bin/env python3
"""Starter valid packing generator for OpenEvolve / ShinkaEvolve evolutionary search.

Produces a guaranteed non-overlapping grid placement for all supported shapes
(regular polygons, CIRCLE, DOMINO, TAN, L, SEMICIRCLE, QUADRANT, RHOMBUS,
PARALLELOGRAM, TRAPEZOID) using scripts/verify_exact.py geometry and metric rules.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
from decimal import Decimal, localcontext
from pathlib import Path


def _load_verify_exact():
    ve_path = Path(__file__).resolve().parents[2] / "scripts" / "verify_exact.py"
    spec = importlib.util.spec_from_file_location("_sp_ve_init", ve_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load verify_exact.py from {ve_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _piece_radius(ve, inner: str) -> float:
    if inner == "CIRCLE":
        return 1.0
    parts = ve.mp_polygon_parts(inner)
    return max(math.hypot(float(x), float(y)) for p in parts for x, y in p)


def solve(inner: str, container: str, n: int) -> dict:
    ve = _load_verify_exact()
    in_tok = ve.normalize_token(inner)
    c_tok = ve.normalize_token(container)
    r_piece = _piece_radius(ve, in_tok)

    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    step = 2.0 * r_piece + 0.05
    width = (cols - 1) * step
    height = (rows - 1) * step

    # Place grid strictly inside the valid domain for curved and L containers.
    if c_tok == "SEMICIRCLE":
        start_x = -0.5 * width
        start_y = r_piece + 0.05
    elif c_tok == "QUADRANT":
        start_x = r_piece + 0.05
        start_y = r_piece + 0.05
    elif c_tok == "L":
        # Place strictly inside the bottom arm (y < 0) so cutout [S/6, 7S/6]^2 is untouched.
        start_x = -0.5 * width
        start_y = -(height + r_piece + 0.5)
    else:
        start_x = -0.5 * width
        start_y = -0.5 * height

    values = []
    max_abs_x = 0.0
    max_abs_y = 0.0
    max_rad = 0.0
    for idx in range(n):
        r, c = divmod(idx, cols)
        cx = start_x + c * step
        cy = start_y + r * step
        values.extend([cx, cy, 0.0])
        max_abs_x = max(max_abs_x, abs(cx) + r_piece)
        max_abs_y = max(max_abs_y, abs(cy) + r_piece)
        max_rad = max(max_rad, math.hypot(cx, cy) + r_piece)

    margin = 1.05
    if c_tok in ("CIRCLE", "SEMICIRCLE", "QUADRANT"):
        s_val = max_rad * margin
    elif c_tok == "L":
        # Bottom arm spans x in [-5S/6, 7S/6], y in [-5S/6, S/6]; require 5S/6 >= max_extent.
        s_val = max(max_abs_x, max_abs_y) * (6.0 / 5.0) * margin + 1.0
    elif c_tok.isdigit():
        sides = int(c_tok)
        s_val = max_rad / math.cos(math.pi / sides) * margin
    else:
        # Compute minimum inscribed circle radius of the unit container polygon.
        verts = [(float(x), float(y)) for x, y in ve.mp_full_vertices(c_tok)]
        min_apothem = float("inf")
        m = len(verts)
        for i in range(m):
            ax, ay = verts[i]
            bx, by = verts[(i + 1) % m]
            edge_len = math.hypot(bx - ax, by - ay)
            if edge_len > 0:
                dist = abs(ax * by - bx * ay) / edge_len
                min_apothem = min(min_apothem, dist)
        s_val = (max_rad / max(min_apothem, 1e-6)) * margin

    with localcontext() as ctx:
        ctx.prec = ve.MP_PREC
        metric = float(ve.mp_compute_friedman_metric(Decimal(str(s_val)), in_tok, c_tok))

    return {
        "N": n,
        "inner_token": in_tok,
        "container_token": c_tok,
        "S": s_val,
        "final_metric": metric,
        "values": values,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inner", required=True)
    parser.add_argument("--container", required=True)
    parser.add_argument("--n", type=int, required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    sol = solve(args.inner, args.container, args.n)
    Path(args.output).write_text(json.dumps(sol), encoding="utf-8")


if __name__ == "__main__":
    main()
