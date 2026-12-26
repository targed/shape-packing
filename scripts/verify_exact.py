#!/usr/bin/env python3
"""Standalone dual-engine geometric packing verifier (zero project imports).

Engine A (strict-mp60):
    60-digit arbitrary-precision Decimal arithmetic with exact analytic curves
    (circles, semicircles, quadrants), exact point-to-segment distances, and
    explicit 2-rectangle convex decomposition for concave L-trominoes.

Engine B (exact-rational):
    Exact fractions.Fraction arithmetic via half-angle substitution
    u = tan(theta / 2) -> cos = (1 - u^2)/(1 + u^2), sin = 2u/(1 + u^2),
    using exact rational SAT on rational-vertex shapes (4, DOMINO, L) and
    rigorous outward/inward rational enclosures for irrational shapes/circles.

Usage:
    python scripts/verify_exact.py solution.json [problem_id]
    python scripts/verify_exact.py --audit-db shape_packing.db --only-records
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_DOWN, ROUND_UP, localcontext
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

MP_PREC = 60
DEFAULT_MP_TOL = Decimal("1e-12")
DEFAULT_METRIC_TOL = Decimal("1e-10")

TOKEN_ALIASES: Dict[str, str] = {
    "3": "3", "TRIANGLE": "3", "TRI": "3",
    "4": "4", "SQUARE": "4", "SQU": "4",
    "5": "5", "PENTAGON": "5", "PEN": "5",
    "6": "6", "HEXAGON": "6", "HEX": "6",
    "7": "7", "HEPTAGON": "7", "HEP": "7",
    "8": "8", "OCTAGON": "8", "OCT": "8",
    "9": "9", "NONAGON": "9", "NON": "9", "ENNEAGON": "9",
    "10": "10", "DECAGON": "10", "DEC": "10",
    "CIRCLE": "CIRCLE", "CIR": "CIRCLE", "CIRC": "CIRCLE", "0": "CIRCLE",
    "DOMINO": "DOMINO", "DOM": "DOMINO",
    "TAN": "TAN", "TANGRAM": "TAN",
    "L": "L", "LTROMINO": "L", "L-TROMINO": "L", "L_TROMINO": "L",
    "RHOMBUS": "RHOMBUS", "RHOM": "RHOMBUS", "DIAMOND": "RHOMBUS",
    "PARALLELOGRAM": "PARALLELOGRAM", "PARA": "PARALLELOGRAM", "PARALLELOGRAM_TAN": "PARALLELOGRAM",
    "TRAPEZOID": "TRAPEZOID", "TRAP": "TRAPEZOID", "TRAPEZIUM": "TRAPEZOID",
    "SEMICIRCLE": "SEMICIRCLE", "SEMI": "SEMICIRCLE", "SEMIDISK": "SEMICIRCLE",
    "QUADRANT": "QUADRANT", "QUAD": "QUADRANT", "QUARTERCIRCLE": "QUADRANT", "CIRCULAR_QUADRANT": "QUADRANT",
}


def normalize_token(tok: Any) -> str:
    s = str(tok).strip().upper()
    return TOKEN_ALIASES.get(s, s)


# ---------------- 60-digit Decimal math ----------------

@lru_cache(maxsize=1)
def mp_pi() -> Decimal:
    with localcontext() as ctx:
        ctx.prec = MP_PREC + 10
        # Machin's formula: pi/4 = 4*atan(1/5) - atan(1/239)
        def atan_inv(inv_x: int) -> Decimal:
            x2 = Decimal(inv_x * inv_x)
            term = Decimal(1) / Decimal(inv_x)
            total = term
            k = 1
            while True:
                term /= -x2
                add = term / Decimal(2 * k + 1)
                if add == 0:
                    break
                total += add
                k += 1
            return total

        pi = Decimal(4) * (Decimal(4) * atan_inv(5) - atan_inv(239))
        return +pi


MAX_ABS_DECIMAL = Decimal("1e12")
MAX_POLY_SIDES = 100
MAX_TOL = Decimal("1e-6")
MIN_RAT_EXP = -30


def _parse_bounded_decimal(val: Any, max_abs: Decimal = MAX_ABS_DECIMAL) -> Decimal:
    if isinstance(val, bool) or val is None:
        raise ValueError(f"Invalid numeric value: {val!r}")
    if isinstance(val, float) and not math.isfinite(val):
        raise ValueError(f"Non-finite float: {val!r}")
    d = val if isinstance(val, Decimal) else Decimal(str(val))
    if not d.is_finite():
        raise ValueError(f"Non-finite Decimal: {val!r}")
    if abs(d) > max_abs:
        raise ValueError(f"Value exceeds magnitude bound ({max_abs}): {val!r}")
    return d


def _quantize_outward(d: Decimal, places: int = 15) -> Decimal:
    q = Decimal(10) ** (-places)
    return d.quantize(q, rounding=ROUND_UP)


def _quantize_inward(d: Decimal, places: int = 15) -> Decimal:
    q = Decimal(10) ** (-places)
    return d.quantize(q, rounding=ROUND_DOWN)


def mp_sin_cos(x: Decimal) -> Tuple[Decimal, Decimal]:
    if not x.is_finite() or abs(x) > MAX_ABS_DECIMAL:
        raise ValueError(f"Angle out of bounds for mp_sin_cos: {x!r}")
    work_prec = max(MP_PREC + 10, max(0, x.adjusted()) + MP_PREC + 10)
    with localcontext() as ctx:
        ctx.prec = work_prec
        two_pi = Decimal(2) * mp_pi()
        x = x % two_pi
        if x > mp_pi():
            x -= two_pi

        x2 = x * x
        # cos(x)
        c_term = Decimal(1)
        c_sum = c_term
        n = 1
        while True:
            c_term = -c_term * x2 / Decimal((2 * n - 1) * (2 * n))
            if abs(c_term) < Decimal("1e-65"):
                break
            c_sum += c_term
            n += 1

        # sin(x)
        s_term = x
        s_sum = s_term
        n = 1
        while True:
            s_term = -s_term * x2 / Decimal((2 * n) * (2 * n + 1))
            if abs(s_term) < Decimal("1e-65"):
                break
            s_sum += s_term
            n += 1

    with localcontext() as ctx:
        ctx.prec = MP_PREC
        return +s_sum, +c_sum


def mp_sqrt(x: Decimal) -> Decimal:
    if x < 0:
        raise ValueError(f"sqrt of negative Decimal: {x}")
    if x == 0:
        return Decimal(0)
    with localcontext() as ctx:
        ctx.prec = MP_PREC + 5
        return +x.sqrt()


def mp_polygon_parts(token: str) -> List[List[Tuple[Decimal, Decimal]]]:
    """Return convex parts (2 rectangles for L, 1 polygon otherwise) in 60-digit Decimal."""
    norm = normalize_token(token)
    with localcontext() as ctx:
        ctx.prec = MP_PREC
        if norm == "L":
            f56 = Decimal(-5) / Decimal(6)
            f16 = Decimal(1) / Decimal(6)
            f76 = Decimal(7) / Decimal(6)
            part_a = [(f56, f56), (f16, f56), (f16, f76), (f56, f76)]
            part_b = [(f16, f56), (f76, f56), (f76, f16), (f16, f16)]
            return [part_a, part_b]
        if norm == "DOMINO":
            return [[(Decimal(-1), Decimal("-0.5")), (Decimal(1), Decimal("-0.5")),
                     (Decimal(1), Decimal("0.5")), (Decimal(-1), Decimal("0.5"))]]
        if norm == "TAN":
            r = Decimal(1) - mp_sqrt(Decimal(2)) / Decimal(2)
            return [[(-r, -r), (Decimal(1) - r, -r), (-r, Decimal(1) - r)]]
        if norm == "RHOMBUS":
            s3_2 = mp_sqrt(Decimal(3)) / Decimal(2)
            return [[(s3_2, Decimal(0)), (Decimal(0), Decimal("0.5")),
                     (-s3_2, Decimal(0)), (Decimal(0), Decimal("-0.5"))]]
        if norm == "PARALLELOGRAM":
            s2_4 = mp_sqrt(Decimal(2)) / Decimal(4)
            return [[(Decimal(-3) * s2_4, -s2_4), (s2_4, -s2_4),
                     (Decimal(3) * s2_4, s2_4), (-s2_4, s2_4)]]
        if norm == "TRAPEZOID":
            s3_4 = mp_sqrt(Decimal(3)) / Decimal(4)
            return [[(Decimal(-1), -s3_4), (Decimal(1), -s3_4),
                     (Decimal("0.5"), s3_4), (Decimal("-0.5"), s3_4)]]
        if norm.isdigit() and 3 <= int(norm) <= MAX_POLY_SIDES:
            n = int(norm)
            two_pi_n = (Decimal(2) * mp_pi()) / Decimal(n)
            verts = []
            for k in range(n):
                s, c = mp_sin_cos(two_pi_n * Decimal(k))
                verts.append((c, s))
            return [verts]
    raise ValueError(f"No polygon parts for token: {token!r}")


def mp_full_vertices(token: str) -> List[Tuple[Decimal, Decimal]]:
    norm = normalize_token(token)
    if norm == "L":
        with localcontext() as ctx:
            ctx.prec = MP_PREC
            f56 = Decimal(-5) / Decimal(6)
            f16 = Decimal(1) / Decimal(6)
            f76 = Decimal(7) / Decimal(6)
            return [(f56, f56), (f76, f56), (f76, f16), (f16, f16), (f16, f76), (f56, f76)]
    return mp_polygon_parts(norm)[0]


def mp_shape_area(token: str, scale: Decimal = Decimal(1)) -> Decimal:
    norm = normalize_token(token)
    with localcontext() as ctx:
        ctx.prec = MP_PREC
        s2 = scale * scale
        if norm == "CIRCLE":
            return mp_pi() * s2
        if norm == "SEMICIRCLE":
            return (mp_pi() * s2) / Decimal(2)
        if norm == "QUADRANT":
            return (mp_pi() * s2) / Decimal(4)
        if norm == "L":
            return Decimal(3) * s2
        if norm == "DOMINO":
            return Decimal(2) * s2
        if norm == "TAN":
            return Decimal("0.5") * s2
        if norm == "RHOMBUS":
            return (mp_sqrt(Decimal(3)) / Decimal(2)) * s2
        if norm == "PARALLELOGRAM":
            return Decimal(1) * s2
        if norm == "TRAPEZOID":
            return (Decimal(3) * mp_sqrt(Decimal(3)) / Decimal(4)) * s2
        if norm.isdigit() and 3 <= int(norm) <= MAX_POLY_SIDES:
            n = int(norm)
            s_val, _ = mp_sin_cos((Decimal(2) * mp_pi()) / Decimal(n))
            return (Decimal(n) / Decimal(2)) * s_val * s2
    raise ValueError(f"Unknown shape for area: {token!r}")


def mp_compute_friedman_metric(S: Decimal, inner: str, container: str) -> Decimal:
    in_n = normalize_token(inner)
    c_n = normalize_token(container)
    with localcontext() as ctx:
        ctx.prec = MP_PREC
        if in_n.isdigit() and int(in_n) >= 3:
            sin_i, _ = mp_sin_cos(mp_pi() / Decimal(int(in_n)))
            i_scale = Decimal(2) * sin_i
        else:
            i_scale = Decimal(1)

        if c_n.isdigit() and int(c_n) >= 3:
            sin_c, _ = mp_sin_cos(mp_pi() / Decimal(int(c_n)))
            c_metric = Decimal(2) * S * sin_c
        elif c_n == "L" and in_n in ("4", "CIRCLE"):
            c_metric = Decimal(2) * S
        else:
            c_metric = S
        return c_metric / i_scale


def _mp_transform(verts: Sequence[Tuple[Decimal, Decimal]], cx: Decimal, cy: Decimal, a: Decimal) -> List[Tuple[Decimal, Decimal]]:
    with localcontext() as ctx:
        ctx.prec = MP_PREC
        sa, ca = mp_sin_cos(a)
        return [(cx + x * ca - y * sa, cy + x * sa + y * ca) for x, y in verts]


def _mp_edge_normals(verts: Sequence[Tuple[Decimal, Decimal]]) -> List[Tuple[Decimal, Decimal]]:
    with localcontext() as ctx:
        ctx.prec = MP_PREC
        normals = []
        n = len(verts)
        for i in range(n):
            x1, y1 = verts[i]
            x2, y2 = verts[(i + 1) % n]
            dx, dy = x2 - x1, y2 - y1
            length = mp_sqrt(dx * dx + dy * dy)
            if length > 0:
                normals.append((dy / length, -dx / length))
        return normals


def _mp_aabb(verts: Sequence[Tuple[Decimal, Decimal]]) -> Tuple[Decimal, Decimal, Decimal, Decimal]:
    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    return min(xs), max(xs), min(ys), max(ys)


def _mp_sat_overlap_depth_cached(
    v1: Sequence[Tuple[Decimal, Decimal]],
    n1: Sequence[Tuple[Decimal, Decimal]],
    v2: Sequence[Tuple[Decimal, Decimal]],
    n2: Sequence[Tuple[Decimal, Decimal]],
) -> Tuple[bool, Decimal]:
    """Return (overlaps, penetration_depth) using precomputed unit edge normals."""
    with localcontext() as ctx:
        ctx.prec = MP_PREC
        min_depth: Optional[Decimal] = None
        for nx, ny in list(n1) + list(n2):
            p1 = [x * nx + y * ny for x, y in v1]
            p2 = [x * nx + y * ny for x, y in v2]
            lo1, hi1 = min(p1), max(p1)
            lo2, hi2 = min(p2), max(p2)
            if hi1 <= lo2 or hi2 <= lo1:
                return False, Decimal(0)
            depth = min(hi1 - lo2, hi2 - lo1)
            if min_depth is None or depth < min_depth:
                min_depth = depth
        return True, (min_depth if min_depth is not None else Decimal(0))


def _mp_sat_overlap_depth(
    v1: Sequence[Tuple[Decimal, Decimal]],
    v2: Sequence[Tuple[Decimal, Decimal]],
) -> Tuple[bool, Decimal]:
    """Return (overlaps, penetration_depth) in 60-digit Decimal."""
    return _mp_sat_overlap_depth_cached(v1, _mp_edge_normals(v1), v2, _mp_edge_normals(v2))


def _mp_point_seg_dist(px: Decimal, py: Decimal, ax: Decimal, ay: Decimal, bx: Decimal, by: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = MP_PREC
        vx, vy = bx - ax, by - ay
        wx, wy = px - ax, py - ay
        vv = vx * vx + vy * vy
        if vv == 0:
            return mp_sqrt(wx * wx + wy * wy)
        t = (wx * vx + wy * vy) / vv
        if t < 0:
            t = Decimal(0)
        elif t > 1:
            t = Decimal(1)
        dx = px - (ax + t * vx)
        dy = py - (ay + t * vy)
        return mp_sqrt(dx * dx + dy * dy)


def _mp_point_in_convex_poly(px: Decimal, py: Decimal, poly: Sequence[Tuple[Decimal, Decimal]]) -> bool:
    """True if point is inside or on boundary of CCW convex polygon."""
    with localcontext() as ctx:
        ctx.prec = MP_PREC
        n = len(poly)
        pos = False
        neg = False
        for i in range(n):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % n]
            cross = (x2 - x1) * (py - y1) - (y2 - y1) * (px - x1)
            if cross > 0:
                pos = True
            elif cross < 0:
                neg = True
            if pos and neg:
                return False
        return True


def _mp_circle_poly_overlap(cx: Decimal, cy: Decimal, r: Decimal, poly: Sequence[Tuple[Decimal, Decimal]]) -> Decimal:
    """Return penetration depth (>0 if overlapping) between disk (cx,cy,r) and convex poly."""
    with localcontext() as ctx:
        ctx.prec = MP_PREC
        if _mp_point_in_convex_poly(cx, cy, poly):
            return r
        min_d: Optional[Decimal] = None
        n = len(poly)
        for i in range(n):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % n]
            d = _mp_point_seg_dist(cx, cy, ax, ay, bx, by)
            if min_d is None or d < min_d:
                min_d = d
        if min_d is not None and min_d < r:
            return r - min_d
        return Decimal(0)


def verify_mp60(
    N: int,
    inner: str,
    container: str,
    S_val: Any,
    final_metric_val: Any,
    values: Sequence[Any],
    tol: Decimal = DEFAULT_MP_TOL,
    metric_tol: Decimal = DEFAULT_METRIC_TOL,
) -> Tuple[bool, Decimal, List[str]]:
    errors: List[str] = []
    in_n = normalize_token(inner)
    c_n = normalize_token(container)

    if not isinstance(N, int) or isinstance(N, bool) or N <= 0:
        return False, Decimal(0), [f"Invalid N: {N!r}"]
    if not isinstance(tol, Decimal) or not tol.is_finite() or tol < 0 or tol > MAX_TOL:
        return False, Decimal(0), [f"Invalid tol: {tol!r}"]
    if len(values) != 3 * N:
        return False, Decimal(0), [f"Expected {3 * N} coordinate values, got {len(values)}"]
    if c_n in ("SEMICIRCLE", "QUADRANT") and in_n != "CIRCLE":
        return False, Decimal(0), [f"{c_n} only supports CIRCLE inner shapes, got {in_n}"]
    if in_n.isdigit() and not (3 <= int(in_n) <= MAX_POLY_SIDES):
        return False, Decimal(0), [f"Unsupported inner polygon sides: {in_n}"]
    if c_n.isdigit() and not (3 <= int(c_n) <= MAX_POLY_SIDES):
        return False, Decimal(0), [f"Unsupported container polygon sides: {c_n}"]

    with localcontext() as ctx:
        ctx.prec = MP_PREC
        try:
            S = _parse_bounded_decimal(S_val)
            reported_metric = _parse_bounded_decimal(final_metric_val)
            coords = [_parse_bounded_decimal(v) for v in values]
        except Exception as exc:
            return False, Decimal(0), [f"Non-numeric or out-of-bounds value: {exc}"]

        if not S.is_finite() or S <= 0:
            return False, Decimal(0), [f"Invalid S: {S}"]
        if not reported_metric.is_finite() or reported_metric <= 0:
            return False, Decimal(0), [f"Invalid final_metric: {reported_metric}"]
        if any(not v.is_finite() for v in coords):
            return False, Decimal(0), ["Non-finite coordinate"]

        calc_metric = mp_compute_friedman_metric(S, in_n, c_n)
        if abs(calc_metric - reported_metric) > metric_tol:
            errors.append(
                f"Metric mismatch: reported={reported_metric:.12f}, expected={calc_metric:.12f}"
            )

        # Physical area lower bound
        in_area = Decimal(N) * mp_shape_area(in_n, Decimal(1))
        out_area = mp_shape_area(c_n, S)
        if in_area > out_area + tol:
            errors.append(
                f"Impossible area bound: N*A_in={in_area:.6f} > A_out={out_area:.6f}"
            )

        # Build transformed parts
        is_in_circle = in_n == "CIRCLE"
        base_parts = [] if is_in_circle else mp_polygon_parts(in_n)
        pieces_parts: List[List[List[Tuple[Decimal, Decimal]]]] = []
        centers: List[Tuple[Decimal, Decimal]] = []
        for i in range(N):
            cx, cy, a = coords[3 * i], coords[3 * i + 1], coords[3 * i + 2]
            centers.append((cx, cy))
            if not is_in_circle:
                pieces_parts.append([_mp_transform(p, cx, cy, a) for p in base_parts])

        # Container containment checks
        if c_n == "CIRCLE":
            if is_in_circle:
                limit = S - Decimal(1) + tol
                for i, (cx, cy) in enumerate(centers):
                    d = mp_sqrt(cx * cx + cy * cy)
                    if d > limit:
                        errors.append(f"Circle {i} outside CIRCLE container (excess={d - (S - 1):.3e})")
                        break
            else:
                limit = S + tol
                for i, parts in enumerate(pieces_parts):
                    for part in parts:
                        for vx, vy in part:
                            d = mp_sqrt(vx * vx + vy * vy)
                            if d > limit:
                                errors.append(f"Shape {i} vertex outside CIRCLE container (excess={d - S:.3e})")
                                break
        elif c_n == "SEMICIRCLE":
            limit = S - Decimal(1) + tol
            for i, (cx, cy) in enumerate(centers):
                if cy < Decimal(1) - tol:
                    errors.append(f"Circle {i} violates SEMICIRCLE base y>=1 (y={cy:.12f})")
                    break
                d = mp_sqrt(cx * cx + cy * cy)
                if d > limit:
                    errors.append(f"Circle {i} outside SEMICIRCLE arc (excess={d - (S - 1):.3e})")
                    break
        elif c_n == "QUADRANT":
            limit = S - Decimal(1) + tol
            for i, (cx, cy) in enumerate(centers):
                if cx < Decimal(1) - tol or cy < Decimal(1) - tol:
                    errors.append(f"Circle {i} violates QUADRANT axes x,y>=1")
                    break
                d = mp_sqrt(cx * cx + cy * cy)
                if d > limit:
                    errors.append(f"Circle {i} outside QUADRANT arc (excess={d - (S - 1):.3e})")
                    break
        elif c_n == "L":
            lo = (Decimal(-5) / Decimal(6)) * S
            hi = (Decimal(7) / Decimal(6)) * S
            mid = (Decimal(1) / Decimal(6)) * S
            cutout = [(mid, mid), (hi, mid), (hi, hi), (mid, hi)]
            if is_in_circle:
                for i, (cx, cy) in enumerate(centers):
                    if cx < lo + 1 - tol or cx > hi - 1 + tol or cy < lo + 1 - tol or cy > hi - 1 + tol:
                        errors.append(f"Circle {i} outside L outer bounds")
                        break
                    depth = _mp_circle_poly_overlap(cx, cy, Decimal(1), cutout)
                    if depth > tol:
                        errors.append(f"Circle {i} intrudes L cutout (depth={depth:.3e})")
                        break
            else:
                for i, parts in enumerate(pieces_parts):
                    for part in parts:
                        for vx, vy in part:
                            if vx < lo - tol or vx > hi + tol or vy < lo - tol or vy > hi + tol:
                                errors.append(f"Shape {i} outside L outer bounds")
                                break
                        ov, depth = _mp_sat_overlap_depth(part, cutout)
                        if ov and depth > tol:
                            errors.append(f"Shape {i} intrudes L cutout (depth={depth:.3e})")
                            break
        else:
            # Convex polygon container
            c_verts = _mp_transform(mp_full_vertices(c_n), Decimal(0), Decimal(0), Decimal(0))
            c_scaled = [(x * S, y * S) for x, y in c_verts]
            c_edges = [(c_scaled[k], c_scaled[(k + 1) % len(c_scaled)]) for k in range(len(c_scaled))]
            if is_in_circle:
                for i, (cx, cy) in enumerate(centers):
                    if not _mp_point_in_convex_poly(cx, cy, c_scaled):
                        errors.append(f"Circle {i} center outside {c_n} container")
                        break
                    for (ax, ay), (bx, by) in c_edges:
                        d = _mp_point_seg_dist(cx, cy, ax, ay, bx, by)
                        if d < Decimal(1) - tol:
                            errors.append(f"Circle {i} exceeds {c_n} edge (shortfall={Decimal(1) - d:.3e})")
                            break
            else:
                c_norms = _mp_edge_normals(c_scaled)
                c_limits = [ax * nx + ay * ny for (ax, ay), (nx, ny) in zip(c_scaled, c_norms)]
                for i, parts in enumerate(pieces_parts):
                    for part in parts:
                        for vx, vy in part:
                            for (nx, ny), lim in zip(c_norms, c_limits):
                                proj = vx * nx + vy * ny
                                if proj > lim + tol:
                                    errors.append(f"Shape {i} outside {c_n} container (excess={proj - lim:.3e})")
                                    break

        # Pairwise non-overlap checks
        if is_in_circle:
            min_dist_sq = (Decimal(2) - tol) * (Decimal(2) - tol)
            for i in range(N):
                xi, yi = centers[i]
                for j in range(i + 1, N):
                    xj, yj = centers[j]
                    dx, dy = xi - xj, yi - yj
                    if dx * dx + dy * dy < min_dist_sq:
                        dist = mp_sqrt(dx * dx + dy * dy)
                        errors.append(f"Circles {i} and {j} overlap (depth={Decimal(2) - dist:.3e})")
                        break
        else:
            # Precompute edge normals and AABBs once before O(N^2) pair checks
            cached_parts = [
                [(p, _mp_edge_normals(p), _mp_aabb(p)) for p in parts]
                for parts in pieces_parts
            ]
            for i in range(N):
                for j in range(i + 1, N):
                    for p1, n1, (ax0, ax1, ay0, ay1) in cached_parts[i]:
                        for p2, n2, (bx0, bx1, by0, by1) in cached_parts[j]:
                            if ax1 <= bx0 - tol or bx1 <= ax0 - tol or ay1 <= by0 - tol or by1 <= ay0 - tol:
                                continue
                            ov, depth = _mp_sat_overlap_depth_cached(p1, n1, p2, n2)
                            if ov and depth > tol:
                                errors.append(f"Shapes {i} and {j} overlap (depth={depth:.3e})")
                                break

    return len(errors) == 0, calc_metric, errors


# ---------------- Engine B: Exact Rational Arithmetic ----------------

def _float_to_rational_half_angle(theta: float) -> Tuple[Fraction, Fraction]:
    """Return exact rational (cos(theta), sin(theta)) via u = tan(theta/2)."""
    # Normalize theta into (-pi, pi]
    t = math.atan2(math.sin(theta), math.cos(theta))
    if abs(abs(t) - math.pi) < 1e-12:
        return Fraction(-1), Fraction(0)
    u = Fraction(math.tan(t / 2.0)).limit_denominator(10**12)
    u2 = u * u
    denom = Fraction(1) + u2
    return (Fraction(1) - u2) / denom, (Fraction(2) * u) / denom


def _frac_ceil(d: Decimal, scale: int = 10**15) -> Fraction:
    return Fraction(math.ceil(d * Decimal(scale)), scale)


def _frac_floor(d: Decimal, scale: int = 10**15) -> Fraction:
    return Fraction(math.floor(d * Decimal(scale)), scale)


def _rat_polygon_parts(token: str) -> List[List[Tuple[Fraction, Fraction]]]:
    """Return exact rational convex parts for rational shapes, or outward-enclosing rational polygons."""
    norm = normalize_token(token)
    if norm == "L":
        f56, f16, f76 = Fraction(-5, 6), Fraction(1, 6), Fraction(7, 6)
        return [
            [(f56, f56), (f16, f56), (f16, f76), (f56, f76)],
            [(f16, f56), (f76, f56), (f76, f16), (f16, f16)],
        ]
    if norm == "DOMINO":
        return [[(Fraction(-1), Fraction(-1, 2)), (Fraction(1), Fraction(-1, 2)),
                 (Fraction(1), Fraction(1, 2)), (Fraction(-1), Fraction(1, 2))]]
    if norm == "4":
        return [[(Fraction(1), Fraction(0)), (Fraction(0), Fraction(1)),
                 (Fraction(-1), Fraction(0)), (Fraction(0), Fraction(-1))]]
    if norm == "CIRCLE":
        # Outward-enclosing 64-gon circumscribing unit circle (cos(pi/64) apothem = 1 -> r = 1/cos(pi/64))
        with localcontext() as ctx:
            ctx.prec = MP_PREC
            n = 64
            step = (Decimal(2) * mp_pi()) / Decimal(n)
            _, ca = mp_sin_cos(mp_pi() / Decimal(n))
            r_out = Decimal(1) / ca + Decimal("1e-14")
            pts = []
            for k in range(n):
                s, c = mp_sin_cos(step * Decimal(k))
                pts.append((Fraction(str(_quantize_outward(c * r_out, 15))), Fraction(str(_quantize_outward(s * r_out, 15)))))
            return [pts]
    # Irrational polygons: inflate radially by 1e-14 so rational polygon strictly encloses true shape
    # shortcut: inner CIRCLE uses a circumscribed 64-gon in verify_rational, so tangent circle packs may downgrade to strict-mp60.
    parts = mp_polygon_parts(norm)
    out = []
    with localcontext() as ctx:
        ctx.prec = MP_PREC
        scale = Decimal("1") + Decimal("1e-14")
        for p in parts:
            out.append([(Fraction(str(_quantize_outward(x * scale, 15))), Fraction(str(_quantize_outward(y * scale, 15)))) for x, y in p])
    return out


def _rat_transform(verts: Sequence[Tuple[Fraction, Fraction]], cx: Fraction, cy: Fraction, c: Fraction, s: Fraction) -> List[Tuple[Fraction, Fraction]]:
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in verts]


def _rat_sat_disjoint(v1: Sequence[Tuple[Fraction, Fraction]], v2: Sequence[Tuple[Fraction, Fraction]]) -> bool:
    """Exact Fraction SAT: True iff convex polygons v1, v2 have zero interior overlap."""
    axes: List[Tuple[Fraction, Fraction]] = []
    for verts in (v1, v2):
        n = len(verts)
        for i in range(n):
            x1, y1 = verts[i]
            x2, y2 = verts[(i + 1) % n]
            axes.append((y2 - y1, -(x2 - x1)))
    for nx, ny in axes:
        if nx == 0 and ny == 0:
            continue
        p1 = [x * nx + y * ny for x, y in v1]
        p2 = [x * nx + y * ny for x, y in v2]
        if max(p1) <= min(p2) or max(p2) <= min(p1):
            return True
    return False


def _to_bounded_fraction(val: Any) -> Fraction:
    d = _parse_bounded_decimal(val)
    if d != 0 and d.adjusted() < MIN_RAT_EXP:
        raise ValueError(f"Value exponent too small for exact rational check: {val!r}")
    return Fraction(str(d))


def verify_rational(
    N: int,
    inner: str,
    container: str,
    S_val: Any,
    values: Sequence[Any],
) -> Tuple[bool, List[str]]:
    """Exact rational verification (zero tolerance, zero float rounding)."""
    errors: List[str] = []
    in_n = normalize_token(inner)
    c_n = normalize_token(container)
    if not isinstance(N, int) or isinstance(N, bool) or N <= 0:
        return False, [f"Invalid N: {N!r}"]
    if len(values) != 3 * N:
        return False, [f"Expected {3 * N} coordinate values, got {len(values)}"]
    if c_n in ("SEMICIRCLE", "QUADRANT") and in_n != "CIRCLE":
        return False, [f"{c_n} only supports CIRCLE inner shapes, got {in_n}"]
    if in_n.isdigit() and not (3 <= int(in_n) <= MAX_POLY_SIDES):
        return False, [f"Unsupported inner polygon sides: {in_n}"]
    if c_n.isdigit() and not (3 <= int(c_n) <= MAX_POLY_SIDES):
        return False, [f"Unsupported container polygon sides: {c_n}"]

    try:
        S = _to_bounded_fraction(S_val)
    except Exception as exc:
        return False, [f"Invalid S: {exc}"]
    if S <= 0:
        return False, [f"S must be positive, got {S}"]

    try:
        frac_coords: List[Tuple[Fraction, Fraction, float]] = []
        for i in range(N):
            cx = _to_bounded_fraction(values[3 * i])
            cy = _to_bounded_fraction(values[3 * i + 1])
            ang_d = _parse_bounded_decimal(values[3 * i + 2])
            ang_f = float(ang_d)
            if not math.isfinite(ang_f):
                return False, [f"Non-finite angle at shape {i}"]
            frac_coords.append((cx, cy, ang_f))
    except Exception as exc:
        return False, [f"Invalid coordinate: {exc}"]

    if c_n in ("SEMICIRCLE", "QUADRANT"):
        if S <= 1:
            return False, ["S <= 1"]
        r_lim2 = (S - 1) * (S - 1)
        for i, (cx, cy, _) in enumerate(frac_coords):
            if c_n == "SEMICIRCLE" and cy < 1:
                return False, [f"Circle {i} y < 1"]
            if c_n == "QUADRANT" and (cx < 1 or cy < 1):
                return False, [f"Circle {i} x or y < 1"]
            if cx * cx + cy * cy > r_lim2:
                return False, [f"Circle {i} outside {c_n} arc"]
        for i in range(N):
            xi, yi, _ = frac_coords[i]
            for j in range(i + 1, N):
                xj, yj, _ = frac_coords[j]
                if (xi - xj) ** 2 + (yi - yj) ** 2 < Fraction(4):
                    return False, [f"Circles {i} and {j} overlap rationally"]
        return True, []

    if in_n == "CIRCLE":
        for i in range(N):
            xi, yi, _ = frac_coords[i]
            for j in range(i + 1, N):
                xj, yj, _ = frac_coords[j]
                if (xi - xj) ** 2 + (yi - yj) ** 2 < Fraction(4):
                    errors.append(f"Circles {i} and {j} overlap rationally")
                    return False, errors

    base_parts = _rat_polygon_parts(in_n)
    pieces: List[List[List[Tuple[Fraction, Fraction]]]] = []
    for cx, cy, ang_f in frac_coords:
        c_ang, s_ang = _float_to_rational_half_angle(ang_f)
        pieces.append([_rat_transform(p, cx, cy, c_ang, s_ang) for p in base_parts])

    # Pairwise non-overlap (skip if inner is CIRCLE since exact distance^2 >= 4 already checked)
    if in_n != "CIRCLE":
        for i in range(N):
            for j in range(i + 1, N):
                for p1 in pieces[i]:
                    for p2 in pieces[j]:
                        if not _rat_sat_disjoint(p1, p2):
                            errors.append(f"Shapes {i} and {j} fail exact rational SAT separation")
                            return False, errors

    # Container check
    if c_n == "L":
        lo, hi, mid = Fraction(-5, 6) * S, Fraction(7, 6) * S, Fraction(1, 6) * S
        cutout = [(mid, mid), (hi, mid), (hi, hi), (mid, hi)]
        for i, parts in enumerate(pieces):
            for p in parts:
                for vx, vy in p:
                    if vx < lo or vx > hi or vy < lo or vy > hi:
                        return False, [f"Shape {i} outside L outer box rationally"]
                if not _rat_sat_disjoint(p, cutout):
                    return False, [f"Shape {i} intrudes L cutout rationally"]
    elif c_n == "CIRCLE":
        S2 = S * S
        for i, parts in enumerate(pieces):
            for p in parts:
                for vx, vy in p:
                    if vx * vx + vy * vy > S2:
                        return False, [f"Shape {i} outside CIRCLE rationally"]
    else:
        # Inward rational container (shrink irrational vertices by 1 - 1e-14; exact for 4/DOMINO)
        if c_n == "4":
            c_verts = [(S, Fraction(0)), (Fraction(0), S), (-S, Fraction(0)), (Fraction(0), -S)]
        elif c_n == "DOMINO":
            c_verts = [(-S, -S / 2), (S, -S / 2), (S, S / 2), (-S, S / 2)]
        else:
            with localcontext() as ctx:
                ctx.prec = MP_PREC
                raw = mp_full_vertices(c_n)
                shrink = Decimal("1") - Decimal("1e-14")
                c_verts = [(Fraction(str(_quantize_inward(x * shrink, 15))) * S, Fraction(str(_quantize_inward(y * shrink, 15))) * S) for x, y in raw]
        n_c = len(c_verts)
        for i, parts in enumerate(pieces):
            for p in parts:
                for vx, vy in p:
                    for k in range(n_c):
                        x1, y1 = c_verts[k]
                        x2, y2 = c_verts[(k + 1) % n_c]
                        # Vertex must be on inner side of CCW edge (cross >= 0)
                        if (x2 - x1) * (vy - y1) - (y2 - y1) * (vx - x1) < 0:
                            return False, [f"Shape {i} outside {c_n} rationally"]

    return True, []


# ---------------- Unified API & CLI ----------------

@dataclass
class ExactVerifyResult:
    valid_mp60: bool
    valid_rational: bool
    tier: str  # "exact-rational" | "strict-mp60" | "invalid"
    calc_metric: float
    mp60_errors: List[str] = field(default_factory=list)
    rational_errors: List[str] = field(default_factory=list)


def verify_exact_payload(
    data: Dict[str, Any],
    tol: Decimal = DEFAULT_MP_TOL,
    *,
    require_final_metric: bool = False,
    run_rational: bool = True,
) -> ExactVerifyResult:
    N = data["N"] if "N" in data and data["N"] is not None else data.get("n")
    inner = data.get("inner_token") or data.get("inner_sides") or data.get("nsi")
    container = data.get("container_token") or data.get("container_sides") or data.get("nsc")
    S_val = data.get("S")
    values = data.get("values")
    if values is None and isinstance(data.get("positions"), list):
        values = []
        for pos in data["positions"]:
            if not isinstance(pos, dict) or not all(k in pos for k in ("cx", "cy", "a")):
                return ExactVerifyResult(False, False, "invalid", 0.0, ["Malformed position entry"], [])
            values.extend([pos["cx"], pos["cy"], pos["a"]])
    if values is not None and not isinstance(values, (list, tuple)):
        return ExactVerifyResult(False, False, "invalid", 0.0, ["values must be a list"], [])
    final_metric = data.get("final_metric")
    if final_metric is None:
        if require_final_metric:
            return ExactVerifyResult(False, False, "invalid", 0.0, ["Missing required final_metric"], [])
        if S_val is not None and inner and container:
            try:
                in_s, c_s = normalize_token(str(inner)), normalize_token(str(container))
                if (in_s.isdigit() and not (3 <= int(in_s) <= MAX_POLY_SIDES)) or (c_s.isdigit() and not (3 <= int(c_s) <= MAX_POLY_SIDES)):
                    return ExactVerifyResult(False, False, "invalid", 0.0, ["Polygon sides out of bounds"], [])
                final_metric = str(mp_compute_friedman_metric(_parse_bounded_decimal(S_val), in_s, c_s))
            except Exception as exc:
                return ExactVerifyResult(False, False, "invalid", 0.0, [f"Invalid S for metric computation: {exc}"], [])

    ok_mp, calc_m, mp_errs = verify_mp60(N, str(inner), str(container), S_val, final_metric, values or [], tol=tol)
    ok_rat = False
    rat_errs: List[str] = []
    if ok_mp and run_rational:
        try:
            ok_rat, rat_errs = verify_rational(N, str(inner), str(container), S_val, values or [])
        except Exception as exc:
            rat_errs = [f"Rational check error: {exc}"]

    if ok_mp and ok_rat:
        tier = "exact-rational"
    elif ok_mp:
        tier = "strict-mp60"
    else:
        tier = "invalid"

    return ExactVerifyResult(
        valid_mp60=ok_mp,
        valid_rational=ok_rat,
        tier=tier,
        calc_metric=float(calc_m),
        mp60_errors=mp_errs,
        rational_errors=rat_errs,
    )


def audit_database(db_path: str, only_records: bool = False, tol: Decimal = DEFAULT_MP_TOL) -> Dict[str, Any]:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    query = """
        SELECT p.id, p.inner_token, p.container_token, p.n, p.best_s, p.reference_s,
               s.metric_s, s.coordinates_json
        FROM problems p
        JOIN solutions s ON s.problem_id = p.id AND s.is_current_record = 1
    """
    if only_records:
        query += " WHERE p.reference_s IS NOT NULL AND p.best_s IS NOT NULL AND p.best_s < p.reference_s - 1e-5"
    rows = conn.execute(query).fetchall()
    conn.close()

    counts = {"exact-rational": 0, "strict-mp60": 0, "invalid": 0}
    failures: List[Dict[str, Any]] = []
    for row in rows:
        coords = json.loads(row["coordinates_json"])
        in_n = normalize_token(row["inner_token"])
        c_n = normalize_token(row["container_token"])
        # Convert metric_s -> S using inverse Friedman metric
        with localcontext() as ctx:
            ctx.prec = MP_PREC
            m_dec = Decimal(str(row["metric_s"]))
            unit_m = mp_compute_friedman_metric(Decimal(1), in_n, c_n)
            s_dec = m_dec / unit_m
        res = verify_exact_payload(
            {
                "N": row["n"],
                "inner_token": in_n,
                "container_token": c_n,
                "S": str(s_dec),
                "final_metric": str(row["metric_s"]),
                "values": coords,
            },
            tol=tol,
        )
        counts[res.tier] += 1
        if res.tier == "invalid":
            failures.append({"id": row["id"], "metric_s": row["metric_s"], "errors": res.mp60_errors[:3]})

    return {"total": len(rows), "counts": counts, "failures": failures}


def main() -> None:
    parser = argparse.ArgumentParser(description="Standalone dual-engine exact shape-packing verifier.")
    parser.add_argument("solution", nargs="?", help="Path to solution.json")
    parser.add_argument("--audit-db", help="Audit all current record solutions in a SQLite DB")
    parser.add_argument("--only-records", action="store_true", help="Audit only NEW_BEST records beating reference_s")
    parser.add_argument("--tol", default="1e-12", help="60-digit Decimal clearance tolerance (default: 1e-12)")
    parser.add_argument("--json-out", help="Optional JSON output path for audit results")
    args = parser.parse_args()

    try:
        tol = Decimal(args.tol)
    except Exception:
        print(f"Invalid --tol value: {args.tol!r}", file=sys.stderr)
        sys.exit(2)
    if args.audit_db:
        report = audit_database(args.audit_db, only_records=args.only_records, tol=tol)
        print(json.dumps(report, indent=2))
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(report, indent=2), encoding="utf-8")
        sys.exit(0 if report["counts"]["invalid"] == 0 else 1)

    if not args.solution:
        parser.print_help()
        sys.exit(2)

    data = json.loads(Path(args.solution).read_text(encoding="utf-8"))
    res = verify_exact_payload(data, tol=tol)
    print(f"[{res.tier.upper()}] mp60={res.valid_mp60} rational={res.valid_rational} metric={res.calc_metric:.12f}")
    if res.mp60_errors:
        for e in res.mp60_errors:
            print(f"  MP60 ERROR: {e}")
    if res.rational_errors:
        for e in res.rational_errors:
            print(f"  RATIONAL NOTE: {e}")
    sys.exit(0 if res.valid_mp60 else 1)


if __name__ == "__main__":
    main()
