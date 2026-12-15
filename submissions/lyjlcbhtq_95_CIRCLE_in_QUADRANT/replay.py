"""Rerun the winning basin of each problem. Existing submissions are read only."""
import argparse
import json
from pathlib import Path
import numpy as np
from find import HERE, LOADS, start, check, get_grad, solve, TAG, pack
from evolve import SCHEDULE, pid
from polish import polish, encoded
from certify_arc import certify


def solve_one(spec, n, q, kernel):
    if 'start_index' in spec:
        seed = start(n, q, spec['start_index'])
        schedule = LOADS
    else:
        seed = np.array(spec['initial_xy'], dtype=float).reshape(n, 2)
        schedule = SCHEDULE
    x, s = solve(seed, q, kernel, schedule)
    raw = pack(x, s, q)
    result = polish(raw, step=spec['lp_step'])
    return result


def replay(folder, kernel, only=None, output=None, exact=False):
    check(kernel)
    if output:
        output.mkdir(parents=True, exist_ok=True)
    drifts = []
    matched = 0
    for q in (True, False):
        recipes = json.loads((folder / ('starts-' + TAG[q].lower() + '.json')).read_bytes())
        for n in range(51, 101):
            case = pid(n, q)
            if only and case != only:
                continue
            record = recipes[case]
            data = solve_one(record, n, q, kernel)
            buf = encoded(data)
            certify(buf, expected_id=case, positive=True)
            expected = (folder / 'solutions' / (case + '.json')).read_bytes()
            delta = data['S'] - json.loads(expected)['S']
            drift = buf != expected.replace(b'\r\n', b'\n')
            print(case, 'different' if drift else 'identical', 'delta', format(delta, '.9g'), flush=True)
            if drift:
                drifts.append((case, delta))
            matched += 1
            if output:
                with (output / (case + '.json')).open('xb') as out:
                    out.write(buf)
    if not matched:
        raise ValueError('No matching problem')
    print('Replayed', matched, 'Identical', matched - len(drifts),
          'Max abs difference', max((abs(d) for _, d in drifts), default=0))
    if exact and drifts:
        raise SystemExit('Nonidentical results. Compare compiler and numerical library versions.')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('library', help='Compiled energy kernel')
    ap.add_argument('--only')
    ap.add_argument('--write-to', type=Path, help='Write replayed solutions to a separate empty directory')
    ap.add_argument('--exact', action='store_true', help='Fail on any byte difference after newline normalization')
    args = ap.parse_args()
    replay(HERE, get_grad(args.library), args.only, args.write_to, args.exact)
