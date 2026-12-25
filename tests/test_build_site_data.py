import json
from pathlib import Path
import pytest
from scripts.build_site_data import main, OUTPUT_PATH


def test_build_site_data():
    main()
    assert OUTPUT_PATH.exists()

    with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert "summary" in data
    assert "families" in data
    assert "problems" in data

    assert data["summary"]["total_families"] > 0
    assert data["summary"]["total_problems"] > 0
    assert len(data["families"]) > 0
    assert len(data["problems"]) > 0

    first_prob = data["problems"][0]
    assert "problem_family" in first_prob
    assert "N" in first_prob
    assert "status" in first_prob


def test_generate_key_variants_all_shapes():
    from scripts.build_site_data import generate_key_variants

    # Test word-based shape tokens
    entry_domino_pentagon = {
        "N": 3,
        "inner_shape": "domino",
        "container_shape": "pentagon",
        "problem_family": "dominpen",
    }
    keys = generate_key_variants(entry_domino_pentagon)
    assert "3_DOMINO_in_5" in keys
    assert "3_domino_in_pentagon" in keys
    assert "3_dominpen" in keys

    # Test numerical shape tokens
    entry_6_8 = {
        "N": 10,
        "inner_shape": "6",
        "container_shape": "8",
        "problem_family": "hexinoct",
    }
    keys_6_8 = generate_key_variants(entry_6_8)
    assert "10_HEXAGON_in_OCTAGON" in keys_6_8
    assert "10_6_in_8" in keys_6_8


def test_all_disk_solution_folders_are_matched():
    from scripts.build_site_data import load_local_solutions, load_reference_entries, generate_key_variants

    sols = load_local_solutions()
    ref_entries = load_reference_entries()

    assert len(sols) > 0, "Expected local solution folders in results/"

    matched_sols = set()
    for e in ref_entries:
        keys = generate_key_variants(e)
        for k in keys:
            if k in sols:
                matched_sols.add(k)

    unmatched = set(sols.keys()) - matched_sols
    assert len(unmatched) == 0, f"Found {len(unmatched)} unmatched local solution folders in results/: {list(unmatched)[:10]}"


def _base_patches(monkeypatch, tmp_path, *, ref_entries=None, db_solutions=None, db_problems=None,
                  local_solutions=None, log_stats=None, pq_dict=None, frontier_families=None,
                  catalog_problems=None):
    import scripts.build_site_data as bsd

    out = tmp_path / "site_data.json"
    monkeypatch.setattr(bsd, "OUTPUT_PATH", out)
    monkeypatch.setattr(bsd, "load_reference_entries", lambda: ref_entries if ref_entries is not None else [])
    monkeypatch.setattr(bsd, "load_local_solutions", lambda: local_solutions if local_solutions is not None else {})
    monkeypatch.setattr(bsd, "load_db_solutions", lambda: db_solutions if db_solutions is not None else {})
    monkeypatch.setattr(bsd, "load_db_problems", lambda: db_problems if db_problems is not None else {})
    monkeypatch.setattr(bsd, "load_recent_solutions", lambda limit=25: [])
    monkeypatch.setattr(bsd, "parse_slurm_mill_logs", lambda: log_stats if log_stats is not None else {})
    monkeypatch.setattr(bsd, "load_priority_queue", lambda: pq_dict if pq_dict is not None else {})
    monkeypatch.setattr(bsd, "list_frontier_families", lambda: frontier_families if frontier_families is not None else [])
    monkeypatch.setattr(bsd, "iter_catalog_problems", lambda: catalog_problems if catalog_problems is not None else [])
    return bsd, out


