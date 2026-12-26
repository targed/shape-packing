"""
Coordinator FastAPI application for distributed 2D shape packing.

Exposes REST API endpoints for:
- Worker node registration
- Work unit leasing via multi-armed bandit scheduler
- In-process geometric SAT verification and atomic solution commit
- Worker heartbeat and telemetry reporting
- Leaderboard ranking and global cluster statistics
- Problem metadata and active record coordinates
"""

from __future__ import annotations

import hmac
import importlib.util
import json
import logging
import math
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import uuid
from contextlib import asynccontextmanager
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any, Dict, Generator, List, Literal, Optional
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from .database import (
    BACKFILL_METRIC_TOLERANCE,
    RECORD_MIN_IMPROVEMENT,
    SUPPORTED_SHAPES,
    commit_backfill_solution,
    get_problem,
    has_active_solution_geometry,
    init_db,
    register_worker,
    sync_problem_catalog,
    sync_records_to_db,
    update_solution_record,
    verify_worker_secret,
)
from .scheduler import assign_work, record_heartbeat
from .security import (
    BodySizeLimitMiddleware,
    SecurityHeadersMiddleware,
    TTLCache,
    TokenBucketRateLimiter,
    get_client_ip,
    sanitize_untrusted_text,
    validate_public_source_url,
)
from ..solution_tools import (
    Solution,
    inverse_friedman_metric,
    verify_solution_obj,
)
from ..catalog import is_pair_supported, is_problem_enabled

logger = logging.getLogger(__name__)


