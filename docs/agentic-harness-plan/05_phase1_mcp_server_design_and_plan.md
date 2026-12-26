# Phase 1: Embedded MCP Server (`2026-07-28`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `subagent-driven-development` (recommended) or `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mount a thin, stateless, `2026-07-28`-compliant Streamable HTTP `/mcp` endpoint inside the existing FastAPI coordinator using the official `mcp` Python SDK v2 (`MCPServer`), exposing **6 curated tools** and **1 canonical resource** backed by `src/shape_packing/server/service.py`.

**Architecture:** Zero new Azure services, zero separate Node/Rust processes, zero OpenAPI auto-wrapping. Mounted via an **exact-path ASGI route** (avoiding Starlette `Mount` 307/404 trailing-slash redirects!), protected by `TransportSecuritySettings` (`allowed_hosts` — avoiding HTTP 421 on Azure!), a hardened `McpGuardMiddleware` (duplicate-header rejection, 405 on non-POST/OPTIONS, 415 on compressed/non-JSON bodies, batch-array rejection, strict SEP-2243 matching, inline 64 KiB cap), header-only Bearer auth, `f64`-only public `verify_packing` (optional `strict_exact` strictly `N <= 40` under shared `Semaphore(1)` + hourly CPU cap), and lazy lock-guarded `_bootstrap_db()` + `lifespan` `AsyncExitStack` for `session_manager.run()`.

**Tech Stack:** Python 3.12, `fastapi>=0.100.0,<0.142.0`, official `mcp` Python SDK v2 (`MCPServer`, exact pinned version after Task 1 spike), `pytest`, Starlette `TestClient`.

**Spec:** [00_README_and_executive_verdict.md](00_README_and_executive_verdict.md), [02_architecture_and_build_vs_reuse.md](02_architecture_and_build_vs_reuse.md), [06_phase1_api_leases_auth_and_graveyard.md](06_phase1_api_leases_auth_and_graveyard.md), [09_security_threat_model_and_abuse_mitigation.md](09_security_threat_model_and_abuse_mitigation.md).

## Global Constraints

