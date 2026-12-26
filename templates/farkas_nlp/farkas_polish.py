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


def main() -> None:
    parser = argparse.ArgumentParser(description="Zero-dependency uniform scaling polisher.")
    parser.add_argument("input", help="Input candidate solution.json")
    parser.add_argument("-o", "--output", required=True, help="Output polished solution.json")
    parser.add_argument("--polish-only", action="store_true", help="Run zero-dep Decimal uniform scaling polish")
    parser.add_argument("--tol", default="1e-12", help="strict-mp60 clearance tolerance (default: 1e-12)")
    parser.add_argument("--max-delta", default="1e-3", help="Maximum relative expansion (default: 1e-3)")
    args = parser.parse_args()

    if not args.polish_only:
        parser.error("Only --polish-only mode is available in Phase 0.")

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    polished = polish_solution(data, tol=Decimal(args.tol), max_delta=Decimal(args.max_delta))
    Path(args.output).write_text(json.dumps(polished, indent=2) + "\n", encoding="utf-8")
    print(f"Polished {args.input} -> {args.output} (S={polished['S']}, final_metric={polished['final_metric']})")


if __name__ == "__main__":
    main()
