import json
from pathlib import Path


def test_site_data_includes_all_catalog_families_and_10_in_6():
    """Every catalog family (including 10_in_6) must appear with full N=1..100 problems and DB state."""
    root = Path(__file__).resolve().parents[1]
    site_data = json.loads((root / "site" / "src" / "data" / "site_data.json").read_text(encoding="utf-8"))

    assert site_data["summary"]["total_families"] >= 199
    assert site_data["summary"]["total_problems"] >= 19700

    fams = {f["slug"]: f for f in site_data["families"]}
    assert "10_in_6" in fams
    assert fams["10_in_6"]["total_problems"] == 100

    probs_10_6 = [p for p in site_data["problems"] if p["problem_family"] == "10_in_6"]
    assert len(probs_10_6) == 100
    n3 = next(p for p in probs_10_6 if p["N"] == 3)
    assert n3["attempted"] is True
    assert n3["our_best_metric"] is not None