- **Depends on Gate 0 ([Doc 03](03_phase0_verifier_and_security_hardening.md)) and [Doc 06 Phase 1](06_phase1_api_leases_auth_and_graveyard.md#phase-1-minimal-implementation-plan) (`service.py`, `ranker.py` helper, minimal DB migration).**
- Spec target: **`2026-07-28` stateless Streamable HTTP** (backward-compatible with `2025-11-25` via official SDK). No Roots, Sampling, Logging, `Last-Event-ID`, or `Mcp-Session-Id`.
- **Single-worker process** on Azure Free F1 (`1 GB RAM`, `60 CPU-min/day`); projected RSS **<= 250 MiB** at Gate 1.
- **No remote prompt prose:** Typed JSON data only; every user-supplied text field (`worker_username`, `source_note`, `source_url`, `ai_model`, `ai_harness`) is tagged untrusted.
- **Token budget:** `tools/list` JSON **<= 2,000 tokens (`<= 8,000` chars)** in Phase 1 (6 tools).
- **Kill switch:** `SHAPE_PACKING_MCP_ENABLED=0` disables `/mcp` cleanly; all `/api/v1/*` routes remain unaffected.
- **Exact env var semantics:**
  - `SHAPE_PACKING_MCP_ENABLED`: defaults to `"1"` (explicit `"0"` disables `/mcp`).
  - `SHAPE_PACKING_MCP_ALLOWED_ORIGINS`: if **unset** (`None`), defaults to `default_origins + SHAPE_PACKING_ALLOWED_ORIGINS`; if set to explicit `""`, allows **zero** browser Origins (CLI/IDE clients without `Origin` still work!).
  - `SHAPE_PACKING_MCP_ALLOWED_HOSTS`: comma-separated `Host` allowlist (defaults to `shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net,localhost:*,127.0.0.1:*,[::1]:*,testserver`).
  - `SHAPE_PACKING_VERIFY_EXACT_HOURLY_CPU_SEC`: defaults to `"600"` (`"0"` disables remote `strict-mp60` on `verify_packing`).
- **No secrets committed** in `.mcp.json`, `.cursor/mcp.json`, or `.vscode/mcp.json`.

---

## 1. Curated Phase 1 Tool & Resource Surface (6 Tools + 1 Resource)

*(Phase 2 adds `claim_target` and `log_graveyard_attempt` — see [Doc 06 §Phase 2](06_phase1_api_leases_auth_and_graveyard.md#phase-2-trigger-gated-blueprint-agent-leases--graveyard).)*

| Primitive | Name | Auth | Annotations | Rate Limit (**stacked** IP + key!) | Purpose |
|---|---|---|---|---|---|
| Tool | `list_open_targets` | Public | `readOnlyHint=True, idempotentHint=True, openWorldHint=False` | `60/min IP` | Ranked open targets (`N >= 4` default; excludes `proved_optimal`/`trivial`/`unsupported` & unbacked `CIRCLE_in_8`). Filters: `family`, `tier`, `min_n`, `max_n`, `min_gap_pct`, `include_unsolved`, `limit (1..25=10)`. Labels `gap_basis: "area_lower_bound"`. |
| Tool | `list_problem_families` | Public | `readOnlyHint=True, idempotentHint=True, openWorldHint=False` | `60/min IP` | Compact summary across 197 active catalog families (`search`, `tier`, `limit 1..50=25`). |
| Tool | `get_problem_spec` | Public | `readOnlyHint=True, idempotentHint=True, openWorldHint=False` | `60/min IP` | Canonical vertices, `S`↔`s` factor (`two_s_L_rule` bool), `lower_bound_s`, `best_s`, `reference_s`, `status`, active incumbent `coordinates` (max ~6.2 KB), plus `untrusted: true` user fields. |
| Tool | `get_recent_activity` | Public | `readOnlyHint=True, idempotentHint=True, openWorldHint=False` | `60/min IP` | Newly improved bounds (`>= 1e-5`), recent verified solves, active workers, leaderboard top `limit (1..20=10)`. |
| Tool | `verify_packing` | Public (Bearer header optional — resolves via `resolve_worker_id_by_secret`!) | `readOnlyHint=True, idempotentHint=True, openWorldHint=False` | **`6/min IP (burst 2)` ALWAYS enforced** + optional `12/min key` (never bypasses IP cap!) + shared `Semaphore(1)` + `600 s/hr` cap | Runs **`f64` fast-fail** by default (`strict_exact=False`). When `strict_exact=True` AND `N <= 40` AND budget available, runs `strict-mp60` (`run_rational=False`); for `N > 40`, returns `f64` result + hint to run `python3 scripts/verify_exact.py` locally! `coordinates`: `min_length=3, max_length=600`. |
| Tool | `submit_packing` | **Required:** HTTP `Authorization: Bearer <worker_secret>` (NEVER a tool arg!) | `readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False` | **Shares** `solution_worker_limiter` (`10/min, burst 5`) + `solution_ip_limiter` (`60/min, burst 15`) with REST `/api/v1/solutions`! | Rejects closed problems, verifies `f64` → `strict-mp60` (`run_rational=False`, shared `Semaphore(1)`), enforces `>= 1e-5` (or backfill), stores `ai_model`/`ai_harness`/`verification_tier`, clears caches. `coordinates`: `min_length=3, max_length=600`. |
| Resource | `shape-packing://spec/format` | Public | Read-only Markdown | `60/min IP` | Canonical coordinate schema, radians/CCW rules, `S` vs `s` table, tolerance tiers, `verify_exact.py` CLI usage. |

> **Why share `solution_worker_limiter` & `solution_ip_limiter` across REST and `/mcp`?** Prevents double-spending rate limits by alternating `/api/v1/solutions` and MCP `submit_packing`.

---

## 2. File Structure

- Modify: `requirements-server.txt`, `pyproject.toml`, `requirements.txt`, `uv.lock` (add exact pinned `mcp==2.x.y`)
- Create: `src/shape_packing/server/mcp_server.py`
- Modify: `src/shape_packing/server/app.py` (lazy lock-guarded `_bootstrap_db()` + `lifespan` `AsyncExitStack`, exact `/mcp` `Route`, shared `exact_verify_semaphore`, `/mcp` `BodySizeLimitMiddleware` `65_536 B`, CORS `allow_headers` += `Mcp-Method`, `Mcp-Name`, `Mcp-Protocol-Version`)
- Create: `tests/test_mcp_server.py`
- Modify (ONLY after Gate 1 passes!): `site/public/llms.txt`, `site/public/join.txt`, `docs/08_distributed_system.md`

---

### Task 1: 15-Minute `mcp` v2 Compatibility Spike & Pin

**Files:**
- Modify: `requirements-server.txt`, `requirements.txt`, `pyproject.toml`, `uv.lock`

**Interfaces:**
- Consumes: PyPI `mcp>=2.0.0,<3.0.0`.
- Produces: Verified pinned `mcp==2.x.y` and confirmed signatures for `MCPServer`, `TransportSecuritySettings`, `streamable_http_app`, `session_manager.run()`, HTTP-header access on tool calls, and `SEP-2549` cache hints (`ttlMs`/`cacheScope`).

- [ ] **Step 1: Install in `.venv` and inspect exact `mcp` v2 API**

Run:
```bash
. .venv/bin/activate
pip install "mcp>=2.0.0,<3.0.0"
python3 - <<'PY'
import inspect, mcp
from mcp.server.mcpserver import MCPServer
print("version:", getattr(mcp, "__version__", "?"))
print("init:", inspect.signature(MCPServer.__init__))
print("streamable_http_app:", inspect.signature(MCPServer.streamable_http_app))
try:
    from mcp.server.transport_security import TransportSecuritySettings
    print("TransportSecuritySettings:", inspect.signature(TransportSecuritySettings.__init__))
except Exception as e:
    print("TransportSecuritySettings import:", e)
PY
```

- [ ] **Step 2: Run 20-line throwaway smoke test** verifying:
  1. Non-localhost `Host: shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net` returns `200` (NOT `421 Misdirected Request`) when configured in `TransportSecuritySettings.allowed_hosts`.
  2. How tool handlers reliably read per-request `Authorization` & client IP (prefer SDK `ctx.request_context.request.headers` if exposed — fall back to `ContextVar` **only** if a 2-concurrent-client test proves zero `None` and zero cross-talk!).
  3. Whether `mcp` v2 natively emits `SEP-2549` `ttlMs`/`cacheScope` on `tools/list` / `resources/read` (if not yet supported by the SDK patch release, omit `ttlMs` claims from docs until supported!).
  4. Process RSS delta (`resource.getrusage(RUSAGE_SELF).ru_maxrss / 1024` before & after importing `mcp`).
- [ ] **Step 3: Pin exact `mcp==2.x.y`** in `requirements-server.txt`, `requirements.txt`, `pyproject.toml`, and regenerate `uv.lock`.
- [ ] **Step 4: Commit**

```bash
git add requirements-server.txt requirements.txt pyproject.toml uv.lock
git commit -m "chore(deps): pin official mcp Python SDK v2 after compatibility spike"
```

---

### Task 2: Implement `src/shape_packing/server/mcp_server.py`

**Files:**
- Create: `src/shape_packing/server/mcp_server.py`
- Test: `tests/test_mcp_server.py`

**Interfaces:**
- Consumes:
  - `src/shape_packing/server/service.py`: `query_open_targets`, `query_families`, `get_problem_spec_payload`, `get_recent_activity_payload`, `verify_candidate_payload`, `submit_candidate_payload`, `format_spec_markdown`.
  - `src/shape_packing/server/database.py`: `resolve_worker_id_by_secret`, `verify_worker_secret`.
  - `src/shape_packing/server/security.py`: `TTLCache`, `TokenBucketRateLimiter`, `get_client_ip`.
- Produces:
  - `McpGuardMiddleware(app: ASGIApp, allowed_origins: Set[str], max_body_bytes: int = 65_536)`
  - `build_mcp_app(db_path: str, allowed_origins: Set[str], allowed_hosts: List[str], read_cache: TTLCache, problem_cache: TTLCache, limiters: Dict[str, TokenBucketRateLimiter], exact_semaphore: threading.Semaphore, hourly_cpu_limit_sec: float) -> Tuple[MCPServer, ASGIApp]`

- [ ] **Step 1: Write failing tests in `tests/test_mcp_server.py`**

```python
import concurrent.futures
import json
import sqlite3
from fastapi.testclient import TestClient
from src.shape_packing.server.app import create_app


def _seed_two_squares(db_file: str) -> None:
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO problems (id, inner_token, container_token, n, best_s, status, tier) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2_4_in_4", "4", "4", 2, None, "unattempted", "benchmark"),
    )
    conn.execute(
        "INSERT INTO problems (id, inner_token, container_token, n, best_s, status, tier) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("1_4_in_4", "4", "4", 1, 1.0, "proved_optimal", "benchmark"),
    )
    conn.commit()
    conn.close()


def _rpc(client: TestClient, method: str, params=None, headers=None):
    hdrs = {"Content-Type": "application/json", "Accept": "application/json", "Mcp-Method": method}
    if params and isinstance(params, dict) and "name" in params:
        hdrs["Mcp-Name"] = params["name"]
    if headers:
        hdrs.update(headers)
    return client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, headers=hdrs)


def test_mcp_exact_path_no_redirect_and_azure_host_allowed(tmp_path):
    db_file = str(tmp_path / "m.db")
    app = create_app(db_path=db_file, auto_seed=False, enable_mcp=True)
    with TestClient(app) as client:
        r = _rpc(client, "tools/list", headers={"Host": "shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net"})
        assert r.status_code == 200  # NOT 307, NOT 404, NOT 421!
        tools = r.json()["result"]["tools"]
        names = {t["name"] for t in tools}
        assert names == {
            "list_open_targets", "list_problem_families", "get_problem_spec",
            "get_recent_activity", "verify_packing", "submit_packing",
        }
        assert all("annotations" in t for t in tools)
        assert len(json.dumps(tools)) <= 8_000


def test_mcp_guard_blocks_bad_methods_origins_duplicates_batches_and_gzip(tmp_path):
    db_file = str(tmp_path / "m.db")
    app = create_app(db_path=db_file, auto_seed=False, enable_mcp=True)
    with TestClient(app) as client:
        for verb in ("GET", "DELETE", "PUT", "PATCH", "HEAD"):
            assert client.request(verb, "/mcp").status_code == 405
        assert _rpc(client, "tools/list", headers={"Origin": "https://evil.example"}).status_code == 403
        assert _rpc(client, "tools/list", headers={"Mcp-Method": "resources/list"}).status_code == 400
        # JSON-RPC batch array rejected
        r_batch = client.post(
            "/mcp",
            content=json.dumps([{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}]),
            headers={"Content-Type": "application/json", "Mcp-Method": "tools/list"},
        )
        assert r_batch.status_code == 400
        # Compressed body rejected
        r_gz = client.post("/mcp", content=b"\x1f\x8b", headers={"Content-Type": "application/json", "Content-Encoding": "gzip"})
        assert r_gz.status_code == 415
        # Oversized body rejected
        r_big = client.post("/mcp", content=" " * 70_000, headers={"Content-Type": "application/json"})
        assert r_big.status_code == 413


def test_mcp_duplicate_origin_header_rejected_at_asgi_layer(tmp_path):
    import asyncio
    from src.shape_packing.server.mcp_server import McpGuardMiddleware
    sent = []
    async def dummy(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})
    mw = McpGuardMiddleware(dummy, allowed_origins={"https://targed.github.io"})
    scope = {
        "type": "http", "method": "POST", "path": "/mcp",
        "headers": [
            (b"content-type", b"application/json"),
            (b"origin", b"https://evil.example"),
            (b"origin", b"https://targed.github.io"),
        ],
    }
    async def recv():
        return {"type": "http.request", "body": b"{}", "more_body": False}
    async def send(msg):
        sent.append(msg)
    asyncio.run(mw(scope, recv, send))
    assert sent[0]["status"] == 400


def test_mcp_submit_auth_header_only_and_concurrent_isolation(tmp_path):
    db_file = str(tmp_path / "m.db")
    app = create_app(db_path=db_file, auto_seed=False, enable_mcp=True)
    _seed_two_squares(db_file)
    with TestClient(app) as client:
        w1 = client.post("/api/v1/workers/register", json={"username": "agent1", "client_type": "agent"}).json()
        w2 = client.post("/api/v1/workers/register", json={"username": "agent2", "client_type": "agent"}).json()
        # Unauthenticated fails
        r_noauth = _rpc(client, "tools/call", {"name": "submit_packing", "arguments": {
            "worker_id": w1["worker_id"], "problem": "2_4_in_4", "s": 5.0,
            "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0],
        }})
        assert r_noauth.json()["result"]["isError"] is True
        # Extra worker_secret arg rejected
        r_arg = _rpc(client, "tools/call", {"name": "submit_packing", "arguments": {
            "worker_id": w1["worker_id"], "worker_secret": w1["worker_secret"],
            "problem": "2_4_in_4", "s": 5.0, "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0],
        }})
        assert r_arg.json().get("error") or r_arg.json()["result"]["isError"] is True
        # Concurrent calls with distinct Bearer tokens must not cross-talk
        def call_as(w, s_val):
            return _rpc(client, "tools/call", {"name": "submit_packing", "arguments": {
                "worker_id": w["worker_id"], "problem": "2_4_in_4", "s": s_val,
                "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0],
            }}, headers={"Authorization": f"Bearer {w['worker_secret']}"})
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(call_as, w1, 5.0)
            f2 = pool.submit(call_as, w2, 4.9)
            r1, r2 = f1.result(), f2.result()
        assert r1.status_code == 200 and r2.status_code == 200
        j1, j2 = r1.json()["result"], r2.json()["result"]
        assert j1.get("isError") is not True and j2.get("isError") is not True
        check_conn = sqlite3.connect(db_file)
        try:
            owners = {row[0] for row in check_conn.execute("SELECT worker_id FROM solutions WHERE problem_id = '2_4_in_4'").fetchall()}
        finally:
            check_conn.close()
        assert w2["worker_id"] in owners and (w1["worker_id"] in owners or j1["structuredContent"]["status"] in ("accepted", "duplicate"))
```

- [ ] **Step 2: Run failing tests** — `pytest tests/test_mcp_server.py -v` (Expected: `ModuleNotFoundError: mcp_server`).
- [ ] **Step 3: Implement `src/shape_packing/server/mcp_server.py`**

Core hardened `McpGuardMiddleware` + `build_mcp_app` contract:
```python
from __future__ import annotations

import contextvars
import json
import sqlite3
import threading
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import service
from .database import resolve_worker_id_by_secret
from .security import TTLCache, TokenBucketRateLimiter, get_client_ip

_req_auth: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("mcp_auth", default=None)
_req_ip: contextvars.ContextVar[str] = contextvars.ContextVar("mcp_ip", default="unknown")

_SINGLETON_HEADERS = ("origin", "authorization", "mcp-method", "mcp-name", "content-length", "content-encoding", "content-type", "host", "mcp-protocol-version")


class HourlyCpuBudget:
    def __init__(self, limit_seconds: float, shared_semaphore: threading.Semaphore) -> None:
        self.limit = max(0.0, float(limit_seconds))
        self.semaphore = shared_semaphore
        self._window_start = time.monotonic()
        self._used = 0.0
        self._lock = threading.Lock()

    def has_budget(self) -> bool:
        with self._lock:
            now = time.monotonic()
            if now - self._window_start >= 3600.0:
                self._window_start = now
                self._used = 0.0
            return self._used < self.limit

    def record(self, elapsed: float) -> None:
        with self._lock:
            self._used += max(0.0, elapsed)


class McpGuardMiddleware:
    """Stateless /mcp guard: method allowlist, duplicate-header ban, Origin 403, 415/413, SEP-2243 check."""

    def __init__(self, app: ASGIApp, allowed_origins: Set[str], max_body_bytes: int = 65_536) -> None:
        self.app = app
        self.allowed_origins = {o.rstrip("/").lower() for o in allowed_origins if o}
        self.max_body_bytes = int(max_body_bytes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET").upper()
        if method == "OPTIONS":
            await self.app(scope, receive, send)
            return
        if method != "POST":
            resp = JSONResponse({"detail": "Method Not Allowed (stateless POST /mcp only)"}, status_code=405, headers={"Allow": "POST, OPTIONS"})
            await resp(scope, receive, send)
            return

        multi: Dict[str, List[str]] = defaultdict(list)
        for k, v in scope.get("headers", []):
            multi[k.decode("latin1").lower()].append(v.decode("latin1"))

        for hdr in _SINGLETON_HEADERS:
            if len(multi.get(hdr, [])) > 1:
                await JSONResponse({"detail": f"Duplicate {hdr} header rejected"}, status_code=400)(scope, receive, send)
                return

        ce = (multi.get("content-encoding", ["identity"])[0] or "identity").strip().lower()
        if ce != "identity":
            await JSONResponse({"detail": "Unsupported Content-Encoding"}, status_code=415)(scope, receive, send)
            return

        ct = (multi.get("content-type", [""])[0] or "").split(";")[0].strip().lower()
        if ct != "application/json":
            await JSONResponse({"detail": "Content-Type must be application/json"}, status_code=415)(scope, receive, send)
            return

        if "origin" in multi:
            origin = (multi["origin"][0] or "").strip().rstrip("/").lower()
            if not origin or origin not in self.allowed_origins:
                await JSONResponse({"detail": "Forbidden Origin"}, status_code=403)(scope, receive, send)
                return

        chunks: List[bytes] = []
        total = 0
        while True:
            msg = await receive()
            if msg["type"] != "http.request":
                await JSONResponse({"detail": "Client disconnected"}, status_code=400)(scope, receive, send)
                return
            chunk = msg.get("body", b"")
            total += len(chunk)
            if total > self.max_body_bytes:
                await JSONResponse({"detail": "Request payload too large"}, status_code=413)(scope, receive, send)
                return
            chunks.append(chunk)
            if not msg.get("more_body", False):
                break
        raw_body = b"".join(chunks)

        try:
            parsed = json.loads(raw_body)
        except Exception:
            await JSONResponse({"detail": "Invalid JSON body"}, status_code=400)(scope, receive, send)
            return

        if not isinstance(parsed, dict):
            await JSONResponse({"detail": "JSON-RPC batch arrays and non-objects are not supported"}, status_code=400)(scope, receive, send)
            return

        body_method = parsed.get("method")
        if "mcp-method" in multi:
            mcp_method_hdr = (multi["mcp-method"][0] or "").strip()
            if not mcp_method_hdr or not isinstance(body_method, str) or not body_method or mcp_method_hdr != body_method:
                await JSONResponse({"detail": "Mcp-Method header mismatch"}, status_code=400)(scope, receive, send)
                return

        if "mcp-name" in multi or body_method == "tools/call":
            mcp_name_hdr = (multi.get("mcp-name", [""])[0] or "").strip()
            params = parsed.get("params")
            body_name = params.get("name") if isinstance(params, dict) else None
            if "mcp-name" in multi and (not mcp_name_hdr or not isinstance(body_name, str) or not body_name or mcp_name_hdr != body_name):
                await JSONResponse({"detail": "Mcp-Name header mismatch"}, status_code=400)(scope, receive, send)
                return

        replayed = False
        async def replay_receive() -> Dict[str, Any]:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": raw_body, "more_body": False}
            return await receive()

        req = Request(scope)
        tok_auth = _req_auth.set(multi.get("authorization", [None])[0])
        tok_ip = _req_ip.set(get_client_ip(req))
        try:
            # Exact-path normalization so streamable_http_path="/" matches POST /mcp cleanly
            inner_scope = {**scope, "path": "/", "root_path": ""}
            await self.app(inner_scope, replay_receive, send)
        finally:
            _req_auth.reset(tok_auth)
            _req_ip.reset(tok_ip)
```

*(Note: verify in Task 1 whether `ctx.request_context.request` gives direct header access instead of `_req_auth`/`_req_ip`; keep `McpGuardMiddleware` either way for security checks! Register the 6 tools with strict `Annotated[..., Field(min_length=3, max_length=600)]` bounds on `coordinates`, calling `service.*` with short-lived SQLite connections closed in `finally:`, and emit one structured JSON log line per tool call per [Doc 10 §3](10_testing_benchmarks_and_rollout_runbook.md#3-minimal-observability). Reject extra unknown tool args on `submit_packing` via Pydantic `ConfigDict(extra="forbid")` or manual check!)*

- [ ] **Step 4: Wire into `src/shape_packing/server/app.py`**
  - Add `enable_mcp: Optional[bool] = None` (defaults to `os.environ.get("SHAPE_PACKING_MCP_ENABLED", "1").strip() != "0"` — explicit `"0"` disables!).
  - Compute `mcp_allowed_origins` with explicit `is None` check (`os.environ.get("SHAPE_PACKING_MCP_ALLOWED_ORIGINS")`): `None` → `set(default_origins + extra_origins)`; explicit `""` → `set()`.
  - Compute `mcp_allowed_hosts` from `SHAPE_PACKING_MCP_ALLOWED_HOSTS` (defaulting to Azure hostname + loopback + `testserver`).
  - Keep `_bootstrap_db()` idempotent via `app.state.db_bootstrapped` + `threading.Lock`: call in `lifespan` AND lazily on first `get_db()` if not yet run (preserves all ~40 non-lifespan `TestClient` callers!). Enter `mcp.session_manager.run()` via `AsyncExitStack` inside `lifespan` when `enable_mcp` is `True`.
  - Attach `/mcp` via an exact-path ASGI wrapper (avoiding `app.mount("/mcp", ...)` which triggers `307`/`404` on `POST /mcp`!). Verify exact registration form during Task 1 spike and assert `POST /mcp` returns `200`, never `307`/`404`, in `test_mcp_exact_path_no_redirect_and_azure_host_allowed`.
  - Add `"/mcp": 65_536, "/mcp/": 65_536` to `BodySizeLimitMiddleware` and `"Mcp-Method", "Mcp-Name", "Mcp-Protocol-Version"` to `CORSMiddleware.allow_headers`.
  - Pass shared `solution_worker_limiter`, `solution_ip_limiter`, `read_ip_limiter`, and `exact_verify_semaphore` into `build_mcp_app(...)`.

- [ ] **Step 5: Run full test suite**

Run: `pytest tests/test_mcp_server.py tests/test_security_api.py tests/test_server_hardening_phase0.py tests/test_server_database.py tests/test_server_scheduler.py tests/test_community_submissions.py -v`  
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add src/shape_packing/server/mcp_server.py src/shape_packing/server/app.py tests/test_mcp_server.py
git commit -m "feat(mcp): mount hardened stateless 2026-07-28 MCPServer at exact /mcp"
```

---

### Task 3: Live Validation with MCP Inspector & Client Config Docs

**Files:**
- Modify (after Azure Gate 1 passes!): `site/public/llms.txt`, `site/public/join.txt`, `docs/08_distributed_system.md`

**Interfaces:**
- Consumes: Deployed `https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/mcp`.
- Produces: Live Inspector validation record, measured RSS & token count, documented zero-secret configs in `docs/08_distributed_system.md`.

- [ ] **Step 1: Validate locally with MCP Inspector** (`server/discover`, `tools/list`, `resources/read`, `tools/call`, and `2025-11-25` fallback).
- [ ] **Step 2: Record measured RSS (`<= 250 MiB`) and `tools/list` size (`<= 8,000` chars / `~2,000` tokens)** in Gate 1 notes.
- [ ] **Step 3: Document zero-secret client configs in `docs/08_distributed_system.md`:**
  - Claude Code (`.mcp.json`): `{"mcpServers": {"shape-packing": {"type": "http", "url": "https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/mcp", "headers": {"Authorization": "Bearer ${SHAPE_PACKING_WORKER_SECRET}"}}}}`
  - Cursor (`.cursor/mcp.json`): `{"mcpServers": {"shape-packing": {"url": "https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/mcp"}}}`
  - VS Code (`.vscode/mcp.json`): `{"servers": {"shape-packing": {"type": "http", "url": "https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/mcp"}}}`
- [ ] **Step 4: Only AFTER production Azure deploy passes Gate 1**, append `/mcp` URL to `site/public/llms.txt` and `site/public/join.txt`.
- [ ] **Step 5: Commit**

```bash
git add docs/08_distributed_system.md site/public/llms.txt site/public/join.txt
git commit -m "docs(mcp): publish verified /mcp endpoint and zero-secret client configs"
```
