"""Phase 2 tests: CIFS DELETE journal mode, isolated agent leases, graveyard caps, and MCP tools #7-#8."""
from __future__ import annotations

import json
import sqlite3
import pytest
from fastapi.testclient import TestClient

from src.shape_packing.server.app import create_app
from src.shape_packing.server.database import init_db, register_worker, resolve_sqlite_journal_mode
from src.shape_packing.server.scheduler import assign_work, claim_agent_lease
from src.shape_packing.server import service


def _rpc(client: TestClient, method: str, params=None, headers=None):
    hdrs = {"Content-Type": "application/json", "Accept": "application/json", "Mcp-Method": method}
    if params and isinstance(params, dict) and "name" in params:
        hdrs["Mcp-Name"] = params["name"]
    if headers:
        hdrs.update(headers)
    return client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, headers=hdrs)


def test_sqlite_journal_mode_defaults_delete_on_azure_cifs(tmp_path, monkeypatch):
    monkeypatch.delenv("SHAPE_PACKING_SQLITE_JOURNAL_MODE", raising=False)
    monkeypatch.delenv("WEBSITE_INSTANCE_ID", raising=False)
    assert resolve_sqlite_journal_mode() == "WAL"

    monkeypatch.setenv("WEBSITE_INSTANCE_ID", "azure-inst-1")
    assert resolve_sqlite_journal_mode() == "DELETE"
    db_azure = str(tmp_path / "azure.db")
    conn_az = init_db(db_azure)
    assert conn_az.execute("PRAGMA journal_mode").fetchone()[0].lower() == "delete"
    assert conn_az.execute("PRAGMA synchronous").fetchone()[0] == 2  # FULL
    conn_az.close()

    # Env override wins over Azure default
    monkeypatch.setenv("SHAPE_PACKING_SQLITE_JOURNAL_MODE", "TRUNCATE")
    assert resolve_sqlite_journal_mode() == "TRUNCATE"

    with pytest.raises(ValueError):
        resolve_sqlite_journal_mode("BOGUS")


def test_agent_and_worker_leases_isolated_and_ip_sybil_capped(tmp_path):
    db_file = str(tmp_path / "leases.db")
    conn = init_db(db_file)
    for n in range(1, 8):
        conn.execute(
            "INSERT INTO problems (id, inner_token, container_token, n, best_s, status, tier) VALUES (?, '4', '4', ?, NULL, 'unattempted', 'benchmark')",
            (f"{n}_4_in_4", n),
        )
    conn.commit()

    w1 = register_worker(conn, "a1", "agent")["worker_id"]
    w2 = register_worker(conn, "a2", "agent")["worker_id"]
    w3 = register_worker(conn, "a3", "agent")["worker_id"]

    # Claim 2 on w1 (per-agent cap = 2)
    c1 = claim_agent_lease(conn, w1, "ip_hash_1", problem_id="1_4_in_4", lease_seconds=60)  # clamps to 300
    assert c1["status"] == "claimed" and c1["lease"]["lease_seconds"] == 300
    c2 = claim_agent_lease(conn, w1, "ip_hash_1", problem_id="2_4_in_4")
    assert c2["status"] == "claimed"
    c3 = claim_agent_lease(conn, w1, "ip_hash_1", problem_id="3_4_in_4")
    assert c3["status"] == "limit_reached"

    # Conflict on already claimed problem
    assert claim_agent_lease(conn, w2, "ip_hash_1", problem_id="1_4_in_4")["status"] == "conflict"

    # Per-IP Sybil cap = 4 across w1 + w2 + w3
    assert claim_agent_lease(conn, w2, "ip_hash_1", problem_id="3_4_in_4")["status"] == "claimed"
    assert claim_agent_lease(conn, w2, "ip_hash_1", problem_id="4_4_in_4")["status"] == "claimed"
    assert claim_agent_lease(conn, w3, "ip_hash_1", problem_id="5_4_in_4")["status"] == "limit_reached"
    # Different IP can claim fine
    assert claim_agent_lease(conn, w3, "ip_hash_2", problem_id="5_4_in_4")["status"] == "claimed"

    # Worker lease is isolated: w1 can still lease worker work despite 2 active agent claims
    wk = assign_work(conn, w1)
    assert wk is not None
    conn.close()


