from decimal import Decimal, localcontext
from fractions import Fraction
import math
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import verify_exact as ve


def test_mp_pi_keeps_full_precision_from_default_context():
    ve.mp_pi.cache_clear()
    pi_val = ve.mp_pi()
    assert len(str(pi_val).replace(".", "")) >= 65


def test_parallelogram_area_matches_shoelace():
    with localcontext() as ctx:
        ctx.prec = 60
        parts = ve.mp_polygon_parts("PARALLELOGRAM")[0]
        area_shoe = Decimal(0)
        for i in range(len(parts)):
            x1, y1 = parts[i]
            x2, y2 = parts[(i + 1) % len(parts)]
            area_shoe += x1 * y2 - x2 * y1
        area_shoe = abs(area_shoe) / Decimal(2)
        area_fn = ve.mp_shape_area("PARALLELOGRAM", Decimal(1))
        assert abs(area_fn - area_shoe) < Decimal("1e-50")
        assert abs(area_fn - Decimal(1)) < Decimal("1e-50")


@pytest.mark.parametrize("alias,expected", [
    ("CIRC", "CIRCLE"), ("0", "CIRCLE"), ("L_TROMINO", "L"),
    ("SEMI", "SEMICIRCLE"), ("SEMIDISK", "SEMICIRCLE"),
    ("QUAD", "QUADRANT"), ("QUARTERCIRCLE", "QUADRANT"), ("CIRCULAR_QUADRANT", "QUADRANT"),
    ("RHOM", "RHOMBUS"), ("DIAMOND", "RHOMBUS"),
    ("PARA", "PARALLELOGRAM"), ("PARALLELOGRAM_TAN", "PARALLELOGRAM"),
    ("TRAP", "TRAPEZOID"), ("TRAPEZIUM", "TRAPEZOID"),
])
def test_token_aliases_match_catalog(alias, expected):
    assert ve.normalize_token(alias) == expected


def test_rat_sat_ignores_zero_length_degenerate_edge():
    sq = [(Fraction(x), Fraction(y)) for x, y in [(0, 0), (0, 0), (1, 0), (1, 1), (0, 1)]]
    assert ve._rat_sat_disjoint(sq, sq) is False


@pytest.mark.parametrize("bad_val", [True, False, float("nan"), float("inf"), float("-inf"), "1e99999999"])
def test_verify_exact_rejects_bool_nonfinite_and_overflow(bad_val):
    res = ve.verify_exact_payload({
        "N": 1, "inner_token": "4", "container_token": "4",
        "S": 1.0, "final_metric": 1.0, "values": [0.0, 0.0, bad_val],
    })
    assert res.valid_mp60 is False and res.valid_rational is False and res.tier == "invalid"


def test_verify_exact_blocks_dos_and_bad_payload_edges():
    assert ve.verify_exact_payload({"N": 0, "inner_token": "4", "container_token": "4", "S": 1.0, "final_metric": 1.0, "values": []}).tier == "invalid"
    assert ve.verify_exact_payload({"N": 1, "inner_token": "1000000", "container_token": "4", "S": 1.0, "final_metric": 1.0, "values": [0, 0, 0]}).tier == "invalid"
    assert ve.verify_exact_payload({"N": 1, "inner_token": "4", "container_token": "4", "S": "bad", "values": [0, 0, 0]}).tier == "invalid"
    assert ve.verify_exact_payload({"N": 1, "inner_token": "4", "container_token": "4", "S": 1.0, "values": [0, 0, 0]}, require_final_metric=True).tier == "invalid"
    assert ve.verify_exact_payload({"N": 1, "inner_token": "4", "container_token": "4", "S": 1.0, "final_metric": 1.0, "values": [0, 0, 0]}, tol=Decimal("2.5")).tier == "invalid"
    assert ve.verify_exact_payload({"N": 1, "inner_token": "4", "container_token": "4", "S": 1.0, "final_metric": 1.0, "values": [0, 0, "1e60"]}).tier == "invalid"