def test_new_best_threshold_uses_1e5_and_skips_circle_in_8_inversion(monkeypatch, tmp_path):
    ref_entries = [
        # Rounding noise: 5e-6 below ref -> NOT NEW_BEST (matches_best_known)
        {
            "problem_family": "4_in_4",
            "N": 4,
            "inner_shape": "4",
            "container_shape": "4",
            "best_value": 2.0,
            "status": "best_known",
        },
        # Genuine tighter bound: 2e-5 below ref -> NEW_BEST
        {
            "problem_family": "4_in_4",
            "N": 5,
            "inner_shape": "4",
            "container_shape": "4",
            "best_value": 2.5,
            "status": "best_known",
        },
        # Unbacked CIRCLE_in_8 metric-inversion false positive:
        # our_best_metric * known_value ~= 2 * sin(pi/8) ~= 0.7653668647
        {
            "problem_family": "circle_in_8",
            "N": 8,
            "inner_shape": "circle",
            "container_shape": "8",
            "best_value": 1.2,
            "status": "best_known",
        },
    ]
    import math
    inverted_metric = (2.0 * math.sin(math.pi / 8.0)) / 1.2
    db_problems = {
        ("4_in_4", 4): {"id": "4_4_in_4", "best_s": 2.0 - 5e-6, "reference_s": 2.0, "status": "best_known", "tier": "benchmark", "total_attempts": 1, "density_rank": None},
        ("4_in_4", 5): {"id": "5_4_in_4", "best_s": 2.5 - 2e-5, "reference_s": 2.5, "status": "best_known", "tier": "benchmark", "total_attempts": 1, "density_rank": None},
        ("circle_in_8", 8): {"id": "8_CIRCLE_in_8", "best_s": inverted_metric, "reference_s": 1.2, "status": "best_known", "tier": "benchmark", "total_attempts": 0, "density_rank": None},
    }
    bsd, out = _base_patches(monkeypatch, tmp_path, ref_entries=ref_entries, db_problems=db_problems)
    bsd.main()
    data = json.loads(out.read_text(encoding="utf-8"))
    by_id = {p["id"]: p for p in data["problems"]}

    assert by_id["4_in_4_4"]["comparison_status"] == "matches_best_known"
    assert by_id["4_in_4_5"]["comparison_status"] == "NEW_BEST"
    assert by_id["circle_in_8_8"]["comparison_status"] != "NEW_BEST"
    assert data["summary"]["total_new_bests"] == 1
    assert [p["id"] for p in data["new_bests"]] == ["4_in_4_5"]


def test_total_visualizations_counts_unique_solved_and_summary_has_first_solves_and_with_coords(monkeypatch, tmp_path):
    ref_entries = [
        {
            "problem_family": "4_in_4",
            "N": 4,
            "inner_shape": "4",
            "container_shape": "4",
            "best_value": 2.0,
            "status": "best_known",
        },
        {
            "problem_family": "4_in_4",
            "N": 5,
            "inner_shape": "4",
            "container_shape": "4",
            "best_value": None,
            "status": "unknown",
        },
    ]
    sol_obj_1 = {
        "N": 4,
        "inner_token": "4",
        "container_token": "4",
        "computed_metric": 2.0,
        "S": 2.0,
        "values": [[0.0, 0.0, 0.0]] * 4,
        "source": "database",
    }
    # Simulate 3x alias keys pointing to the same solution object
    db_solutions = {
        "4_4_in_4": sol_obj_1,
        "4_SQUARE_in_SQUARE": sol_obj_1,
        "4_square_in_square": sol_obj_1,
    }
    db_problems = {
        ("4_in_4", 5): {"id": "5_4_in_4", "best_s": 3.1, "reference_s": None, "status": "unknown", "tier": "benchmark", "total_attempts": 0, "density_rank": None},
    }
    bsd, out = _base_patches(monkeypatch, tmp_path, ref_entries=ref_entries, db_solutions=db_solutions, db_problems=db_problems)
    bsd.main()
    data = json.loads(out.read_text(encoding="utf-8"))
    by_id = {p["id"]: p for p in data["problems"]}

    assert data["summary"]["total_visualizations"] == 1
    assert data["summary"]["with_coords"] == 1
    assert data["summary"]["first_solves"] == 1
    assert data["summary"]["total_attempted"] == 2
    assert by_id["4_in_4_4"]["has_coords"] is True
    assert by_id["4_in_4_5"]["has_coords"] is False
    assert by_id["4_in_4_5"]["attempted"] is True


def test_pass2_frontier_reads_db_problems_and_consistent_schema(monkeypatch, tmp_path):
    ref_entries = [
        {
            "problem_family": "4_in_4",
            "N": 4,
            "inner_shape": "4",
            "container_shape": "4",
            "best_value": 2.0,
            "status": "best_known",
        },
    ]
    frontier_families = [("L_in_quad", "L", "QUAD")]
    db_problems = {
        ("L_in_quad", 3): {"id": "3_L_in_QUAD", "best_s": 4.25, "reference_s": None, "status": "frontier", "tier": "frontier", "total_attempts": 17, "density_rank": 0.72},
    }
    catalog_problems = [("10_3_in_4", "3", "4", 10, "benchmark")]
    bsd, out = _base_patches(
        monkeypatch,
        tmp_path,
        ref_entries=ref_entries,
        db_problems=db_problems,
        frontier_families=frontier_families,
        catalog_problems=catalog_problems,
    )
    bsd.main()
    data = json.loads(out.read_text(encoding="utf-8"))
    by_id = {p["id"]: p for p in data["problems"]}

    f_prob = by_id["L_in_quad_3"]
    assert f_prob["attempted"] is True
    assert f_prob["attempts"] == 17
    assert f_prob["our_best_metric"] == 4.25
    assert f_prob["comparison_status"] == "frontier_best"
    assert f_prob["has_coords"] is False

    for pid in ("4_in_4_4", "L_in_quad_3", "3_in_4_10"):
        p = by_id[pid]
        assert "has_coords" in p and isinstance(p["has_coords"], bool)
        assert "benchmark_type" in p
        assert "status" in p
        assert "lower_bound_s" in p
        assert "gap_ratio" in p