def test_graveyard_non_squatting_sanitization_and_per_worker_cap(tmp_path):
    db_file = str(tmp_path / "gy.db")
    conn = init_db(db_file)
    conn.execute("INSERT INTO problems (id, inner_token, container_token, n, status, tier) VALUES ('2_4_in_4', '4', '4', 2, 'unattempted', 'benchmark')")
    conn.commit()
    w1 = register_worker(conn, "c1", "agent")["worker_id"]
    w2 = register_worker(conn, "c2", "agent")["worker_id"]

    # Both workers may log the same approach_name (no canonical-name squatting)
    c1, b1 = service.add_graveyard_entry(conn, w1, "problem", "2_4_in_4", "dead_end", "slsqp", "bad\u202e seed", evidence_s=5.0, attempt_count=100)
    c2, b2 = service.add_graveyard_entry(conn, w2, "problem", "2_4_in_4", "plateaued", "slsqp", "also stalled", evidence_s=4.9)
    assert c1 == 200 and c2 == 200
    assert b1["entry"]["summary"] == "bad seed" and b1["entry"]["untrusted"] is True

    # Invalid scope rejected
    assert service.add_graveyard_entry(conn, w1, "problem", "nonexistent", "dead_end", "x", "y")[0] == 404
    assert service.add_graveyard_entry(conn, w1, "family", "circle_in_ellipse", "dead_end", "x", "y")[0] == 404

    # Per-worker cap = 50 (superseded evicted first)
    for i in range(55):
        st = "superseded" if i < 5 else "dead_end"
        code, _ = service.add_graveyard_entry(conn, w1, "family", "4_in_4", st, f"a_{i}", f"sum {i}")
        assert code == 200
    w1_count = conn.execute("SELECT COUNT(*) FROM graveyard_entries WHERE worker_id = ?", (w1,)).fetchone()[0]
    w2_count = conn.execute("SELECT COUNT(*) FROM graveyard_entries WHERE worker_id = ?", (w2,)).fetchone()[0]
    sup_left = conn.execute("SELECT COUNT(*) FROM graveyard_entries WHERE worker_id = ? AND status = 'superseded'", (w1,)).fetchone()[0]
    assert w1_count == 50
    assert w2_count == 1
    assert sup_left == 0

    # 51st superseded entry when worker already holds 50 active entries must NOT crash with TypeError
    code_51, body_51 = service.add_graveyard_entry(conn, w1, "family", "4_in_4", "superseded", "extra_sup", "should skip")
    assert code_51 == 409 and body_51["status"] == "skipped_cap"
    assert conn.execute("SELECT COUNT(*) FROM graveyard_entries WHERE worker_id = ?", (w1,)).fetchone()[0] == 50
    conn.close()


def test_claim_self_reclaim_message_and_graveyard_get_route(tmp_path):
    db_file = str(tmp_path / "m3.db")
    init_db(db_file).close()
    conn = sqlite3.connect(db_file)
    conn.execute("INSERT INTO problems (id, inner_token, container_token, n, status, tier) VALUES ('2_4_in_4', '4', '4', 2, 'unattempted', 'benchmark')")
    conn.commit()
    conn.close()
    app = create_app(db_path=db_file, auto_seed=False, enable_mcp=True)
    with TestClient(app) as client:
        reg = client.post("/api/v1/workers/register", json={"username": "ag", "client_type": "agent"}).json()
        hdrs = {"Authorization": f"Bearer {reg['worker_secret']}"}
        _rpc(client, "tools/call", {"name": "claim_target", "arguments": {"worker_id": reg["worker_id"], "problem_id": "2_4_in_4"}}, headers=hdrs)
        r_dup = _rpc(client, "tools/call", {"name": "claim_target", "arguments": {"worker_id": reg["worker_id"], "problem_id": "2_4_in_4"}}, headers=hdrs)
        assert "already claimed by you" in json.dumps(r_dup.json()).lower()
        r_gy = client.get("/api/v1/graveyard?scope_type=problem&scope_id=2_4_in_4")
        assert r_gy.status_code == 200 and r_gy.json()["untrusted"] is True


def test_mcp_claim_and_graveyard_tools_plus_kill_switches_and_deregister(tmp_path, monkeypatch):
    db_file = str(tmp_path / "m2.db")
    init_db(db_file).close()
    conn = sqlite3.connect(db_file)
    conn.execute("INSERT INTO problems (id, inner_token, container_token, n, status, tier) VALUES ('2_4_in_4', '4', '4', 2, 'unattempted', 'benchmark')")
    conn.commit()
    conn.close()

    monkeypatch.setenv("SHAPE_PACKING_AGENT_CLAIMS_ENABLED", "1")
    monkeypatch.setenv("SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED", "1")
    app = create_app(db_path=db_file, auto_seed=False, enable_mcp=True)
    with TestClient(app) as client:
        reg = client.post("/api/v1/workers/register", json={"username": "ag", "client_type": "agent"}).json()
        hdrs = {"Authorization": f"Bearer {reg['worker_secret']}"}

        r_claim = _rpc(client, "tools/call", {"name": "claim_target", "arguments": {"worker_id": reg["worker_id"], "problem_id": "2_4_in_4"}}, headers=hdrs)
        assert r_claim.status_code == 200 and '"claimed"' in json.dumps(r_claim.json())

        # Deregister clears worker leases only, NOT agent claims
        client.post("/api/v1/workers/deregister", json={"worker_id": reg["worker_id"]}, headers=hdrs)
        check = sqlite3.connect(db_file)
        left = check.execute("SELECT COUNT(*) FROM active_leases WHERE worker_id = ? AND lease_kind = 'agent'", (reg["worker_id"],)).fetchone()[0]
        check.close()
        assert left == 1

        # Kill switches disable claim and graveyard writes cleanly
        monkeypatch.setenv("SHAPE_PACKING_AGENT_CLAIMS_ENABLED", "0")
        monkeypatch.setenv("SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED", "0")
        r_c_off = _rpc(client, "tools/call", {"name": "claim_target", "arguments": {"worker_id": reg["worker_id"], "problem_id": "2_4_in_4"}}, headers=hdrs)
        r_g_off = _rpc(client, "tools/call", {"name": "log_graveyard_attempt", "arguments": {
            "worker_id": reg["worker_id"], "scope_type": "problem", "scope_id": "2_4_in_4",
            "status": "dead_end", "approach_name": "a", "summary": "s",
        }}, headers=hdrs)
        assert r_c_off.json()["result"]["isError"] is True
        assert r_g_off.json()["result"]["isError"] is True