def test_verify_rational_guards_direct_calls():
    assert ve.verify_rational(1, "4", "4", -1.0, [0.0, 0.0, 0.0])[0] is False
    assert ve.verify_rational(1, "CIRCLE", "SEMICIRCLE", 2.0, [0.0, 1.0, 0.0, 999.0, 999.0, 0.0])[0] is False
    assert ve.verify_rational(1, "4", "SEMICIRCLE", 2.0, [0.0, 1.0, 0.0])[0] is False
    assert ve.verify_rational(1, "4", "4", 1.0, [0.0, 0.0, "1e9999"])[0] is False
    assert ve.verify_rational(1, "4", "4", 1.0, ["1e-5000", 0.0, 0.0])[0] is False
    assert ve.verify_rational(1, "4", "4", 1.0, [True, 0.0, 0.0])[0] is False


def test_run_rational_false_skips_engine_b():
    res = ve.verify_exact_payload({
        "N": 1, "inner_token": "4", "container_token": "4",
        "S": 1.0, "final_metric": 1.0, "values": [0.0, 0.0, 0.0],
    }, run_rational=False)
    assert res.valid_mp60 is True and res.valid_rational is False and res.tier == "strict-mp60"


def test_detects_tiny_overlap_at_1e6_1e9_1e11():
    # Penetration depth between diagonal-touching squares is eps / sqrt(2); 1e-11 -> 7.07e-12 > 1e-12 tol.
    for eps in (1e-6, 1e-9, 1e-11):
        res = ve.verify_exact_payload({
            "N": 2, "inner_token": "4", "container_token": "4",
            "S": 5.0, "final_metric": 5.0, "values": [0.0, 0.0, 0.0, 2.0 - eps, 0.0, 0.0],
        }, tol=Decimal("1e-12"), run_rational=False)
        assert res.valid_mp60 is False, f"Failed to catch overlap eps={eps}"


def test_quantize_outward_and_inward_handle_negative_coords():
    neg = Decimal("-1.1234567890123456")
    assert ve._quantize_outward(neg, 15) <= neg
    assert ve._quantize_inward(neg, 15) >= neg


# --- Task 2: Python geometry / solution_tools parity tests ---

def test_l_edge2_outward_normal_is_positive_y():
    import numpy as np
    from src.shape_packing.geometry import get_shape_geometry
    _, verts, normals, radii = get_shape_geometry("L")
    assert abs(normals[2, 0] - 0.0) < 1e-12
    assert abs(normals[2, 1] - 1.0) < 1e-12
    assert abs(float(np.dot(verts[2], normals[2])) - radii[2]) < 1e-12


def test_l_aliases_use_two_rect_decomposition():
    from src.shape_packing.geometry import get_shape_convex_parts
    for tok in ("L", "LTROMINO", "L-TROMINO", "L_TROMINO"):
        assert len(get_shape_convex_parts(tok)) == 2, f"{tok} skipped 2-rect decomposition"


def test_circle_alias_cannot_bypass_analytic_container_check():
    from src.shape_packing.solution_tools import Solution, verify_solution_obj
    for tok in ("CIRCLE", "CIR", "CIRC", "0"):
        sol = Solution(
            path="<t>", N=1, inner_token=tok, container_token="4",
            S=math.sqrt(2.0), final_metric=2.0,
            values=[0.004, 0.0, math.pi / 32.0],
        )
        assert verify_solution_obj(sol, check_record=False).valid is False, f"{tok} bypassed analytic circle!"


