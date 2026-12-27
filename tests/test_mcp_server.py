"""Tests for the embedded stateless Streamable HTTP MCP server (/mcp)."""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import sqlite3
from fastapi.testclient import TestClient

from src.shape_packing.server.app import create_app
from src.shape_packing.server.database import init_db
from src.shape_packing.server.mcp_server import McpGuardMiddleware


def _seed_two_squares(db_file: str) -> None:
    conn = sqlite3.connect(db_file)
    conn.executemany(
        "INSERT INTO problems (id, inner_token, container_token, n, best_s, reference_s, status, tier) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("2_4_in_4", "4", "4", 2, None, None, "unattempted", "benchmark"),
            ("4_4_in_L", "4", "L", 4, 4.0, 4.0, "best_known", "benchmark"),
            ("1_4_in_4", "4", "4", 1, 1.0, 1.0, "proved_optimal", "benchmark"),
        ],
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


def test_mcp_exact_path_no_redirect_azure_host_and_token_budget(tmp_path):
    db_file = str(tmp_path / "m.db")
    init_db(db_file).close()
    _seed_two_squares(db_file)
    app = create_app(db_path=db_file, auto_seed=False, enable_mcp=True)
    with TestClient(app) as client:
        r = _rpc(client, "tools/list", headers={"Host": "shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net"})
        assert r.status_code == 200, r.text
        tools = r.json()["result"]["tools"]
        names = {t["name"] for t in tools}
        assert names == {
            "list_open_targets",
            "list_problem_families",
            "get_problem_spec",
            "get_recent_activity",
            "verify_packing",
            "submit_packing",
            "claim_target",
            "log_graveyard_attempt",
        }
        assert all("annotations" in t for t in tools)
        assert len(json.dumps(tools)) <= 10_000

        r_res = _rpc(client, "resources/read", {"uri": "shape-packing://spec/format"})
        assert r_res.status_code == 200, r_res.text
        assert "2 * S" in json.dumps(r_res.json())


def test_mcp_guard_blocks_bad_methods_origins_duplicates_batches_gzip_and_oversize(tmp_path):
    db_file = str(tmp_path / "g.db")
    init_db(db_file).close()
    app = create_app(db_path=db_file, auto_seed=False, enable_mcp=True)
    with TestClient(app) as client:
        for verb in ("GET", "DELETE", "PUT", "PATCH", "HEAD"):
            assert client.request(verb, "/mcp").status_code == 405
        assert _rpc(client, "tools/list", headers={"Origin": "https://evil.example"}).status_code == 403
        assert _rpc(client, "tools/list", headers={"Mcp-Method": "resources/list"}).status_code == 400
        assert _rpc(client, "tools/call", {"name": "list_open_targets", "arguments": {}}, headers={"Mcp-Name": "other"}).status_code == 400
        r_batch = client.post(
            "/mcp",
            content=json.dumps([{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}]),
            headers={"Content-Type": "application/json", "Mcp-Method": "tools/list"},
        )
        assert r_batch.status_code == 400
        r_gz = client.post("/mcp", content=b"\x1f\x8b", headers={"Content-Type": "application/json", "Content-Encoding": "gzip"})
        assert r_gz.status_code == 415
        r_txt = client.post("/mcp", content="hello", headers={"Content-Type": "text/plain"})
        assert r_txt.status_code == 415
        r_big = client.post("/mcp", content=" " * 70_000, headers={"Content-Type": "application/json"})
        assert r_big.status_code == 413