def test_stale_priority_rank_cleared_outside_top_25(monkeypatch, tmp_path):
    ref_entries = []
    pq_dict = {}
    for n in range(4, 39):  # 35 eligible problems
        ref_entries.append({
            "problem_family": "4_in_4",
            "N": n,
            "inner_shape": "4",
            "container_shape": "4",
            "best_value": float(n),
            "status": "best_known",
        })
        pq_dict[f"{n}_4_in_4"] = {
            "priority_rank": n,
            "density": 0.5,
            "lower_bound_s": float(n) * 0.8,
            "gap_ratio": 0.2 - n * 0.001,
            "status": "best_known",
            "best_value": float(n),
        }
    bsd, out = _base_patches(monkeypatch, tmp_path, ref_entries=ref_entries, pq_dict=pq_dict)
    bsd.main()
    data = json.loads(out.read_text(encoding="utf-8"))

    assert len(data["priority_targets"]) == 25
    ranked = [p for p in data["problems"] if p.get("priority_rank") is not None]
    assert len(ranked) == 25
    assert sorted(p["priority_rank"] for p in ranked) == list(range(1, 26))


def test_new_bests_diversified_across_families(monkeypatch, tmp_path):
    ref_entries = [
        {"problem_family": "L_in_5", "N": n, "inner_shape": "L", "container_shape": "5", "best_value": 10.0, "status": "best_known"}
        for n in (5, 6, 7, 8)
    ] + [
        {"problem_family": "4_in_4", "N": 5, "inner_shape": "4", "container_shape": "4", "best_value": 10.0, "status": "best_known"},
    ]
    db_problems = {
        ("L_in_5", 5): {"id": "5_L_in_5", "best_s": 9.0, "reference_s": 10.0, "status": "best_known", "tier": "benchmark", "total_attempts": 1, "density_rank": None},
        ("L_in_5", 6): {"id": "6_L_in_5", "best_s": 9.1, "reference_s": 10.0, "status": "best_known", "tier": "benchmark", "total_attempts": 1, "density_rank": None},
        ("L_in_5", 7): {"id": "7_L_in_5", "best_s": 9.2, "reference_s": 10.0, "status": "best_known", "tier": "benchmark", "total_attempts": 1, "density_rank": None},
        ("L_in_5", 8): {"id": "8_L_in_5", "best_s": 9.3, "reference_s": 10.0, "status": "best_known", "tier": "benchmark", "total_attempts": 1, "density_rank": None},
        ("4_in_4", 5): {"id": "5_4_in_4", "best_s": 9.5, "reference_s": 10.0, "status": "best_known", "tier": "benchmark", "total_attempts": 1, "density_rank": None},
    }
    bsd, out = _base_patches(monkeypatch, tmp_path, ref_entries=ref_entries, db_problems=db_problems)
    bsd.main()
    data = json.loads(out.read_text(encoding="utf-8"))

    assert len(data["new_bests"]) == 5
    # First two should not both be L_in_5
    top2_families = {p["problem_family"] for p in data["new_bests"][:2]}
    assert top2_families == {"L_in_5", "4_in_4"}


def test_cirinoct_alias_triggers_inversion_skip_and_db_lookup():
    from scripts.build_site_data import _is_circle_in_8_inversion_fp, _classify_comparison

    assert _is_circle_in_8_inversion_fp("cirinoct", None, 0.123164266115, 6.211242133308) is True
    assert _is_circle_in_8_inversion_fp("circle_in_8", None, 0.123164266115, 6.211242133308) is True
    assert _is_circle_in_8_inversion_fp("other_slug", None, 0.123164266115, 6.211242133308, inner_shape="cir", container_shape="oct") is True
    status, _, _ = _classify_comparison("cirinoct", None, 0.123164266115, 6.211242133308)
    assert status == "metric_inversion_skipped"


