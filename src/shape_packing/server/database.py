"""Coordinator database layer for distributed shape packing.

Implements SQLite storage in WAL mode storing problems, solution records,
registered volunteer workers, and active work leases.
"""
from __future__ import annotations

import glob
import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import sqlite3
import uuid
from typing import Any, Dict, List, Optional, Set, Tuple

from ..catalog import (
    canonical_problem_id,
    get_canonical_tokens,
    get_pair_tier,
    is_pair_supported,
    is_problem_enabled,
    iter_catalog_problems,
    list_frontier_families,
    normalize_token,
)

from .security import sanitize_untrusted_text

logger = logging.getLogger(__name__)

CLOSED_PROBLEM_STATUSES = ("proved_optimal", "trivial", "unsupported")

# Minimum improvement delta required to break an existing solution record.
# Consistent with shape_packing.packing_config.RECORD_MIN_IMPROVEMENT.
RECORD_MIN_IMPROVEMENT: float = 1e-5

# Metric tolerance allowed when backfilling missing coordinates for an existing bound.
BACKFILL_METRIC_TOLERANCE: float = 1e-4

# Set of shape tokens supported by geometry kernels and solver engines.
SUPPORTED_SHAPES: Set[str] = get_canonical_tokens()

# Map shape tokens and aliases to canonical tokens recognized by geometry.py,
# solution_tools.py, and packer_rs.
CANONICAL_SHAPE_TOKENS: Dict[str, str] = {
    "3": "3",
    "TRIANGLE": "3",
    "TRI": "3",
    "4": "4",
    "SQUARE": "4",
    "SQU": "4",
    "5": "5",
    "PENTAGON": "5",
    "PEN": "5",
    "6": "6",
    "HEXAGON": "6",
    "HEX": "6",
    "7": "7",
    "HEPTAGON": "7",
    "HEP": "7",
    "8": "8",
    "OCTAGON": "8",
    "OCT": "8",
    "9": "9",
    "NONAGON": "9",
    "NON": "9",
    "ENNEAGON": "9",
    "10": "10",
    "DECAGON": "10",
    "DEC": "10",
    "CIRCLE": "CIRCLE",
    "CIR": "CIRCLE",
    "DOMINO": "DOMINO",
    "DOM": "DOMINO",
    "TAN": "TAN",
    "TANGRAM": "TAN",
    "L": "L",
    "LTROMINO": "L",
    "L-TROMINO": "L",
}

VALID_VERIFICATION_TIERS = ("exact-rational", "strict-mp60", "float-sat")
VALID_JOURNAL_MODES = ("WAL", "DELETE", "TRUNCATE", "PERSIST", "MEMORY", "OFF")


def resolve_sqlite_journal_mode(journal_mode: Optional[str] = None) -> str:
    """Choose SQLite journal mode: explicit arg > env var > DELETE on Azure CIFS > WAL locally."""
    if journal_mode is not None:
        candidate = str(journal_mode).strip().upper()
        if candidate not in VALID_JOURNAL_MODES:
            raise ValueError(f"Unsupported SQLite journal mode: {journal_mode!r}")
        return candidate
    env_mode = os.environ.get("SHAPE_PACKING_SQLITE_JOURNAL_MODE", "").strip().upper()
    if env_mode:
        if env_mode not in VALID_JOURNAL_MODES:
            logger.warning("Ignoring invalid SHAPE_PACKING_SQLITE_JOURNAL_MODE=%r", env_mode)
        else:
            return env_mode
    if os.environ.get("WEBSITE_INSTANCE_ID"):
        return "DELETE"
    return "WAL"


