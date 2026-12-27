#!/usr/bin/env python3
"""Zero-dependency uniform scaling polisher for 2D shape packing solutions.

Given a near-valid candidate packing (e.g. 1e-8 micro-overlap from f64 SLSQP or
gradient descent), binary-searches the smallest uniform expansion (1 + delta)
applied simultaneously to container scale S AND piece centers (cx, cy) while
keeping unit piece sizes and angles fixed, until scripts/verify_exact.py passes
strict-mp60 at <= 1e-12 clearance.

Usage:
    python3 templates/farkas_nlp/farkas_polish.py --polish-only input.json -o output.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any, Dict


def _load_verify_exact():
    ve_path = Path(__file__).resolve().parents[2] / "scripts" / "verify_exact.py"
    spec = importlib.util.spec_from_file_location("_verify_exact_polish", ve_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load verify_exact.py from {ve_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


_VE = _load_verify_exact()


def _extract_values(data: Dict[str, Any]) -> list[Any]:
    if "values" in data and isinstance(data["values"], list):
        return list(data["values"])
    if "positions" in data and isinstance(data["positions"], list):
        out: list[Any] = []
        for pos in data["positions"]:
            out.extend([pos["cx"], pos["cy"], pos["a"]])
        return out
    raise ValueError("Input JSON must contain 'values' or 'positions'.")


def _scale_payload(
    data: Dict[str, Any],
    base_S: Decimal,
    base_values: list[Decimal],
    delta: Decimal,
    inner: str,
    container: str,
    N: int,
) -> Dict[str, Any]:
    with localcontext() as ctx:
        ctx.prec = _VE.MP_PREC
        factor = Decimal(1) + delta
        new_S = base_S * factor
        new_values: list[float] = []
        for i in range(N):
            new_values.append(float(base_values[3 * i] * factor))
            new_values.append(float(base_values[3 * i + 1] * factor))
            new_values.append(float(base_values[3 * i + 2]))
        new_metric = _VE.mp_compute_friedman_metric(new_S, inner, container)
    out = dict(data)
    out.pop("positions", None)
    out["N"] = N
    out["inner_token"] = inner
    out["container_token"] = container
    out["S"] = float(new_S)
    out["final_metric"] = float(new_metric)
    out["values"] = new_values
    return out


def polish_solution(
    data: Dict[str, Any],
    *,
    tol: Decimal = Decimal("1e-12"),
    max_delta: Decimal = Decimal("1e-3"),
    iterations: int = 50,
) -> Dict[str, Any]:
    N = data["N"] if "N" in data and data["N"] is not None else data.get("n")
    inner = _VE.normalize_token(data.get("inner_token") or data.get("inner_sides") or data.get("nsi") or "")
    container = _VE.normalize_token(data.get("container_token") or data.get("container_sides") or data.get("nsc") or "")
    raw_vals = _extract_values(data)
    if not isinstance(N, int) or isinstance(N, bool) or N <= 0 or len(raw_vals) != 3 * N:
        raise ValueError(f"Invalid N ({N!r}) or values length ({len(raw_vals)})")

    base_S = _VE._parse_bounded_decimal(data["S"])
    base_vals = [_VE._parse_bounded_decimal(v) for v in raw_vals]

    # Check delta=0 first (already valid).
    cand0 = _scale_payload(data, base_S, base_vals, Decimal(0), inner, container, N)
    if _VE.verify_exact_payload(cand0, tol=tol, run_rational=False).valid_mp60:
        return cand0

    # Confirm max_delta actually repairs the packing before binary searching.
    cand_hi = _scale_payload(data, base_S, base_vals, max_delta, inner, container, N)
    if not _VE.verify_exact_payload(cand_hi, tol=tol, run_rational=False).valid_mp60:
        raise ValueError(f"Candidate still invalid at max_delta={max_delta}")

    lo = Decimal(0)
    hi = max_delta
    best = cand_hi
    with localcontext() as ctx:
        ctx.prec = _VE.MP_PREC
        for _ in range(iterations):
            mid = (lo + hi) / Decimal(2)
            cand = _scale_payload(data, base_S, base_vals, mid, inner, container, N)
            if _VE.verify_exact_payload(cand, tol=tol, run_rational=False).valid_mp60:
                hi = mid
                best = cand
            else:
                lo = mid
    return best


def _solve_with_scipy(data: Dict[str, Any], *, symmetry_breaking: bool = False, maxiter: int = 200) -> Dict[str, Any]:
    """Optional local SLSQP solver stage followed by Stage 2 exact uniform scaling polish."""
    try:
        import numpy as np
        from scipy.optimize import minimize
    except ImportError as exc:
        raise RuntimeError("Install numpy and scipy (templates/farkas_nlp/requirements.txt) for --solve mode.") from exc

    raw_n = data["N"] if "N" in data and data["N"] is not None else data.get("n")
    inner = _VE.normalize_token(data.get("inner_token") or data.get("inner_sides") or data.get("nsi") or "")
    container = _VE.normalize_token(data.get("container_token") or data.get("container_sides") or data.get("nsc") or "")
    if not isinstance(raw_n, int) or isinstance(raw_n, bool) or raw_n <= 0:
        raise ValueError(f"Invalid N: {raw_n!r}")
    n = int(raw_n)
    vals = [float(v) for v in _extract_values(data)]
    if len(vals) != 3 * n:
        raise ValueError(f"Expected {3 * n} values, got {len(vals)}")
    s0 = float(data["S"])

    repo_root = Path(__file__).resolve().parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from src.shape_packing.geometry import get_shape_convex_parts, get_shape_geometry, polygon_normals, sat_check_overlap, transform_polygon

    is_inner_c = inner == "CIRCLE"
    is_cont_c = container == "CIRCLE"
    is_cont_semi = container == "SEMICIRCLE"
    is_cont_quad = container == "QUADRANT"
    is_cont_l = container == "L"

    if is_cont_semi or is_cont_quad:
        if not is_inner_c:
            raise ValueError(f"Curved container {container} only supports CIRCLE inner shapes.")
        in_verts = None
        base_parts = []
        cont_normals = None
        cont_radii = None
    else:
        in_verts = None if is_inner_c else get_shape_geometry(inner)[1]
        base_parts = [] if is_inner_c else get_shape_convex_parts(inner)
        if is_cont_c or is_cont_l:
            cont_normals = None
            cont_radii = None
        else:
            _, _, cont_normals, cont_radii = get_shape_geometry(container)

    def _obj(x):
        s_val = float(x[0])
        if not (s_val > 0.0 and np.isfinite(s_val)):
            return 1e9
        pen = 0.0
        parts_list = []
        norms_list = []
        centers = []
        for i in range(n):
            cx, cy, ang = float(x[1 + 3 * i]), float(x[2 + 3 * i]), float(x[3 + 3 * i])
            centers.append((cx, cy))
            if not is_inner_c:
                tparts = [transform_polygon(p, cx, cy, ang) for p, _ in base_parts]
                tnorms = [polygon_normals(p) for p in tparts]
                parts_list.append(tparts)
                norms_list.append(tnorms)
                for poly in tparts:
                    if is_cont_c:
                        r = np.hypot(poly[:, 0], poly[:, 1])
                        over = np.maximum(0.0, r - s_val)
                        pen += float(np.sum(over * over))
                    elif is_cont_l:
                        lo, hi = -5.0 * s_val / 6.0, 7.0 * s_val / 6.0
                        cut = s_val / 6.0
                        pen += float(np.sum(np.maximum(0.0, lo - poly[:, 0]) ** 2))
                        pen += float(np.sum(np.maximum(0.0, poly[:, 0] - hi) ** 2))
                        pen += float(np.sum(np.maximum(0.0, lo - poly[:, 1]) ** 2))
                        pen += float(np.sum(np.maximum(0.0, poly[:, 1] - hi) ** 2))
                        in_cut = (poly[:, 0] > cut) & (poly[:, 1] > cut)
                        if np.any(in_cut):
                            dx = poly[in_cut, 0] - cut
                            dy = poly[in_cut, 1] - cut
                            pen += float(np.sum(np.minimum(dx, dy) ** 2))
                    else:
                        dots = poly @ cont_normals.T - (s_val * cont_radii)
                        over = np.maximum(0.0, dots)
                        pen += float(np.sum(over * over))
        for i in range(n):
            for j in range(i + 1, n):
                if is_inner_c:
                    d = float(np.hypot(centers[i][0] - centers[j][0], centers[i][1] - centers[j][1]))
                    if d < 2.0:
                        pen += (2.0 - d) ** 2
                else:
                    for pi, ni in zip(parts_list[i], norms_list[i]):
                        for pj, nj in zip(parts_list[j], norms_list[j]):
                            ov, depth = sat_check_overlap(pi, pj, ni, nj, tolerance=0.0)
                            if ov:
                                pen += float(depth) ** 2
        if is_inner_c:
            for cx, cy in centers:
                if is_cont_c:
                    d = float(np.hypot(cx, cy)) + 1.0
                    if d > s_val:
                        pen += (d - s_val) ** 2
                elif is_cont_semi:
                    d = float(np.hypot(cx, cy)) + 1.0
                    if d > s_val:
                        pen += (d - s_val) ** 2
                    if cy < 1.0:
                        pen += (1.0 - cy) ** 2
                elif is_cont_quad:
                    d = float(np.hypot(cx, cy)) + 1.0
                    if d > s_val:
                        pen += (d - s_val) ** 2
                    if cy < 1.0:
                        pen += (1.0 - cy) ** 2
                    if cx < 1.0:
                        pen += (1.0 - cx) ** 2
                elif is_cont_l:
                    lo, hi, cut = -5.0 * s_val / 6.0, 7.0 * s_val / 6.0, s_val / 6.0
                    pen += max(0.0, (lo + 1.0) - cx) ** 2 + max(0.0, cx - (hi - 1.0)) ** 2
                    pen += max(0.0, (lo + 1.0) - cy) ** 2 + max(0.0, cy - (hi - 1.0)) ** 2
                    if cx > cut - 1.0 and cy > cut - 1.0:
                        pen += min(cx - (cut - 1.0), cy - (cut - 1.0)) ** 2
                else:
                    dots = np.array([cx, cy]) @ cont_normals.T + 1.0 - (s_val * cont_radii)
                    over = np.maximum(0.0, dots)
                    pen += float(np.sum(over * over))
        return s_val + 1e4 * pen

    x0 = np.array([s0] + vals, dtype=float)
    bounds = [(1e-3, s0 * 2.0)] + [(-s0 * 2.0, s0 * 2.0), (-s0 * 2.0, s0 * 2.0), (-2.0 * np.pi, 2.0 * np.pi)] * n
    res = minimize(_obj, x0, method="SLSQP", bounds=bounds, options={"maxiter": maxiter, "ftol": 1e-10})
    s_opt = float(res.x[0])
    v_opt = [float(v) for v in res.x[1:]]
    if not np.isfinite(s_opt) or s_opt <= 0.0 or not all(np.isfinite(v) for v in v_opt):
        raise ValueError("SLSQP diverged to non-finite values.")
    with localcontext() as ctx:
        ctx.prec = _VE.MP_PREC
        metric_opt = float(_VE.mp_compute_friedman_metric(Decimal(str(s_opt)), inner, container))
    cand = {
        "N": n,
        "inner_token": inner,
        "container_token": container,
        "S": s_opt,
        "final_metric": metric_opt,
        "values": v_opt,
    }
    return polish_solution(cand, max_delta=Decimal("0.5"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Uniform scaling polisher and optional local Farkas/SLSQP solver.")
    parser.add_argument("input", help="Input candidate solution.json")
    parser.add_argument("-o", "--output", required=True, help="Output polished solution.json")
    parser.add_argument("--polish-only", action="store_true", help="Run zero-dep Decimal uniform scaling polish")
    parser.add_argument("--solve", action="store_true", help="Run optional local SciPy SLSQP solve then exact polish")
    parser.add_argument("--symmetry-breaking", action="store_true", help="Enable optional symmetry breaking (default: off)")
    parser.add_argument("--tol", default="1e-12", help="strict-mp60 clearance tolerance (default: 1e-12)")
    parser.add_argument("--max-delta", default="1e-3", help="Maximum relative expansion (default: 1e-3)")
    args = parser.parse_args()

    if not args.polish_only and not args.solve:
        parser.error("Specify --polish-only or --solve.")

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    if args.solve:
        polished = _solve_with_scipy(data, symmetry_breaking=args.symmetry_breaking)
    else:
        polished = polish_solution(data, tol=Decimal(args.tol), max_delta=Decimal(args.max_delta))
    Path(args.output).write_text(json.dumps(polished, indent=2) + "\n", encoding="utf-8")
    print(f"Polished {args.input} -> {args.output} (S={polished['S']}, final_metric={polished['final_metric']})")


if __name__ == "__main__":
    main()
