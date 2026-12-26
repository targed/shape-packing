from __future__ import annotations

import json
import math
import os
import glob
from typing import Any, Dict, List, Optional, Tuple, Set, Union
from .packing_config import PACKING_VERIFICATION_DIR, PRIORITY_QUEUE_PATH
from .catalog import canonical_problem_id, normalize_token, shape_area, list_frontier_families

def polygon_area(sides: int, side_length: float) -> float:
    # Area = (1/4) * n * s^2 * cot(pi/n)
    return 0.25 * sides * (side_length ** 2) / math.tan(math.pi / sides)

def get_shape_area(shape_token: str, size: float) -> Optional[float]:
    """
    Calculate the area of a shape given its token and a size parameter.
    Delegates to shared shape catalog for consistent coverage across all shapes.
    """
    return shape_area(shape_token, size)


def compute_lower_bound_and_gap(
    inner: str,
    container: str,
    n: int,
    best_value: Optional[float],
    single_best: Optional[float] = None,
    prev_proved_best: Optional[float] = None,
    is_covering: bool = False,
) -> Tuple[float, float, float]:
    """Compute (density, lower_bound_s, gap_ratio) for a packing/covering instance."""
    in_tok = normalize_token(inner)
    c_tok = normalize_token(container)
    inner_area_unit = get_shape_area(in_tok, 1.0)
    unit_c_area = get_shape_area(c_tok, 1.0)
    if inner_area_unit is None or unit_c_area is None or unit_c_area <= 0:
        return (0.0, 0.0, 0.0)

    total_inner_area = float(n) * inner_area_unit
    two_s_l_rule = c_tok == "L" and in_tok in {"4", "CIRCLE"}

    lb_area = 0.0
    if not is_covering:
        lb_s = math.sqrt(max(0.0, total_inner_area / unit_c_area))
        lb_area = lb_s * 2.0 if two_s_l_rule else lb_s
    lb_single = float(single_best) if (not is_covering and single_best is not None and single_best > 0) else 0.0
    lb_mono = float(prev_proved_best) if (not is_covering and prev_proved_best is not None and prev_proved_best > 0) else 0.0
    lower_bound_s = max(lb_area, lb_single, lb_mono)

    if best_value is None or best_value <= 0:
        return (0.0, lower_bound_s, 0.0)

    container_size = best_value / 2.0 if two_s_l_rule else best_value
    container_area_val = get_shape_area(c_tok, container_size)
    if container_area_val is None or container_area_val <= 0:
        return (0.0, lower_bound_s, 0.0)

    if is_covering:
        density = container_area_val / total_inner_area if total_inner_area > 0 else float("inf")
        gap_ratio = 0.0
    else:
        density = total_inner_area / container_area_val
        gap_ratio = max(0.0, (best_value - lower_bound_s) / best_value) if lower_bound_s > 0 else 0.0

    return (density, lower_bound_s, gap_ratio)

def generate_queue(verif_dir=None, out_path=None):
    queue = []
    
    if verif_dir is None:
        verif_dir = PACKING_VERIFICATION_DIR
        if not os.path.exists(verif_dir):
            if os.path.exists(os.path.join("data", "packingVerification")):
                verif_dir = os.path.join("data", "packingVerification")
            elif os.path.exists("packingVerification"):
                verif_dir = "packingVerification"
    if out_path is None:
        out_path = PRIORITY_QUEUE_PATH
        
    if not os.path.exists(verif_dir):
        print(f"Verification directory not found: {verif_dir}")
        return
        
    json_files = glob.glob(os.path.join(verif_dir, "*.json"))
    
    # Build per-family N->best_value lookup for monotonicity lower bound
    family_best: dict = {}
    for filepath in json_files:
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            if not isinstance(raw, list):
                continue
            for entry in raw:
                in_s = entry.get("inner_shape", "")
                c_s = entry.get("container_shape", "").replace(" (covering)", "")
                n_val = entry.get("N")
                bv = entry.get("best_value")
                st = (entry.get("status") or "").strip().lower()
                if in_s and c_s and n_val is not None and bv is not None:
                    try:
                        key = (normalize_token(in_s), normalize_token(c_s))
                        family_best.setdefault(key, {})[int(n_val)] = (float(bv), st)
                    except (ValueError, TypeError):
                        pass
        except Exception:
            pass

    for filepath in json_files:
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if not isinstance(data, list):
                    continue
                
                for item in data:
                    our_problem = (item.get("our_problem") or "").strip()
                    if not our_problem:
                        continue
                        
                    status = (item.get("status") or "").strip().lower()
                    if status in ("trivial", "proved_optimal"):
                        continue
                        
                    best_value = item.get("best_value")
                    if best_value is None:
                        continue
                    try:
                        best_value = float(best_value)
                    except (ValueError, TypeError):
                        continue
                        
                    inner_shape = item.get("inner_shape", "")
                    container_shape = item.get("container_shape", "").replace(" (covering)", "")
                    N = item.get("N")
                    
                    if not inner_shape or not container_shape or N is None:
                        continue
                    if "cov" not in our_problem.lower():
                        try:
                            our_problem = canonical_problem_id(int(N), inner_shape, container_shape)
                        except (ValueError, TypeError):
                            pass
                        
                    inner_area_unit = get_shape_area(inner_shape, 1.0)
                    container_size = (
                        best_value / 2.0
                        if normalize_token(container_shape) == "L"
                        and normalize_token(inner_shape) in {"4", "CIRCLE"}
                        else best_value
                    )
                    container_area_val = get_shape_area(container_shape, container_size)
                    
                    if inner_area_unit is None or container_area_val is None:
                        # Cannot compute mathematical density for this shape pair (e.g. minrect, rigid)
                        # Push to a default priority or skip.
                        continue
                        
                    total_inner_area = N * inner_area_unit
                    
                    is_covering = "cov" in our_problem.lower() or "cov" in item.get("problem_family", "").lower()
                    fam_map = family_best.get((normalize_token(inner_shape), normalize_token(container_shape)), {})
                    single_best = fam_map.get(1, (0.0, ""))[0] if not is_covering else None
                    prev_val, prev_st = fam_map.get(int(N) - 1, (0.0, ""))
                    prev_proved_best = prev_val if (not is_covering and prev_st in ("trivial", "proved_optimal")) else None
                    density, lower_bound_s, gap_ratio = compute_lower_bound_and_gap(
                        inner_shape,
                        container_shape,
                        int(N),
                        best_value,
                        single_best=single_best,
                        prev_proved_best=prev_proved_best,
                        is_covering=is_covering,
                    )

                    queue.append({
                        "problem": our_problem,
                        "density": density,
                        "lower_bound_s": round(lower_bound_s, 6) if lower_bound_s > 0 else None,
                        "gap_ratio": round(gap_ratio, 6),
                        "N": N,
                        "status": status,
                        "tier": item.get("tier", "benchmark"),
                        "inner_shape": inner_shape,
                        "container_shape": container_shape,
                        "best_value": best_value
                    })
        except Exception as e:
            print(f"Failed to process {filepath}: {e}")
            continue
            
    # Sort lowest density first. (For packing: most wasted space. For covering: highest overlap).
    queue.sort(key=lambda x: x["density"])
    
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(queue, f, indent=2)
    print(f"Generated priority queue with {len(queue)} items.")

if __name__ == "__main__":
    generate_queue()
