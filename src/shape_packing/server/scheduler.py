"""Work scheduler and priority allocator for distributed shape packing coordinator.

Implements multi-armed bandit scheduling to allocate problem leases to volunteer
workers, handles active lease lifecycles and expiration, and records progress heartbeats.
"""
from __future__ import annotations

import datetime
import logging
import math
import random
import sqlite3
import uuid
from typing import Any, Dict, Optional, Tuple

from ..catalog import normalize_token

logger = logging.getLogger(__name__)


def parse_family_filter(raw: Optional[str]) -> Optional[Tuple[str, str]]:
    """Parse a family slug like '8_in_9' or 'circle_in_semicircle' into canonical (inner, container) tokens."""
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    lower = cleaned.lower()
    if "_in_" not in lower:
        return None
    idx = lower.find("_in_")
    raw_inner = cleaned[:idx].strip()
    raw_container = cleaned[idx + 4 :].strip()
    if not raw_inner or not raw_container:
        return None
    c_tok = "ARBITRARY_TRIANGLE" if raw_container.upper() == "TRIANGLE (ARBITRARY)" else normalize_token(raw_container)
    return normalize_token(raw_inner), c_tok


def expire_stale_leases(conn: sqlite3.Connection) -> int:
    """
    Delete expired leases from active_leases where expires_at <= CURRENT_TIMESTAMP.

    Returns the count of pruned stale leases.
    """
    if not isinstance(conn, sqlite3.Connection):
        return 0

    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        cursor.execute("DELETE FROM active_leases WHERE expires_at <= CURRENT_TIMESTAMP")
        deleted = cursor.rowcount
        conn.commit()
        return max(0, deleted or 0)
    except Exception:
        conn.rollback()
        raise


