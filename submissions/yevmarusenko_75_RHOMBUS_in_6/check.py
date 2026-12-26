"""Reproduce the ideal and serialized checks in a clone of shape-packing."""

from dataclasses import replace
import json
import math
from pathlib import Path
import sys

from generate import certify, faces, path_for, payload

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
from verify_exact import verify_exact_payload, verify_rational  # noqa: E402
from shape_packing.solution_tools import load_solution, verify_solution_obj  # noqa: E402


def check(m):
    for level in range(3 * m - 1):
        tiles = list(faces(m, level))
        certify(m, tiles)
        try:
            certify(m, tiles[:-1] + tiles[:1])  # Same count, one hole and one repeat.
        except ValueError:
            pass
        else:
            raise AssertionError(f"Damaged tiling accepted at {m=}, {level=}")

    path = path_for(m)
    data = json.loads(path.read_text(encoding="utf-8"))
    regenerated = payload(m)
    if (
        data.keys() != regenerated.keys()
        or any(data[k] != regenerated[k] for k in data if k != "values")
        or len(data["values"]) != 9 * m * m
        or any(
            not math.isclose(x, y, abs_tol=1e-14, rel_tol=0)
            for x, y in zip(data["values"], regenerated["values"])
        )
    ):
        raise AssertionError(f"Regeneration mismatch in {path.name}")

    exact = verify_exact_payload(data)
    sol = load_solution(str(path))
    result = verify_solution_obj(sol, check_record=False)
    if not (exact.valid_mp60 and exact.valid_rational and result.valid):
        raise AssertionError((exact, result))
    if not all(m <= v < m + 2e-11 for v in (exact.calc_metric, result.metric)):
        raise AssertionError("Unexpected hexagon metric")

    # The geometric checks must also reject an overlap and a boundary error.
    overlap = data["values"][:]
    overlap[3:6] = overlap[:3]
    outside = data["values"][:]
    outside[0] = 2 * m
    for coords in (overlap, outside):
        bad = verify_exact_payload({**data, "values": coords})
        bad_sat = verify_solution_obj(replace(sol, values=coords), check_record=False)
        # The wrapper can stop after the decimal check fails.
        rational_ok, _ = verify_rational(
            sol.N, sol.inner_token, sol.container_token, sol.S, coords
        )
        if bad.valid_mp60 or rational_ok or bad_sat.valid:
            raise AssertionError(f"A negative control was accepted for {path.name}")
    print(f"{path.name}: {exact.tier}, SAT passed, s={result.metric:.12f}")


if __name__ == "__main__":
    for side in range(1, 6):
        check(side)
