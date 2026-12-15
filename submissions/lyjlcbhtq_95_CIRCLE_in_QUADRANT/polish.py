"""Monotone local refinement of unit circles in a semicircle or quadrant.

polish(solution) takes and returns a canonical six-field solution. It does
not read or write files. The optional batch driver can compare several seeds
per problem, retaining the winner independently for each problem.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
import warnings
from zipfile import ZipFile

import numpy as np
from scipy.optimize import linprog, OptimizeWarning
from scipy.sparse import coo_matrix, vstack
from scipy.spatial.distance import pdist


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FAMILIES = ("QUADRANT", "SEMICIRCLE")
FIELDS = {"N", "inner_token", "container_token", "S", "final_metric", "values"}
STEP = 0.03
UNIT = 1e-5            # one LP unit in physical coordinates
PAD = 1e-10           # target distance beyond a pair or straight-wall contact
RIM = 3e-10           # extra radius beyond the farthest disk
STOP = 1e-12


def _norm(x):
    return np.hypot(x[:, 0], x[:, 1])


def _slacks(x, quarter, s):
    walls = x if quarter else x[:, 1:]
    return (float(walls.min() - 1), float(pdist(x).min(initial=np.inf) - 2),
            float(s - 1 - _norm(x).max()))


def _unpack(sol):
    if set(sol) != FIELDS or sol["inner_token"] != "CIRCLE" or sol["container_token"] not in FAMILIES:
        raise ValueError("expected a canonical CIRCLE solution in QUADRANT or SEMICIRCLE")
    n, s = sol["N"], sol["S"]
    if type(n) is not int or n < 1 or len(sol["values"]) != 3*n:
        raise ValueError("expected a positive N and a flat vector of 3*N values")
    xyz = np.asarray(sol["values"], dtype=float)
    if xyz.ndim != 1 or not np.isfinite(xyz).all() or not math.isfinite(s) or sol["final_metric"] != s:
        raise ValueError("expected finite coordinates and S == final_metric")
    return xyz.reshape(n, 3).copy(), sol["container_token"] == "QUADRANT"


def _rows(data, columns, n):
    m, width = data.shape
    rows = np.repeat(np.arange(m), width)
    return coo_matrix((data.ravel(), (rows, columns.ravel())), shape=(m, 2*n+1)).tocsr()


def _move(x, quarter, h):
    """LP variables are the 2N center increments and the change in max norm."""
    n = len(x)
    r = _norm(x)
    R = r.max()
    i, j = np.triu_indices(n, 1)
    d = x[i] - x[j]
    v = _norm(d)
    # Each center moves by at most sqrt(2)*h. The remaining pairs cannot touch.
    near = v < 2 + PAD + 2.83*h
    i, j, v = i[near], j[near], v[near]
    u = d[near] / v[:, None]
    # Projection of the new relative position on its old unit direction
    # lower-bounds its true length. Each retained separation is sufficient.
    A = _rows(np.c_[-u, u], np.c_[2*i, 2*i+1, 2*j, 2*j+1], n)
    b = (v - 2 - PAD) / UNIT
    cost = np.zeros(2*n+1)
    cost[-1] = 1.0
    bounds = np.tile([-h/UNIT, h/UNIT], (2*n+1, 1))
    bounds[-1] *= 2
    lo = (1 + PAD - x) / UNIT
    if not quarter:
        lo[:, 0] = -h/UNIT
    bounds[:-1, 0] = np.maximum(bounds[:-1, 0], lo.ravel())

    # The center attaining R can move inward by at most sqrt(2)*h.
    # Start with radial supports and cut off proposed outward violations.
    k = np.flatnonzero(r > R - 3*h)
    w = x[k] / r[k, None]
    for _ in range(7):
        cols = np.c_[2*k, 2*k+1, np.full(len(k), 2*n)]
        arc = _rows(np.c_[w, -np.ones(len(k))], cols, n)
        A = vstack((A, arc), format="csr")
        b = np.r_[b, (R - (x[k]*w).sum(axis=1)) / UNIT]
        with warnings.catch_warnings():
            # SciPy forwards this HiGHS-specific setting and warns about it.
            warnings.filterwarnings("ignore", "Unrecognized options detected: .*threads.*", OptimizeWarning)
            out = linprog(cost, A, b, bounds=bounds, method="highs-ds",
                          options={"threads": 1, "dual_feasibility_tolerance": 1e-9,
                                   "primal_feasibility_tolerance": 1e-8})
        if not out.success:
            return x, 0.0
        y = x + out.x[:-1].reshape(n, 2)*UNIT
        predicted = -out.fun*UNIT
        new_r = _norm(y)
        k = np.flatnonzero(new_r - R + predicted > max(2*STOP, 0.03*predicted))
        if not len(k) or predicted <= STOP:
            break
        w = y[k] / new_r[k, None]
    return y, predicted


def polish(solution, *, step=STEP, max_iter=60):
    """Return a strictly feasible solution with S no larger than the input.

    The input must already have positive clearances, as do the trial and
    evolved seeds. No rotations, circle order or container conventions change.
    """
    if not math.isfinite(step) or step <= 0 or max_iter < 0:
        raise ValueError("expected a positive step and nonnegative iteration count")
    xyz, quarter = _unpack(solution)
    x = xyz[:, :2]
    s = solution["S"]
    if min(_slacks(x, quarter, s)) <= 0:
        raise ValueError("seed must have strictly positive wall, pair and arc clearances")
    h = step
    for _ in range(max_iter):
        y, predicted = _move(x, quarter, h)
        # The LP supports only approximate the arc. Recompute true containment
        # and check ALL pairs, including those omitted from the LP.
        new_s = float(_norm(y).max() + 1 + RIM)
        gain = s - new_s
        if gain > 0 and min(_slacks(y, quarter, new_s)) > PAD/2:
            x, s = y, new_s
        else:
            gain = 0.0
        if predicted <= STOP:
            break
        if gain < 0.2*predicted:
            h *= 0.25
        elif gain > 0.9*predicted:
            h = min(step, 1.6*h)
        if h < 1e-7:
            break
    xyz[:, :2] = x
    return dict(solution, S=s, final_metric=s, values=xyz.ravel().tolist())


def encoded(solution):
    return (json.dumps(solution, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def seeds(source, ids):
    """Accept trial directories, canonical directories, state.json and ZIPs."""
    if source.is_dir():
        for pid in ids:
            f = source / (pid + ".json")
            if f.exists():
                yield pid, json.loads(f.read_bytes())
    elif source.suffix.lower() == ".zip":
        with ZipFile(source) as archive:
            names = set(archive.namelist())
            for pid in ids:
                if pid + ".json" in names:
                    yield pid, json.loads(archive.read(pid + ".json"))
    else:
        data = json.loads(source.read_bytes())
        pool = data["pool"] if "pool" in data else {source.stem: data}
        for pid in ids:
            if pid in pool:
                yield pid, pool[pid]


def compare(sources, ids, steps):
    """Compare every distinct candidate, including seeds with larger initial S."""
    grouped = {pid: {} for pid in ids}
    for source in sources:
        for pid, record in seeds(source, ids):
            sol = record.get("solution", record)
            if pid != f"{sol['N']}_CIRCLE_in_{sol['container_token']}":
                raise ValueError(f"wrong problem ID in {source} for {pid}")
            sha = hashlib.sha256(encoded(sol)).hexdigest()
            grouped[pid].setdefault(sha, (source, sol))
    missing = [pid for pid, pool in grouped.items() if not pool]
    if missing:
        raise ValueError("missing seeds for " + ", ".join(missing))
    winners, report = {}, {}
    for pid, pool in grouped.items():
        best_start = min(sol["S"] for _, sol in pool.values())
        single_s = best_start
        best_s = math.inf
        for sha, (source, sol) in pool.items():
            for step in steps:
                result = polish(sol, step=step)
                if sol["S"] == best_start:
                    single_s = min(single_s, result["S"])
                if result["S"] < best_s:
                    best_s = result["S"]
                    winners[pid] = result
                    label = source.relative_to(ROOT) if source.is_relative_to(ROOT) else source.name
                    report[pid] = dict(source=label.as_posix(), seed_sha256=sha, step=step,
                                       seed_s=sol["S"], best_initial_s=best_start, candidates=len(pool),
                                       S=best_s, sha256=hashlib.sha256(encoded(result)).hexdigest())
        report[pid]["single_s"] = single_s
    return winners, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="*", type=Path, help="trial dir, evolution state, or frozen ZIP")
    parser.add_argument("--only", action="append", help="repeat for specific problem IDs")
    parser.add_argument("--step", action="append", type=float, help="repeat to compare several LP step caps")
    parser.add_argument("--export", action="store_true", help="write best/ and report.json next to this script")
    args = parser.parse_args()
    sources = args.sources or [HERE / "trials"]
    state = HERE / "evolved" / "state.json"
    if not args.sources and state.exists():
        sources.append(state)
    ids = [f"{n}_CIRCLE_in_{tag}" for tag in FAMILIES for n in range(51, 101)]
    if args.only:
        if set(args.only) - set(ids):
            parser.error("expected an ID such as 51_CIRCLE_in_QUADRANT")
        ids = sorted(set(args.only))
    winners, report = compare([p.resolve() for p in sources], ids, args.step or [STEP])
    if args.export:
        folder = HERE / "best"
        folder.mkdir(exist_ok=True)
        for pid, sol in winners.items():
            (folder / (pid + ".json")).write_bytes(encoded(sol))
        (HERE / "report.json").write_bytes(encoded(report))
    gain = np.array([r["best_initial_s"] - r["S"] for r in report.values()])
    extra = np.array([r["single_s"] - r["S"] for r in report.values()])
    print(f"{sum(r['candidates'] for r in report.values())} seeds, {len(winners)} problems")
    print(f"Improved {sum(gain > 0)}, above 1e-5 {sum(gain > 1e-5)}, total {gain.sum():.12g}")
    print(f"Extra from multiple seeds above 1e-5 {sum(extra > 1e-5)}, total {extra.sum():.12g}")


if __name__ == "__main__":
    main()
