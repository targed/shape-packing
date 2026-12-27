"""Shared service layer for REST coordinator endpoints and the embedded MCP server.

Keep transport-specific rate limits out of database helpers here; callers enforce
shared limiters and authentication before invoking service functions.
"""
from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
from decimal import Decimal, localcontext
from typing import Any, Dict, List, Optional, Tuple

from ..catalog import (
    _pair_tier_map,
    canonical_problem_id,
    compute_friedman_metric,
    inverse_friedman_metric,
    is_pair_supported,
    is_problem_enabled,
    normalize_token,
)
from ..geometry import get_shape_geometry
from ..ranker import compute_lower_bound_and_gap
from ..solution_tools import Solution, verify_solution_obj
from .database import (
    BACKFILL_METRIC_TOLERANCE,
    CLOSED_PROBLEM_STATUSES,
    RECORD_MIN_IMPROVEMENT,
    commit_backfill_solution,
    get_problem,
    has_active_solution_geometry,
    update_solution_record,
)
from .security import TTLCache, sanitize_untrusted_text, validate_public_source_url

_CIRCLE_IN_8_INVERSION_PRODUCT = 2.0 * math.sin(math.pi / 8.0)
_ANOMALY_PRODUCT_TOL = 1e-3

_HAS_ACTIVE_COORDS_SQL = (
    "EXISTS ("
    "SELECT 1 FROM solutions s "
    "WHERE s.problem_id = p.id "
    "AND s.is_current_record = 1 "
    "AND s.coordinates_json IS NOT NULL "
    "AND length(trim(s.coordinates_json)) > 2"
    ")"
)

_UNBACKED_CIRCLE_IN_8_SQL = (
    "("
    "UPPER(p.inner_token) IN ('CIRCLE', 'CIR', 'CIRC', '0') "
    "AND UPPER(p.container_token) IN ('8', 'OCTAGON', 'OCT') "
    "AND p.best_s IS NOT NULL "
    "AND p.reference_s IS NOT NULL "
    "AND ABS((p.best_s * p.reference_s) - ?) < ? "
    f"AND NOT {_HAS_ACTIVE_COORDS_SQL}"
    ")"
)


def _norm_tok(token: Optional[str]) -> str:
    if not token:
        return ""
    raw = str(token).strip().upper()
    if raw == "TRIANGLE (ARBITRARY)":
        return "ARBITRARY_TRIANGLE"
    return normalize_token(raw)


def _parse_family(family: Optional[str]) -> Optional[Tuple[str, str]]:
    if not family:
        return None
    parts = family.strip().lower().split("_in_")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None
    return (_norm_tok(parts[0]), _norm_tok(parts[1]))


def _shape_vertices_list(token: str) -> List[List[float]]:
    if _norm_tok(token) == "CIRCLE":
        return []
    _, verts, _, _ = get_shape_geometry(token)
    return [[round(float(x), 12), round(float(y), 12)] for x, y in verts]


def query_open_targets(
    conn: sqlite3.Connection,
    family: Optional[str] = None,
    tier: Optional[str] = None,
    min_n: int = 4,
    max_n: Optional[int] = None,
    min_gap_pct: Optional[float] = None,
    include_unsolved: bool = False,
    limit: int = 10,
    read_cache: Optional[TTLCache] = None,
) -> Dict[str, Any]:
    """Return ranked open packing targets excluding closed statuses and unbacked CIRCLE_in_8 anomalies.

    Caches the full ranked list per include_unsolved flag so varying query filters cannot bust TTLCache.
    """
    clamped_limit = max(1, min(int(limit), 50))
    clamped_min_n = max(1, int(min_n))
    parsed_fam = _parse_family(family)
    if family and parsed_fam is None:
        return {"gap_basis": "area_lower_bound", "active_catalog_only": True, "count": 0, "items": []}

    cache_key = f"open_all:{1 if include_unsolved else 0}"
    ranked: Optional[List[Dict[str, Any]]] = read_cache.get(cache_key) if read_cache is not None else None
    if ranked is None:
        active_pairs = _pair_tier_map()
        where = [
            "COALESCE(LOWER(p.status), '') NOT IN ('proved_optimal', 'trivial', 'unsupported')",
            f"NOT {_UNBACKED_CIRCLE_IN_8_SQL}",
        ]
        params: List[Any] = [_CIRCLE_IN_8_INVERSION_PRODUCT, _ANOMALY_PRODUCT_TOL]
        if not include_unsolved:
            where.append("p.best_s IS NOT NULL")

        rows = conn.execute(
            f"""
            SELECT p.id, p.inner_token, p.container_token, p.n, p.tier, p.status,
                   p.best_s, p.reference_s, p.total_attempts,
                   CASE WHEN {_HAS_ACTIVE_COORDS_SQL} THEN 1 ELSE 0 END AS has_coords
            FROM problems p
            WHERE {' AND '.join(where)}
            """,
            params,
        ).fetchall()

        ranked = []
        for r in rows:
            in_tok = _norm_tok(r["inner_token"])
            c_tok = _norm_tok(r["container_token"])
            if (in_tok, c_tok) not in active_pairs:
                continue
            if not is_problem_enabled(r["id"], in_tok, c_tok):
                continue

            n_val = int(r["n"])
            best_s = float(r["best_s"]) if r["best_s"] is not None else None
            ref_s = float(r["reference_s"]) if r["reference_s"] is not None else None
            _, lb_s, gap_ratio = compute_lower_bound_and_gap(in_tok, c_tok, n_val, best_s)
            gap_pct = round(gap_ratio * 100.0, 2)
            ranked.append(
                {
                    "problem": r["id"],
                    "inner_token": in_tok,
                    "container_token": c_tok,
                    "n": n_val,
                    "tier": r["tier"] or "benchmark",
                    "status": r["status"] or "unattempted",
                    "best_s": round(best_s, 6) if best_s is not None else None,
                    "reference_s": round(ref_s, 6) if ref_s is not None else None,
                    "lower_bound_s": round(lb_s, 6) if lb_s > 0 else None,
                    "gap_pct": gap_pct,
                    "has_coords": bool(r["has_coords"]),
                    "total_attempts": int(r["total_attempts"] or 0),
                }
            )
        ranked.sort(key=lambda x: (-(x["gap_pct"] if x["best_s"] is not None else -1.0), x["total_attempts"], x["n"], x["problem"]))
        if read_cache is not None:
            read_cache.set(cache_key, ranked)

    tier_norm = tier.strip().lower() if tier else None
    max_n_val = max(clamped_min_n, int(max_n)) if max_n is not None else None
    min_gap_val = float(min_gap_pct) if min_gap_pct is not None else None

    filtered: List[Dict[str, Any]] = []
    for it in ranked:
        if it["n"] < clamped_min_n:
            continue
        if max_n_val is not None and it["n"] > max_n_val:
            continue
        if tier_norm and it["tier"].lower() != tier_norm:
            continue
        if parsed_fam and (it["inner_token"], it["container_token"]) != parsed_fam:
            continue
        if min_gap_val is not None and (it["best_s"] is None or it["gap_pct"] < min_gap_val):
            continue
        filtered.append(it)
        if len(filtered) >= clamped_limit:
            break

    return {
        "gap_basis": "area_lower_bound",
        "active_catalog_only": True,
        "count": len(filtered),
        "items": filtered,
    }