def _load_verify_exact_module():
    ve_path = Path(__file__).resolve().parents[3] / "scripts" / "verify_exact.py"
    spec = importlib.util.spec_from_file_location("_sp_verify_exact", ve_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load verify_exact.py from {ve_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


_VERIFY_EXACT = _load_verify_exact_module()

_SHAPE_TOKEN_ALIASES: Dict[str, str] = {
    "CIR": "CIRCLE",
    "CIRC": "CIRCLE",
    "0": "CIRCLE",
    "OCTAGON": "8",
    "OCT": "8",
    "PENTAGON": "5",
    "HEXAGON": "6",
    "HEPTAGON": "7",
    "NONAGON": "9",
    "DECAGON": "10",
    "TRIANGLE": "3",
    "SQUARE": "4",
    "DOM": "DOMINO",
    "SEMI": "SEMICIRCLE",
    "QUAD": "QUADRANT",
    "RHOM": "RHOMBUS",
    "PARA": "PARALLELOGRAM",
    "TRAP": "TRAPEZOID",
    "TRIANGLE (ARBITRARY)": "ARBITRARY_TRIANGLE",
}

_CANONICAL_TO_DB_TOKENS: Dict[str, tuple[str, ...]] = {}
for _alias, _canon in _SHAPE_TOKEN_ALIASES.items():
    _CANONICAL_TO_DB_TOKENS.setdefault(_canon, (_canon,))
    _CANONICAL_TO_DB_TOKENS[_canon] = _CANONICAL_TO_DB_TOKENS[_canon] + (_alias,)


def _normalize_shape_token(token: str) -> str:
    """Normalize legacy/word shape tokens to canonical API identifiers."""
    raw = (token or "").strip().upper()
    return _SHAPE_TOKEN_ALIASES.get(raw, raw)


def _db_token_candidates(token: str) -> tuple[str, ...]:
    """Return canonical token plus known legacy/word aliases for SQL matching."""
    canonical = _normalize_shape_token(token)
    return _CANONICAL_TO_DB_TOKENS.get(canonical, (canonical,))


_CIRCLE_IN_8_INVERSION_PRODUCT = 2.0 * math.sin(math.pi / 8.0)  # 0.7653668647301796
_ANOMALY_PRODUCT_TOL = 1e-3

_HAS_ACTIVE_COORDS_SQL = (
    "EXISTS ("
    "SELECT 1 FROM solutions s "
    "WHERE s.problem_id = problems.id "
    "AND s.is_current_record = 1 "
    "AND s.coordinates_json IS NOT NULL "
    "AND s.coordinates_json != ''"
    ")"
)

_UNBACKED_CIRCLE_IN_8_SQL = (
    "("
    "UPPER(problems.inner_token) IN ('CIRCLE', 'CIR') "
    "AND UPPER(problems.container_token) IN ('8', 'OCTAGON', 'OCT') "
    "AND problems.best_s IS NOT NULL "
    "AND problems.reference_s IS NOT NULL "
    "AND ABS((problems.best_s * problems.reference_s) - ?) < ? "
    f"AND NOT {_HAS_ACTIVE_COORDS_SQL}"
    ")"
)


class WorkerRegisterRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    client_type: Literal["native", "wasm", "python", "web"] = "native"
    worker_id: Optional[str] = Field(default=None, max_length=64)

    @field_validator("username")
    @classmethod
    def _clean_username(cls, v: str) -> str:
        cleaned = sanitize_untrusted_text(v, 64)
        if not cleaned:
            raise ValueError("Username cannot be empty")
        return cleaned


class WorkerDeregisterRequest(BaseModel):
    worker_id: str = Field(..., min_length=1, max_length=64)


class SolutionSubmitRequest(BaseModel):
    work_id: Optional[str] = Field(default=None, max_length=64)
    worker_id: str = Field(..., min_length=1, max_length=64)
    problem: str = Field(..., min_length=1, max_length=80)
    s: float = Field(..., gt=0.0, le=1e6)
    coordinates: List[float] = Field(..., min_length=3, max_length=600)
    source_note: Optional[str] = Field(default=None, max_length=240)
    source_url: Optional[str] = Field(default=None, max_length=500)

    @field_validator("source_note")
    @classmethod
    def _clean_source_note(cls, v: Optional[str]) -> Optional[str]:
        return sanitize_untrusted_text(v, 240)

    @field_validator("source_url")
    @classmethod
    def _validate_source_url(cls, v: Optional[str]) -> Optional[str]:
        return validate_public_source_url(v, 500)


class HeartbeatRequest(BaseModel):
    worker_id: str = Field(..., min_length=1, max_length=64)
    work_id: str = Field(..., min_length=1, max_length=64)
    attempts_completed: int = Field(..., ge=0, le=50_000)
    best_local_s: Optional[float] = Field(default=None, gt=0.0, le=1e12)
    completed: bool = False


def _extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization[7:].strip()
    return token or None


def _require_worker_auth(conn: sqlite3.Connection, worker_id: str, authorization: Optional[str]) -> None:
    token = _extract_bearer(authorization)
    if not verify_worker_secret(conn, worker_id, token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing worker credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


def _enforce_rate_limit(limiter: TokenBucketRateLimiter, key: str) -> None:
    allowed, retry_after = limiter.allow(key)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )


def get_db(request: Request) -> Generator[sqlite3.Connection, None, None]:
    """
    FastAPI dependency yielding a thread-isolated SQLite connection.
    Schema initialization runs once at startup lifespan.
    """
    db_path = getattr(request.app.state, "db_path", "shape_packing.db")
    conn = sqlite3.connect(db_path, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    try:
        yield conn
    finally:
        conn.close()


def create_app(db_path: str = "shape_packing.db", auto_seed: bool = False) -> FastAPI:
    """
    Factory creating a FastAPI coordinator service instance.

    Initializes database tables and WAL configuration on startup.
    When auto_seed=True, migrates legacy IDs and seeds Benchmark + Frontier problems.
    """
    if (
        db_path != ":memory:"
        and not db_path.startswith("file:")
        and not os.path.exists(db_path)
        and os.path.abspath(db_path) != os.path.abspath("shape_packing.db")
        and os.path.exists("shape_packing.db")
    ):
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        shutil.copy2("shape_packing.db", db_path)

    def _bootstrap_db() -> None:
        init_conn = init_db(db_path)
        try:
            if auto_seed:
                sync_problem_catalog(init_conn)
            sync_records_to_db(init_conn)
        except Exception as exc:
            logger.warning("Startup DB sync warning: %s", exc)
        finally:
            init_conn.close()

    _bootstrap_db()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield

    enable_docs = os.environ.get("SHAPE_PACKING_ENABLE_DOCS", "0") == "1"
    app = FastAPI(
        title="Distributed Shape Packing Coordinator",
        description="REST API for coordinating continuous geometric shape-packing optimization.",
        version="1.0.0",
        docs_url="/docs" if enable_docs else None,
        redoc_url="/redoc" if enable_docs else None,
        openapi_url="/openapi.json" if enable_docs else None,
        lifespan=lifespan,
    )
    app.state.db_path = db_path

    default_origins = [
        "https://targed.github.io",
        "https://erich-friedman.github.io",
        "http://localhost:4321",
        "http://127.0.0.1:4321",
    ]
    extra_origins = [
        o.strip()
        for o in os.environ.get("SHAPE_PACKING_ALLOWED_ORIGINS", "").split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=default_origins + extra_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )
    app.add_middleware(
        BodySizeLimitMiddleware,
        path_limits={
            "/api/v1/solutions": 65_536,
            "/api/v1/workers/register": 8_192,
            "/api/v1/workers/deregister": 4_096,
            "/api/v1/heartbeat": 8_192,
            "/api/v1/work/heartbeat": 8_192,
        },
        default_limit=16_384,
    )
    app.add_middleware(SecurityHeadersMiddleware)

    # Donor-friendly rate limiters & 10s read cache
    register_ip_limiter = TokenBucketRateLimiter(rate_per_sec=10.0 / 60.0, capacity=20.0)
    work_worker_limiter = TokenBucketRateLimiter(rate_per_sec=60.0 / 60.0, capacity=15.0)
    work_ip_limiter = TokenBucketRateLimiter(rate_per_sec=600.0 / 60.0, capacity=120.0)
    solution_worker_limiter = TokenBucketRateLimiter(rate_per_sec=10.0 / 60.0, capacity=5.0)
    solution_ip_limiter = TokenBucketRateLimiter(rate_per_sec=60.0 / 60.0, capacity=15.0)
    read_ip_limiter = TokenBucketRateLimiter(rate_per_sec=120.0 / 60.0, capacity=40.0)
    export_limiter = TokenBucketRateLimiter(rate_per_sec=1.0 / 60.0, capacity=2.0)
    read_cache = TTLCache(ttl_seconds=10.0, max_items=128)
    problem_cache = TTLCache(ttl_seconds=10.0, max_items=256)
    exact_verify_semaphore = threading.Semaphore(1)
    app.state.read_cache = read_cache
    app.state.problem_cache = problem_cache
    app.state.exact_verify_semaphore = exact_verify_semaphore

    @app.post("/api/v1/workers/register", status_code=status.HTTP_200_OK)
    def register(
        req: WorkerRegisterRequest,
        request: Request,
        authorization: Optional[str] = Header(None),
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Dict[str, Any]:
        """Register or update a worker node handle and issue a per-worker bearer secret."""
        _enforce_rate_limit(register_ip_limiter, f"reg:{get_client_ip(request)}")
        clean_worker_id = req.worker_id.strip() if req.worker_id and req.worker_id.strip() else None

        result = register_worker(
            conn,
            username=req.username,
            client_type=req.client_type,
            worker_id=clean_worker_id,
            presented_secret=_extract_bearer(authorization),
            require_secret_on_existing=True,
        )
        return {
            "worker_id": result["worker_id"],
            "worker_secret": result["worker_secret"],
            "username": result["username"],
            "client_type": result["client_type"],
            "status": "registered",
        }

    @app.post("/api/v1/workers/deregister", status_code=status.HTTP_200_OK)
    def deregister(
        request: Request,
        req: WorkerDeregisterRequest,
        authorization: Optional[str] = Header(None),
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Dict[str, Any]:
        """Mark worker node as offline and clear its active leases on graceful shutdown."""
        _enforce_rate_limit(work_ip_limiter, f"dereg_ip:{get_client_ip(request)}")
        clean_worker_id = req.worker_id.strip() if req.worker_id else ""
        if clean_worker_id:
            _enforce_rate_limit(work_worker_limiter, f"dereg_w:{clean_worker_id}")
            _require_worker_auth(conn, clean_worker_id, authorization)
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE workers SET last_seen_at = datetime('now', '-10 minutes') WHERE id = ?",
                (clean_worker_id,),
            )
            cursor.execute(
                "DELETE FROM active_leases WHERE worker_id = ?",
                (clean_worker_id,),
            )
            conn.commit()
        return {"status": "deregistered"}

    @app.get("/api/v1/work")
    def get_work(
        request: Request,
        worker_id: str = Query(..., min_length=1, max_length=64),
        cores: int = Query(1, ge=1, le=128),
        lease_seconds: int = Query(300, ge=1, le=1800),
        tier: Optional[str] = Query(None),
        family: Optional[str] = Query(None, max_length=64),
        authorization: Optional[str] = Header(None),
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Any:
        """
        Lease a work unit via the multi-armed bandit scheduler.
        Returns HTTP 204 No Content with an empty body when no work is available.
        """
        clean_worker_id = worker_id.strip() if worker_id else ""
        if not clean_worker_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="worker_id cannot be empty",
            )
        _require_worker_auth(conn, clean_worker_id, authorization)
        _enforce_rate_limit(work_worker_limiter, f"work_w:{clean_worker_id}")
        _enforce_rate_limit(work_ip_limiter, f"work_ip:{get_client_ip(request)}")

        assignment = assign_work(
            conn,
            worker_id=clean_worker_id,
            cores=cores,
            lease_seconds=lease_seconds,
            tier_filter=tier,
            family_filter=family,
        )
        if assignment is None:
            return Response(status_code=status.HTTP_204_NO_CONTENT)

        assignment["timeout_seconds"] = assignment["lease_seconds"]
        return assignment

    @app.post("/api/v1/solutions", status_code=status.HTTP_200_OK)
    def submit_solution(
        req: SolutionSubmitRequest,
        request: Request,
        authorization: Optional[str] = Header(None),
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Any:
        """
        In-process geometric SAT verification and atomic solution commit.
        """
        clean_worker_id = req.worker_id.strip() if req.worker_id else ""
        if not clean_worker_id:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "rejected", "verified": False, "message": "worker_id cannot be empty"},
            )

        _require_worker_auth(conn, clean_worker_id, authorization)
        _enforce_rate_limit(solution_worker_limiter, f"sol_w:{clean_worker_id}")
        _enforce_rate_limit(solution_ip_limiter, f"sol_ip:{get_client_ip(request)}")

        if math.isnan(req.s) or math.isinf(req.s) or req.s <= 0.0 or req.s > 1e6:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "rejected", "verified": False, "message": "Metric s must be finite and within bounds."},
            )

        prob = get_problem(conn, req.problem)
        if not prob:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Problem not found",
            )

        prob_status = str(prob.get("status") or "").lower()
        if prob_status in ("proved_optimal", "trivial", "unsupported"):
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "rejected", "verified": False, "message": f"Problem is closed ({prob_status})."},
            )

        n_shapes = int(prob["n"])
        expected_coords = n_shapes * 3
        if len(req.coordinates) != expected_coords:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "rejected", "verified": False, "message": f"Expected {expected_coords} coordinates (3 * N)."},
            )

        for idx, val in enumerate(req.coordinates):
            if math.isnan(val) or math.isinf(val) or abs(val) > 1e9:
                return JSONResponse(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    content={"status": "rejected", "verified": False, "message": f"Coordinate at index {idx} is invalid."},
                )

        inner_token = prob["inner_token"]
        container_token = prob["container_token"]
        if not is_pair_supported(inner_token, container_token) or not is_problem_enabled(req.problem, inner_token, container_token):
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "rejected", "verified": False, "message": "Shape problem is disabled or unsupported."},
            )

        # Cheap pre-SAT rejection: only verify candidates that improve on best_s
        # or backfill missing verified geometry for an existing bound.
        current_best = prob.get("best_s")
        can_backfill_pre = False
        if current_best is not None:
            best_f = float(current_best)
            if req.s >= (best_f - RECORD_MIN_IMPROVEMENT):
                is_tie = abs(req.s - best_f) <= BACKFILL_METRIC_TOLERANCE
                can_backfill_pre = is_tie and not has_active_solution_geometry(conn, req.problem)
                if not can_backfill_pre:
                    return {
                        "status": "duplicate",
                        "verified": False,
                        "is_new_record": False,
                        "backfilled_geometry": False,
                        "metric_s": req.s,
                        "previous_best_s": current_best,
                        "message": "Not lower than current best record.",
                    }

        try:
            solver_s = inverse_friedman_metric(req.s, inner_token, container_token)
            sol_obj = Solution(
                path="<api>",
                N=n_shapes,
                inner_token=inner_token,
                container_token=container_token,
                S=float(solver_s),
                final_metric=float(req.s),
                values=[float(c) for c in req.coordinates],
            )
            res = verify_solution_obj(sol_obj, problem_str=req.problem, check_record=False, fast_fail=True)
        except Exception:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "rejected", "verified": False, "message": "Geometric verification failed."},
            )

        if not res.valid:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "rejected", "verified": False, "message": "Geometric verification failed (overlap or containment violation)."},
            )

        # Post-f64 authoritative strict-mp60 gate (1e-12 clearance; run_rational=False for Free F1 CPU safety)
        acquired = exact_verify_semaphore.acquire(timeout=5.0)
        if not acquired:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Verification busy, please retry.",
                headers={"Retry-After": "2"},
            )
        try:
            with localcontext() as ctx:
                ctx.prec = _VERIFY_EXACT.MP_PREC
                m_dec = Decimal(str(req.s))
                unit_m = _VERIFY_EXACT.mp_compute_friedman_metric(Decimal(1), inner_token, container_token)
                s_dec = m_dec / unit_m
            exact_res = _VERIFY_EXACT.verify_exact_payload(
                {
                    "N": n_shapes,
                    "inner_token": inner_token,
                    "container_token": container_token,
                    "S": str(s_dec),
                    "final_metric": str(req.s),
                    "values": [str(c) for c in req.coordinates],
                },
                tol=_VERIFY_EXACT.DEFAULT_MP_TOL,
                run_rational=False,
            )
        except Exception:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "rejected", "verified": False, "message": "Exact geometric verification failed."},
            )
        finally:
            exact_verify_semaphore.release()

        metric_tol = max(1e-12, 1e-13 * abs(float(res.metric)))
        if not exact_res.valid_mp60 or abs(exact_res.calc_metric - float(res.metric)) > metric_tol:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "rejected", "verified": False, "message": "Geometric verification failed at strict 1e-12 tolerance."},
            )

        cursor = conn.cursor()
        cursor.execute("SELECT username FROM workers WHERE id = ?", (clean_worker_id,))
        w_row = cursor.fetchone()
        username = (w_row["username"] if hasattr(w_row, "keys") else w_row[0]) if w_row else clean_worker_id

        improved = update_solution_record(
            conn=conn,
            problem_id=req.problem,
            worker_id=clean_worker_id,
            username=username,
            metric_s=res.metric,
            coordinates=req.coordinates,
            source_note=req.source_note,
            source_url=req.source_url,
        )
        backfilled = False
        if not improved and can_backfill_pre:
            backfilled = commit_backfill_solution(
                conn=conn,
                problem_id=req.problem,
                worker_id=clean_worker_id,
                username=username,
                metric_s=res.metric,
                coordinates=req.coordinates,
                source_note=req.source_note,
                source_url=req.source_url,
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

        return {
            "status": "accepted" if accepted else "duplicate",
            "verified": True,
            "is_new_record": improved,
            "backfilled_geometry": backfilled,
            "metric_s": res.metric,
            "previous_best_s": prob["best_s"],
            "source_note": req.source_note,
            "source_url": req.source_url,
            "message": msg,
        }

    @app.post("/api/v1/heartbeat", status_code=status.HTTP_200_OK)
    @app.post("/api/v1/work/heartbeat", status_code=status.HTTP_200_OK)
    def heartbeat(
        req: HeartbeatRequest,
        request: Request,
        authorization: Optional[str] = Header(None),
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Dict[str, Any]:
        """Record heartbeat and compute attempts for an active lease."""
        clean_worker_id = req.worker_id.strip() if req.worker_id else ""
        clean_work_id = req.work_id.strip() if req.work_id else ""
        if not clean_worker_id or not clean_work_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Identifiers cannot be empty",
            )
        _require_worker_auth(conn, clean_worker_id, authorization)
        _enforce_rate_limit(work_worker_limiter, f"hb_w:{clean_worker_id}")
        _enforce_rate_limit(work_ip_limiter, f"hb_ip:{get_client_ip(request)}")

        success = record_heartbeat(
            conn,
            work_id=clean_work_id,
            worker_id=clean_worker_id,
            attempts=req.attempts_completed,
            best_s=req.best_local_s,
            require_existing_lease=True,
            completed=req.completed,
        )

        cursor = conn.cursor()
        cursor.execute("SELECT total_attempts FROM workers WHERE id = ?", (clean_worker_id,))
        w_row = cursor.fetchone()
        total_attempts = (
            w_row["total_attempts"] if w_row and hasattr(w_row, "keys") else (w_row[0] if w_row else 0)
        )

        return {
            "status": "recorded" if success else "ignored",
            "total_worker_attempts": total_attempts,
        }

    @app.get("/api/v1/stats", status_code=status.HTTP_200_OK)
    def get_stats(
        request: Request,
        response: Response,
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Dict[str, Any]:
        """Return cluster-wide summary statistics."""
        _enforce_rate_limit(read_ip_limiter, f"read:{get_client_ip(request)}")
        response.headers["Cache-Control"] = "public, max-age=5"
        cached = read_cache.get("stats")
        if cached is not None:
            return cached

        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM problems")
        total_probs = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM workers")
        total_workers = cursor.fetchone()[0]

        # Active workers: nodes that checked in or heartbeat within the last 2 minutes
        cursor.execute(
            """
            SELECT COUNT(*) FROM workers
            WHERE last_seen_at >= datetime('now', '-2 minutes')
            """
        )
        active_workers = cursor.fetchone()[0]

        cursor.execute("SELECT COALESCE(SUM(total_attempts), 0) FROM problems")
        total_attempts = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM solutions")
        total_solutions = cursor.fetchone()[0]

        cursor.execute("SELECT COALESCE(SUM(records_broken), 0) FROM workers")
        records_broken = cursor.fetchone()[0]

        prob_stats = cursor.execute(
            f"""
            SELECT
                COALESCE(SUM(
                    CASE WHEN best_s IS NOT NULL AND reference_s IS NOT NULL
                              AND best_s < reference_s - ?
                              AND NOT {_UNBACKED_CIRCLE_IN_8_SQL}
                         THEN 1 ELSE 0 END
                ), 0),
                COALESCE(SUM(
                    CASE WHEN best_s IS NOT NULL AND reference_s IS NULL
                         THEN 1 ELSE 0 END
                ), 0),
                COALESCE(SUM(
                    CASE WHEN {_HAS_ACTIVE_COORDS_SQL}
                         THEN 1 ELSE 0 END
                ), 0),
                COALESCE(SUM(
                    CASE WHEN {_UNBACKED_CIRCLE_IN_8_SQL}
                         THEN 1 ELSE 0 END
                ), 0)
            FROM problems
            """,
            (
                RECORD_MIN_IMPROVEMENT,
                _CIRCLE_IN_8_INVERSION_PRODUCT,
                _ANOMALY_PRODUCT_TOL,
                _CIRCLE_IN_8_INVERSION_PRODUCT,
                _ANOMALY_PRODUCT_TOL,
            ),
        ).fetchone()
        tighter_bounds = prob_stats[0]
        first_solves = prob_stats[1]
        with_coords = prob_stats[2]
        flagged_anomalies = prob_stats[3]

        cursor.execute("SELECT COALESCE(tier, 'benchmark'), COUNT(*) FROM problems GROUP BY COALESCE(tier, 'benchmark')")
        tier_counts = {row[0]: row[1] for row in cursor.fetchall()}

        payload = {
            "total_problems": total_probs,
            "tier_counts": tier_counts,
            "active_workers": active_workers,
            "total_workers": total_workers,
            "total_attempts": total_attempts,
            "records_broken": records_broken,
            "tighter_bounds": tighter_bounds,
            "first_solves": first_solves,
            "with_coords": with_coords,
            "flagged_anomalies": flagged_anomalies,
            "verified_solutions": total_solutions,
        }
        read_cache.set("stats", payload)
        return payload

    @app.get("/api/v1/results/live", status_code=status.HTTP_200_OK)
    def get_results_live(
        request: Request,
        response: Response,
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Dict[str, Any]:
        """Return compact live delta updates, summary counts, and priority targets for /results."""
        _enforce_rate_limit(read_ip_limiter, f"read:{get_client_ip(request)}")
        response.headers["Cache-Control"] = "public, max-age=5"
        cached = read_cache.get("results_live")
        if cached is not None:
            return cached

        cursor = conn.cursor()
        counts_row = cursor.execute(
            f"""
            SELECT
                COUNT(*),
                COALESCE(SUM(CASE WHEN total_attempts > 0 OR best_s IS NOT NULL THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN best_s IS NOT NULL AND reference_s IS NOT NULL
                                       AND best_s < reference_s - ?
                                       AND NOT {_UNBACKED_CIRCLE_IN_8_SQL}
                                  THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN best_s IS NOT NULL AND reference_s IS NOT NULL
                                       AND best_s >= reference_s - ?
                                       AND ABS(best_s - reference_s) < 1e-4
                                  THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN best_s IS NOT NULL AND reference_s IS NULL THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN {_HAS_ACTIVE_COORDS_SQL} THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN LOWER(COALESCE(status, '')) = 'proved_optimal' THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN {_UNBACKED_CIRCLE_IN_8_SQL} THEN 1 ELSE 0 END), 0)
            FROM problems
            """,
            (
                RECORD_MIN_IMPROVEMENT,
                _CIRCLE_IN_8_INVERSION_PRODUCT,
                _ANOMALY_PRODUCT_TOL,
                RECORD_MIN_IMPROVEMENT,
                _CIRCLE_IN_8_INVERSION_PRODUCT,
                _ANOMALY_PRODUCT_TOL,
            ),
        ).fetchone()

        total_solutions = cursor.execute("SELECT COUNT(*) FROM solutions").fetchone()[0]
        records_broken = cursor.execute("SELECT COALESCE(SUM(records_broken), 0) FROM workers").fetchone()[0]

        update_rows = cursor.execute(
            f"""
            SELECT
                id, inner_token, container_token, n, best_s, reference_s, status, tier, total_attempts,
                CASE WHEN {_HAS_ACTIVE_COORDS_SQL} THEN 1 ELSE 0 END AS has_coords
            FROM problems
            WHERE total_attempts > 0 OR best_s IS NOT NULL
            ORDER BY tier ASC, inner_token ASC, container_token ASC, n ASC
            """
        ).fetchall()
        updates = []
        for r in update_rows:
            if hasattr(r, "keys"):
                row_dict = dict(r)
            else:
                row_dict = {
                    "id": r[0],
                    "inner_token": r[1],
                    "container_token": r[2],
                    "n": r[3],
                    "best_s": r[4],
                    "reference_s": r[5],
                    "status": r[6],
                    "tier": r[7],
                    "total_attempts": r[8],
                    "has_coords": r[9],
                }
            row_dict["has_coords"] = bool(row_dict.get("has_coords"))
            norm_inner = _normalize_shape_token(str(row_dict.get("inner_token") or ""))
            norm_container = _normalize_shape_token(str(row_dict.get("container_token") or ""))
            row_dict["canonical_id"] = f"{row_dict['n']}_{norm_inner}_in_{norm_container}"
            updates.append(row_dict)

        priority_rows = cursor.execute(
            f"""
            SELECT id, inner_token, container_token, n, best_s, reference_s, status, tier, total_attempts, density_rank
            FROM problems
            WHERE n >= 4
              AND LOWER(COALESCE(status, '')) NOT IN ('proved_optimal', 'trivial', 'unsupported')
              AND reference_s IS NOT NULL
              AND NOT (best_s IS NOT NULL AND best_s < reference_s - ?)
              AND NOT {_HAS_ACTIVE_COORDS_SQL}
              AND NOT {_UNBACKED_CIRCLE_IN_8_SQL}
            ORDER BY total_attempts ASC, COALESCE(density_rank, 1.0) ASC, n ASC, id ASC
            LIMIT 25
            """,
            (
                RECORD_MIN_IMPROVEMENT,
                _CIRCLE_IN_8_INVERSION_PRODUCT,
                _ANOMALY_PRODUCT_TOL,
            ),
        ).fetchall()
        priority_targets = [
            dict(r)
            if hasattr(r, "keys")
            else {
                "id": r[0],
                "inner_token": r[1],
                "container_token": r[2],
                "n": r[3],
                "best_s": r[4],
                "reference_s": r[5],
                "status": r[6],
                "tier": r[7],
                "total_attempts": r[8],
                "density_rank": r[9],
            }
            for r in priority_rows
        ]
        if len(priority_targets) < 25:
            remaining = 25 - len(priority_targets)
            existing_ids = {p["id"] for p in priority_targets}
            backfill_rows = cursor.execute(
                """
                SELECT id, inner_token, container_token, n, best_s, reference_s, status, tier, total_attempts, density_rank
                FROM problems
                WHERE reference_s IS NULL
                  AND best_s IS NULL
                  AND n >= 4
                  AND LOWER(COALESCE(status, '')) NOT IN ('proved_optimal', 'trivial', 'unsupported')
                ORDER BY total_attempts ASC, COALESCE(density_rank, 1.0) ASC, n ASC, id ASC
                LIMIT ?
                """,
                (remaining + len(existing_ids),),
            ).fetchall()
            for r in backfill_rows:
                row_dict = (
                    dict(r)
                    if hasattr(r, "keys")
                    else {
                        "id": r[0],
                        "inner_token": r[1],
                        "container_token": r[2],
                        "n": r[3],
                        "best_s": r[4],
                        "reference_s": r[5],
                        "status": r[6],
                        "tier": r[7],
                        "total_attempts": r[8],
                        "density_rank": r[9],
                    }
                )
                if row_dict["id"] not in existing_ids:
                    priority_targets.append(row_dict)
                    existing_ids.add(row_dict["id"])
                    if len(priority_targets) >= 25:
                        break

        for p_item in priority_targets:
            norm_inner = _normalize_shape_token(str(p_item.get("inner_token") or ""))
            norm_container = _normalize_shape_token(str(p_item.get("container_token") or ""))
            p_item["canonical_id"] = f"{p_item['n']}_{norm_inner}_in_{norm_container}"

        payload = {
            "summary": {
                "total_problems": counts_row[0],
                "total_attempted": counts_row[1],
                "tighter_bounds": counts_row[2],
                "matches_best_known": counts_row[3],
                "first_solves": counts_row[4],
                "with_coords": counts_row[5],
                "proved_optimal": counts_row[6],
                "flagged_anomalies": counts_row[7],
                "verified_solutions": total_solutions,
                "records_broken": records_broken,
            },
            "priority_targets": priority_targets,
            "updates": updates,
        }
        read_cache.set("results_live", payload)
        return payload

    @app.get("/api/v1/problems", status_code=status.HTTP_200_OK)
    def list_problems(
        request: Request,
        response: Response,
        tier: Optional[str] = Query(None),
        problem_status: Optional[str] = Query(None, alias="status"),
        inner: Optional[str] = Query(None),
        container: Optional[str] = Query(None),
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Dict[str, Any]:
        """List defined problems in the coordinator database with optional tier/shape filters."""
        _enforce_rate_limit(read_ip_limiter, f"read:{get_client_ip(request)}")
        response.headers["Cache-Control"] = "public, max-age=5"
        norm_inner = _normalize_shape_token(inner) if inner else None
        norm_container = _normalize_shape_token(container) if container else None
        cache_key = f"problems:{tier}:{problem_status}:{norm_inner}:{norm_container}:{limit}:{offset}"
        cached = read_cache.get(cache_key)
        if cached is not None:
            return cached

        where_clauses = []
        params: List[Any] = []
        if tier:
            where_clauses.append("LOWER(COALESCE(tier, 'benchmark')) = ?")
            params.append(tier.strip().lower())
        if problem_status:
            where_clauses.append("LOWER(COALESCE(status, '')) = ?")
            params.append(problem_status.strip().lower())
        if inner:
            candidates = _db_token_candidates(inner)
            placeholders = ", ".join("?" for _ in candidates)
            where_clauses.append(f"UPPER(inner_token) IN ({placeholders})")
            params.extend(candidates)
        if container:
            candidates = _db_token_candidates(container)
            placeholders = ", ".join("?" for _ in candidates)
            where_clauses.append(f"UPPER(container_token) IN ({placeholders})")
            params.extend(candidates)

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        cursor = conn.cursor()
        total = cursor.execute(f"SELECT COUNT(*) FROM problems {where_sql}", params).fetchone()[0]
        rows = cursor.execute(
            f"""
            SELECT
                id, inner_token, container_token, n, best_s, reference_s, status, tier, total_attempts,
                CASE WHEN {_HAS_ACTIVE_COORDS_SQL} THEN 1 ELSE 0 END AS has_coords
            FROM problems {where_sql}
            ORDER BY tier ASC, inner_token ASC, container_token ASC, n ASC
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset],
        ).fetchall()
        items = []
        for r in rows:
            row_dict = dict(r) if hasattr(r, "keys") else {
                "id": r[0], "inner_token": r[1], "container_token": r[2], "n": r[3],
                "best_s": r[4], "reference_s": r[5], "status": r[6], "tier": r[7],
                "total_attempts": r[8], "has_coords": r[9],
            }
            row_dict["has_coords"] = bool(row_dict.get("has_coords"))
            row_norm_inner = _normalize_shape_token(str(row_dict.get("inner_token") or ""))
            row_norm_container = _normalize_shape_token(str(row_dict.get("container_token") or ""))
            row_dict["canonical_id"] = f"{row_dict['n']}_{row_norm_inner}_in_{row_norm_container}"
            items.append(row_dict)
        payload = {"total": total, "limit": limit, "offset": offset, "items": items}
        read_cache.set(cache_key, payload)
        return payload

    @app.get("/api/v1/leaderboard", status_code=status.HTTP_200_OK)
    def get_leaderboard(
        request: Request,
        response: Response,
        limit: int = Query(100, ge=1, le=500),
        conn: sqlite3.Connection = Depends(get_db),
    ) -> List[Dict[str, Any]]:
        """Return contributor leaderboard ranked by records broken and attempts."""
        _enforce_rate_limit(read_ip_limiter, f"read:{get_client_ip(request)}")
        response.headers["Cache-Control"] = "public, max-age=5"
        cache_key = f"leaderboard:{limit}"
        cached = read_cache.get(cache_key)
        if cached is not None:
            return cached

        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                w.username,
                COALESCE(SUM(w.total_attempts), 0) AS total_attempts,
                COALESCE(SUM(w.records_broken), 0) AS records_broken,
                GROUP_CONCAT(DISTINCT w.client_type) AS client_types,
                COUNT(*) AS worker_count,
                MAX(w.last_seen_at) AS last_seen_at,
                CASE WHEN MAX(w.last_seen_at) >= datetime('now', '-10 minutes') THEN 1 ELSE 0 END AS is_active,
                (
                    SELECT COUNT(*)
                    FROM solutions s
                    JOIN problems p ON s.problem_id = p.id
                    WHERE s.worker_username = w.username
                      AND s.is_current_record = 1
                      AND s.coordinates_json IS NOT NULL
                      AND s.coordinates_json != ''
                      AND p.reference_s IS NOT NULL
                      AND s.metric_s < p.reference_s - ?
                ) AS tighter_bounds
            FROM workers w
            WHERE w.username IS NOT NULL AND TRIM(w.username) NOT IN ('', 'None')
            GROUP BY w.username
            ORDER BY records_broken DESC, total_attempts DESC, w.username ASC
            LIMIT ?
            """,
            (RECORD_MIN_IMPROVEMENT, limit),
        )
        rows = cursor.fetchall()
        payload = []
        for r in rows:
            if hasattr(r, "keys"):
                raw_types = r["client_types"]
                username = r["username"]
                total_attempts = r["total_attempts"]
                records_broken = r["records_broken"]
                worker_count = r["worker_count"]
                last_seen_at = r["last_seen_at"]
                is_active = bool(r["is_active"])
                tighter_bounds = r["tighter_bounds"]
            else:
                username, total_attempts, records_broken, raw_types, worker_count, last_seen_at, is_active, tighter_bounds = r
                is_active = bool(is_active)
            client_types = sorted({c.strip() for c in str(raw_types).split(",") if c and c.strip()}) if raw_types else []
            payload.append(
                {
                    "username": username,
                    "total_attempts": total_attempts,
                    "records_broken": records_broken,
                    "tighter_bounds": tighter_bounds,
                    "client_types": client_types,
                    "worker_count": worker_count,
                    "last_seen_at": str(last_seen_at) if last_seen_at is not None else None,
                    "is_active": is_active,
                }
            )
        read_cache.set(cache_key, payload)
        return payload

    @app.get("/api/v1/recent_solutions", status_code=status.HTTP_200_OK)
    def get_recent_solutions(
        request: Request,
        response: Response,
        limit: int = Query(20, ge=1, le=100),
        conn: sqlite3.Connection = Depends(get_db),
    ) -> List[Dict[str, Any]]:
        """Return the most recently verified packing solutions in descending order."""
        _enforce_rate_limit(read_ip_limiter, f"read:{get_client_ip(request)}")
        response.headers["Cache-Control"] = "public, max-age=5"
        cache_key = f"recent:{limit}"
        cached = read_cache.get(cache_key)
        if cached is not None:
            return cached
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT 
                s.id,
                s.problem_id,
                s.metric_s,
                s.worker_username,
                s.verified_at,
                s.is_current_record,
                s.source_note,
                s.source_url,
                p.n,
                p.inner_token,
                p.container_token,
                p.reference_s,
                p.status
            FROM solutions s
            LEFT JOIN problems p ON s.problem_id = p.id
            ORDER BY s.verified_at DESC, s.id DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = cursor.fetchall()
        results = []
        for r in rows:
            prob_id = r["problem_id"] if hasattr(r, "keys") else r[1]
            metric_s = float(r["metric_s"] if hasattr(r, "keys") else r[2])
            worker_username = r["worker_username"] if hasattr(r, "keys") else r[3]
            verified_at = r["verified_at"] if hasattr(r, "keys") else r[4]
            is_record = bool(r["is_current_record"] if hasattr(r, "keys") else r[5])
            source_note = r["source_note"] if hasattr(r, "keys") else r[6]
            source_url = r["source_url"] if hasattr(r, "keys") else r[7]
            n = r["n"] if hasattr(r, "keys") else r[8]
            inner_token = r["inner_token"] if hasattr(r, "keys") else r[9]
            container_token = r["container_token"] if hasattr(r, "keys") else r[10]
            ref_s = r["reference_s"] if hasattr(r, "keys") else r[11]
            diff = (metric_s - float(ref_s)) if (ref_s is not None) else None

            results.append({
                "id": r["id"] if hasattr(r, "keys") else r[0],
                "problem_id": prob_id,
                "n": n,
                "inner_token": inner_token,
                "container_token": container_token,
                "metric_s": round(metric_s, 6),
                "reference_s": round(float(ref_s), 6) if ref_s is not None else None,
                "diff": round(diff, 6) if diff is not None else None,
                "is_current_record": is_record,
                "worker_username": worker_username,
                "source_note": source_note,
                "source_url": source_url,
                "verified_at": str(verified_at),
            })
        read_cache.set(cache_key, results)
        return results

    @app.get("/api/v1/problems/{problem_id}", status_code=status.HTTP_200_OK)
    def get_problem_detail(
        request: Request,
        response: Response,
        problem_id: str,
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Dict[str, Any]:
        """Retrieve problem metadata and current record coordinates."""
        _enforce_rate_limit(read_ip_limiter, f"read:{get_client_ip(request)}")
        cache_key = f"problem:{problem_id}"
        cached = problem_cache.get(cache_key)
        if cached is not None:
            response.headers["Cache-Control"] = "public, max-age=5"
            return cached
        prob = get_problem(conn, problem_id)
        if not prob:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Problem '{problem_id}' not found",
            )

        cursor = conn.cursor()
        cursor.execute(
            "SELECT coordinates_json, source_note, source_url FROM solutions WHERE problem_id = ? AND is_current_record = 1",
            (problem_id,),
        )
        sol_row = cursor.fetchone()
        if sol_row:
            raw_coords = sol_row["coordinates_json"] if hasattr(sol_row, "keys") else sol_row[0]
            try:
                prob["coordinates"] = json.loads(raw_coords) if raw_coords else None
            except Exception:
                prob["coordinates"] = None
            prob["source_note"] = sol_row["source_note"] if hasattr(sol_row, "keys") else sol_row[1]
            prob["source_url"] = sol_row["source_url"] if hasattr(sol_row, "keys") else sol_row[2]
        else:
            prob["coordinates"] = None
            prob["source_note"] = None
            prob["source_url"] = None

        problem_cache.set(cache_key, prob)
        response.headers["Cache-Control"] = "public, max-age=5"
        return prob

    @app.get("/api/v1/export/db", status_code=status.HTTP_200_OK)
    def export_database_snapshot(
        request: Request,
        authorization: Optional[str] = Header(None),
        conn: sqlite3.Connection = Depends(get_db),
    ) -> StreamingResponse:
        """Create and stream an atomic online SQLite backup snapshot of the coordinator DB."""
        expected_token = os.environ.get("SHAPE_PACKING_BACKUP_TOKEN", "").strip()
        allow_unauth = os.environ.get("SHAPE_PACKING_ALLOW_UNAUTH_EXPORT", "0") == "1"
        if not expected_token:
            if not allow_unauth:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Database export token is not configured",
                )
        else:
            supplied = _extract_bearer(authorization)
            if not supplied or not hmac.compare_digest(supplied, expected_token):
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid backup token")
        _enforce_rate_limit(export_limiter, f"export:{get_client_ip(request)}")

        fd, tmp_path = tempfile.mkstemp(prefix="shape_packing_backup_", suffix=".db")
        os.close(fd)
        dest_conn = sqlite3.connect(tmp_path)
        backup_failed = False
        try:
            conn.backup(dest_conn)
        except Exception:
            backup_failed = True
            raise
        finally:
            dest_conn.close()
            if backup_failed and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

        def _stream_and_cleanup():
            try:
                with open(tmp_path, "rb") as f:
                    while True:
                        chunk = f.read(65_536)
                        if not chunk:
                            break
                        yield chunk
            finally:
                if os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass

        return StreamingResponse(
            _stream_and_cleanup(),
            media_type="application/x-sqlite3",
            headers={"Content-Disposition": 'attachment; filename="shape_packing.db"'},
        )

    return app


# Default application instance for standard ASGI servers (e.g. uvicorn)
app = create_app(
    db_path=os.environ.get("SHAPE_PACKING_DB_PATH", "shape_packing.db"),
    auto_seed=os.environ.get("SHAPE_PACKING_AUTO_SEED", "1") == "1",
)
