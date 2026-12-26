"""Phase 1 tests for ranker extraction, DB migration, revocation, service layer, and REST endpoints."""
from __future__ import annotations

import sqlite3
import pytest
from fastapi.testclient import TestClient

from src.shape_packing.ranker import compute_lower_bound_and_gap
from src.shape_packing.server.app import create_app
from src.shape_packing.server.database import (
    init_db,
    normalize_shape_token,
    register_worker,
    resolve_worker_id_by_secret,
    update_solution_record,
    verify_worker_secret,
)
from src.shape_packing.server.scheduler import assign_work
from src.shape_packing.server import service


def test_ranker_compute_lower_bound_and_gap_helper():
    density, lb, gap = compute_lower_bound_and_gap("4", "4", 4, 2.0)
    assert density == pytest.approx(1.0)
    assert lb == pytest.approx(2.0)
    assert gap == pytest.approx(0.0)

    density3, lb3, gap3 = compute_lower_bound_and_gap("3", "4", 4, 3.0)
    assert density3 > 0.0
    assert lb3 > 0.0
    assert gap3 > 0.0

    # 2*S rule for 4_in_L
    _, lb_l, _ = compute_lower_bound_and_gap("4", "L", 3, 2.0)
    assert lb_l == pytest.approx(2.0)


def test_db_migration_idempotent_revoked_and_normalize(tmp_path):
    db_file = str(tmp_path / "legacy.db")
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE problems (id TEXT PRIMARY KEY, inner_token TEXT, container_token TEXT, n INTEGER, best_s REAL, reference_s REAL, status TEXT, total_attempts INTEGER DEFAULT 0, density_rank REAL DEFAULT 0.0, source_attribution TEXT, updated_at TIMESTAMP)")
    conn.execute("CREATE TABLE workers (id TEXT PRIMARY KEY, username TEXT NOT NULL, client_type TEXT NOT NULL DEFAULT 'native', total_attempts INTEGER DEFAULT 0, records_broken INTEGER DEFAULT 0, last_seen_at TIMESTAMP, created_at TIMESTAMP)")
    conn.execute("CREATE TABLE solutions (id INTEGER PRIMARY KEY AUTOINCREMENT, problem_id TEXT NOT NULL, metric_s REAL NOT NULL, worker_username TEXT NOT NULL, worker_id TEXT NOT NULL, coordinates_json TEXT NOT NULL, is_current_record BOOLEAN DEFAULT 1, verified_at TIMESTAMP)")
    conn.execute("INSERT INTO problems (id, inner_token, container_token, n, best_s, status) VALUES ('2_4_in_4', '4', '4', 2, NULL, 'unattempted')")
    conn.commit()
    conn.close()

    c1 = init_db(db_file)
    c1.close()
    c2 = init_db(db_file)
    wcols = {r[1] for r in c2.execute("PRAGMA table_info(workers)").fetchall()}
    scols = {r[1] for r in c2.execute("PRAGMA table_info(solutions)").fetchall()}
    idxs = {r[1] for r in c2.execute("PRAGMA index_list(workers)").fetchall()}
    assert "revoked_at" in wcols
    assert {"ai_model", "ai_harness", "verification_tier"}.issubset(scols)
    assert "idx_workers_secret_hash" in idxs

    reg = register_worker(c2, username="bot", client_type="agent")
    wid, sec = reg["worker_id"], reg["worker_secret"]
    assert resolve_worker_id_by_secret(c2, sec) == wid
    assert verify_worker_secret(c2, wid, sec) is True

    # Persist sanitized agent attribution & tier
    ok = update_solution_record(
        c2, "2_4_in_4", wid, "bot", 5.0, [0.0, 0.0, 0.0, 2.5, 0.0, 0.0],
        ai_model="m1\u202e", ai_harness="h1\x00", verification_tier="strict-mp60",
    )
    assert ok is True
    row = c2.execute("SELECT ai_model, ai_harness, verification_tier FROM solutions WHERE problem_id = '2_4_in_4'").fetchone()
    assert (row[0], row[1], row[2]) == ("m1", "h1", "strict-mp60")

    # Revoke worker: must fail auth, resolve, re-register, submit, and assign_work
    c2.execute("UPDATE workers SET revoked_at = CURRENT_TIMESTAMP WHERE id = ?", (wid,))
    c2.commit()
    assert verify_worker_secret(c2, wid, sec) is False
    assert resolve_worker_id_by_secret(c2, sec) is None
    with pytest.raises(PermissionError):
        register_worker(c2, username="bot", client_type="agent", worker_id=wid, presented_secret=sec, require_secret_on_existing=True)
    assert update_solution_record(c2, "2_4_in_4", wid, "bot", 4.0, [0.0, 0.0, 0.0, 2.5, 0.0, 0.0]) is False
    assert assign_work(c2, wid) is None
    c2.close()

    assert normalize_shape_token("CIRC") == normalize_shape_token("0") == "CIRCLE"
    assert normalize_shape_token("PARALLELOGRAM_TAN") == "PARALLELOGRAM"
    assert normalize_shape_token("TRIANGLE (ARBITRARY)") == "ARBITRARY_TRIANGLE"


