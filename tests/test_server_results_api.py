"""TDD tests for Task 1: token normalization, stats, results/live, problems, and leaderboard APIs."""
from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path
from typing import Optional

import pytest
from fastapi.testclient import TestClient

from shape_packing.server.app import create_app
from shape_packing.server.database import init_db


@pytest.fixture()
def api_env(tmp_path: Path):
    """Create an isolated SQLite DB and TestClient without auto-seeding production data."""
    db_path = tmp_path / "results_api_test.db"
    conn = init_db(str(db_path))
    app = create_app(db_path=str(db_path), auto_seed=False)
    client = TestClient(app)
    yield client, conn
    conn.close()


def _insert_problem(
    conn: sqlite3.Connection,
    problem_id: str,
    inner: str,
    container: str,
    n: int,
    best_s: Optional[float] = None,
    reference_s: Optional[float] = None,
    status: str = "best_known",
    tier: str = "benchmark",
    total_attempts: int = 0,
    density_rank: float = 0.0,
) -> None:
    conn.execute(
        """
        INSERT INTO problems (
            id, inner_token, container_token, n, best_s, reference_s,
            status, tier, total_attempts, density_rank
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (problem_id, inner, container, n, best_s, reference_s, status, tier, total_attempts, density_rank),
    )
    conn.commit()


def _insert_solution(
    conn: sqlite3.Connection,
    problem_id: str,
    metric_s: float,
    worker_username: str = "alice",
    worker_id: str = "w_alice",
    coords: Optional[list[float]] = None,
    is_current_record: int = 1,
) -> None:
    coords_json = json.dumps(coords) if coords is not None else ""
    conn.execute(
        """
        INSERT INTO solutions (
            problem_id, metric_s, worker_username, worker_id,
            coordinates_json, is_current_record
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (problem_id, metric_s, worker_username, worker_id, coords_json, is_current_record),
    )
    conn.commit()


def _insert_worker(
    conn: sqlite3.Connection,
    worker_id: str,
    username: Optional[str],
    client_type: str = "native",
    total_attempts: int = 0,
    records_broken: int = 0,
    last_seen_modifier: str = "-1 minute",
) -> None:
    conn.execute(
        f"""
        INSERT INTO workers (
            id, username, client_type, total_attempts, records_broken, last_seen_at
        )
        VALUES (?, ?, ?, ?, ?, datetime('now', ?))
        """,
        (worker_id, username if username is not None else "", client_type, total_attempts, records_broken, last_seen_modifier),
    )
    conn.commit()


def test_stats_uses_1e5_threshold_excludes_inversion_and_splits_first_solves(api_env):
    client, conn = api_env

    # 1) 1e-6 rounding diff: must NOT count as tighter_bounds
    _insert_problem(conn, "4_3_in_3", "3", "3", 4, best_s=1.999999, reference_s=2.0)

    # 2) Genuine 1e-4 tighter bound WITH active coordinates
    _insert_problem(conn, "5_3_in_4", "3", "4", 5, best_s=1.9999, reference_s=2.0)
    _insert_solution(conn, "5_3_in_4", 1.9999, coords=[0.0, 0.0, 0.0] * 5)

    # 3) First solve (reference_s IS NULL) WITH active coordinates
    _insert_problem(conn, "6_4_in_5", "4", "5", 6, best_s=3.5, reference_s=None, tier="frontier")
    _insert_solution(conn, "6_4_in_5", 3.5, coords=[0.0, 0.0, 0.0] * 6)

    # 4) Seeded best_s == reference_s with NO solution coordinates
    _insert_problem(conn, "7_4_in_4", "4", "4", 7, best_s=3.0, reference_s=3.0)

    # 5) Unbacked CIRCLE_in_8 metric inversion row (best_s * reference_s == 2*sin(pi/8))
    inv_product = 2.0 * math.sin(math.pi / 8.0)
    ref_s = 1.2
    best_s_inv = inv_product / ref_s  # ~0.6378 < 1.2 - 1e-5
    _insert_problem(conn, "8_CIRCLE_in_8", "CIRCLE", "8", 8, best_s=best_s_inv, reference_s=ref_s)

    # 6) 47_CIRCLE_in_8 inversion row with err = 3.64e-4 (requires 1e-3 tol)
    _insert_problem(conn, "47_CIRCLE_in_8", "CIRCLE", "8", 47, best_s=0.123164266115, reference_s=6.211242133308)

    resp = client.get("/api/v1/stats")
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "public, max-age=5"

    data = resp.json()
    assert data["tighter_bounds"] == 1
    assert data["first_solves"] == 1
    assert data["with_coords"] == 2
    assert data["flagged_anomalies"] == 2


def test_results_live_returns_non_empty_priority_targets_has_coords_and_canonical_id(api_env):
    client, conn = api_env

    # Seeded-only row (best_s == reference_s, no active coords) -> MUST appear in priority_targets
    _insert_problem(
        conn, "5_CIR_in_OCTAGON", "CIR", "OCTAGON", 5,
        best_s=1.5, reference_s=1.5, status="best_known", total_attempts=10, density_rank=0.6,
    )

    # Solved row with active coords -> must NOT appear in priority_targets, has_coords=True
    _insert_problem(
        conn, "6_3_in_4", "3", "4", 6,
        best_s=2.0, reference_s=2.1, status="best_known", total_attempts=20, density_rank=0.5,
    )
    _insert_solution(conn, "6_3_in_4", 2.0, coords=[0.1, 0.2, 0.0] * 6)

    # Proved optimal row -> must NOT appear in priority_targets
    _insert_problem(
        conn, "4_4_in_4", "4", "4", 4,
        best_s=2.0, reference_s=2.0, status="proved_optimal", total_attempts=0,
    )

    # Small n < 4 row -> must NOT appear in priority_targets
    _insert_problem(
        conn, "2_3_in_3", "3", "3", 2,
        best_s=1.0, reference_s=1.0, status="best_known", total_attempts=0,
    )

    # Unbacked CIRCLE_in_8 inversion row -> excluded from tighter_bounds
    ref_s = 1.2
    best_s_inv = (2.0 * math.sin(math.pi / 8.0)) / ref_s
    _insert_problem(conn, "9_CIRCLE_in_8", "CIRCLE", "8", 9, best_s=best_s_inv, reference_s=ref_s)

    # Open frontier row (reference_s IS NULL, best_s IS NULL, n >= 4) -> backfills priority_targets
    _insert_problem(
        conn, "4_5_in_6", "5", "6", 4,
        best_s=None, reference_s=None, status="unattempted", tier="frontier", total_attempts=0,
    )

    resp = client.get("/api/v1/results/live")
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "public, max-age=5"

    data = resp.json()
    summary = data["summary"]
    assert summary["tighter_bounds"] == 1
    assert summary["first_solves"] == 0
    assert summary["with_coords"] == 1
    assert summary["flagged_anomalies"] == 1

    updates_by_id = {u["id"]: u for u in data["updates"]}
    assert updates_by_id["5_CIR_in_OCTAGON"]["has_coords"] is False
    assert updates_by_id["5_CIR_in_OCTAGON"]["canonical_id"] == "5_CIRCLE_in_8"
    assert updates_by_id["6_3_in_4"]["has_coords"] is True
    assert updates_by_id["6_3_in_4"]["canonical_id"] == "6_3_in_4"

    priority_ids = [p["id"] for p in data["priority_targets"]]
    assert "5_CIR_in_OCTAGON" in priority_ids
    assert "4_5_in_6" in priority_ids
    assert "6_3_in_4" not in priority_ids
    assert "4_4_in_4" not in priority_ids
    assert "2_3_in_3" not in priority_ids


def test_problems_filter_normalizes_word_and_alias_tokens(api_env):
    client, conn = api_env

    _insert_problem(conn, "5_CIRCLE_in_8", "CIRCLE", "8", 5, best_s=1.4, reference_s=1.4)
    _insert_problem(conn, "4_3_in_ARB", "TRIANGLE", "TRIANGLE (ARBITRARY)", 4, best_s=2.0, reference_s=2.0)

    resp1 = client.get("/api/v1/problems?inner=CIR&container=OCTAGON")
    assert resp1.status_code == 200
    assert resp1.headers.get("cache-control") == "public, max-age=5"
    body1 = resp1.json()
    assert body1["total"] == 1
    assert body1["items"][0]["id"] == "5_CIRCLE_in_8"

    resp2 = client.get("/api/v1/problems?inner=3&container=ARBITRARY_TRIANGLE")
    assert resp2.status_code == 200
    body2 = resp2.json()
    assert body2["total"] == 1
    assert body2["items"][0]["id"] == "4_3_in_ARB"


def test_leaderboard_excludes_none_adds_metadata_and_ties_deterministically(api_env):
    client, conn = api_env

    _insert_problem(conn, "5_3_in_4", "3", "4", 5, best_s=1.9, reference_s=2.0)
    _insert_solution(conn, "5_3_in_4", 1.9, worker_username="zara", worker_id="w_zara", coords=[0.0] * 15)

    _insert_problem(conn, "6_3_in_4", "3", "4", 6, best_s=2.0, reference_s=2.0)
    _insert_solution(conn, "6_3_in_4", 2.0, worker_username="anna", worker_id="w_anna", coords=[0.0] * 18)

    # Excluded usernames
    _insert_worker(conn, "w_none", "None", "native", total_attempts=999, records_broken=99)
    _insert_worker(conn, "w_empty", "   ", "native", total_attempts=999, records_broken=99)

    # Unbacked solution with empty coordinates must NOT count toward leaderboard tighter_bounds
    _insert_problem(conn, "7_3_in_4", "3", "4", 7, best_s=1.8, reference_s=2.0)
    _insert_solution(conn, "7_3_in_4", 1.8, worker_username="anna", worker_id="w_anna_1", coords=None)

    # Tie between zara and anna (same records_broken and total_attempts -> anna before zara)
    _insert_worker(conn, "w_zara_1", "zara", "web", total_attempts=100, records_broken=1, last_seen_modifier="-30 minutes")
    _insert_worker(conn, "w_zara_2", "zara", "native", total_attempts=50, records_broken=0, last_seen_modifier="-1 minute")
    _insert_worker(conn, "w_anna_1", "anna", "python", total_attempts=150, records_broken=1, last_seen_modifier="-20 minutes")

    resp = client.get("/api/v1/leaderboard")
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "public, max-age=5"

    rows = resp.json()
    assert [r["username"] for r in rows] == ["anna", "zara"]

    anna, zara = rows
    assert anna["worker_count"] == 1
    assert anna["client_types"] == ["python"]
    assert anna["is_active"] is False
    assert anna["last_seen_at"] is not None
    assert anna["tighter_bounds"] == 0

    assert zara["worker_count"] == 2
    assert zara["client_types"] == ["native", "web"]
    assert zara["is_active"] is True
    assert zara["last_seen_at"] is not None
    assert zara["tighter_bounds"] == 1