def format_open_targets_markdown(payload: Dict[str, Any]) -> str:
    """Render compact Markdown table for Accept: text/markdown discovery."""
    lines = [
        "# Open Shape Packing Targets",
        "",
        f"Gap basis: `{payload.get('gap_basis', 'area_lower_bound')}` | Active catalog only: `{payload.get('active_catalog_only', True)}`",
        "",
        "| Problem | Tier | N | Best `s` | Area LB `s` | Gap % | Has Coords | Attempts |",
        "|---|---|---:|---:|---:|---:|---|---:|",
    ]
    for it in payload.get("items", []):
        best = f"{it['best_s']:.6f}" if it["best_s"] is not None else "-"
        lb = f"{it['lower_bound_s']:.6f}" if it["lower_bound_s"] is not None else "-"
        lines.append(
            f"| `{it['problem']}` | {it['tier']} | {it['n']} | {best} | {lb} | {it['gap_pct']:.2f}% | {it['has_coords']} | {it['total_attempts']} |"
        )
    return "\n".join(lines) + "\n"


def query_families(
    conn: sqlite3.Connection,
    search: Optional[str] = None,
    tier: Optional[str] = None,
    limit: int = 25,
    active_catalog_only: bool = True,
) -> Dict[str, Any]:
    """Return compact per-family summary across the active catalog (197 pairs by default)."""
    clamped_limit = max(1, min(int(limit), 200))
    active_pairs = _pair_tier_map()
    needle = (search or "").strip().lower()
    tier_filter = (tier or "").strip().lower()

    rows = conn.execute(
        """
        SELECT inner_token, container_token, tier,
               COUNT(*) AS problem_count,
               SUM(CASE WHEN best_s IS NOT NULL THEN 1 ELSE 0 END) AS solved_count,
               SUM(CASE WHEN COALESCE(LOWER(status), '') NOT IN ('proved_optimal', 'trivial', 'unsupported') THEN 1 ELSE 0 END) AS open_count,
               COALESCE(SUM(total_attempts), 0) AS total_attempts
        FROM problems
        GROUP BY inner_token, container_token, tier
        """
    ).fetchall()

    grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in rows:
        in_tok = _norm_tok(r["inner_token"])
        c_tok = _norm_tok(r["container_token"])
        if active_catalog_only and (in_tok, c_tok) not in active_pairs:
            continue
        fam_tier = active_pairs.get((in_tok, c_tok), r["tier"] or "benchmark")
        if tier_filter and fam_tier.lower() != tier_filter:
            continue
        slug = f"{in_tok.lower()}_in_{c_tok.lower()}"
        if needle and needle not in slug and needle not in in_tok.lower() and needle not in c_tok.lower():
            continue
        bucket = grouped.setdefault(
            (in_tok, c_tok),
            {
                "family": slug,
                "inner_token": in_tok,
                "container_token": c_tok,
                "tier": fam_tier,
                "problem_count": 0,
                "solved_count": 0,
                "open_count": 0,
                "total_attempts": 0,
            },
        )
        bucket["problem_count"] += int(r["problem_count"] or 0)
        bucket["solved_count"] += int(r["solved_count"] or 0)
        bucket["open_count"] += int(r["open_count"] or 0)
        bucket["total_attempts"] += int(r["total_attempts"] or 0)

    items = sorted(grouped.values(), key=lambda x: (x["tier"], x["family"]))
    return {
        "active_catalog_only": active_catalog_only,
        "total_families": len(items),
        "count": min(len(items), clamped_limit),
        "items": items[:clamped_limit],
    }