def test_mcp_duplicate_origin_header_rejected_at_asgi_layer():
    sent = []

    async def dummy(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    mw = McpGuardMiddleware(dummy, allowed_origins={"https://targed.github.io"})
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/mcp",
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
    db_file = str(tmp_path / "c.db")
    init_db(db_file).close()
    _seed_two_squares(db_file)
    app = create_app(db_path=db_file, auto_seed=False, enable_mcp=True)
    with TestClient(app) as client:
        w1 = client.post("/api/v1/workers/register", json={"username": "agent1", "client_type": "agent"}).json()
        w2 = client.post("/api/v1/workers/register", json={"username": "agent2", "client_type": "agent"}).json()

        r_noauth = _rpc(client, "tools/call", {"name": "submit_packing", "arguments": {
            "worker_id": w1["worker_id"], "problem": "2_4_in_4", "s": 5.0,
            "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0],
        }})
        assert r_noauth.json()["result"]["isError"] is True
        assert "authorization" in json.dumps(r_noauth.json()).lower()

        r_arg = _rpc(client, "tools/call", {"name": "submit_packing", "arguments": {
            "worker_id": w1["worker_id"], "worker_secret": w1["worker_secret"],
            "problem": "2_4_in_4", "s": 5.0, "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0],
        }})
        assert r_arg.status_code == 400

        # Credential-like args blocked case-insensitively and unknown extra args rejected
        r_tok = _rpc(client, "tools/call", {"name": "verify_packing", "arguments": {
            "problem": "2_4_in_4", "s": 5.0, "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0], "API_KEY": "nope",
        }})
        assert r_tok.status_code == 400
        r_extra = _rpc(client, "tools/call", {"name": "submit_packing", "arguments": {
            "worker_id": w1["worker_id"], "problem": "2_4_in_4", "s": 5.0,
            "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0], "unexpected": 1,
        }})
        assert r_extra.status_code == 400

        def call_as(w, s_val):
            return _rpc(client, "tools/call", {"name": "submit_packing", "arguments": {
                "worker_id": w["worker_id"], "problem": "2_4_in_4", "s": s_val,
                "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0],
                "ai_model": "mcp-test",
            }}, headers={"Authorization": f"Bearer {w['worker_secret']}"})

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(call_as, w1, 5.0)
            f2 = pool.submit(call_as, w2, 4.9)
            r1, r2 = f1.result(), f2.result()

        assert r1.status_code == 200 and r2.status_code == 200
        j1, j2 = r1.json()["result"], r2.json()["result"]
        assert j1.get("isError") is not True and j2.get("isError") is not True
        conn = sqlite3.connect(db_file)
        try:
            owners = {row[0] for row in conn.execute("SELECT worker_id FROM solutions WHERE problem_id = '2_4_in_4'").fetchall()}
        finally:
            conn.close()
        assert w2["worker_id"] in owners


def test_mcp_verify_and_read_tools_plus_kill_switch(tmp_path, monkeypatch):
    db_file = str(tmp_path / "v.db")
    init_db(db_file).close()
    _seed_two_squares(db_file)
    app = create_app(db_path=db_file, auto_seed=False, enable_mcp=True)
    with TestClient(app) as client:
        r_open = _rpc(client, "tools/call", {"name": "list_open_targets", "arguments": {}})
        assert r_open.status_code == 200 and r_open.json()["result"].get("isError") is not True
        r_spec = _rpc(client, "tools/call", {"name": "get_problem_spec", "arguments": {"problem_id": "4_4_in_L"}})
        assert r_spec.status_code == 200 and "two_s_L_rule" in json.dumps(r_spec.json())
        r_fams = _rpc(client, "tools/call", {"name": "list_problem_families", "arguments": {}})
        assert r_fams.status_code == 200 and r_fams.json()["result"].get("isError") is not True
        r_act = _rpc(client, "tools/call", {"name": "get_recent_activity", "arguments": {}})
        assert r_act.status_code == 200 and r_act.json()["result"].get("isError") is not True

        r_ver = _rpc(client, "tools/call", {"name": "verify_packing", "arguments": {
            "problem": "2_4_in_4", "s": 5.0, "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0], "strict_exact": True,
        }})
        assert r_ver.status_code == 200
        assert "strict-mp60" in json.dumps(r_ver.json())

    monkeypatch.setenv("SHAPE_PACKING_MCP_ENABLED", "0")
    app_off = create_app(db_path=db_file, auto_seed=False)
    assert app_off.state.mcp_enabled is False
    with TestClient(app_off) as client_off:
        assert client_off.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 404
        assert client_off.get("/api/v1/open-problems").status_code == 200