def assign_work(
    conn: sqlite3.Connection,
    worker_id: str,
    cores: int = 1,
    lease_seconds: int = 300,
    tier_filter: Optional[str] = None,
    family_filter: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Lease a problem to a worker using a multi-armed bandit allocation policy.

    Parameters:
    - conn: Active SQLite connection in WAL mode.
    - worker_id: Identifier of the requesting worker node.
    - cores: Hardware cores available to worker (scales batch attempt recommendation).
    - lease_seconds: Lease validity duration (default 300s).

    Returns:
    - Dictionary with 8 keys describing the work unit, or None if no eligible problems exist.
    """
    if not isinstance(conn, sqlite3.Connection):
        return None
    if not isinstance(worker_id, str) or not worker_id.strip():
        return None

    clean_worker_id = worker_id.strip()

    # Validate filters before touching the database so malformed values never lease unrelated work.
    normalized_tier: Optional[str] = None
    if tier_filter is not None:
        if not isinstance(tier_filter, str):
            return None
        tier_candidate = tier_filter.strip().lower()
        if tier_candidate in ("", "all"):
            normalized_tier = None
        elif tier_candidate in ("benchmark", "frontier"):
            normalized_tier = tier_candidate
        else:
            return None

    parsed_family: Optional[Tuple[str, str]] = None
    if family_filter is not None:
        if not isinstance(family_filter, str):
            return None
        family_candidate = family_filter.strip()
        if family_candidate.lower() not in ("", "all"):
            parsed_family = parse_family_filter(family_candidate)
            if parsed_family is None:
                return None

    MAX_LEASE_SECONDS = 1800  # 30 minutes max lease duration
    MAX_ACTIVE_LEASES_PER_WORKER = 4

    # Normalize cores and calculate recommended attempts: max(1000, min(cores * 1000, 20000))
    if isinstance(cores, bool) or not isinstance(cores, int):
        try:
            c = max(1, int(cores))
        except (ValueError, TypeError, OverflowError):
            c = 1
    else:
        c = max(1, cores)
    recommended_attempts = max(1000, min(c * 1000, 20000))

    # Normalize lease_seconds
    if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int):
        try:
            ls = min(max(1, int(lease_seconds)), MAX_LEASE_SECONDS)
        except (ValueError, TypeError, OverflowError):
            ls = 300
    else:
        ls = min(max(1, lease_seconds), MAX_LEASE_SECONDS)

    # Automatically purge stale leases before querying problem availability
    expire_stale_leases(conn)

    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        # Reject revoked workers before refreshing last_seen_at or issuing leases
        rev_row = cursor.execute(
            "SELECT revoked_at FROM workers WHERE id = ?",
            (clean_worker_id,),
        ).fetchone()
        if rev_row is not None and (rev_row["revoked_at"] if hasattr(rev_row, "keys") else rev_row[0]) is not None:
            conn.rollback()
            return None

        # Auto-register worker or ensure worker_id exists in workers table before inserting lease
        cursor.execute(
            """
            INSERT INTO workers (id, username, client_type, last_seen_at)
            VALUES (?, ?, 'native', CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET last_seen_at = CURRENT_TIMESTAMP
            """,
            (clean_worker_id, clean_worker_id),
        )

        active_count_row = cursor.execute(
            "SELECT COUNT(*) FROM active_leases WHERE worker_id = ? AND lease_kind = 'worker' AND expires_at > CURRENT_TIMESTAMP",
            (clean_worker_id,),
        ).fetchone()
        if active_count_row and active_count_row[0] >= MAX_ACTIVE_LEASES_PER_WORKER:
            conn.rollback()
            return None

        tier_clause = ""
        tier_params: list = []
        if normalized_tier is not None:
            tier_clause = " AND COALESCE(LOWER(p.tier), 'benchmark') = ?"
            tier_params.append(normalized_tier)

        if parsed_family:
            tier_clause += " AND UPPER(p.inner_token) = ? AND UPPER(p.container_token) = ?"
            tier_params.extend([parsed_family[0].upper(), parsed_family[1].upper()])
        filter_params = tuple(tier_params)

        prob = None
        # 10% Probability exploration stage over unattempted shape configurations
        if random.random() < 0.10:
            # Explore unattempted benchmark problems unless caller explicitly requested frontier tier or a specific family
            if normalized_tier is not None:
                explore_clause = tier_clause
                explore_params = filter_params
            elif parsed_family:
                explore_clause = tier_clause
                explore_params = filter_params
            else:
                explore_clause = " AND COALESCE(LOWER(p.tier), 'benchmark') = 'benchmark'"
                explore_params = ()
            cursor.execute(
                f"""
                SELECT p.*
                FROM problems p
                LEFT JOIN active_leases l ON p.id = l.problem_id AND l.lease_kind = 'worker'
                WHERE COALESCE(LOWER(p.status), '') NOT IN ('proved_optimal', 'trivial', 'unsupported')
                  AND (p.status = 'unattempted' OR p.total_attempts = 0)
                  AND l.work_id IS NULL
                  {explore_clause}
                ORDER BY RANDOM()
                LIMIT 1
                """,
                explore_params,
            )
            prob = cursor.fetchone()

        # 90% Exploitation scoring stage (or fall-through if no unattempted candidates exist)
        if prob is None:
            # Primary: unleased non-proved_optimal candidates
            cursor.execute(
                f"""
                SELECT p.*
                FROM problems p
                LEFT JOIN active_leases l ON p.id = l.problem_id AND l.lease_kind = 'worker'
                WHERE COALESCE(LOWER(p.status), '') NOT IN ('proved_optimal', 'trivial', 'unsupported')
                  AND l.work_id IS NULL
                  {tier_clause}
                ORDER BY
                    -- Tier 0: Benchmark targets before Frontier exploration targets
                    CASE WHEN COALESCE(LOWER(p.tier), 'benchmark') = 'benchmark' THEN 0 ELSE 1 END ASC,
                    -- Tier 1: Stuck backoff (>50k attempts without improvement decays priority)
                    CASE
                        WHEN p.total_attempts > 50000
                             AND (p.updated_at IS NULL OR p.updated_at < datetime('now', '-1 day'))
                        THEN 1 ELSE 0
                    END ASC,
                    -- Tier 2: Closeness boost (within 1% of baseline record prioritized)
                    CASE
                        WHEN p.reference_s IS NOT NULL AND p.best_s IS NOT NULL AND p.reference_s > 0
                             AND (abs(p.best_s - p.reference_s) / p.reference_s) <= 0.01
                        THEN 0 ELSE 1
                    END ASC,
                    -- Tier 3: Attempt count fair balancing (total_attempts ASC)
                    p.total_attempts ASC,
                    -- Tier 4: Density rank void space (density_rank DESC)
                    p.density_rank DESC,
                    -- Tier 5: Random tie-breaker
                    RANDOM()
                LIMIT 1
                """,
                filter_params,
            )
            prob = cursor.fetchone()

            # Fallback: if all eligible candidates are currently leased, fall back to shared leasing
            if prob is None:
                cursor.execute(
                    f"""
                    SELECT p.*
                    FROM problems p
                    WHERE COALESCE(LOWER(p.status), '') NOT IN ('proved_optimal', 'trivial', 'unsupported')
                      {tier_clause}
                    ORDER BY
                        CASE WHEN COALESCE(LOWER(p.tier), 'benchmark') = 'benchmark' THEN 0 ELSE 1 END ASC,
                        CASE
                            WHEN p.total_attempts > 50000
                                 AND (p.updated_at IS NULL OR p.updated_at < datetime('now', '-1 day'))
                            THEN 1 ELSE 0
                        END ASC,
                        CASE
                            WHEN p.reference_s IS NOT NULL AND p.best_s IS NOT NULL AND p.reference_s > 0
                                 AND (abs(p.best_s - p.reference_s) / p.reference_s) <= 0.01
                            THEN 0 ELSE 1
                        END ASC,
                        p.total_attempts ASC,
                        p.density_rank DESC,
                        RANDOM()
                    LIMIT 1
                    """,
                    filter_params,
                )
                prob = cursor.fetchone()

        if prob is None:
            conn.rollback()
            return None

        # Convert row to dictionary for robust field access
        if hasattr(prob, "keys"):
            prob_dict = dict(prob)
        else:
            col_names = [col[0] for col in cursor.description]
            prob_dict = dict(zip(col_names, prob))

        best_s = prob_dict.get("best_s")
        ref_s = prob_dict.get("reference_s")
        if best_s is not None:
            target_s: Optional[float] = float(best_s)
        elif ref_s is not None:
            target_s = float(ref_s)
        else:
            target_s = None

        work_id = f"wu_{uuid.uuid4().hex[:12]}"
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        expires_at_dt = now_utc + datetime.timedelta(seconds=ls)
        expires_at_str = expires_at_dt.strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute(
            """
            INSERT INTO active_leases (work_id, problem_id, worker_id, lease_kind, leased_at, expires_at)
            VALUES (?, ?, ?, 'worker', CURRENT_TIMESTAMP, ?)
            """,
            (work_id, prob_dict["id"], clean_worker_id, expires_at_str),
        )
        conn.commit()

        return {
            "work_id": work_id,
            "problem": prob_dict["id"],
            "inner_token": prob_dict["inner_token"],
            "container_token": prob_dict["container_token"],
            "n": int(prob_dict["n"]),
            "target_s": float(target_s) if target_s is not None else None,
            "recommended_attempts": int(recommended_attempts),
            "lease_seconds": int(ls),
        }
    except Exception:
        conn.rollback()
        raise


MAX_ACTIVE_LEASES_PER_AGENT = 2
MAX_AGENT_LEASES_PER_IP = 4
MAX_GLOBAL_AGENT_LEASES = 100
CLOSED_PROBLEM_STATUSES = ("proved_optimal", "trivial", "unsupported")


def claim_agent_lease(
    conn: sqlite3.Connection,
    worker_id: str,
    client_ip_hash: str,
    problem_id: Optional[str] = None,
    family_filter: Optional[str] = None,
    tier_filter: Optional[str] = None,
    lease_seconds: int = 1800,
) -> Dict[str, Any]:
    """Claim an exclusive agent lease (lease_kind='agent') isolated from worker leases.

    Enforces per-agent (2), per-IP-hash (4), and global (100) caps with no shared-lease fallback.
    """
    if not isinstance(conn, sqlite3.Connection):
        return {"status": "empty", "reason": "Invalid database connection."}
    if not isinstance(worker_id, str) or not worker_id.strip():
        return {"status": "empty", "reason": "worker_id is required."}
    clean_worker_id = worker_id.strip()
    clean_ip_hash = str(client_ip_hash or "unknown").strip()[:64] or "unknown"

    try:
        ls_raw = 1800 if isinstance(lease_seconds, bool) else int(lease_seconds)
    except (ValueError, TypeError, OverflowError):
        ls_raw = 1800
    ls = max(300, min(ls_raw, 3600))

    normalized_tier: Optional[str] = None
    if tier_filter is not None:
        tc = str(tier_filter).strip().lower()
        if tc and tc != "all":
            if tc not in ("benchmark", "frontier"):
                return {"status": "empty", "reason": f"Invalid tier filter: {tier_filter!r}"}
            normalized_tier = tc

    parsed_family: Optional[Tuple[str, str]] = None
    if family_filter is not None:
        fc = str(family_filter).strip()
        if fc and fc.lower() != "all":
            parsed_family = parse_family_filter(fc)
            if parsed_family is None:
                return {"status": "empty", "reason": f"Invalid family filter: {family_filter!r}"}

    clean_problem_id = problem_id.strip() if isinstance(problem_id, str) and problem_id.strip() else None

    expire_stale_leases(conn)
    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        w_row = cursor.execute(
            "SELECT revoked_at FROM workers WHERE id = ?",
            (clean_worker_id,),
        ).fetchone()
        if w_row is None:
            conn.rollback()
            return {"status": "empty", "reason": "Worker not registered."}
        if (w_row["revoked_at"] if hasattr(w_row, "keys") else w_row[0]) is not None:
            conn.rollback()
            return {"status": "empty", "reason": "Worker key revoked."}

        agent_active = int(
            cursor.execute(
                "SELECT COUNT(*) FROM active_leases WHERE worker_id = ? AND lease_kind = 'agent' AND expires_at > CURRENT_TIMESTAMP",
                (clean_worker_id,),
            ).fetchone()[0]
        )
        if agent_active >= MAX_ACTIVE_LEASES_PER_AGENT:
            conn.rollback()
            return {"status": "limit_reached", "reason": f"Agent already holds {MAX_ACTIVE_LEASES_PER_AGENT} active claims."}

        ip_active = int(
            cursor.execute(
                "SELECT COUNT(*) FROM active_leases WHERE client_ip_hash = ? AND lease_kind = 'agent' AND expires_at > CURRENT_TIMESTAMP",
                (clean_ip_hash,),
            ).fetchone()[0]
        )
        if ip_active >= MAX_AGENT_LEASES_PER_IP:
            conn.rollback()
            return {"status": "limit_reached", "reason": f"IP already holds {MAX_AGENT_LEASES_PER_IP} active agent claims."}

        global_active = int(
            cursor.execute(
                "SELECT COUNT(*) FROM active_leases WHERE lease_kind = 'agent' AND expires_at > CURRENT_TIMESTAMP"
            ).fetchone()[0]
        )
        if global_active >= MAX_GLOBAL_AGENT_LEASES:
            conn.rollback()
            return {"status": "limit_reached", "reason": "Global agent claim capacity reached."}

        if clean_problem_id is not None:
            prob = cursor.execute("SELECT * FROM problems WHERE id = ?", (clean_problem_id,)).fetchone()
            if prob is None:
                conn.rollback()
                return {"status": "not_found", "reason": f"Problem '{clean_problem_id}' not found."}
            p_status = str((prob["status"] if hasattr(prob, "keys") else prob[6]) or "").lower()
            if p_status in CLOSED_PROBLEM_STATUSES:
                conn.rollback()
                return {"status": "closed", "reason": f"Problem '{clean_problem_id}' is closed ({p_status})."}
            conflict = cursor.execute(
                "SELECT worker_id FROM active_leases WHERE problem_id = ? AND lease_kind = 'agent' AND expires_at > CURRENT_TIMESTAMP LIMIT 1",
                (clean_problem_id,),
            ).fetchone()
            if conflict is not None:
                holder = conflict["worker_id"] if hasattr(conflict, "keys") else conflict[0]
                msg = (
                    f"Problem '{clean_problem_id}' is already claimed by you."
                    if str(holder) == clean_worker_id
                    else f"Problem '{clean_problem_id}' is already claimed by another agent."
                )
                conn.rollback()
                return {"status": "conflict", "reason": msg}
        else:
            inv_prod = 2.0 * math.sin(math.pi / 8.0)
            where = [
                "COALESCE(LOWER(p.status), '') NOT IN ('proved_optimal', 'trivial', 'unsupported')",
                "l.work_id IS NULL",
                "NOT ("
                "UPPER(p.inner_token) IN ('CIRCLE', 'CIR', 'CIRC', '0') "
                "AND UPPER(p.container_token) IN ('8', 'OCTAGON', 'OCT') "
                "AND p.best_s IS NOT NULL AND p.reference_s IS NOT NULL "
                "AND ABS((p.best_s * p.reference_s) - ?) < 1e-3 "
                "AND NOT EXISTS (SELECT 1 FROM solutions s WHERE s.problem_id = p.id AND s.is_current_record = 1 AND s.coordinates_json IS NOT NULL AND length(trim(s.coordinates_json)) > 2)"
                ")",
            ]
            params: list = [inv_prod]
            if normalized_tier is not None:
                where.append("COALESCE(LOWER(p.tier), 'benchmark') = ?")
                params.append(normalized_tier)
            if parsed_family is not None:
                where.append("UPPER(p.inner_token) = ? AND UPPER(p.container_token) = ?")
                params.extend([parsed_family[0].upper(), parsed_family[1].upper()])
            prob = cursor.execute(
                f"""
                SELECT p.*
                FROM problems p
                LEFT JOIN active_leases l
                  ON p.id = l.problem_id AND l.lease_kind = 'agent' AND l.expires_at > CURRENT_TIMESTAMP
                WHERE {' AND '.join(where)}
                ORDER BY
                    CASE WHEN COALESCE(LOWER(p.tier), 'benchmark') = 'benchmark' THEN 0 ELSE 1 END ASC,
                    p.total_attempts ASC,
                    p.density_rank DESC,
                    p.n ASC,
                    p.id ASC
                LIMIT 1
                """,
                params,
            ).fetchone()
            if prob is None:
                conn.rollback()
                return {"status": "empty", "reason": "No unclaimed open problems match the requested filters."}

        prob_dict = dict(prob) if hasattr(prob, "keys") else dict(zip([c[0] for c in cursor.description], prob))
        best_s = prob_dict.get("best_s")
        ref_s = prob_dict.get("reference_s")
        target_s = float(best_s) if best_s is not None else (float(ref_s) if ref_s is not None else None)

        work_id = f"ag_{uuid.uuid4().hex[:12]}"
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        expires_at_str = (now_utc + datetime.timedelta(seconds=ls)).strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute(
            """
            INSERT INTO active_leases (work_id, problem_id, worker_id, lease_kind, client_ip_hash, leased_at, expires_at)
            VALUES (?, ?, ?, 'agent', ?, CURRENT_TIMESTAMP, ?)
            """,
            (work_id, prob_dict["id"], clean_worker_id, clean_ip_hash, expires_at_str),
        )
        cursor.execute(
            "UPDATE workers SET last_seen_at = CURRENT_TIMESTAMP WHERE id = ? AND revoked_at IS NULL",
            (clean_worker_id,),
        )
        conn.commit()
        return {
            "status": "claimed",
            "lease": {
                "work_id": work_id,
                "problem": prob_dict["id"],
                "inner_token": prob_dict["inner_token"],
                "container_token": prob_dict["container_token"],
                "n": int(prob_dict["n"]),
                "target_s": target_s,
                "expires_at": expires_at_str,
                "lease_seconds": ls,
            },
        }
    except Exception:
        conn.rollback()
        raise


def record_heartbeat(
    conn: sqlite3.Connection,
    work_id: str,
    worker_id: str,
    attempts: int,
    best_s: Optional[float] = None,
    require_existing_lease: bool = False,
    completed: bool = False,
) -> bool:
    """
    Record search progress and telemetry from an active work lease.

    Parameters:
    - conn: Active SQLite connection.
    - work_id: Work unit identifier from assign_work.
    - worker_id: Reporting worker identifier.
    - attempts: Incremental count of search attempts completed (must be integer >= 0).
    - best_s: Optional local candidate metric (telemetry only; NEVER updates problems.best_s).

    Returns:
    - True if progress recorded against active lease;
    - False if lease not found / expired (worker compute is still credited) or input invalid.
    """
    if not isinstance(conn, sqlite3.Connection):
        return False
    if not isinstance(work_id, str) or not work_id.strip():
        return False
    if not isinstance(worker_id, str) or not worker_id.strip():
        return False

    MAX_HEARTBEAT_ATTEMPTS = 50_000
    # attempts must be integer in [0, MAX_HEARTBEAT_ATTEMPTS], and not boolean
    if (
        isinstance(attempts, bool)
        or not isinstance(attempts, int)
        or attempts < 0
        or attempts > MAX_HEARTBEAT_ATTEMPTS
    ):
        return False

    # Validate best_s if provided: must be finite positive float <= 1e308
    if best_s is not None:
        if isinstance(best_s, bool) or not isinstance(best_s, (int, float)):
            return False
        try:
            f_best_s = float(best_s)
        except (ValueError, TypeError, OverflowError):
            return False
        if math.isnan(f_best_s) or math.isinf(f_best_s) or f_best_s <= 0.0 or f_best_s > 1e308:
            return False

    clean_work_id = work_id.strip()
    clean_worker_id = worker_id.strip()

    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        # Check active_leases for matching lease
        cursor.execute(
            """
            SELECT problem_id, expires_at
            FROM active_leases
            WHERE work_id = ? AND worker_id = ?
            """,
            (clean_work_id, clean_worker_id),
        )
        lease_row = cursor.fetchone()

        if require_existing_lease and lease_row is None:
            conn.rollback()
            return False

        # Update workers: total_attempts += attempts, last_seen_at = CURRENT_TIMESTAMP
        cursor.execute(
            """
            INSERT INTO workers (id, username, client_type, total_attempts, last_seen_at)
            VALUES (?, ?, 'native', ?, CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET
                total_attempts = workers.total_attempts + excluded.total_attempts,
                last_seen_at = CURRENT_TIMESTAMP
            """,
            (clean_worker_id, clean_worker_id, attempts),
        )

        if lease_row is None:
            conn.commit()
            return False

        # Verify lease is still active (expires_at > CURRENT_TIMESTAMP)
        cursor.execute(
            """
            SELECT 1
            FROM active_leases
            WHERE work_id = ? AND worker_id = ? AND expires_at > CURRENT_TIMESTAMP
            """,
            (clean_work_id, clean_worker_id),
        )
        is_active = cursor.fetchone() is not None

        if is_active:
            prob_id = lease_row["problem_id"] if hasattr(lease_row, "keys") else lease_row[0]
            cursor.execute(
                """
                UPDATE problems
                SET total_attempts = total_attempts + ?
                WHERE id = ?
                """,
                (attempts, prob_id),
            )
            if completed:
                cursor.execute(
                    "DELETE FROM active_leases WHERE work_id = ? AND worker_id = ?",
                    (clean_work_id, clean_worker_id),
                )
            conn.commit()
            return True
        else:
            cursor.execute(
                "DELETE FROM active_leases WHERE work_id = ? AND worker_id = ?",
                (clean_work_id, clean_worker_id),
            )
            conn.commit()
            return False
    except Exception:
        conn.rollback()
        raise
