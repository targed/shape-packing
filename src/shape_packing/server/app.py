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
from contextlib import AsyncExitStack, asynccontextmanager
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any, Dict, Generator, List, Literal, Optional
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from starlette.routing import BaseRoute, Match, NoMatchFound
from starlette.types import ASGIApp, Receive, Scope, Send

from . import service
from .database import (
    BACKFILL_METRIC_TOLERANCE,
    RECORD_MIN_IMPROVEMENT,
    SUPPORTED_SHAPES,
    commit_backfill_solution,
    get_problem,
    has_active_solution_geometry,
    init_db,
    register_worker,
    resolve_sqlite_journal_mode,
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
from ..catalog import is_pair_supported, is_problem_enabled, normalize_token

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
    """Normalize legacy/word shape tokens to canonical API identifiers via catalog.normalize_token."""
    raw = (token or "").strip().upper()
    if raw == "TRIANGLE (ARBITRARY)":
        return "ARBITRARY_TRIANGLE"
    return normalize_token(raw)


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
    client_type: Literal["native", "wasm", "python", "web", "agent"] = "native"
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
    ai_model: Optional[str] = Field(default=None, max_length=80)
    ai_harness: Optional[str] = Field(default=None, max_length=80)

    @field_validator("source_note")
    @classmethod
    def _clean_source_note(cls, v: Optional[str]) -> Optional[str]:
        return sanitize_untrusted_text(v, 240)

    @field_validator("ai_model", "ai_harness")
    @classmethod
    def _clean_agent_meta(cls, v: Optional[str]) -> Optional[str]:
        return sanitize_untrusted_text(v, 80)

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
    Ensures lazy lock-guarded schema initialization for non-lifespan TestClient callers.
    """
    ensure_fn = getattr(request.app.state, "ensure_bootstrapped", None)
    if ensure_fn is not None:
        ensure_fn()
    db_path = getattr(request.app.state, "db_path", "shape_packing.db")
    conn = sqlite3.connect(db_path, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA synchronous = FULL;" if resolve_sqlite_journal_mode() == "DELETE" else "PRAGMA synchronous = NORMAL;")
    try:
        yield conn
    finally:
        conn.close()


class _ExactPathAsgiRoute(BaseRoute):
    """Route matching a single exact HTTP path without 307/404 trailing-slash redirects."""

    def __init__(self, path: str, asgi_app: ASGIApp) -> None:
        self.path = path
        self.asgi_app = asgi_app

    def matches(self, scope: Scope):
        if scope.get("type") == "http" and scope.get("path") == self.path:
            return Match.FULL, {}
        return Match.NONE, {}

    def url_path_for(self, name: str, /, **path_params: Any):
        raise NoMatchFound(name, path_params)

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self.asgi_app(scope, receive, send)


def create_app(
    db_path: str = "shape_packing.db",
    auto_seed: bool = False,
    enable_mcp: Optional[bool] = None,
) -> FastAPI:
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

    bootstrap_lock = threading.Lock()
    db_bootstrapped = False

    def _bootstrap_db() -> None:
        nonlocal db_bootstrapped
        if db_bootstrapped:
            return
        with bootstrap_lock:
            if db_bootstrapped:
                return
            init_conn = init_db(db_path)
            try:
                if auto_seed:
                    sync_problem_catalog(init_conn)
                sync_records_to_db(init_conn)
            except Exception as exc:
                logger.warning("Startup DB sync warning: %s", exc)
            finally:
                init_conn.close()
            db_bootstrapped = True

    _bootstrap_db()

    if enable_mcp is None:
        enable_mcp = os.environ.get("SHAPE_PACKING_MCP_ENABLED", "1").strip() != "0"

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
    raw_mcp_origins = os.environ.get("SHAPE_PACKING_MCP_ALLOWED_ORIGINS")
    if raw_mcp_origins is None:
        mcp_allowed_origins = set(default_origins + extra_origins)
    else:
        mcp_allowed_origins = {o.strip() for o in raw_mcp_origins.split(",") if o.strip()}

    raw_mcp_hosts = os.environ.get(
        "SHAPE_PACKING_MCP_ALLOWED_HOSTS",
        "shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net,localhost:*,127.0.0.1:*,[::1]:*,testserver",
    )
    mcp_allowed_hosts = [h.strip() for h in raw_mcp_hosts.split(",") if h.strip()]
    try:
        hourly_cpu_limit = float(os.environ.get("SHAPE_PACKING_VERIFY_EXACT_HOURLY_CPU_SEC", "600"))
    except ValueError:
        hourly_cpu_limit = 600.0

    # Shared rate limiters, caches, and single-slot exact verifier semaphore
    register_ip_limiter = TokenBucketRateLimiter(rate_per_sec=10.0 / 60.0, capacity=20.0)
    work_worker_limiter = TokenBucketRateLimiter(rate_per_sec=60.0 / 60.0, capacity=15.0)
    work_ip_limiter = TokenBucketRateLimiter(rate_per_sec=600.0 / 60.0, capacity=120.0)
    solution_worker_limiter = TokenBucketRateLimiter(rate_per_sec=10.0 / 60.0, capacity=5.0)
    solution_ip_limiter = TokenBucketRateLimiter(rate_per_sec=60.0 / 60.0, capacity=15.0)
    read_ip_limiter = TokenBucketRateLimiter(rate_per_sec=120.0 / 60.0, capacity=40.0)
    claim_ip_limiter = TokenBucketRateLimiter(rate_per_sec=20.0 / 60.0, capacity=10.0)
    graveyard_worker_limiter = TokenBucketRateLimiter(rate_per_sec=5.0 / 60.0, capacity=5.0)
    graveyard_ip_limiter = TokenBucketRateLimiter(rate_per_sec=10.0 / 3600.0, capacity=10.0)
    export_limiter = TokenBucketRateLimiter(rate_per_sec=1.0 / 60.0, capacity=2.0)
    read_cache = TTLCache(ttl_seconds=10.0, max_items=128)
    problem_cache = TTLCache(ttl_seconds=10.0, max_items=256)
    exact_verify_semaphore = threading.Semaphore(1)

    mcp_server_obj = None
    mcp_asgi_app = None
    if enable_mcp:
        from .mcp_server import build_mcp_app

        mcp_server_obj, mcp_asgi_app = build_mcp_app(
            db_path=db_path,
            allowed_origins=mcp_allowed_origins,
            allowed_hosts=mcp_allowed_hosts,
            read_cache=read_cache,
            problem_cache=problem_cache,
            limiters={
                "read_ip": read_ip_limiter,
                "solution_ip": solution_ip_limiter,
                "solution_worker": solution_worker_limiter,
                "claim_ip": claim_ip_limiter,
                "graveyard_worker": graveyard_worker_limiter,
                "graveyard_ip": graveyard_ip_limiter,
            },
            exact_semaphore=exact_verify_semaphore,
            verify_exact_mod=_VERIFY_EXACT,
            hourly_cpu_limit_sec=hourly_cpu_limit,
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        _bootstrap_db()
        async with AsyncExitStack() as stack:
            if mcp_server_obj is not None:
                await stack.enter_async_context(mcp_server_obj.session_manager.run())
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
    app.state.ensure_bootstrapped = _bootstrap_db
    app.state.mcp_enabled = bool(enable_mcp)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=default_origins + extra_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Mcp-Method", "Mcp-Name", "Mcp-Protocol-Version"],
    )
    app.add_middleware(
        BodySizeLimitMiddleware,
        path_limits={
            "/api/v1/solutions": 65_536,
            "/api/v1/workers/register": 8_192,
            "/api/v1/workers/deregister": 4_096,
            "/api/v1/heartbeat": 8_192,
            "/api/v1/work/heartbeat": 8_192,
            "/mcp": 65_536,
            "/mcp/": 65_536,
        },
        default_limit=16_384,
    )
    app.add_middleware(SecurityHeadersMiddleware)

    app.state.read_cache = read_cache
    app.state.problem_cache = problem_cache
    app.state.exact_verify_semaphore = exact_verify_semaphore
    if mcp_asgi_app is not None:
        app.router.routes.append(_ExactPathAsgiRoute("/mcp", mcp_asgi_app))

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

        try:
            result = register_worker(
                conn,
                username=req.username,
                client_type=req.client_type,
                worker_id=clean_worker_id,
                presented_secret=_extract_bearer(authorization),
                require_secret_on_existing=True,
            )
        except PermissionError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=str(exc) or "Worker key revoked",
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
                "DELETE FROM active_leases WHERE worker_id = ? AND lease_kind = 'worker'",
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

        _enforce_rate_limit(solution_ip_limiter, f"sol_ip:{get_client_ip(request)}")
        _require_worker_auth(conn, clean_worker_id, authorization)
        _enforce_rate_limit(solution_worker_limiter, f"sol_w:{clean_worker_id}")

        code, body = service.submit_candidate_payload(
            conn=conn,
            worker_id=clean_worker_id,
            problem_id=req.problem,
            metric_s=req.s,
            coordinates=req.coordinates,
            verify_exact_mod=_VERIFY_EXACT,
            exact_semaphore=exact_verify_semaphore,
            read_cache=read_cache,
            problem_cache=problem_cache,
            source_note=req.source_note,
            source_url=req.source_url,
            ai_model=req.ai_model,
            ai_harness=req.ai_harness,
        )
        if code == 404:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=body.get("detail", "Problem not found"))
        if code == 429:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=body.get("detail", "Verification busy, please retry."),
                headers={"Retry-After": "2"},
            )
        if code != 200:
            return JSONResponse(status_code=code, content=body)
        return body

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
                CASE WHEN MAX(CASE WHEN w.revoked_at IS NULL THEN w.last_seen_at END) >= datetime('now', '-10 minutes') THEN 1 ELSE 0 END AS is_active,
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

    @app.get("/api/v1/open-problems", status_code=status.HTTP_200_OK)
    def get_open_problems(
        request: Request,
        response: Response,
        family: Optional[str] = Query(None, max_length=64),
        tier: Optional[str] = Query(None, max_length=32),
        min_n: int = Query(4, ge=1, le=100),
        max_n: Optional[int] = Query(None, ge=1, le=100),
        min_gap_pct: Optional[float] = Query(None, ge=0.0, le=100.0),
        include_unsolved: bool = Query(False),
        limit: int = Query(10, ge=1, le=50),
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Any:
        """Ranked open packing targets (JSON default; Accept: text/markdown returns compact table)."""
        _enforce_rate_limit(read_ip_limiter, f"read:{get_client_ip(request)}")
        response.headers["Cache-Control"] = "public, max-age=5"
        payload = service.query_open_targets(
            conn,
            family=family,
            tier=tier,
            min_n=min_n,
            max_n=max_n,
            min_gap_pct=min_gap_pct,
            include_unsolved=include_unsolved,
            limit=limit,
            read_cache=read_cache,
        )
        accept = (request.headers.get("accept") or "").lower()
        if "text/markdown" in accept:
            return Response(
                content=service.format_open_targets_markdown(payload),
                media_type="text/markdown",
                headers={"Cache-Control": "public, max-age=5"},
            )
        return payload

    @app.get("/api/v1/graveyard", status_code=status.HTTP_200_OK)
    def get_graveyard(
        request: Request,
        response: Response,
        scope_type: Optional[str] = Query(None, max_length=16),
        scope_id: Optional[str] = Query(None, max_length=80),
        limit: int = Query(20, ge=1, le=100),
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Dict[str, Any]:
        """Read untrusted graveyard entries (stays online when writes are disabled)."""
        _enforce_rate_limit(read_ip_limiter, f"read:{get_client_ip(request)}")
        response.headers["Cache-Control"] = "public, max-age=5"
        return service.list_graveyard_entries(conn, scope_type=scope_type, scope_id=scope_id, limit=limit)

    @app.get("/api/v1/targets/{problem_id}", status_code=status.HTTP_200_OK)
    def get_target_spec(
        request: Request,
        response: Response,
        problem_id: str,
        conn: sqlite3.Connection = Depends(get_db),
    ) -> Dict[str, Any]:
        """Canonical problem spec including vertices, S-to-s factor, active coords, and untrusted attribution."""
        _enforce_rate_limit(read_ip_limiter, f"read:{get_client_ip(request)}")
        payload = service.get_problem_spec_payload(conn, problem_id, problem_cache=problem_cache)
        if payload is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Problem '{problem_id}' not found",
            )
        response.headers["Cache-Control"] = "public, max-age=5"
        return payload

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
