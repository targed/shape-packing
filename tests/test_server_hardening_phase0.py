import sqlite3
from fastapi.testclient import TestClient
from src.shape_packing.server.app import _load_verify_exact_module, create_app
from src.shape_packing.server.database import commit_backfill_solution, init_db
from src.shape_packing.server.security import TokenBucketRateLimiter, sanitize_untrusted_text


def test_rate_limiter_evicts_on_deny_path():
    lim = TokenBucketRateLimiter(rate_per_sec=0.0, capacity=1.0, max_keys=3)
    for i in range(10):
        lim.allow(f"k{i}")
        lim.allow(f"k{i}")
    assert len(lim._buckets) <= 3


def test_sanitize_strips_bidi_and_unicode_tags():
    raw = "hi\u202e\u200b\U000e0041\x9bthere"
    assert sanitize_untrusted_text(raw, 100) == "hithere"


def test_closed_problems_rejected_by_api_and_backfill(tmp_path):
    db_file = str(tmp_path / "t.db")
    init_db(db_file).close()
    app = create_app(db_path=db_file, auto_seed=False)
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    for pid, st in (("1_4_in_4", "proved_optimal"), ("1_3_in_3", "trivial")):
        conn.execute(
            "INSERT INTO problems (id, inner_token, container_token, n, best_s, status, tier) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (pid, pid.split("_")[1], pid.split("_")[3], 1, 1.0, st, "benchmark"),
        )
    conn.commit()
    assert commit_backfill_solution(conn, "1_4_in_4", "w1", "u1", 1.0, [0.0, 0.0, 0.0]) is False
    conn.close()

    with TestClient(app) as client:
        reg = client.post("/api/v1/workers/register", json={"username": "tester", "client_type": "python"}).json()
        headers = {"Authorization": f"Bearer {reg['worker_secret']}"}
        for pid in ("1_4_in_4", "1_3_in_3"):
            r = client.post("/api/v1/solutions", headers=headers, json={
                "worker_id": reg["worker_id"], "problem": pid, "s": 0.99, "coordinates": [0.0, 0.0, 0.0],
            })
            assert r.status_code == 400 and "closed" in r.json()["message"].lower()


def test_solutions_rejects_1e9_overlap_ssrf_and_huge_s(tmp_path):
    db_file = str(tmp_path / "t.db")
    init_db(db_file).close()
    app = create_app(db_path=db_file, auto_seed=False)
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO problems (id, inner_token, container_token, n, best_s, status, tier) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2_4_in_4", "4", "4", 2, None, "unattempted", "benchmark"),
    )
    conn.commit()
    conn.close()

    with TestClient(app) as client:
        reg = client.post("/api/v1/workers/register", json={"username": "tester", "client_type": "python"}).json()
        headers = {"Authorization": f"Bearer {reg['worker_secret']}"}
        r = client.post("/api/v1/solutions", headers=headers, json={
            "worker_id": reg["worker_id"], "problem": "2_4_in_4", "s": 5.0,
            "coordinates": [0.0, 0.0, 0.0, 2.0 - 1e-9, 0.0, 0.0],
        })
        assert r.status_code == 400 and r.json()["verified"] is False
        r_ssrf = client.post("/api/v1/solutions", headers=headers, json={
            "worker_id": reg["worker_id"], "problem": "2_4_in_4", "s": 5.0,
            "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0],
            "source_url": "http://169.254.169.254/latest/meta-data/",
        })
        assert r_ssrf.status_code == 422
        r_huge = client.post("/api/v1/solutions", headers=headers, json={
            "worker_id": reg["worker_id"], "problem": "2_4_in_4", "s": 1e9,
            "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0],
        })
        assert r_huge.status_code == 422


def test_problem_detail_uses_separate_cache_and_404_uncached(tmp_path):
    db_file = str(tmp_path / "t.db")
    init_db(db_file).close()
    app = create_app(db_path=db_file, auto_seed=False)
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO problems (id, inner_token, container_token, n, best_s, status, tier) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2_4_in_4", "4", "4", 2, 2.0, "best_known", "benchmark"),
    )
    conn.commit()
    conn.close()
    with TestClient(app) as client:
        r = client.get("/api/v1/problems/2_4_in_4")
        assert r.status_code == 200 and "max-age=5" in r.headers.get("cache-control", "")
        assert client.get("/api/v1/problems/does_not_exist").status_code == 404
        assert app.state.problem_cache.get("problem:does_not_exist") is None
        assert app.state.read_cache.get("problem:2_4_in_4") is None


def test_load_verify_exact_module_independent_of_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    mod = _load_verify_exact_module()
    res = mod.verify_exact_payload(
        {
            "N": 1,
            "inner_token": "4",
            "container_token": "4",
            "S": "1.0",
            "final_metric": "1.0",
            "values": ["0.0", "0.0", "0.0"],
        },
        run_rational=False,
    )
    assert res.valid_mp60 is True
