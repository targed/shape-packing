"""Tests for scripts/fix_circle_in_8_inversions.py."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from scripts.fix_circle_in_8_inversions import apply_fix, find_inverted_rows, main
from shape_packing.server.database import init_db


def _seed_test_db(db_path: Path) -> None:
    conn = init_db(str(db_path))
    rows = [
        # Inverted unbacked CIRCLE_in_8 (exact and rounding-err 3.64e-4)
        ("2_CIRCLE_in_8", "CIRCLE", "8", 2, 0.480216935052, 1.593793989475, "best_known"),
        ("47_CIRCLE_in_8", "CIRCLE", "8", 47, 0.123164266115, 6.211242133308, "best_known"),
        # Normal CIRCLE_in_8 n=1
        ("1_CIRCLE_in_8", "CIRCLE", "8", 1, 0.828427124746, 0.828427124746, "trivial"),
        # Backed CIRCLE_in_8 (must NOT be touched even if product matches)
        ("3_CIRCLE_in_8", "CIRCLE", "8", 3, 0.435387434219, 1.757898378724, "best_known"),
        # Genuine tighter bound in another family (must NOT be touched)
        ("21_L_in_5", "L", "5", 21, 7.18193, 7.25, "best_known"),
    ]
    for r in rows:
        conn.execute(
            """
            INSERT INTO problems (id, inner_token, container_token, n, best_s, reference_s, status, tier)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'benchmark')
            """,
            r,
        )
    conn.execute(
        """
        INSERT INTO solutions (problem_id, worker_id, worker_username, metric_s, is_current_record, coordinates_json)
        VALUES ('3_CIRCLE_in_8', 'w1', 'tester', 0.435387434219, 1, ?)
        """,
        (json.dumps([0.0, 0.0, 0.0]),),
    )
    conn.commit()
    conn.close()


def test_dry_run_reports_only_unbacked_inversions_without_mutating(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "test.db"
    _seed_test_db(db_path)

    code = main(["--db", str(db_path)])
    assert code == 0
    out = capsys.readouterr().out
    assert "Matched 2 unbacked CIRCLE_in_8 inverted rows" in out
    assert "2_CIRCLE_in_8" in out
    assert "47_CIRCLE_in_8" in out
    assert "3_CIRCLE_in_8" not in out
    assert "21_L_in_5" not in out

    conn = sqlite3.connect(str(db_path))
    val = conn.execute("SELECT best_s FROM problems WHERE id='2_CIRCLE_in_8'").fetchone()[0]
    conn.close()
    assert abs(val - 0.480216935052) < 1e-12


def test_apply_creates_backup_updates_only_inversions_and_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    _seed_test_db(db_path)

    res = apply_fix(db_path, create_backup=True)
    assert res["matched"] == 2
    assert res["updated"] == 2
    assert res["remaining"] == 0
    assert res["backup_path"] is not None
    assert Path(res["backup_path"]).exists()

    conn = sqlite3.connect(str(db_path))
    data = dict(conn.execute("SELECT id, best_s FROM problems").fetchall())
    remaining = find_inverted_rows(conn)
    conn.close()

    assert remaining == []
    assert abs(data["2_CIRCLE_in_8"] - 1.593793989475) < 1e-12
    assert abs(data["47_CIRCLE_in_8"] - 6.211242133308) < 1e-12
    assert abs(data["3_CIRCLE_in_8"] - 0.435387434219) < 1e-12
    assert abs(data["21_L_in_5"] - 7.18193) < 1e-12

    res2 = apply_fix(db_path, create_backup=False)
    assert res2["matched"] == 0
    assert res2["updated"] == 0
    assert res2["remaining"] == 0


def test_handles_special_chars_in_path_empty_coords_and_aliases(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "test #1?a b.db"
    conn = init_db(str(db_path))
    conn.execute(
        """
        INSERT INTO problems (id, inner_token, container_token, n, best_s, reference_s, status, tier, total_attempts, source_attribution)
        VALUES ('5_cir_in_oct', 'cir', 'oct', 5, 0.348203325454, 2.198045822027, 'best_known', 'benchmark', 500, 'Packomania')
        """
    )
    conn.execute(
        """
        INSERT INTO solutions (problem_id, worker_id, worker_username, metric_s, is_current_record, coordinates_json)
        VALUES ('5_cir_in_oct', 'w1', 'tester', 0.348203325454, 1, '')
        """
    )
    conn.commit()
    conn.close()

    assert main(["--db", str(db_path)]) == 0
    out = capsys.readouterr().out
    assert "Matched 1 unbacked CIRCLE_in_8 inverted rows" in out

    res = apply_fix(db_path, create_backup=True)
    assert res["updated"] == 1
    assert res["remaining"] == 0

    conn = sqlite3.connect(str(db_path))
    row = conn.execute(
        "SELECT best_s, total_attempts, source_attribution, status FROM problems WHERE id='5_cir_in_oct'"
    ).fetchone()
    conn.close()
    assert abs(row[0] - 2.198045822027) < 1e-12
    assert row[1] == 500
    assert row[2] == "Packomania"
    assert row[3] == "best_known"
