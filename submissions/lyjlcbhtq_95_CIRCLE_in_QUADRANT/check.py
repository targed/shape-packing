"""Batch validation, including deliberate corruptions. No service calls or uploads."""
from pathlib import Path
from decimal import Decimal
import argparse
import csv
import hashlib
import io
import json
import math
import subprocess
import sys
from certify_arc import certify

HERE = Path(__file__).resolve().parent
FAMILIES = ("QUADRANT", "SEMICIRCLE")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def run(repo, root, write):
    sys.path.insert(0, str(repo / "src"))
    from shape_packing.catalog import inverse_friedman_metric
    from shape_packing.solution_tools import load_solution, verify_solution_obj
    expected = [f"{n}_CIRCLE_in_{family}" for family in FAMILIES for n in range(51, 101)]
    require(set(expected) == {f.stem for f in (root / 'solutions').glob('*.json')},
            'Expected two entire series with N = 51 through 100')
    comparison = json.loads((root / "baseline.json").read_text(encoding="utf-8"),
                            parse_float=Decimal)["best_s"]
    require(set(expected) == set(comparison), 'comparison problem list differs')
    verified, previous = [], {}
    results = io.StringIO(newline='')
    table = csv.writer(results, lineterminator='\n')
    table.writerow(['id', 'S', 'previous_best_s', 'best_s_minus_S', 'sha256'])
    for pid in expected:
        path = root / 'solutions' / (pid + '.json')
        data = path.read_bytes()
        doc = json.loads(data)
        proof = certify(data, expected_id=pid, positive=True, baseline=comparison)
        digest = hashlib.sha256(data).hexdigest()
        require(proof['sha256'] == digest and all(v == 0 for v in doc['values'][2::3]), pid)
        comp = proof['comparison']
        require(comp['status'] in ('empty', 'improved'), pid + ' no improvement')
        family = doc["container_token"]
        require(previous.get(family, 0) < doc["S"], pid + ' review non-monotone bounds')
        previous[family] = doc["S"]
        # A zero exit status on its own does not establish verifier tier.
        r = subprocess.run([sys.executable, "-B", str(repo / "scripts/verify_exact.py"), str(path)],
                           text=True, capture_output=True, timeout=150)
        line = r.stdout.strip()
        require(r.returncode == 0 and line.startswith("[EXACT-RATIONAL] mp60=True rational=True"),
                str((pid, r.returncode, line, r.stderr)))
        sol = load_solution(str(path))
        sol.S = inverse_friedman_metric(sol.final_metric, sol.inner_token, sol.container_token)
        require(abs(doc['S'] - sol.S) < 1e-14, pid)
        def legal():
            return verify_solution_obj(sol, problem_str=pid, tolerance=0.0, check_record=False)
        result = legal()
        require(result.valid and math.isclose(result.metric, doc['S'], abs_tol=1e-12, rel_tol=0.0),
                pid + ' ' + result.message)
        old = sol.values[3:6]
        sol.values[3:6] = sol.values[:3]
        require(not legal().valid, pid + ' accepted duplicate')
        sol.values[3:6] = old
        sol.values[1] = 0.95
        require(not legal().valid, pid + ' accepted wall crossing')
        verified.append(dict(id=pid, sha256=digest, exact=line, coordinator_zero=True,
                             duplicate_rejected=True, wall_crossing_rejected=True, strict_integer=True))
        table.writerow([pid, proof["S"], comp["best_s"], comp.get("best_s_minus_S"), digest])
        if len(verified) % 10 == 0:
            print(len(verified), pid, line, flush=True)
    files = {"verification.json": (json.dumps(verified, indent=2) + "\n").encode(),
             "results.csv": results.getvalue().encode()}
    for name, content in files.items():
        p = root / name
        if write:
            p.write_bytes(content)
        else:
            require(p.read_bytes().replace(b'\r\n', b'\n') == content, name + ' changed')
    print('Verified', len(verified), 'entries. Rejected', 2 * len(verified), 'invalid placements.')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('repo', type=Path, help='Root of the upstream shape-packing checkout')
    ap.add_argument('--root', type=Path, default=HERE)
    ap.add_argument('--write', action='store_true', help='Regenerate the digest report and CSV')
    args = ap.parse_args()
    run(args.repo.resolve(), args.root.resolve(), args.write)