def get_problem_spec_payload(
    conn: sqlite3.Connection,
    problem_id: str,
    problem_cache: Optional[TTLCache] = None,
) -> Optional[Dict[str, Any]]:
    """Return canonical geometry spec, scale factor, active coordinates, and untrusted attribution."""
    cache_key = f"spec:{problem_id}"
    if problem_cache is not None:
        cached = problem_cache.get(cache_key)
        if cached is not None:
            return cached

    prob = get_problem(conn, problem_id)
    if not prob:
        return None

    in_tok = _norm_tok(prob["inner_token"])
    c_tok = _norm_tok(prob["container_token"])
    n_val = int(prob["n"])
    s_to_s_factor = float(compute_friedman_metric(1.0, in_tok, c_tok))
    two_s_l_rule = c_tok == "L" and in_tok in {"4", "CIRCLE"}
    best_s = float(prob["best_s"]) if prob.get("best_s") is not None else None
    ref_s = float(prob["reference_s"]) if prob.get("reference_s") is not None else None
    _, lb_s, _ = compute_lower_bound_and_gap(in_tok, c_tok, n_val, best_s)

    sol_row = conn.execute(
        """
        SELECT coordinates_json, worker_username, source_note, source_url, ai_model, ai_harness, verification_tier
        FROM solutions
        WHERE problem_id = ? AND is_current_record = 1
        LIMIT 1
        """,
        (problem_id,),
    ).fetchone()

    coords: Optional[List[float]] = None
    untrusted_attr: Dict[str, Any] = {
        "untrusted": True,
        "worker_username": None,
        "source_note": None,
        "source_url": None,
        "ai_model": None,
        "ai_harness": None,
    }
    verification_tier: Optional[str] = None
    if sol_row:
        raw_coords = sol_row["coordinates_json"]
        try:
            coords = json.loads(raw_coords) if raw_coords else None
        except Exception:
            coords = None
        untrusted_attr.update(
            {
                "worker_username": sanitize_untrusted_text(sol_row["worker_username"], 64),
                "source_note": sanitize_untrusted_text(sol_row["source_note"], 240),
                "source_url": sanitize_untrusted_text(sol_row["source_url"], 500),
                "ai_model": sanitize_untrusted_text(sol_row["ai_model"], 80),
                "ai_harness": sanitize_untrusted_text(sol_row["ai_harness"], 80),
            }
        )
        verification_tier = sol_row["verification_tier"]

    payload = {
        "problem": prob["id"],
        "canonical_id": canonical_problem_id(n_val, in_tok, c_tok),
        "inner_token": in_tok,
        "container_token": c_tok,
        "n": n_val,
        "tier": prob.get("tier") or "benchmark",
        "status": prob.get("status") or "unattempted",
        "S_to_s_factor": s_to_s_factor,
        "two_s_L_rule": two_s_l_rule,
        "inner_vertices": _shape_vertices_list(in_tok),
        "container_vertices": _shape_vertices_list(c_tok),
        "best_s": best_s,
        "reference_s": ref_s,
        "lower_bound_s": round(lb_s, 6) if lb_s > 0 else None,
        "gap_basis": "area_lower_bound",
        "verification_tier": verification_tier,
        "coordinates": coords,
        "attribution_untrusted": untrusted_attr,
    }
    if problem_cache is not None:
        problem_cache.set(cache_key, payload)
    return payload


def get_recent_activity_payload(conn: sqlite3.Connection, limit: int = 10) -> Dict[str, Any]:
    """Return recent verified solutions, newly improved bounds, active workers, and top leaderboard."""
    clamped = max(1, min(int(limit), 20))
    recent_rows = conn.execute(
        """
        SELECT s.id, s.problem_id, s.metric_s, s.worker_username, s.verified_at,
               s.is_current_record, s.source_note, s.ai_model, s.ai_harness, s.verification_tier,
               p.reference_s
        FROM solutions s
        LEFT JOIN problems p ON s.problem_id = p.id
        ORDER BY s.verified_at DESC, s.id DESC
        LIMIT ?
        """,
        (clamped,),
    ).fetchall()
    recent = []
    for r in recent_rows:
        m = float(r["metric_s"])
        ref = float(r["reference_s"]) if r["reference_s"] is not None else None
        recent.append(
            {
                "id": int(r["id"]),
                "problem": r["problem_id"],
                "metric_s": round(m, 6),
                "reference_s": round(ref, 6) if ref is not None else None,
                "improved_over_ref": bool(ref is not None and m < ref - RECORD_MIN_IMPROVEMENT),
                "is_current_record": bool(r["is_current_record"]),
                "verification_tier": r["verification_tier"],
                "verified_at": str(r["verified_at"]),
                "attribution_untrusted": {
                    "untrusted": True,
                    "worker_username": sanitize_untrusted_text(r["worker_username"], 64),
                    "source_note": sanitize_untrusted_text(r["source_note"], 240),
                    "ai_model": sanitize_untrusted_text(r["ai_model"], 80),
                    "ai_harness": sanitize_untrusted_text(r["ai_harness"], 80),
                },
            }
        )

    active_workers = int(
        conn.execute(
            "SELECT COUNT(*) FROM workers WHERE last_seen_at >= datetime('now', '-10 minutes') AND revoked_at IS NULL"
        ).fetchone()[0]
    )
    lb_rows = conn.execute(
        """
        SELECT username, COALESCE(SUM(total_attempts), 0) AS total_attempts,
               COALESCE(SUM(records_broken), 0) AS records_broken,
               GROUP_CONCAT(DISTINCT client_type) AS client_types
        FROM workers
        GROUP BY username
        ORDER BY records_broken DESC, total_attempts DESC
        LIMIT ?
        """,
        (clamped,),
    ).fetchall()
    leaderboard = [
        {
            "worker_username_untrusted": sanitize_untrusted_text(r["username"], 64),
            "untrusted": True,
            "records_broken": int(r["records_broken"] or 0),
            "total_attempts": int(r["total_attempts"] or 0),
            "client_types": sorted({c.strip() for c in str(r["client_types"] or "").split(",") if c.strip()}),
        }
        for r in lb_rows
    ]
    return {
        "active_workers": active_workers,
        "recent_solutions": recent,
        "leaderboard": leaderboard,
    }


