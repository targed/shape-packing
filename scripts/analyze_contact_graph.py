#!/usr/bin/env python3
"""Label-invariant contact-graph, degree-sequence, and rattler analyzer for 2D packings.

Stdlib-only; reuses exact geometry helpers from scripts/verify_exact.py.
Usage:
    python3 scripts/analyze_contact_graph.py solution.json [--tol 1e-5] [--json]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
from collections import deque
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple


def _load_verify_exact():
    ve_path = Path(__file__).resolve().parent / "verify_exact.py"
    spec = importlib.util.spec_from_file_location("_sp_verify_exact_cg", ve_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load verify_exact.py from {ve_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


_VE = _load_verify_exact()


def _seg_dist(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom <= 0.0:
        return math.hypot(cx - ax, cy - ay)
    t = max(0.0, min(1.0, ((cx - ax) * dx + (cy - ay) * dy) / denom))
    return math.hypot(cx - (ax + t * dx), cy - (ay + t * dy))


def _orient(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_seg(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> bool:
    return (
        min(ax, bx) - 1e-15 <= px <= max(ax, bx) + 1e-15
        and min(ay, by) - 1e-15 <= py <= max(ay, by) + 1e-15
    )


def _segs_intersect(
    ax: float, ay: float, bx: float, by: float,
    cx: float, cy: float, dx: float, dy: float,
) -> bool:
    o1 = _orient(ax, ay, bx, by, cx, cy)
    o2 = _orient(ax, ay, bx, by, dx, dy)
    o3 = _orient(cx, cy, dx, dy, ax, ay)
    o4 = _orient(cx, cy, dx, dy, bx, by)
    if (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0):
        return True
    if abs(o1) <= 1e-15 and _on_seg(ax, ay, bx, by, cx, cy):
        return True
    if abs(o2) <= 1e-15 and _on_seg(ax, ay, bx, by, dx, dy):
        return True
    if abs(o3) <= 1e-15 and _on_seg(cx, cy, dx, dy, ax, ay):
        return True
    if abs(o4) <= 1e-15 and _on_seg(cx, cy, dx, dy, bx, by):
        return True
    return False


def _point_in_poly(px: float, py: float, poly: Sequence[Tuple[float, float]]) -> bool:
    inside = False
    m = len(poly)
    for i in range(m):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % m]
        if (y1 > py) != (y2 > py):
            x_int = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < x_int:
                inside = not inside
    return inside


def _poly_min_dist(p1: Sequence[Tuple[float, float]], p2: Sequence[Tuple[float, float]]) -> float:
    n1, n2 = len(p1), len(p2)
    for i in range(n1):
        ax, ay = p1[i]
        bx, by = p1[(i + 1) % n1]
        for j in range(n2):
            cx, cy = p2[j]
            dx, dy = p2[(j + 1) % n2]
            if _segs_intersect(ax, ay, bx, by, cx, cy, dx, dy):
                return 0.0
    if _point_in_poly(p1[0][0], p1[0][1], p2) or _point_in_poly(p2[0][0], p2[0][1], p1):
        return 0.0

    best = float("inf")
    for i in range(n1):
        ax, ay = p1[i]
        bx, by = p1[(i + 1) % n1]
        for j in range(n2):
            cx, cy = p2[j]
            d = _seg_dist(ax, ay, bx, by, cx, cy)
            if d < best:
                best = d
    for j in range(n2):
        ax, ay = p2[j]
        bx, by = p2[(j + 1) % n2]
        for i in range(n1):
            cx, cy = p1[i]
            d = _seg_dist(ax, ay, bx, by, cx, cy)
            if d < best:
                best = d
    return best


def _extract_values(data: Dict[str, Any]) -> List[float]:
    if isinstance(data.get("values"), list):
        return [float(v) for v in data["values"]]
    if isinstance(data.get("positions"), list):
        out: List[float] = []
        for pos in data["positions"]:
            out.extend([float(pos["cx"]), float(pos["cy"]), float(pos["a"])])
        return out
    raise ValueError("Solution JSON must contain 'values' or 'positions'.")


def _point_to_poly_boundary_dist(px: float, py: float, poly: Sequence[Tuple[float, float]]) -> float:
    best = float("inf")
    m = len(poly)
    for i in range(m):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % m]
        d = _seg_dist(ax, ay, bx, by, px, py)
        if d < best:
            best = d
    return best


def analyze_contacts(data: Dict[str, Any], contact_tol: float = 1e-5) -> Dict[str, Any]:
    """Compute label-invariant contact graph stats, rattler indices, and connected components."""
    raw_n = data["N"] if "N" in data and data["N"] is not None else data.get("n")
    if isinstance(raw_n, bool) or not isinstance(raw_n, int) or raw_n <= 0:
        raise ValueError(f"Invalid N: {raw_n!r}")
    n = int(raw_n)
    inner = _VE.normalize_token(data.get("inner_token") or data.get("inner_sides") or data.get("nsi") or "")
    container = _VE.normalize_token(data.get("container_token") or data.get("container_sides") or data.get("nsc") or "")
    vals = [float(_VE._parse_bounded_decimal(v)) for v in _extract_values(data)]
    if len(vals) != 3 * n:
        raise ValueError(f"Expected {3 * n} coordinates, got {len(vals)}")
    s_dec = _VE._parse_bounded_decimal(data["S"])
    s_float = float(s_dec)
    if s_float <= 0.0:
        raise ValueError("S must be positive")
    with localcontext() as ctx:
        ctx.prec = _VE.MP_PREC
        metric_s = float(_VE.mp_compute_friedman_metric(s_dec, inner, container))

    tol = float(contact_tol)
    is_inner_circle = inner == "CIRCLE"
    is_cont_circle = container == "CIRCLE"
    is_cont_semi = container == "SEMICIRCLE"
    is_cont_quad = container == "QUADRANT"

    centers: List[Tuple[float, float]] = [(vals[3 * i], vals[3 * i + 1]) for i in range(n)]
    piece_parts: List[List[List[Tuple[float, float]]]] = []
    if not is_inner_circle:
        with localcontext() as ctx:
            ctx.prec = _VE.MP_PREC
            base_parts = _VE.mp_polygon_parts(inner)
            for i in range(n):
                cx_d = Decimal(str(vals[3 * i]))
                cy_d = Decimal(str(vals[3 * i + 1]))
                ang_d = Decimal(str(vals[3 * i + 2]))
                tparts = [[(float(x), float(y)) for x, y in _VE._mp_transform(p, cx_d, cy_d, ang_d)] for p in base_parts]
                piece_parts.append(tparts)

    # Container wall geometry
    cont_verts: List[Tuple[float, float]] = []
    if not (is_cont_circle or is_cont_semi or is_cont_quad):
        with localcontext() as ctx:
            ctx.prec = _VE.MP_PREC
            s_d = Decimal(str(data["S"]))
            cont_verts = [(float(x * s_d), float(y * s_d)) for x, y in _VE.mp_full_vertices(container)]

    adj: List[List[int]] = [[] for _ in range(n)]
    degrees = [0] * n
    edge_count = 0
    min_clearance = float("inf")

    for i in range(n):
        for j in range(i + 1, n):
            if is_inner_circle:
                dist = math.hypot(centers[i][0] - centers[j][0], centers[i][1] - centers[j][1]) - 2.0
            else:
                dist = min(_poly_min_dist(pa, pb) for pa in piece_parts[i] for pb in piece_parts[j])
            if dist < min_clearance:
                min_clearance = dist
            if dist <= tol:
                adj[i].append(j)
                adj[j].append(i)
                degrees[i] += 1
                degrees[j] += 1
                edge_count += 1

    wall_contact_count = 0
    wall_degrees = [0] * n
    for i in range(n):
        cx, cy = centers[i]
        wall_dists: List[float] = []
        if is_inner_circle:
            if is_cont_circle:
                wall_dists.append((s_float - 1.0) - math.hypot(cx, cy))
            elif is_cont_semi:
                wall_dists.append((s_float - 1.0) - math.hypot(cx, cy))
                wall_dists.append(cy - 1.0)
            elif is_cont_quad:
                wall_dists.append((s_float - 1.0) - math.hypot(cx, cy))
                wall_dists.append(cy - 1.0)
                wall_dists.append(cx - 1.0)
            else:
                inside = _point_in_poly(cx, cy, cont_verts)
                for e_idx in range(len(cont_verts)):
                    ax, ay = cont_verts[e_idx]
                    bx, by = cont_verts[(e_idx + 1) % len(cont_verts)]
                    d = _seg_dist(ax, ay, bx, by, cx, cy) - 1.0
                    wall_dists.append(d if inside else -abs(d) - 1.0)
        elif is_cont_circle:
            verts_i = [v for part in piece_parts[i] for v in part]
            wall_dists.append(s_float - max(math.hypot(vx, vy) for vx, vy in verts_i))
        elif cont_verts:
            verts_i = [v for part in piece_parts[i] for v in part]
            for e_idx in range(len(cont_verts)):
                ax, ay = cont_verts[e_idx]
                bx, by = cont_verts[(e_idx + 1) % len(cont_verts)]
                min_edge_d = min(
                    (_seg_dist(ax, ay, bx, by, vx, vy) if _point_in_poly(vx, vy, cont_verts) else -_seg_dist(ax, ay, bx, by, vx, vy))
                    for vx, vy in verts_i
                )
                wall_dists.append(min_edge_d)
        if wall_dists:
            min_clearance = min(min_clearance, min(wall_dists))
            hits = sum(1 for d in wall_dists if d <= tol)
            wall_degrees[i] += hits
            wall_contact_count += hits

    rattler_indices = [i for i in range(n) if (degrees[i] + wall_degrees[i]) < 3]

    # Connected components via BFS
    seen = [False] * n
    components = 0
    for start in range(n):
        if seen[start]:
            continue
        components += 1
        q: deque[int] = deque([start])
        seen[start] = True
        while q:
            u = q.popleft()
            for v in adj[u]:
                if not seen[v]:
                    seen[v] = True
                    q.append(v)

    if min_clearance == float("inf"):
        min_clearance = 0.0

    hint = (
        "All pieces jammed (0 rattlers)."
        if not rattler_indices
        else f"{len(rattler_indices)} potential rattler(s) with <3 total contacts; try shaking/re-seeding local neighborhoods."
    )
    return {
        "problem": f"{n}_{inner}_in_{container}",
        "n": n,
        "metric_s": round(metric_s, 12),
        "contact_tol": tol,
        "edge_count": edge_count,
        "wall_contact_count": wall_contact_count,
        "degree_sequence_sorted": sorted(degrees),
        "rattler_indices": rattler_indices,
        "connected_components": components,
        "min_clearance": round(min_clearance, 12),
        "summary_hint": hint,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze contact graph and rattlers for a 2D packing JSON.")
    parser.add_argument("solution", help="Path to solution.json")
    parser.add_argument("--tol", type=float, default=1e-5, help="Contact distance tolerance (default: 1e-5)")
    parser.add_argument("--json", action="store_true", help="Output JSON (default: compact JSON)")
    args = parser.parse_args()

    data = json.loads(Path(args.solution).read_text(encoding="utf-8"))
    report = analyze_contacts(data, contact_tol=args.tol)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
