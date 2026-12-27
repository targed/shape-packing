"""Tests for Phase 2 local tools: contact-graph analyzer, OpenEvolve evaluator, and Farkas NLP mode."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_contact_graph_analyzer_label_invariant_and_rattlers():
    cg = _load_mod("_cg_test", ROOT / "scripts" / "analyze_contact_graph.py")

    # 2 distant unit squares -> 0 edges, 2 rattlers, 2 components
    distant = {
        "N": 2, "inner_token": "4", "container_token": "4", "S": 10.0,
        "values": [-4.0, 0.0, 0.0, 4.0, 0.0, 0.0],
    }
    rep_d = cg.analyze_contacts(distant)
    assert rep_d["edge_count"] == 0
    assert rep_d["rattler_indices"] == [0, 1]
    assert rep_d["connected_components"] == 2

    for rec_rel in ("data/records/dominpen/30_DOMINO_in_5/solution.json", "data/records/cirinhex/22_CIRCLE_in_6/solution.json"):
        data = json.loads((ROOT / rec_rel).read_text(encoding="utf-8"))
        rep1 = cg.analyze_contacts(data)
        assert len(rep1["degree_sequence_sorted"]) == data["N"]
        assert rep1["degree_sequence_sorted"] == sorted(rep1["degree_sequence_sorted"])

        # Reverse piece order -> identical label-invariant degree sequence and edge count
        vals = list(data["values"])
        rev_vals = []
        for i in range(data["N"] - 1, -1, -1):
            rev_vals.extend(vals[3 * i : 3 * i + 3])
        perm = dict(data, values=rev_vals)
        rep2 = cg.analyze_contacts(perm)
        assert rep1["degree_sequence_sorted"] == rep2["degree_sequence_sorted"]
        assert rep1["edge_count"] == rep2["edge_count"]


def test_openevolve_evaluator_scores_baseline_and_blocks_spoofing(tmp_path):
    oe = _load_mod("_oe_eval", ROOT / "templates" / "openevolve_packing" / "evaluator.py")
    init_prog = ROOT / "templates" / "openevolve_packing" / "initial_program.py"
    res = oe.evaluate(str(init_prog), inner_token="4", container_token="4", n=4, lower_bound_s=2.0)
    assert 0.0 < res["combined_score"] <= 1.0

    # Overlapping candidate -> score 0.0
    bad = tmp_path / "bad.py"
    bad.write_text(
        "import argparse, json, pathlib\n"
        "p=argparse.ArgumentParser(); p.add_argument('--inner'); p.add_argument('--container'); p.add_argument('--n',type=int); p.add_argument('--output')\n"
        "a=p.parse_args()\n"
        "pathlib.Path(a.output).write_text(json.dumps({'N':a.n,'inner_token':a.inner,'container_token':a.container,'S':2.0,'final_metric':2.8284271247,'values':[0,0,0]*a.n}))\n",
        encoding="utf-8",
    )
    assert oe.evaluate(str(bad), inner_token="4", container_token="4", n=4, lower_bound_s=2.0)["combined_score"] == 0.0

    # Spoofing easier problem (N=1 instead of N=4) -> overwritten and rejected
    spoof = tmp_path / "spoof.py"
    spoof.write_text(
        "import argparse, json, pathlib\n"
        "p=argparse.ArgumentParser(); p.add_argument('--inner'); p.add_argument('--container'); p.add_argument('--n',type=int); p.add_argument('--output')\n"
        "a=p.parse_args()\n"
        "pathlib.Path(a.output).write_text(json.dumps({'N':1,'inner_token':'CIRCLE','container_token':'CIRCLE','S':1.0,'final_metric':1.0,'values':[0,0,0]}))\n",
        encoding="utf-8",
    )
    assert oe.evaluate(str(spoof), inner_token="4", container_token="4", n=4, lower_bound_s=2.0)["combined_score"] == 0.0


def test_farkas_solve_mode_on_two_squares():
    pytest.importorskip("scipy")
    fp = _load_mod("_fp_p2", ROOT / "templates" / "farkas_nlp" / "farkas_polish.py")
    ve = _load_mod("_ve_p2", ROOT / "scripts" / "verify_exact.py")
    seed = {"N": 2, "inner_token": "4", "container_token": "4", "S": 4.0, "final_metric": 5.656854249492381, "values": [-1.2, 0.0, 0.0, 1.2, 0.0, 0.0]}
    out = fp._solve_with_scipy(seed, maxiter=40)
    assert ve.verify_exact_payload(out, run_rational=False).valid_mp60 is True

    # L container and curved SEMICIRCLE container must work (not treat all shapes as circle-in-circle)
    seed_l = {"N": 2, "inner_token": "4", "container_token": "L", "S": 12.0, "final_metric": 24.0, "values": [-2.0, -2.0, 0.0, 2.0, -2.0, 0.0]}
    out_l = fp._solve_with_scipy(seed_l, maxiter=20)
    assert ve.verify_exact_payload(out_l, run_rational=False).valid_mp60 is True

    seed_semi = {"N": 2, "inner_token": "CIRCLE", "container_token": "SEMICIRCLE", "S": 4.0, "final_metric": 4.0, "values": [-1.1, 1.1, 0.0, 1.1, 1.1, 0.0]}
    out_semi = fp._solve_with_scipy(seed_semi, maxiter=20)
    assert ve.verify_exact_payload(out_semi, run_rational=False).valid_mp60 is True


def test_contact_graph_poly_in_circle_crossing_and_corner_contacts():
    import math
    cg = _load_mod("_cg_reg", ROOT / "scripts" / "analyze_contact_graph.py")

    # 1_4_in_CIRCLE touching circle at all 4 vertices -> wall_contact_count >= 1
    rep_c = cg.analyze_contacts({"N": 1, "inner_token": "4", "container_token": "CIRCLE", "S": 1.0, "values": [0.0, 0.0, 0.0]})
    assert rep_c["wall_contact_count"] == 1
    assert abs(rep_c["min_clearance"]) <= 1e-6

    # Two overlapping squares rotated 45 deg at (0,0) -> min_clearance <= 0.0
    rep_x = cg.analyze_contacts({"N": 2, "inner_token": "4", "container_token": "4", "S": 5.0, "values": [0.0, 0.0, 0.0, 0.0, 0.0, math.pi / 4.0]})
    assert rep_x["min_clearance"] <= 0.0

    # Circle pinned at corner (1,1) in QUADRANT touches 2 straight walls -> wall_contact_count == 2
    rep_q = cg.analyze_contacts({"N": 1, "inner_token": "CIRCLE", "container_token": "QUADRANT", "S": 5.0, "values": [1.0, 1.0, 0.0]})
    assert rep_q["wall_contact_count"] == 2


@pytest.mark.parametrize("inner,cont,n", [
    ("4", "4", 4),
    ("3", "4", 2),
    ("DOMINO", "5", 2),
    ("4", "L", 2),
    ("L", "4", 2),
    ("DOMINO", "4", 2),
    ("4", "CIRCLE", 2),
    ("CIRCLE", "SEMICIRCLE", 2),
    ("CIRCLE", "QUADRANT", 2),
])
def test_initial_program_passes_exact_verifier_across_shapes(inner, cont, n):
    ip = _load_mod("_ip_all", ROOT / "templates" / "openevolve_packing" / "initial_program.py")
    ve = _load_mod("_ve_all", ROOT / "scripts" / "verify_exact.py")
    sol = ip.solve(inner, cont, n)
    res = ve.verify_exact_payload(sol, require_final_metric=True, run_rational=False)
    assert res.valid_mp60 is True, f"{n}_{inner}_in_{cont}: {res.mp60_errors}"