def test_sat_check_overlap_guards_zero_axis_and_respects_zero_tolerance():
    import numpy as np
    from src.shape_packing.geometry import polygon_normals, sat_check_overlap
    p = np.array([[0.0, 0.0], [0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    np_p = polygon_normals(p)
    assert sat_check_overlap(p, p, np_p, np_p, tolerance=0.0)[0] is True

    a = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    b = np.array([[1.0 - 5e-13, 0.0], [2.0, 0.0], [2.0, 1.0], [1.0 - 5e-13, 1.0]])
    na, nb = polygon_normals(a), polygon_normals(b)
    assert sat_check_overlap(a, b, na, nb, tolerance=0.0)[0] is True


def test_verify_solution_obj_rejects_bool_fields_and_forwards_tolerance():
    from src.shape_packing.solution_tools import Solution, verify_solution_obj
    for bad_sol in (
        Solution(path="<t>", N=1, inner_token="4", container_token="4", S=2.0, final_metric=2.0, values=[True, 0.0, 0.0]),
        Solution(path="<t>", N=1, inner_token="4", container_token="4", S=True, final_metric=2.0, values=[0.0, 0.0, 0.0]),
        Solution(path="<t>", N=1, inner_token="4", container_token="4", S=2.0, final_metric=True, values=[0.0, 0.0, 0.0]),
    ):
        with pytest.raises(ValueError):
            verify_solution_obj(bad_sol, check_record=False)
    sol_tight = Solution(path="<t>", N=2, inner_token="4", container_token="4", S=5.0, final_metric=5.0, values=[0.0, 0.0, 0.0, 2.0 - 5e-13, 0.0, 0.0])
    assert verify_solution_obj(sol_tight, check_record=False, tolerance=0.0).valid is False


def test_load_solution_rejects_bool_n_and_validates_positions(tmp_path):
    import json
    from src.shape_packing.solution_tools import load_solution
    p_bool = tmp_path / "bool_n.json"
    p_bool.write_text(json.dumps({"N": True, "inner_token": "4", "container_token": "4", "S": 2.0, "final_metric": 2.0, "values": [0, 0, 0]}))
    with pytest.raises(ValueError):
        load_solution(str(p_bool))
    p_pos = tmp_path / "bad_pos.json"
    p_pos.write_text(json.dumps({"N": 1, "nsi": "4", "nsc": "4", "S": 2.0, "positions": [{"cx": 0.0, "cy": 0.0, "a": 0.0}, {"cx": 1.0, "cy": 0.0, "a": 0.0}]}))
    with pytest.raises(ValueError):
        load_solution(str(p_pos))


# --- Task 4: Script & CLI smoke tests ---

def test_verify_all_results_defines_script_dir():
    src = (ROOT / "scripts" / "verify_all_results.py").read_text(encoding="utf-8")
    assert "_SCRIPT_DIR = Path(__file__).resolve().parent" in src


def test_autoresearch_loop_initializes_counters_before_while():
    src = (ROOT / "scripts" / "autoresearch" / "run_autoresearch_loop.py").read_text(encoding="utf-8")
    assert "consecutive_failures = 0" in src
    assert "results_since_commit = 0" in src


def test_cli_handle_run_rejects_missing_solution_file(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from src.shape_packing import cli
    monkeypatch.setattr(cli, "run_solver", lambda **kw: {"success": True, "score": 2.0, "returncode": 0})
    monkeypatch.setattr(cli, "RESULTS_DIR", str(tmp_path))
    args = SimpleNamespace(problem="1_4_in_4", attempts=10, init_script=None, no_commit=True, no_png=True, no_build=True, json_out=False)
    res = cli.handle_run(args, direct_call=True)
    assert res["success"] is False


# --- Task 5: Zero-dep uniform scaling polisher ---

def test_farkas_polish_repairs_micro_overlap():
    import importlib.util
    spec = importlib.util.spec_from_file_location("_fp", ROOT / "templates" / "farkas_nlp" / "farkas_polish.py")
    fp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fp)
    bad = {"N": 2, "inner_token": "4", "container_token": "4", "S": 5.0, "final_metric": 5.0, "values": [0.0, 0.0, 0.0, 2.0 - 1e-8, 0.0, 0.0]}
    assert ve.verify_exact_payload(bad, run_rational=False).valid_mp60 is False
    polished = fp.polish_solution(bad, max_delta=Decimal("1e-3"))
    assert ve.verify_exact_payload(polished, run_rational=False).valid_mp60 is True
    assert polished["S"] <= 5.0 * (1.0 + 1e-7)