SCHEMA: str = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS problems (
    id TEXT PRIMARY KEY CHECK (length(trim(id)) > 0),
    inner_token TEXT NOT NULL,
    container_token TEXT NOT NULL,
    n INTEGER NOT NULL CHECK (n > 0),
    best_s REAL CHECK (best_s IS NULL OR (best_s > 0 AND best_s < 1e999)),
    reference_s REAL CHECK (reference_s IS NULL OR (reference_s > 0 AND reference_s < 1e999)),
    status TEXT NOT NULL DEFAULT 'unattempted',
    total_attempts INTEGER DEFAULT 0,
    density_rank REAL DEFAULT 0.0,
    source_attribution TEXT,
    tier TEXT NOT NULL DEFAULT 'benchmark',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS solutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    problem_id TEXT NOT NULL REFERENCES problems(id),
    metric_s REAL NOT NULL CHECK (metric_s > 0 AND metric_s < 1e999),
    worker_username TEXT NOT NULL,
    worker_id TEXT NOT NULL,
    coordinates_json TEXT NOT NULL,
    is_current_record BOOLEAN DEFAULT 1,
    source_note TEXT,
    source_url TEXT,
    ai_model TEXT CHECK (ai_model IS NULL OR length(ai_model) <= 80),
    ai_harness TEXT CHECK (ai_harness IS NULL OR length(ai_harness) <= 80),
    verification_tier TEXT CHECK (verification_tier IS NULL OR verification_tier IN ('exact-rational', 'strict-mp60', 'float-sat')),
    verified_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS workers (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    client_type TEXT NOT NULL DEFAULT 'native',
    secret_hash TEXT,
    revoked_at TIMESTAMP,
    total_attempts INTEGER DEFAULT 0,
    records_broken INTEGER DEFAULT 0,
    last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS active_leases (
    work_id TEXT PRIMARY KEY,
    problem_id TEXT NOT NULL REFERENCES problems(id),
    worker_id TEXT NOT NULL REFERENCES workers(id),
    lease_kind TEXT NOT NULL DEFAULT 'worker' CHECK (lease_kind IN ('worker', 'agent')),
    client_ip_hash TEXT,
    leased_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS graveyard_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('problem', 'family')),
    scope_id TEXT NOT NULL CHECK (length(scope_id) BETWEEN 1 AND 80),
    status TEXT NOT NULL CHECK (status IN ('dead_end', 'plateaued', 'superseded')),
    approach_name TEXT NOT NULL CHECK (length(approach_name) BETWEEN 1 AND 100),
    summary TEXT NOT NULL CHECK (length(summary) BETWEEN 1 AND 400),
    evidence_s REAL CHECK (evidence_s IS NULL OR (evidence_s > 0 AND evidence_s < 1e999)),
    attempt_count INTEGER CHECK (attempt_count IS NULL OR (attempt_count >= 0 AND attempt_count <= 1000000000)),
    worker_id TEXT NOT NULL REFERENCES workers(id),
    ai_model TEXT CHECK (ai_model IS NULL OR length(ai_model) <= 80),
    ai_harness TEXT CHECK (ai_harness IS NULL OR length(ai_harness) <= 80),
    discoverer_credit TEXT CHECK (discoverer_credit IS NULL OR length(discoverer_credit) <= 80),
    refiner_credit TEXT CHECK (refiner_credit IS NULL OR length(refiner_credit) <= 80),
    verifier_version TEXT CHECK (verifier_version IS NULL OR length(verifier_version) <= 40),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (worker_id, scope_type, scope_id, approach_name)
);

CREATE INDEX IF NOT EXISTS idx_active_leases_problem ON active_leases(problem_id);
CREATE INDEX IF NOT EXISTS idx_active_leases_expires ON active_leases(expires_at);
CREATE INDEX IF NOT EXISTS idx_graveyard_scope ON graveyard_entries(scope_type, scope_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_graveyard_worker ON graveyard_entries(worker_id, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_solutions_problem_record ON solutions(problem_id, is_current_record);
CREATE INDEX IF NOT EXISTS idx_problems_status_attempts ON problems(status, total_attempts, density_rank);
CREATE INDEX IF NOT EXISTS idx_problems_tier_status ON problems(tier, status, total_attempts);
CREATE INDEX IF NOT EXISTS idx_workers_records_broken ON workers(records_broken DESC, total_attempts DESC);
CREATE INDEX IF NOT EXISTS idx_workers_username ON workers(username);
CREATE UNIQUE INDEX IF NOT EXISTS idx_workers_secret_hash ON workers(secret_hash) WHERE secret_hash IS NOT NULL;
"""


def normalize_shape_token(token: Any) -> str:
    """Normalize shape token to canonical format via catalog.normalize_token."""
    if token is None:
        return ""
    s = str(token).strip().upper()
    if s == "TRIANGLE (ARBITRARY)":
        return "ARBITRARY_TRIANGLE"
    return normalize_token(s)


def init_db(
    db_path: str = "data/distributed.db",
    journal_mode: Optional[str] = None,
) -> sqlite3.Connection:
    """
    Initialize SQLite database schema and journal mode.

    Defaults to DELETE on Azure App Service (WEBSITE_INSTANCE_ID set, CIFS mount)
    and WAL locally, or respects SHAPE_PACKING_SQLITE_JOURNAL_MODE.
    Idempotent across multiple runs.
    """
    if db_path != ":memory:" and not db_path.startswith(":memory:") and not db_path.startswith("file:"):
        dirname = os.path.dirname(os.path.abspath(db_path))
        if dirname:
            os.makedirs(dirname, exist_ok=True)

    target_mode = resolve_sqlite_journal_mode(journal_mode)
    conn = sqlite3.connect(db_path, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000;")
    actual_row = conn.execute(f"PRAGMA journal_mode = {target_mode};").fetchone()
    actual_mode = str(actual_row[0]).upper() if actual_row else ""
    if db_path != ":memory:" and not db_path.startswith(":memory:") and actual_mode != target_mode:
        logger.warning("SQLite journal_mode requested %s but got %s on %s", target_mode, actual_mode, db_path)
    conn.execute("PRAGMA synchronous = FULL;" if target_mode == "DELETE" else "PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA foreign_keys = ON;")

    # Idempotent migration for pre-existing databases lacking the `tier` or `secret_hash` columns
    existing_table = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='problems'"
    ).fetchone()
    if existing_table:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(problems)").fetchall()}
        if "tier" not in cols:
            conn.execute("ALTER TABLE problems ADD COLUMN tier TEXT NOT NULL DEFAULT 'benchmark'")
            conn.commit()

    existing_workers = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='workers'"
    ).fetchone()
    if existing_workers:
        wcols = {row[1] for row in conn.execute("PRAGMA table_info(workers)").fetchall()}
        if "secret_hash" not in wcols:
            conn.execute("ALTER TABLE workers ADD COLUMN secret_hash TEXT")
            conn.commit()
        if "revoked_at" not in wcols:
            conn.execute("ALTER TABLE workers ADD COLUMN revoked_at TIMESTAMP")
            conn.commit()

    existing_solutions = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='solutions'"
    ).fetchone()
    if existing_solutions:
        scols = {row[1] for row in conn.execute("PRAGMA table_info(solutions)").fetchall()}
        if "source_note" not in scols:
            conn.execute("ALTER TABLE solutions ADD COLUMN source_note TEXT")
            conn.commit()
        if "source_url" not in scols:
            conn.execute("ALTER TABLE solutions ADD COLUMN source_url TEXT")
            conn.commit()
        if "ai_model" not in scols:
            conn.execute("ALTER TABLE solutions ADD COLUMN ai_model TEXT CHECK (ai_model IS NULL OR length(ai_model) <= 80)")
            conn.commit()
        if "ai_harness" not in scols:
            conn.execute("ALTER TABLE solutions ADD COLUMN ai_harness TEXT CHECK (ai_harness IS NULL OR length(ai_harness) <= 80)")
            conn.commit()
        if "verification_tier" not in scols:
            conn.execute(
                "ALTER TABLE solutions ADD COLUMN verification_tier TEXT "
                "CHECK (verification_tier IS NULL OR verification_tier IN ('exact-rational', 'strict-mp60', 'float-sat'))"
            )
            conn.commit()

    existing_leases = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='active_leases'"
    ).fetchone()
    if existing_leases:
        lcols = {row[1] for row in conn.execute("PRAGMA table_info(active_leases)").fetchall()}
        if "lease_kind" not in lcols:
            conn.execute(
                "ALTER TABLE active_leases ADD COLUMN lease_kind TEXT NOT NULL DEFAULT 'worker' "
                "CHECK (lease_kind IN ('worker', 'agent'))"
            )
            conn.commit()
        if "client_ip_hash" not in lcols:
            conn.execute("ALTER TABLE active_leases ADD COLUMN client_ip_hash TEXT")
            conn.commit()

    conn.executescript(SCHEMA)
    # Create lease_kind index only after ALTER TABLE ensures column exists on legacy DBs
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_active_leases_kind_ip "
        "ON active_leases(lease_kind, client_ip_hash, expires_at)"
    )
    conn.commit()
    return conn


def _hash_worker_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def verify_worker_secret(
    conn: sqlite3.Connection,
    worker_id: str,
    presented_secret: Optional[str],
) -> bool:
    """Verify a bearer worker_secret against the stored SHA-256 secret_hash (rejecting revoked workers)."""
    if not worker_id or not presented_secret or not str(presented_secret).strip():
        return False
    row = conn.execute(
        "SELECT secret_hash, revoked_at FROM workers WHERE id = ?",
        (worker_id.strip(),),
    ).fetchone()
    if row is None:
        return False
    stored_hash = row["secret_hash"] if hasattr(row, "keys") else row[0]
    revoked_at = row["revoked_at"] if hasattr(row, "keys") else row[1]
    if not stored_hash or revoked_at is not None:
        return False
    return hmac.compare_digest(str(stored_hash), _hash_worker_secret(presented_secret.strip()))


def resolve_worker_id_by_secret(
    conn: sqlite3.Connection,
    presented_secret: Optional[str],
) -> Optional[str]:
    """Resolve an active (non-revoked) worker_id from a bearer secret using idx_workers_secret_hash."""
    if not presented_secret or not isinstance(presented_secret, str) or not presented_secret.strip():
        return None
    secret_hash = _hash_worker_secret(presented_secret.strip())
    row = conn.execute(
        "SELECT id, secret_hash FROM workers WHERE secret_hash = ? AND revoked_at IS NULL",
        (secret_hash,),
    ).fetchone()
    if row is None:
        return None
    stored_hash = row["secret_hash"] if hasattr(row, "keys") else row[1]
    if not stored_hash or not hmac.compare_digest(str(stored_hash), secret_hash):
        return None
    return str(row["id"] if hasattr(row, "keys") else row[0])


def register_worker(
    conn: sqlite3.Connection,
    username: str,
    client_type: str = "native",
    worker_id: Optional[str] = None,
    presented_secret: Optional[str] = None,
    require_secret_on_existing: bool = False,
) -> Dict[str, Any]:
    """
    Register or update a worker handle and return registration details + worker_secret.

    When require_secret_on_existing=True (HTTP API), existing worker_id rows without a matching
    presented_secret are issued a fresh UUID4 worker_id so existing workers cannot be impersonated.
    """
    w_id = str(worker_id).strip() if worker_id and str(worker_id).strip() else str(uuid.uuid4())
    cursor = conn.cursor()

    existing = cursor.execute("SELECT secret_hash, revoked_at FROM workers WHERE id = ?", (w_id,)).fetchone()
    if existing is not None:
        stored_hash = existing["secret_hash"] if hasattr(existing, "keys") else existing[0]
        revoked_at = existing["revoked_at"] if hasattr(existing, "keys") else existing[1]
        secret_matches = bool(
            stored_hash and presented_secret and hmac.compare_digest(str(stored_hash), _hash_worker_secret(presented_secret.strip()))
        )
        if secret_matches and revoked_at is not None:
            raise PermissionError("Worker key revoked")
        if secret_matches or not require_secret_on_existing:
            if revoked_at is not None:
                raise PermissionError("Worker key revoked")
            new_secret = presented_secret.strip() if secret_matches else secrets.token_urlsafe(32)
            new_hash = stored_hash if secret_matches else _hash_worker_secret(new_secret)
            cursor.execute(
                """
                UPDATE workers
                SET last_seen_at = CURRENT_TIMESTAMP, username = ?, client_type = ?, secret_hash = COALESCE(secret_hash, ?)
                WHERE id = ? AND revoked_at IS NULL
                """,
                (username, client_type, new_hash, w_id),
            )
            conn.commit()
            return {
                "worker_id": w_id,
                "username": username,
                "client_type": client_type,
                "worker_secret": new_secret,
            }
        # Existing worker_id without matching secret: issue a new isolated worker_id
        w_id = str(uuid.uuid4())

    worker_secret = secrets.token_urlsafe(32)
    secret_hash = _hash_worker_secret(worker_secret)
    cursor.execute(
        """
        INSERT INTO workers (id, username, client_type, secret_hash, last_seen_at)
        VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
        """,
        (w_id, username, client_type, secret_hash),
    )
    conn.commit()
    return {
        "worker_id": w_id,
        "username": username,
        "client_type": client_type,
        "worker_secret": worker_secret,
    }


def get_problem(conn: sqlite3.Connection, problem_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve problem record by canonical problem identifier."""
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM problems WHERE id = ?", (problem_id,))
    row = cursor.fetchone()
    if row is None:
        return None
    if hasattr(row, "keys"):
        return dict(row)
    col_names = [col[0] for col in cursor.description]
    return dict(zip(col_names, row))


def has_active_solution_geometry(conn: sqlite3.Connection, problem_id: str) -> bool:
    """Return True if an active verified solution with coordinates exists for problem_id."""
    if not problem_id or not isinstance(problem_id, str):
        return False
    row = conn.execute(
        """
        SELECT 1 FROM solutions
        WHERE problem_id = ? AND is_current_record = 1
          AND coordinates_json IS NOT NULL AND length(trim(coordinates_json)) > 2
        LIMIT 1
        """,
        (problem_id,),
    ).fetchone()
    return row is not None


def _validate_solution_inputs(
    conn: sqlite3.Connection,
    problem_id: str,
    worker_id: str,
    username: str,
    metric_s: float,
    coordinates: List[float],
) -> Optional[List[float]]:
    """Validate database connection, identifiers, positive finite metric_s, and coordinate array."""
    if not isinstance(conn, sqlite3.Connection):
        return None
    if not isinstance(problem_id, str) or not problem_id.strip():
        return None
    if not isinstance(worker_id, str) or not worker_id.strip():
        return None
    if not isinstance(username, str) or not username.strip():
        return None
    if isinstance(metric_s, bool) or not isinstance(metric_s, (int, float)):
        return None
    if math.isnan(metric_s) or math.isinf(metric_s) or metric_s <= 0.0:
        return None
    if not isinstance(coordinates, (list, tuple)) or len(coordinates) == 0:
        return None
    for c in coordinates:
        if isinstance(c, bool) or not isinstance(c, (int, float)) or math.isnan(c) or math.isinf(c):
            return None
    return [float(c) for c in coordinates]


def _normalize_optional_text(value: Optional[str], max_len: int) -> Optional[str]:
    return sanitize_untrusted_text(value, max_len)


def _normalize_verification_tier(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    tier = str(value).strip().lower()
    return tier if tier in VALID_VERIFICATION_TIERS else None


def update_solution_record(
    conn: sqlite3.Connection,
    problem_id: str,
    worker_id: str,
    username: str,
    metric_s: float,
    coordinates: List[float],
    source_note: Optional[str] = None,
    source_url: Optional[str] = None,
    ai_model: Optional[str] = None,
    ai_harness: Optional[str] = None,
    verification_tier: Optional[str] = None,
) -> bool:
    """
    Atomically verify improvement and commit new solution record.

    Must use BEGIN IMMEDIATE for atomic concurrency.
    Requires metric_s < current_best - RECORD_MIN_IMPROVEMENT (1e-5) to qualify.
    Updates solutions.is_current_record, problems.best_s, and workers.records_broken.
    """
    coords_list = _validate_solution_inputs(conn, problem_id, worker_id, username, metric_s, coordinates)
    if coords_list is None:
        return False

    clean_note = _normalize_optional_text(source_note, 240)
    clean_url = _normalize_optional_text(source_url, 500)
    clean_model = _normalize_optional_text(ai_model, 80)
    clean_harness = _normalize_optional_text(ai_harness, 80)
    clean_tier = _normalize_verification_tier(verification_tier)

    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        w_row = cursor.execute("SELECT revoked_at FROM workers WHERE id = ?", (worker_id,)).fetchone()
        if w_row is not None and (w_row["revoked_at"] if hasattr(w_row, "keys") else w_row[0]) is not None:
            conn.rollback()
            return False

        cursor.execute("SELECT best_s, status FROM problems WHERE id = ?", (problem_id,))
        row = cursor.fetchone()
        if not row:
            conn.rollback()
            return False
        if str(row["status"] or "").lower() in CLOSED_PROBLEM_STATUSES:
            conn.rollback()
            return False

        current_best = row["best_s"]
        if current_best is not None and metric_s >= (current_best - RECORD_MIN_IMPROVEMENT):
            conn.rollback()
            return False

        # Demote previous active records for this problem
        cursor.execute(
            "UPDATE solutions SET is_current_record = 0 WHERE problem_id = ?",
            (problem_id,),
        )
        # Insert new record with verified flag and coordinates JSON
        cursor.execute(
            """
            INSERT INTO solutions (
                problem_id, metric_s, worker_username, worker_id, coordinates_json,
                is_current_record, source_note, source_url, ai_model, ai_harness, verification_tier
            )
            VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
            """,
            (
                problem_id,
                float(metric_s),
                username,
                worker_id,
                json.dumps(coords_list, allow_nan=False),
                clean_note,
                clean_url,
                clean_model,
                clean_harness,
                clean_tier,
            ),
        )
        # Update problem's current best metric, timestamp, and empty source_attribution
        cursor.execute(
            """
            UPDATE problems
            SET best_s = ?,
                source_attribution = COALESCE(NULLIF(trim(source_attribution), ''), ?),
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (float(metric_s), clean_note, problem_id),
        )
        # Update worker record break count and last seen
        cursor.execute(
            """
            INSERT INTO workers (id, username, client_type, records_broken, last_seen_at)
            VALUES (?, ?, 'native', 1, CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET
                records_broken = workers.records_broken + 1,
                last_seen_at = CURRENT_TIMESTAMP,
                username = excluded.username
            """,
            (worker_id, username),
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise


def commit_backfill_solution(
    conn: sqlite3.Connection,
    problem_id: str,
    worker_id: str,
    username: str,
    metric_s: float,
    coordinates: List[float],
    source_note: Optional[str] = None,
    source_url: Optional[str] = None,
    ai_model: Optional[str] = None,
    ai_harness: Optional[str] = None,
    verification_tier: Optional[str] = None,
) -> bool:
    """
    Atomically backfill verified geometry for a problem whose best_s is seeded without active coordinates.

    Requires abs(metric_s - best_s) <= BACKFILL_METRIC_TOLERANCE and no active solutions row.
    Does not increment workers.records_broken or change problems.best_s.
    """
    coords_list = _validate_solution_inputs(conn, problem_id, worker_id, username, metric_s, coordinates)
    if coords_list is None:
        return False

    clean_note = _normalize_optional_text(source_note, 240)
    clean_url = _normalize_optional_text(source_url, 500)
    clean_model = _normalize_optional_text(ai_model, 80)
    clean_harness = _normalize_optional_text(ai_harness, 80)
    clean_tier = _normalize_verification_tier(verification_tier)

    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        w_row = cursor.execute("SELECT revoked_at FROM workers WHERE id = ?", (worker_id,)).fetchone()
        if w_row is not None and (w_row["revoked_at"] if hasattr(w_row, "keys") else w_row[0]) is not None:
            conn.rollback()
            return False

        cursor.execute("SELECT best_s, status FROM problems WHERE id = ?", (problem_id,))
        row = cursor.fetchone()
        if not row or row["best_s"] is None:
            conn.rollback()
            return False
        if str(row["status"] or "").lower() in CLOSED_PROBLEM_STATUSES:
            conn.rollback()
            return False

        current_best = float(row["best_s"])
        if abs(float(metric_s) - current_best) > BACKFILL_METRIC_TOLERANCE:
            conn.rollback()
            return False

        existing = cursor.execute(
            """
            SELECT 1 FROM solutions
            WHERE problem_id = ? AND is_current_record = 1
              AND coordinates_json IS NOT NULL AND length(trim(coordinates_json)) > 2
            LIMIT 1
            """,
            (problem_id,),
        ).fetchone()
        if existing:
            conn.rollback()
            return False

        cursor.execute(
            """
            INSERT INTO solutions (
                problem_id, metric_s, worker_username, worker_id, coordinates_json,
                is_current_record, source_note, source_url, ai_model, ai_harness, verification_tier
            )
            VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
            """,
            (
                problem_id,
                float(metric_s),
                username,
                worker_id,
                json.dumps(coords_list, allow_nan=False),
                clean_note,
                clean_url,
                clean_model,
                clean_harness,
                clean_tier,
            ),
        )
        cursor.execute(
            """
            UPDATE problems
            SET source_attribution = COALESCE(NULLIF(trim(source_attribution), ''), ?),
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (clean_note, problem_id),
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise


def seed_problems_from_verification(
    conn: sqlite3.Connection, verification_dir: str = "data/packingVerification"
) -> int:
    """
    Seed problems table from data/packingVerification/*.json.

    Normalizes shape tokens to canonical forms. Handles duplicate keys gracefully
    via ON CONFLICT(id) DO UPDATE without overwriting better live records.
    Tolerates corrupt or missing files.

    Returns the total number of items processed/upserted.
    """
    if not os.path.isdir(verification_dir):
        logger.warning("Verification directory '%s' does not exist.", verification_dir)
        return 0

    pattern = os.path.join(verification_dir, "*.json")
    files = sorted(glob.glob(pattern))
    if not files:
        return 0

    rows: List[Tuple[str, str, str, int, Optional[float], Optional[float], str, str]] = []
    for file_path in files:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                continue

            for item in data:
                if not isinstance(item, dict):
                    continue

                raw_prob = item.get("our_problem")
                if not isinstance(raw_prob, str):
                    continue
                our_problem = raw_prob.strip()
                if not our_problem:
                    continue

                raw_n = item.get("N")
                if isinstance(raw_n, bool):
                    continue
                try:
                    n = int(raw_n)
                    if n <= 0:
                        continue
                except (ValueError, TypeError):
                    continue

                raw_val = item.get("best_value")
                best_val: Optional[float] = None
                if raw_val is not None and not isinstance(raw_val, bool):
                    try:
                        parsed_val = float(raw_val)
                        if not (math.isnan(parsed_val) or math.isinf(parsed_val) or parsed_val <= 0.0):
                            best_val = parsed_val
                    except (ValueError, TypeError):
                        best_val = None

                inner = normalize_shape_token(item.get("inner_shape"))
                container = normalize_shape_token(item.get("container_shape"))
                if not inner or not container:
                    continue

                raw_status = item.get("status")
                clean_status = str(raw_status).strip().lower() if raw_status else ""
                canonical_id = canonical_problem_id(n, inner, container)

                if clean_status == "proved_optimal":
                    status = "proved_optimal"
                elif not is_problem_enabled(canonical_id, inner, container):
                    status = "unsupported"
                elif raw_status:
                    status = str(raw_status)
                elif best_val is not None:
                    status = "best_known"
                else:
                    status = "unattempted"

                tier = str(item.get("tier") or get_pair_tier(inner, container) or "benchmark")
                note = str(item.get("source_note") or "")

                rows.append((canonical_id, inner, container, n, best_val, best_val, status, note, tier))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Failed to parse verification file %s: %s", file_path, exc)
            continue

    if not rows:
        return 0

    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        cursor.executemany(
            """
            INSERT INTO problems (
                id, inner_token, container_token, n, best_s, reference_s, status, source_attribution, tier
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                reference_s = excluded.reference_s,
                tier = excluded.tier,
                source_attribution = COALESCE(excluded.source_attribution, problems.source_attribution),
                status = CASE
                    WHEN problems.status = 'proved_optimal' THEN problems.status
                    WHEN excluded.status = 'proved_optimal' THEN excluded.status
                    ELSE excluded.status
                END,
                best_s = CASE
                    WHEN problems.best_s IS NULL THEN excluded.best_s
                    WHEN excluded.best_s IS NOT NULL AND excluded.best_s < problems.best_s THEN excluded.best_s
                    ELSE problems.best_s
                END
            """,
            rows,
        )
        conn.commit()
        return len(rows)
    except Exception:
        conn.rollback()
        raise


def seed_frontier_problems(conn: sqlite3.Connection, max_n: int = 20) -> int:
    """
    Seed curated canonical quadrilateral Frontier families (tier='frontier', reference_s=NULL)
    for N=1..max_n across RHOMBUS, PARALLELOGRAM, and TRAPEZOID pairings.
    """
    if max_n <= 0:
        return 0

    rows: List[Tuple[str, str, str, int, str, str, str]] = []
    for _, inner, container in list_frontier_families():
        for n in range(1, max_n + 1):
            prob_id = canonical_problem_id(n, inner, container)
            f_status = "unattempted" if is_problem_enabled(prob_id, inner, container) else "unsupported"
            rows.append((prob_id, inner, container, n, f_status, "Frontier Canonical Baseline", "frontier"))

    if not rows:
        return 0

    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        cursor.executemany(
            """
            INSERT INTO problems (
                id, inner_token, container_token, n, status, source_attribution, tier
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                tier = excluded.tier,
                source_attribution = COALESCE(problems.source_attribution, excluded.source_attribution)
            """,
            rows,
        )
        conn.commit()
        return len(rows)
    except Exception:
        conn.rollback()
        raise


def sync_records_to_db(
    conn: sqlite3.Connection,
    manifest_path: str = "data/records/manifest.json",
    records_dir: str = "data/records",
    results_dir: str = "data/results",
) -> int:
    """
    Sync verified world records from data/records/manifest.json into shape_packing.db.
    Ensures solutions table, problems.best_s, and worker attribution are consistent.
    """
    if not os.path.exists(manifest_path):
        return 0

    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
    except Exception as exc:
        logger.warning("Could not read manifest at %s: %s", manifest_path, exc)
        return 0

    records = manifest.get("records", [])
    if not records:
        return 0

    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    inserted = 0
    try:
        for r in records:
            prob_str = r.get("problem", "")
            if not prob_str:
                continue
            parts = prob_str.split("_")
            try:
                n = int(parts[0])
            except (ValueError, IndexError):
                continue
            inner = normalize_shape_token(parts[1]) if len(parts) > 1 else ""
            container = normalize_shape_token(parts[3]) if len(parts) > 3 else ""

            row = cursor.execute(
                "SELECT id, best_s, reference_s FROM problems WHERE id = ?", (prob_str,)
            ).fetchone()
            if not row:
                row = cursor.execute(
                    "SELECT id, best_s, reference_s FROM problems WHERE n = ? AND inner_token = ? AND container_token = ?",
                    (n, inner, container),
                ).fetchone()

            if not row:
                continue

            prob_id = row[0]
            m_metric = float(r["metric"])

            sol_file = None
            cand1 = os.path.join(records_dir, f"{prob_str}/solution.json")
            if os.path.exists(cand1):
                sol_file = cand1
            else:
                for root, _, files in os.walk(records_dir):
                    if root.endswith(prob_str) and "solution.json" in files:
                        sol_file = os.path.join(root, "solution.json")
                        break
            if not sol_file and os.path.exists(results_dir):
                for root, _, files in os.walk(os.path.join(results_dir, prob_str)):
                    if "solution.json" in files:
                        sol_file = os.path.join(root, "solution.json")
                        break

            if not sol_file:
                continue

            try:
                with open(sol_file, "r", encoding="utf-8") as sf:
                    sol_data = json.load(sf)
                coords = sol_data.get("values", [])
            except Exception:
                continue

            existing = cursor.execute(
                "SELECT id, metric_s FROM solutions WHERE problem_id = ? AND is_current_record = 1",
                (prob_id,),
            ).fetchone()

            if existing:
                ex_id, ex_metric = existing
                if m_metric < ex_metric - 1e-5:
                    cursor.execute(
                        "UPDATE solutions SET is_current_record = 0 WHERE problem_id = ?",
                        (prob_id,),
                    )
                    cursor.execute(
                        """
                        INSERT INTO solutions (
                            problem_id, metric_s, worker_username, worker_id, coordinates_json, is_current_record, verified_at
                        ) VALUES (?, ?, 'local_solver', 'archive_node', ?, 1, datetime('now', '-1 day'))
                        """,
                        (prob_id, m_metric, json.dumps(coords)),
                    )
                    cursor.execute(
                        "UPDATE problems SET best_s = ? WHERE id = ?", (m_metric, prob_id)
                    )
                    inserted += 1
            else:
                cursor.execute(
                    """
                    INSERT INTO solutions (
                        problem_id, metric_s, worker_username, worker_id, coordinates_json, is_current_record, verified_at
                    ) VALUES (?, ?, 'local_solver', 'archive_node', ?, 1, datetime('now', '-2 days'))
                    """,
                    (prob_id, m_metric, json.dumps(coords)),
                )
                cursor.execute(
                    "UPDATE problems SET best_s = ? WHERE id = ?", (m_metric, prob_id)
                )
                inserted += 1

        archive_records = cursor.execute(
            "SELECT COUNT(*) FROM solutions WHERE worker_id = 'archive_node' AND is_current_record = 1"
        ).fetchone()[0]
        if archive_records > 0:
            cursor.execute(
                """
                INSERT INTO workers (id, username, client_type, records_broken, total_attempts, last_seen_at)
                VALUES ('archive_node', 'local_solver', 'native', ?, 100000, datetime('now', '-1 day'))
                ON CONFLICT(id) DO UPDATE SET records_broken = ?
                """,
                (archive_records, archive_records),
            )
        conn.commit()
        return inserted
    except Exception:
        conn.rollback()
        raise


def migrate_legacy_problem_ids(conn: sqlite3.Connection) -> int:
    """
    Migrate any legacy problem IDs (e.g. '2_dominhex', '1_cirinsemi') in `problems`
    to canonical '{N}_{INNER}_in_{CONTAINER}' IDs while preserving linked `solutions`
    and `active_leases`. Idempotent.
    """
    rows = conn.execute(
        """
        SELECT id, inner_token, container_token, n, best_s, reference_s, status,
               total_attempts, density_rank, source_attribution, tier, updated_at
        FROM problems
        """
    ).fetchall()

    migrations = []
    for row in rows:
        old_id = row["id"] if hasattr(row, "keys") else row[0]
        inner_tok = normalize_shape_token(row["inner_token"] if hasattr(row, "keys") else row[1])
        cont_tok = normalize_shape_token(row["container_token"] if hasattr(row, "keys") else row[2])
        n_val = int(row["n"] if hasattr(row, "keys") else row[3])
        if not inner_tok or not cont_tok or n_val <= 0:
            continue
        canon_id = canonical_problem_id(n_val, inner_tok, cont_tok)
        if old_id != canon_id:
            migrations.append((old_id, canon_id, inner_tok, cont_tok, row))

    if not migrations:
        return 0

    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    migrated = 0
    try:
        for old_id, canon_id, inner_tok, cont_tok, row in migrations:
            existing = cursor.execute(
                "SELECT best_s, reference_s, status, total_attempts, density_rank, source_attribution, tier FROM problems WHERE id = ?",
                (canon_id,),
            ).fetchone()
            old_best = row["best_s"] if hasattr(row, "keys") else row[4]
            old_ref = row["reference_s"] if hasattr(row, "keys") else row[5]
            old_status = row["status"] if hasattr(row, "keys") else row[6]
            old_attempts = int((row["total_attempts"] if hasattr(row, "keys") else row[7]) or 0)
            old_density = row["density_rank"] if hasattr(row, "keys") else row[8]
            old_source = row["source_attribution"] if hasattr(row, "keys") else row[9]
            old_tier = (row["tier"] if hasattr(row, "keys") else row[10]) or "benchmark"
            old_updated = row["updated_at"] if hasattr(row, "keys") else row[11]
            n_val = int(row["n"] if hasattr(row, "keys") else row[3])

            if existing is None:
                cursor.execute(
                    """
                    INSERT INTO problems (
                        id, inner_token, container_token, n, best_s, reference_s, status,
                        total_attempts, density_rank, source_attribution, tier, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        canon_id,
                        inner_tok,
                        cont_tok,
                        n_val,
                        old_best,
                        old_ref,
                        old_status,
                        old_attempts,
                        old_density,
                        old_source,
                        old_tier,
                        old_updated,
                    ),
                )
            else:
                ex_best = existing["best_s"] if hasattr(existing, "keys") else existing[0]
                ex_status = existing["status"] if hasattr(existing, "keys") else existing[2]
                ex_attempts = int((existing["total_attempts"] if hasattr(existing, "keys") else existing[3]) or 0)
                if ex_best is None:
                    merged_best = old_best
                elif old_best is not None and old_best < ex_best:
                    merged_best = old_best
                else:
                    merged_best = ex_best
                merged_status = "proved_optimal" if "proved_optimal" in (ex_status, old_status) else ex_status
                cursor.execute(
                    """
                    UPDATE problems
                    SET best_s = ?, status = ?, total_attempts = ?
                    WHERE id = ?
                    """,
                    (merged_best, merged_status, ex_attempts + old_attempts, canon_id),
                )

            cursor.execute("UPDATE solutions SET problem_id = ? WHERE problem_id = ?", (canon_id, old_id))
            cursor.execute("UPDATE active_leases SET problem_id = ? WHERE problem_id = ?", (canon_id, old_id))
            cursor.execute("DELETE FROM problems WHERE id = ?", (old_id,))

            # Ensure at most one current record remains per problem_id after merging
            rec_rows = cursor.execute(
                "SELECT id, metric_s FROM solutions WHERE problem_id = ? AND is_current_record = 1 ORDER BY metric_s ASC",
                (canon_id,),
            ).fetchall()
            if len(rec_rows) > 1:
                keep_id = rec_rows[0]["id"] if hasattr(rec_rows[0], "keys") else rec_rows[0][0]
                cursor.execute(
                    "UPDATE solutions SET is_current_record = 0 WHERE problem_id = ? AND id != ?",
                    (canon_id, keep_id),
                )
            migrated += 1

        conn.commit()
        return migrated
    except Exception:
        conn.rollback()
        raise


def seed_catalog_problems(
    conn: sqlite3.Connection,
    max_n_override: Optional[Dict[str, int]] = None,
) -> Tuple[int, int]:
    """
    Seed all enabled benchmark and frontier problems up to their configured max N
    from shape_catalog.json without overwriting existing records or proved statuses.

    Returns (total_seeded, frontier_seeded).
    """
    rows: List[Tuple[str, str, str, int, str, str, str]] = []
    frontier_count = 0
    for prob_id, inner, container, n, tier in iter_catalog_problems(max_n_override=max_n_override):
        attribution = "Frontier Canonical Baseline" if tier == "frontier" else "Catalog Extended Range"
        if tier == "frontier":
            frontier_count += 1
        rows.append((prob_id, inner, container, n, "unattempted", attribution, tier))

    if not rows:
        return (0, 0)

    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        cursor.executemany(
            """
            INSERT INTO problems (
                id, inner_token, container_token, n, status, source_attribution, tier
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                tier = excluded.tier,
                source_attribution = COALESCE(problems.source_attribution, excluded.source_attribution),
                status = CASE
                    WHEN problems.status = 'unsupported' THEN excluded.status
                    ELSE problems.status
                END
            """,
            rows,
        )
        conn.commit()
        return (len(rows), frontier_count)
    except Exception:
        conn.rollback()
        raise


def sync_problem_catalog(
    conn: sqlite3.Connection,
    verification_dir: str = "data/packingVerification",
    frontier_max_n: Optional[int] = None,
) -> Dict[str, int]:
    """Migrate legacy IDs and idempotently seed all Benchmark and Frontier problems."""
    migrated = migrate_legacy_problem_ids(conn)
    benchmark = seed_problems_from_verification(conn, verification_dir=verification_dir)
    if frontier_max_n is not None:
        frontier = seed_frontier_problems(conn, max_n=frontier_max_n)
        catalog_total = benchmark + frontier
    else:
        catalog_total, frontier = seed_catalog_problems(conn)
    return {
        "migrated": migrated,
        "benchmark": benchmark,
        "frontier": frontier,
        "catalog": catalog_total,
    }
