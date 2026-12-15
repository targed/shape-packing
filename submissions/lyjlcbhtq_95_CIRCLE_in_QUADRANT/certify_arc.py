"""Exact, dependency-free audit of canonical CIRCLE in SEMICIRCLE / QUADRANT files.

Each radius and centroid is represented by an integer numerator on a common
grid D. A disk fits iff its center is >= 1 from each wall and its squared
radius from the origin is <= (S-1)^2. Disks are disjoint in their interiors iff
all squared center distances are >= 4. No square roots or tolerances are used.
Every inequality is checked for the file's literal decimals, for the decimals
obtained by a float/str round trip, and for the exact binary64 values themselves.
"""
import argparse
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from math import isfinite, lcm
from pathlib import Path
import sys

FAMILIES = ("QUADRANT", "SEMICIRCLE")
FIELDS = {"N", "inner_token", "container_token", "S", "final_metric", "values"}
FULL = {f"{n}_CIRCLE_in_{family}" for n in range(51, 101) for family in FAMILIES}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def no_duplicates(items):
    result = {}
    for k, v in items:
        require(k not in result, f"duplicate key {k!r}")
        result[k] = v
    return result


def reject_constant(value):
    raise ValueError(f"invalid JSON number {value}")


def decode(raw):
    return json.loads(raw.decode("utf-8"), parse_float=Decimal,
                      parse_constant=reject_constant, object_pairs_hook=no_duplicates)


def numeric(x):
    require(type(x) in (Decimal, int), "expected a JSON number")
    d = Decimal(x)
    # Bound work on malformed input, in particular an unbounded decimal exponent.
    require(d.is_finite() and len(d.as_tuple().digits) <= 512
            and abs(d.as_tuple().exponent) <= 512 and isfinite(float(d)),
            "number outside supported finite range")
    return d