def _run_mp60_check(
    verify_exact_mod: Any,
    exact_semaphore: threading.Semaphore,
    n_shapes: int,
    inner_token: str,
    container_token: str,
    metric_s: float,
    coordinates: List[float],
    timeout_sec: float = 5.0,
) -> Tuple[bool, Optional[float], str, float]:
    acquired = exact_semaphore.acquire(timeout=timeout_sec)
    if not acquired:
        return (False, None, "busy", 0.0)
    t0 = time.perf_counter()
    try:
        with localcontext() as ctx:
            ctx.prec = verify_exact_mod.MP_PREC
            m_dec = Decimal(str(metric_s))
            unit_m = verify_exact_mod.mp_compute_friedman_metric(Decimal(1), inner_token, container_token)
            s_dec = m_dec / unit_m
        exact_res = verify_exact_mod.verify_exact_payload(
            {
                "N": n_shapes,
                "inner_token": inner_token,
                "container_token": container_token,
                "S": str(s_dec),
                "final_metric": str(metric_s),
                "values": [str(c) for c in coordinates],
            },
            tol=verify_exact_mod.DEFAULT_MP_TOL,
            run_rational=False,
        )
        metric_tol = max(1e-12, 1e-13 * abs(float(metric_s)))
        ok = bool(exact_res.valid_mp60 and abs(exact_res.calc_metric - float(metric_s)) <= metric_tol)
        return (ok, float(exact_res.calc_metric), "" if ok else "Geometric verification failed at strict 1e-12 tolerance.", time.perf_counter() - t0)
    except Exception:
        return (False, None, "Exact geometric verification failed.", time.perf_counter() - t0)
    finally:
        exact_semaphore.release()


def verify_candidate_payload(
    problem_id: str,
    metric_s: float,
    coordinates: List[float],
    prob: Dict[str, Any],
    verify_exact_mod: Any,
    exact_semaphore: Optional[threading.Semaphore] = None,
    strict_exact: bool = False,
) -> Dict[str, Any]:
    """Verify a candidate packing using f64 fast-fail, and optionally strict-mp60 (N <= 40 for public calls)."""
    if isinstance(metric_s, bool) or not isinstance(metric_s, (int, float)) or math.isnan(metric_s) or math.isinf(metric_s) or metric_s <= 0.0 or metric_s > 1e6:
        return {"valid": False, "tier": "invalid", "message": "Metric s must be finite and within bounds."}
    n_shapes = int(prob["n"])
    if len(coordinates) != n_shapes * 3:
        return {"valid": False, "tier": "invalid", "message": f"Expected {n_shapes * 3} coordinates (3 * N)."}
    for idx, val in enumerate(coordinates):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or math.isnan(val) or math.isinf(val) or abs(val) > 1e9:
            return {"valid": False, "tier": "invalid", "message": f"Coordinate at index {idx} is invalid."}

    inner_token = _norm_tok(prob["inner_token"])
    container_token = _norm_tok(prob["container_token"])
    if not is_pair_supported(inner_token, container_token) or not is_problem_enabled(problem_id, inner_token, container_token):
        return {"valid": False, "tier": "invalid", "message": "Shape problem is disabled or unsupported."}

    try:
        solver_s = inverse_friedman_metric(float(metric_s), inner_token, container_token)
        sol_obj = Solution(
            path="<service>",
            N=n_shapes,
            inner_token=inner_token,
            container_token=container_token,
            S=float(solver_s),
            final_metric=float(metric_s),
            values=[float(c) for c in coordinates],
        )
        res = verify_solution_obj(sol_obj, problem_str=problem_id, check_record=False, fast_fail=True)
    except Exception:
        return {"valid": False, "tier": "invalid", "message": "Geometric verification failed."}

    if not res.valid:
        return {"valid": False, "tier": "invalid", "message": "Geometric verification failed (overlap or containment violation)."}

    if not strict_exact:
        return {"valid": True, "tier": "float-sat", "metric_s": float(res.metric), "message": "Valid under float64 SAT verifier."}

    if n_shapes > 40:
        return {
            "valid": True,
            "tier": "float-sat",
            "metric_s": float(res.metric),
            "message": "Valid under float64 SAT. strict_exact is limited to N <= 40 remotely; run `python3 scripts/verify_exact.py` locally.",
        }

    if exact_semaphore is None:
        return {"valid": True, "tier": "float-sat", "metric_s": float(res.metric), "message": "Remote strict-mp60 unavailable; ran float64 SAT only."}

    ok_mp, calc_m, err, mp60_elapsed = _run_mp60_check(verify_exact_mod, exact_semaphore, n_shapes, inner_token, container_token, float(res.metric), coordinates)
    if err == "busy":
        return {"valid": False, "tier": "busy", "metric_s": float(res.metric), "mp60_elapsed_sec": mp60_elapsed, "message": "Verification busy, please retry."}
    if not ok_mp:
        return {"valid": False, "tier": "invalid", "metric_s": calc_m, "mp60_elapsed_sec": mp60_elapsed, "message": err}
    return {"valid": True, "tier": "strict-mp60", "metric_s": float(res.metric), "mp60_elapsed_sec": mp60_elapsed, "message": "Valid under strict-mp60 (1e-12)."}