def test_open_problems_targets_agent_registration_and_revoked_403(tmp_path):
    db_file = str(tmp_path / "p1.db")
    init_db(db_file).close()
    app = create_app(db_path=db_file, auto_seed=False)
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    conn.executemany(
        "INSERT INTO problems (id, inner_token, container_token, n, best_s, reference_s, status, tier) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("4_4_in_L", "4", "L", 4, 4.0, 4.0, "best_known", "benchmark"),
            ("4_6_in_5", "6", "5", 4, 3.0152, 3.0152, "best_known", "benchmark"),
            ("1_4_in_4", "4", "4", 1, 1.0, 1.0, "proved_optimal", "benchmark"),
            ("2_4_in_4", "4", "4", 2, None, None, "unattempted", "benchmark"),
            # Legacy non-catalog pair must be filtered out when active_catalog_only=True
            ("4_CIRCLE_in_ELLIPSE", "CIRCLE", "ELLIPSE", 4, 5.0, 5.0, "best_known", "benchmark"),
        ],
    )
    conn.commit()
    conn.close()

    with TestClient(app) as client:
        r_open = client.get("/api/v1/open-problems")
        assert r_open.status_code == 200
        data = r_open.json()
        assert data["gap_basis"] == "area_lower_bound"
        assert data["active_catalog_only"] is True
        ids = [it["problem"] for it in data["items"]]
        assert "4_6_in_5" in ids and "4_4_in_L" in ids
        assert "1_4_in_4" not in ids
        assert "4_CIRCLE_in_ELLIPSE" not in ids

        r_md = client.get("/api/v1/open-problems", headers={"Accept": "text/markdown"})
        assert r_md.status_code == 200 and "text/markdown" in r_md.headers["content-type"]
        assert "| `4_6_in_5` |" in r_md.text

        r_spec = client.get("/api/v1/targets/4_4_in_L")
        assert r_spec.status_code == 200
        spec = r_spec.json()
        assert spec["two_s_L_rule"] is True
        assert spec["attribution_untrusted"]["untrusted"] is True
        assert spec["gap_basis"] == "area_lower_bound"
        assert client.get("/api/v1/targets/missing_id").status_code == 404

        reg = client.post("/api/v1/workers/register", json={"username": "my_agent", "client_type": "agent"})
        assert reg.status_code == 200 and reg.json()["client_type"] == "agent"
        wid, sec = reg.json()["worker_id"], reg.json()["worker_secret"]

        sub = client.post(
            "/api/v1/solutions",
            headers={"Authorization": f"Bearer {sec}"},
            json={
                "worker_id": wid,
                "problem": "2_4_in_4",
                "s": 5.0,
                "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0],
                "ai_model": "claude-test",
                "ai_harness": "pytest",
            },
        )
        assert sub.status_code == 200
        body = sub.json()
        assert body["status"] == "accepted"
        assert body["verification_tier"] == "strict-mp60"
        assert body["ai_model"] == "claude-test"
        assert body["ai_harness"] == "pytest"

        # Revoked worker re-register returns 403
        conn = sqlite3.connect(db_file)
        conn.execute("UPDATE workers SET revoked_at = CURRENT_TIMESTAMP WHERE id = ?", (wid,))
        conn.commit()
        conn.close()
        r_rev = client.post(
            "/api/v1/workers/register",
            headers={"Authorization": f"Bearer {sec}"},
            json={"username": "my_agent", "client_type": "agent", "worker_id": wid},
        )
        assert r_rev.status_code == 403


def test_query_families_and_recent_activity(tmp_path):
    db_file = str(tmp_path / "fam.db")
    conn = init_db(db_file)
    conn.executemany(
        "INSERT INTO problems (id, inner_token, container_token, n, best_s, status, tier) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("4_4_in_4", "4", "4", 4, 2.0, "best_known", "benchmark"),
            ("4_CIRCLE_in_ELLIPSE", "CIRCLE", "ELLIPSE", 4, 3.0, "unsupported", "benchmark"),
        ],
    )
    conn.commit()
    fams = service.query_families(conn, active_catalog_only=True)
    assert fams["total_families"] == 1
    assert fams["items"][0]["family"] == "4_in_4"
    act = service.get_recent_activity_payload(conn, limit=5)
    assert "active_workers" in act and "recent_solutions" in act and "leaderboard" in act
    conn.close()
