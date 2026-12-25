#!/usr/bin/env python3
"""Repair unbacked CIRCLE_in_8 metric-inversion rows in shape_packing.db.

Default mode is --dry-run (read-only). Pass --apply to write a timestamped
SQLite backup and reset best_s = reference_s on matched rows inside a single
transaction.
"""
from __future__ import annotations

import argparse
import math
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CIRCLE_IN_8_PRODUCT = 2.0 * math.sin(math.pi / 8.0)
PRODUCT_TOL = 1e-3
MIN_DIFF = 1e-5

MATCH_WHERE_SQL = """
UPPER(p.inner_token) IN ('CIRCLE', 'CIR')
  AND UPPER(p.container_token) IN ('8', 'OCTAGON', 'OCT')
  AND p.best_s IS NOT NULL
  AND p.reference_s IS NOT NULL
  AND p.best_s < p.reference_s - ?
  AND ABS(p.best_s * p.reference_s - ?) < ?
  AND NOT EXISTS (
      SELECT 1
      FROM solutions s
      WHERE s.problem_id = p.id
        AND s.is_current_record = 1
        AND s.coordinates_json IS NOT NULL
        AND s.coordinates_json != ''
  )
"""


def _ro_uri(path: Path) -> str:
    return f"{path.resolve().as_uri()}?mode=ro"


def find_inverted_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        f"""
        SELECT p.id, p.n, p.best_s, p.reference_s, p.status, p.total_attempts
        FROM problems p
        WHERE {MATCH_WHERE_SQL}
        ORDER BY p.n ASC, p.id ASC
        """,
        (MIN_DIFF, CIRCLE_IN_8_PRODUCT, PRODUCT_TOL),
    ).fetchall()
    result = []
    for r in rows:
        best_s = float(r[2])
        ref_s = float(r[3])
        result.append(
            {
                "id": r[0],
                "n": r[1],
                "best_s": best_s,
                "reference_s": ref_s,
                "product_err": abs(best_s * ref_s - CIRCLE_IN_8_PRODUCT),
                "status": r[4],
                "total_attempts": r[5],
            }
        )
    return result


def find_opposite_direction_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT p.id, p.n, p.best_s, p.reference_s
        FROM problems p
        WHERE UPPER(p.inner_token) IN ('CIRCLE', 'CIR')
          AND UPPER(p.container_token) IN ('8', 'OCTAGON', 'OCT')
          AND p.best_s IS NOT NULL
          AND p.reference_s IS NOT NULL
          AND p.best_s > p.reference_s + ?
          AND ABS(p.best_s * p.reference_s - ?) < ?
          AND NOT EXISTS (
              SELECT 1
              FROM solutions s
              WHERE s.problem_id = p.id
                AND s.is_current_record = 1
                AND s.coordinates_json IS NOT NULL
                AND s.coordinates_json != ''
          )
        ORDER BY p.n ASC, p.id ASC
        """,
        (MIN_DIFF, CIRCLE_IN_8_PRODUCT, PRODUCT_TOL),
    ).fetchall()
    return [
        {"id": r[0], "n": r[1], "best_s": float(r[2]), "reference_s": float(r[3])}
        for r in rows
    ]


def backup_sqlite(src_path: Path, backup_path: Path) -> None:
    src = sqlite3.connect(_ro_uri(src_path), uri=True)
    dst = sqlite3.connect(str(backup_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def apply_fix(db_path: Path, create_backup: bool = True) -> dict[str, Any]:
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    ro_conn = sqlite3.connect(_ro_uri(db_path), uri=True)
    try:
        matched = find_inverted_rows(ro_conn)
    finally:
        ro_conn.close()

    if not matched:
        return {"matched": 0, "updated": 0, "remaining": 0, "backup_path": None}

    backup_path: Path | None = None
    if create_backup:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        backup_path = db_path.with_name(f"{db_path.name}.bak-{ts}")
        backup_sqlite(db_path, backup_path)

    conn = sqlite3.connect(str(db_path), timeout=30.0)
    try:
        cursor = conn.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            f"""
            UPDATE problems AS p
            SET best_s = p.reference_s,
                updated_at = CURRENT_TIMESTAMP
            WHERE {MATCH_WHERE_SQL}
            """,
            (MIN_DIFF, CIRCLE_IN_8_PRODUCT, PRODUCT_TOL),
        )
        updated = cursor.rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    else:
        remaining = len(find_inverted_rows(conn))
    finally:
        conn.close()

    return {
        "matched": len(matched),
        "updated": updated,
        "remaining": remaining,
        "backup_path": str(backup_path) if backup_path else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("shape_packing.db"), help="Path to SQLite database")
    parser.add_argument("--apply", action="store_true", help="Apply UPDATE (default is read-only dry run)")
    parser.add_argument("--no-backup", action="store_true", help="Skip creating timestamped backup when applying")
    args = parser.parse_args(argv)

    if not args.db.exists():
        print(f"Error: database not found: {args.db}", file=sys.stderr)
        return 1

    if not args.apply:
        conn = sqlite3.connect(_ro_uri(args.db), uri=True)
        try:
            rows = find_inverted_rows(conn)
            opposite = find_opposite_direction_rows(conn)
        finally:
            conn.close()
        print(f"[DRY RUN] Matched {len(rows)} unbacked CIRCLE_in_8 inverted rows in {args.db}:")
        for r in rows:
            print(
                f"  {r['id']:16s} best_s={r['best_s']:.6f} -> ref_s={r['reference_s']:.6f} "
                f"(prod_err={r['product_err']:.2e}, attempts={r['total_attempts']})"
            )
        if opposite:
            print(f"[WARN] Found {len(opposite)} opposite-direction unbacked CIRCLE_in_8 rows (not modified):")
            for r in opposite:
                print(f"  {r['id']:16s} best_s={r['best_s']:.6f} ref_s={r['reference_s']:.6f}")
        if rows:
            print("Re-run with --apply to back up and reset best_s = reference_s.")
        return 0

    result = apply_fix(args.db, create_backup=not args.no_backup)
    if result["backup_path"]:
        print(f"Backup created: {result['backup_path']}")
    print(f"Updated {result['updated']} rows (remaining inverted rows: {result['remaining']}).")
    return 0 if result["remaining"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