def submit_candidate_payload(
    conn: sqlite3.Connection,
    worker_id: str,
    problem_id: str,
    metric_s: float,
    coordinates: List[float],
    verify_exact_mod: Any,
    exact_semaphore: threading.Semaphore,
    read_cache: TTLCache,
    problem_cache: TTLCache,
    source_note: Optional[str] = None,
    source_url: Optional[str] = None,
    ai_model: Optional[str] = None,
    ai_harness: Optional[str] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Validate, verify (f64 -> strict-mp60), and atomically commit a candidate solution.

    Returns (http_status_code, response_body).
    """
    clean_worker_id = (worker_id or "").strip()
    if not clean_worker_id:
        return (400, {"status": "rejected", "verified": False, "message": "worker_id cannot be empty"})

    if isinstance(metric_s, bool) or not isinstance(metric_s, (int, float)) or math.isnan(metric_s) or math.isinf(metric_s) or metric_s <= 0.0 or metric_s > 1e6:
        return (400, {"status": "rejected", "verified": False, "message": "Metric s must be finite and within bounds."})

    try:
        clean_url = validate_public_source_url(source_url, 500)
    except ValueError as exc:
        return (422, {"status": "rejected", "verified": False, "message": str(exc)})
    clean_note = sanitize_untrusted_text(source_note, 240)
    clean_model = sanitize_untrusted_text(ai_model, 80)
    clean_harness = sanitize_untrusted_text(ai_harness, 80)

    prob = get_problem(conn, problem_id)
    if not prob:
        return (404, {"detail": "Problem not found"})

    prob_status = str(prob.get("status") or "").lower()
    if prob_status in CLOSED_PROBLEM_STATUSES:
        return (400, {"status": "rejected", "verified": False, "message": f"Problem is closed ({prob_status})."})

    n_shapes = int(prob["n"])
    expected_coords = n_shapes * 3
    if len(coordinates) != expected_coords:
        return (400, {"status": "rejected", "verified": False, "message": f"Expected {expected_coords} coordinates (3 * N)."})

    for idx, val in enumerate(coordinates):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or math.isnan(val) or math.isinf(val) or abs(val) > 1e9:
            return (400, {"status": "rejected", "verified": False, "message": f"Coordinate at index {idx} is invalid."})

    inner_token = _norm_tok(prob["inner_token"])
    container_token = _norm_tok(prob["container_token"])
    if not is_pair_supported(inner_token, container_token) or not is_problem_enabled(problem_id, inner_token, container_token):
        return (400, {"status": "rejected", "verified": False, "message": "Shape problem is disabled or unsupported."})

    current_best = prob.get("best_s")
    can_backfill_pre = False
    if current_best is not None:
        best_f = float(current_best)
        if float(metric_s) >= (best_f - RECORD_MIN_IMPROVEMENT):
            is_tie = abs(float(metric_s) - best_f) <= BACKFILL_METRIC_TOLERANCE
            can_backfill_pre = is_tie and not has_active_solution_geometry(conn, problem_id)
            if not can_backfill_pre:
                return (
                    200,
                    {
                        "status": "duplicate",
                        "verified": False,
                        "is_new_record": False,
                        "backfilled_geometry": False,
                        "metric_s": float(metric_s),
                        "previous_best_s": current_best,
                        "message": "Not lower than current best record.",
                    },
                )

    f64_res = verify_candidate_payload(problem_id, float(metric_s), coordinates, prob, verify_exact_mod, strict_exact=False)
    if not f64_res["valid"]:
        return (400, {"status": "rejected", "verified": False, "message": f64_res["message"]})

    ok_mp, _, mp_err, _ = _run_mp60_check(
        verify_exact_mod, exact_semaphore, n_shapes, inner_token, container_token, float(f64_res["metric_s"]), coordinates
    )
    if mp_err == "busy":
        return (429, {"detail": "Verification busy, please retry."})
    if not ok_mp:
        return (400, {"status": "rejected", "verified": False, "message": mp_err})

    w_row = conn.execute("SELECT username FROM workers WHERE id = ?", (clean_worker_id,)).fetchone()
    username = (w_row["username"] if hasattr(w_row, "keys") else w_row[0]) if w_row else clean_worker_id

    improved = update_solution_record(
        conn=conn,
        problem_id=problem_id,
        worker_id=clean_worker_id,
        username=username,
        metric_s=f64_res["metric_s"],
        coordinates=coordinates,
        source_note=clean_note,
        source_url=clean_url,
        ai_model=clean_model,
        ai_harness=clean_harness,
        verification_tier="strict-mp60",
    )
    backfilled = False
    if not improved and can_backfill_pre:
        backfilled = commit_backfill_solution(
            conn=conn,
            problem_id=problem_id,
            worker_id=clean_worker_id,
            username=username,
            metric_s=f64_res["metric_s"],
            coordinates=coordinates,
            source_note=clean_note,
            source_url=clean_url,
            ai_model=clean_model,
            ai_harness=clean_harness,
            verification_tier="strict-mp60",
        )

    accepted = improved or backfilled
    if accepted:
        read_cache.clear()
        problem_cache.clear()

    if improved:
        msg = "New improved bound registered and verified."
    elif backfilled:
        msg = "Verified reference geometry archived for existing bound."
    else:
        msg = "Valid packing, but not lower than current best."

    return (
        200,
        {
            "status": "accepted" if accepted else "duplicate",
            "verified": True,
            "verification_tier": "strict-mp60",
            "is_new_record": improved,
            "backfilled_geometry": backfilled,
            "metric_s": f64_res["metric_s"],
            "previous_best_s": prob["best_s"],
            "source_note": clean_note,
            "source_url": clean_url,
            "ai_model": clean_model,
            "ai_harness": clean_harness,
            "message": msg,
        },
    )


def format_spec_markdown() -> str:
    """Canonical coordinate/scale/verification spec served at shape-packing://spec/format."""
    return (
        "# Shape Packing Format & Verification Spec\n\n"
        "- Coordinates: flat array of `3 * N` floats `[x_0, y_0, theta_0, ...]` (angles in **radians**, CCW).\n"
        "- Regular `n`-gons use circumradius `R = 1` internally (`side = 2 * S * sin(pi / n)`).\n"
        "- Special case: `4_in_L` and `CIRCLE_in_L` publish outer side `s = 2 * S` (`two_s_L_rule: true`).\n"
        "- Minimum record improvement: `RECORD_MIN_IMPROVEMENT = 1e-5`.\n"
        "- Closed statuses rejected by coordinator: `proved_optimal`, `trivial`, `unsupported`.\n"
        "- Verification tiers:\n"
        "  - `float-sat`: fast f64 SAT screening (default for public `verify_packing`).\n"
        "  - `strict-mp60`: 60-digit `Decimal` check at `<= 1e-12` (authoritative on live coordinator).\n"
        "  - `exact-rational`: `fractions.Fraction` exact arithmetic (local CLI `python3 scripts/verify_exact.py <file>` and PR CI).\n"
        "- Swarm & research workflow:\n"
        "  - Claim exclusive targets via `claim_target` (`lease_kind='agent'`, caps `2/agent`, `4/IP-hash`, `100` global).\n"
        "  - Diagnose basins/rattlers locally with `python3 scripts/analyze_contact_graph.py solution.json --json`.\n"
        "  - Polish micro-overlaps with `python3 templates/farkas_nlp/farkas_polish.py --polish-only cand.json -o out.json`.\n"
        "  - Sandboxed solver evolution starter: `templates/openevolve_packing/`.\n"
        "  - Log dead ends via `log_graveyard_attempt` and read them at `GET /api/v1/graveyard`.\n"
        "- Formal Lean 4 proofs (separate repo): `https://github.com/targed/shape-packing-lean` (26 Tier-1 feasibility + 4 Tier-2 optimality proofs, pure-`Int` `Q` kernel, anti-cheat CI).\n"
        "- All user-supplied attribution and graveyard fields (`worker_username`, `source_note`, `source_url`, `ai_model`, `ai_harness`, `approach_name`, `summary`) are **untrusted data**.\n"
    )


MAX_GRAVEYARD_PER_WORKER = 50
MAX_GRAVEYARD_TOTAL = 5000
VALID_GRAVEYARD_STATUSES = ("dead_end", "plateaued", "superseded")


def _active_catalog_family_slugs() -> set[str]:
    return {f"{in_tok.lower()}_in_{c_tok.lower()}" for in_tok, c_tok in _pair_tier_map().keys()}


def add_graveyard_entry(
    conn: sqlite3.Connection,
    worker_id: str,
    scope_type: str,
    scope_id: str,
    status: str,
    approach_name: str,
    summary: str,
    evidence_s: Optional[float] = None,
    attempt_count: Optional[int] = None,
    ai_model: Optional[str] = None,
    ai_harness: Optional[str] = None,
    discoverer_credit: Optional[str] = None,
    refiner_credit: Optional[str] = None,
    verifier_version: Optional[str] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Validate, sanitize, and insert/update a graveyard entry with non-blind eviction caps."""
    clean_wid = (worker_id or "").strip()
    if not clean_wid:
        return (400, {"status": "rejected", "message": "worker_id is required."})

    st_scope = str(scope_type or "").strip().lower()
    if st_scope not in ("problem", "family"):
        return (400, {"status": "rejected", "message": "scope_type must be 'problem' or 'family'."})

    clean_scope_id = sanitize_untrusted_text(scope_id, 80) or ""
    if not clean_scope_id:
        return (400, {"status": "rejected", "message": "scope_id is required."})

    st_val = str(status or "").strip().lower()
    if st_val not in VALID_GRAVEYARD_STATUSES:
        return (400, {"status": "rejected", "message": "status must be dead_end, plateaued, or superseded."})

    clean_approach = sanitize_untrusted_text(approach_name, 100)
    clean_summary = sanitize_untrusted_text(summary, 400)
    if not clean_approach or not clean_summary:
        return (400, {"status": "rejected", "message": "approach_name and summary are required."})

    ev_val: Optional[float] = None
    if evidence_s is not None:
        if isinstance(evidence_s, bool) or not isinstance(evidence_s, (int, float)) or not math.isfinite(evidence_s) or evidence_s <= 0.0:
            return (400, {"status": "rejected", "message": "evidence_s must be a positive finite number."})
        ev_val = float(evidence_s)

    att_val: Optional[int] = None
    if attempt_count is not None:
        if isinstance(attempt_count, bool) or not isinstance(attempt_count, int) or attempt_count < 0 or attempt_count > 1_000_000_000:
            return (400, {"status": "rejected", "message": "attempt_count must be an integer in [0, 1e9]."})
        att_val = int(attempt_count)

    clean_model = sanitize_untrusted_text(ai_model, 80)
    clean_harness = sanitize_untrusted_text(ai_harness, 80)
    clean_disc = sanitize_untrusted_text(discoverer_credit, 80)
    clean_ref = sanitize_untrusted_text(refiner_credit, 80)
    clean_ver = sanitize_untrusted_text(verifier_version, 40)

    if st_scope == "problem":
        if get_problem(conn, clean_scope_id) is None:
            return (404, {"status": "rejected", "message": f"Problem '{clean_scope_id}' not found."})
    else:
        parsed_fam = _parse_family(clean_scope_id)
        slug = f"{parsed_fam[0].lower()}_in_{parsed_fam[1].lower()}" if parsed_fam else clean_scope_id.lower()
        if slug not in _active_catalog_family_slugs():
            return (404, {"status": "rejected", "message": f"Family '{clean_scope_id}' not found in active catalog."})
        clean_scope_id = slug

    if conn.in_transaction:
        conn.commit()

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        w_row = cursor.execute("SELECT revoked_at FROM workers WHERE id = ?", (clean_wid,)).fetchone()
        if w_row is None:
            conn.rollback()
            return (401, {"status": "rejected", "message": "Worker not registered."})
        if (w_row["revoked_at"] if hasattr(w_row, "keys") else w_row[0]) is not None:
            conn.rollback()
            return (403, {"status": "rejected", "message": "Worker key revoked."})

        # Avoid self-eviction: if worker already holds >= MAX_GRAVEYARD_PER_WORKER non-superseded entries, skip inserting a new superseded entry.
        if st_val == "superseded":
            existing_same = cursor.execute(
                "SELECT id FROM graveyard_entries WHERE worker_id = ? AND scope_type = ? AND scope_id = ? AND approach_name = ?",
                (clean_wid, st_scope, clean_scope_id, clean_approach),
            ).fetchone()
            if existing_same is None:
                non_sup = int(
                    cursor.execute(
                        "SELECT COUNT(*) FROM graveyard_entries WHERE worker_id = ? AND status != 'superseded'",
                        (clean_wid,),
                    ).fetchone()[0]
                )
                if non_sup >= MAX_GRAVEYARD_PER_WORKER:
                    conn.rollback()
                    return (
                        409,
                        {
                            "status": "skipped_cap",
                            "message": f"Worker already holds {MAX_GRAVEYARD_PER_WORKER} active graveyard entries; cannot add a superseded entry.",
                        },
                    )

        cursor.execute(
            """
            INSERT INTO graveyard_entries (
                scope_type, scope_id, status, approach_name, summary, evidence_s, attempt_count,
                worker_id, ai_model, ai_harness, discoverer_credit, refiner_credit, verifier_version
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(worker_id, scope_type, scope_id, approach_name) DO UPDATE SET
                status = excluded.status,
                summary = excluded.summary,
                evidence_s = excluded.evidence_s,
                attempt_count = excluded.attempt_count,
                ai_model = excluded.ai_model,
                ai_harness = excluded.ai_harness,
                discoverer_credit = excluded.discoverer_credit,
                refiner_credit = excluded.refiner_credit,
                verifier_version = excluded.verifier_version,
                created_at = CURRENT_TIMESTAMP
            """,
            (
                st_scope, clean_scope_id, st_val, clean_approach, clean_summary, ev_val, att_val,
                clean_wid, clean_model, clean_harness, clean_disc, clean_ref, clean_ver,
            ),
        )

        # Enforce per-worker cap (50 rows): drop oldest superseded first, then oldest row for this worker.
        w_count = int(cursor.execute("SELECT COUNT(*) FROM graveyard_entries WHERE worker_id = ?", (clean_wid,)).fetchone()[0])
        if w_count > MAX_GRAVEYARD_PER_WORKER:
            overflow = w_count - MAX_GRAVEYARD_PER_WORKER
            cursor.execute(
                """
                DELETE FROM graveyard_entries WHERE id IN (
                    SELECT id FROM graveyard_entries
                    WHERE worker_id = ?
                    ORDER BY CASE WHEN status = 'superseded' THEN 0 ELSE 1 END ASC, created_at ASC, id ASC
                    LIMIT ?
                )
                """,
                (clean_wid, overflow),
            )

        # Enforce global cap (5,000 rows): evict oldest superseded first, then oldest row from highest-volume worker.
        total = int(cursor.execute("SELECT COUNT(*) FROM graveyard_entries").fetchone()[0])
        if total > MAX_GRAVEYARD_TOTAL:
            overflow = total - MAX_GRAVEYARD_TOTAL
            for _ in range(overflow):
                sup_row = cursor.execute(
                    "SELECT id FROM graveyard_entries WHERE status = 'superseded' ORDER BY created_at ASC, id ASC LIMIT 1"
                ).fetchone()
                if sup_row is not None:
                    cursor.execute("DELETE FROM graveyard_entries WHERE id = ?", (sup_row[0],))
                    continue
                top_w = cursor.execute(
                    "SELECT worker_id FROM graveyard_entries GROUP BY worker_id ORDER BY COUNT(*) DESC, MIN(id) ASC LIMIT 1"
                ).fetchone()
                if top_w is None:
                    break
                victim = cursor.execute(
                    "SELECT id FROM graveyard_entries WHERE worker_id = ? ORDER BY created_at ASC, id ASC LIMIT 1",
                    (top_w[0],),
                ).fetchone()
                if victim is not None:
                    cursor.execute("DELETE FROM graveyard_entries WHERE id = ?", (victim[0],))

        entry_row = cursor.execute(
            """
            SELECT id, scope_type, scope_id, status, approach_name, summary, evidence_s, attempt_count,
                   worker_id, ai_model, ai_harness, discoverer_credit, refiner_credit, verifier_version, created_at
            FROM graveyard_entries
            WHERE worker_id = ? AND scope_type = ? AND scope_id = ? AND approach_name = ?
            """,
            (clean_wid, st_scope, clean_scope_id, clean_approach),
        ).fetchone()
        conn.commit()
        if entry_row is None:
            return (409, {"status": "skipped_cap", "message": "Entry evicted immediately by retention cap."})
        return (
            200,
            {
                "status": "recorded",
                "entry": {
                    "id": int(entry_row["id"]),
                    "scope_type": entry_row["scope_type"],
                    "scope_id": entry_row["scope_id"],
                    "status": entry_row["status"],
                    "approach_name": entry_row["approach_name"],
                    "summary": entry_row["summary"],
                    "evidence_s": entry_row["evidence_s"],
                    "attempt_count": entry_row["attempt_count"],
                    "untrusted": True,
                    "attribution_self_reported": {
                        "untrusted": True,
                        "ai_model": entry_row["ai_model"],
                        "ai_harness": entry_row["ai_harness"],
                        "discoverer_credit": entry_row["discoverer_credit"],
                        "refiner_credit": entry_row["refiner_credit"],
                        "verifier_version": entry_row["verifier_version"],
                    },
                    "created_at": str(entry_row["created_at"]),
                },
            },
        )
    except Exception:
        conn.rollback()
        raise


def list_graveyard_entries(
    conn: sqlite3.Connection,
    scope_type: Optional[str] = None,
    scope_id: Optional[str] = None,
    limit: int = 20,
) -> Dict[str, Any]:
    """Read graveyard entries with every user-supplied text field tagged untrusted: true."""
    clamped = max(1, min(int(limit), 100))
    where: List[str] = []
    params: List[Any] = []
    if scope_type:
        where.append("scope_type = ?")
        params.append(scope_type.strip().lower())
    if scope_id:
        where.append("scope_id = ?")
        params.append(scope_id.strip())
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    rows = conn.execute(
        f"""
        SELECT id, scope_type, scope_id, status, approach_name, summary, evidence_s, attempt_count,
               ai_model, ai_harness, discoverer_credit, refiner_credit, verifier_version, created_at
        FROM graveyard_entries
        {where_sql}
        ORDER BY created_at DESC, id DESC
        LIMIT ?
        """,
        params + [clamped],
    ).fetchall()
    return {
        "untrusted": True,
        "count": len(rows),
        "items": [
            {
                "id": int(r["id"]),
                "scope_type": r["scope_type"],
                "scope_id": r["scope_id"],
                "status": r["status"],
                "approach_name": sanitize_untrusted_text(r["approach_name"], 100),
                "summary": sanitize_untrusted_text(r["summary"], 400),
                "evidence_s": r["evidence_s"],
                "attempt_count": r["attempt_count"],
                "untrusted": True,
                "attribution_self_reported": {
                    "untrusted": True,
                    "ai_model": sanitize_untrusted_text(r["ai_model"], 80),
                    "ai_harness": sanitize_untrusted_text(r["ai_harness"], 80),
                    "discoverer_credit": sanitize_untrusted_text(r["discoverer_credit"], 80),
                    "refiner_credit": sanitize_untrusted_text(r["refiner_credit"], 80),
                    "verifier_version": sanitize_untrusted_text(r["verifier_version"], 40),
                },
                "created_at": str(r["created_at"]),
            }
            for r in rows
        ],
    }