def grid_check(family, numbers, positive):
    ratios = [x.as_integer_ratio() for x in numbers]
    D = lcm(*(b for _, b in ratios))
    R, *xy = (a * (D // b) for a, b in ratios)
    pts = list(zip(xy[::2], xy[1::2]))
    quarter = family == "QUADRANT"
    require(R > D, "container radius must exceed one")
    require(R * R >= (4 if quarter else 2) * len(pts) * D * D, "area bound")
    wall = min((y - D, i, "y") for i, (x, y) in enumerate(pts))
    if quarter:
        wall = min(wall, min((x - D, i, "x") for i, (x, y) in enumerate(pts)))
    arc = min(((R - D) ** 2 - x*x - y*y, i) for i, (x, y) in enumerate(pts))
    pair = min((((x - u)**2 + (y - v)**2 - 4*D*D, i, j)
                for j, (x, y) in enumerate(pts)
                for i, (u, v) in enumerate(pts[:j])), default=None)
    record = {"D": str(D), "R": str(R)}
    for name, witness in (("wall", wall), ("arc2", arc), ("pair2", pair)):
        if witness is None:
            record[name] = None
            continue
        slack, *where = witness
        require(slack >= 0, f"{name} violation at {where}")
        require(not positive or slack > 0, f"{name} contact at {where}")
        record[name] = [str(slack), *where]
    return record


def certify(raw, *, expected_id=None, trial=False, positive=False, baseline=None):
    """Return exact minima and 0-based witnesses. Input is unmodified JSON bytes."""
    doc = decode(raw)
    require(type(doc) is dict, "expected object")
    sol = doc.get("solution") if trial else doc
    require(type(sol) is dict and set(sol) == FIELDS, "expected canonical six fields")
    n, family = sol["N"], sol["container_token"]
    require(type(n) is int and 1 <= n <= 100, "N must be an integer in 1..100")
    require(sol["inner_token"] == "CIRCLE" and family in FAMILIES, "invalid family")
    pid = f"{n}_CIRCLE_in_{family}"
    require(expected_id is None or expected_id == pid, f"expected {expected_id}, got {pid}")
    s = numeric(sol["S"])
    require(s == numeric(sol["final_metric"]), "score must equal S")
    if trial:
        require(doc.get("id") == pid and numeric(doc.get("metric")) == s,
                "inconsistent trial metadata")
    values = sol["values"]
    require(type(values) is list and len(values) == 3*n, "expected 3*N values")
    xyz = [numeric(x) for x in values]
    # A circle's angle is irrelevant but must still be a finite JSON number.
    literal = [s] + [x for i, x in enumerate(xyz) if i % 3 != 2]
    binary = [float(x) for x in literal]
    rounded = [Decimal(str(x)) for x in binary]
    result = {"id": pid, "sha256": sha256(raw).hexdigest(), "S": str(s)}
    for name, numbers in (("decimal", literal), ("roundtrip", rounded), ("binary64", binary)):
        try:
            if name == "roundtrip" and numbers == literal:
                result[name] = "same as decimal"
            else:
                result[name] = grid_check(family, numbers, positive)
        except ValueError as error:
            raise ValueError(f"{pid} {name} {error}") from error
    if baseline is not None:
        require(pid in baseline, f"no catalog entry for {pid}")
        best = baseline[pid]
        if trial:
            require("previous" in doc and (doc["previous"] is None if best is None
                    else numeric(doc["previous"]) == best), "previous differs from snapshot")
        if best is None:
            result["comparison"] = {"best_s": None, "status": "empty"}
        else:
            with localcontext() as ctx:
                ctx.prec = 1600  # exact for all numbers permitted by numeric()
                delta = best - s
                improved = delta > Decimal("0.00001")
            binary_improved = float(s) < float(best) - 1e-5
            require(improved == binary_improved, "threshold depends on numeric representation")
            result["comparison"] = {"best_s": str(best), "best_s_minus_S": str(delta),
                                    "status": "improved" if improved else "other"}
    return result


def load_baselines(folder):
    """Use only the supplied local snapshot's best_s. No record status is inferred."""
    rows, hashes = {}, {}
    for family in FAMILIES:
        name = family.lower() + ".json"
        raw = (folder / name).read_bytes()
        hashes[name] = sha256(raw).hexdigest()
        for row in decode(raw)["items"]:
            n = row["n"]
            require(type(n) is int and 1 <= n <= 100, "bad baseline N")
            pid = f"{n}_CIRCLE_in_{family}"
            require(pid not in rows and row["id"] == pid and row["inner_token"] == "CIRCLE"
                    and row["container_token"] == family, f"bad baseline entry {pid}")
            v = row["best_s"]
            rows[pid] = None if v is None else numeric(v)
            require(rows[pid] is None or rows[pid] > 1, "invalid baseline radius")
    return rows, hashes


def audit(path, *, full=False, trial=False, positive=False, baseline_dir=None):
    baseline, hashes = (None, {}) if baseline_dir is None else load_baselines(baseline_dir)
    paths = sorted(path.glob("*.json")) if path.is_dir() else [path]
    require(paths, "no solutions found")
    if full:
        require({p.stem for p in paths} == FULL and len(paths) == 100,
                "expected exactly 100 files for N=51..100 in both families")
    rows = []
    for file in paths:
        try:
            row = certify(file.read_bytes(), expected_id=file.stem if path.is_dir() else None,
                          trial=trial, positive=positive, baseline=baseline)
        except ValueError as error:
            raise ValueError(f"{file.name}: {error}") from error
        rows.append(row)
    return {"format": "arc-integer-v1", "positive": positive, "trials": trial,
            "baselines_sha256": hashes, "cases": rows}


def encoded(report):
    return (json.dumps(report, sort_keys=True, indent=2) + "\n").encode("ascii")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path, help="one JSON or directory of problem-id.json files")
    ap.add_argument("--full", action="store_true", help="require exactly both families, N=51..100")
    ap.add_argument("--trials", action="store_true", help="read search trial wrappers")
    ap.add_argument("--positive", action="store_true", help="also reject exact tangencies")
    ap.add_argument("--baseline", type=Path, help="directory of local family snapshots")
    output = ap.add_mutually_exclusive_group()
    output.add_argument("--out", type=Path, help="write the reproducible certificate")
    output.add_argument("--check", type=Path, help="compare against a saved certificate")
    args = ap.parse_args()
    try:
        report = audit(args.input, full=args.full, trial=args.trials,
                       positive=args.positive, baseline_dir=args.baseline)
        data = encoded(report)
        if args.check:
            require(args.check.read_bytes() == data, "certificate mismatch")
        if args.out:
            require(args.out.resolve() != args.input.resolve() and
                    args.out.resolve().parent != args.input.resolve(), "keep output outside inputs")
            if args.baseline:
                require(args.out.resolve().parent != args.baseline.resolve(),
                        "keep output outside baselines")
            args.out.write_bytes(data)
        rows = report["cases"]
        print(f"Verified {len(rows)} layouts. Certificate SHA-256 {sha256(data).hexdigest()}")
        if args.baseline:
            for status in ("improved", "empty", "other"):
                print(status, sum(r["comparison"]["status"] == status for r in rows))
        return 0
    except (ValueError, OSError, ArithmeticError, KeyError, TypeError) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
