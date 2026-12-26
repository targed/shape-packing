"""Tests for community packing submissions, backfill geometry, closed-status rejection, and attribution."""
from __future__ import annotations

import asyncio
import json
import sqlite3


async def _asgi_call(app, method: str, path: str, body: dict | bytes | None = None, headers: dict | None = None):
    payload = b""
    req_headers = [(b"host", b"testserver")]
    if isinstance(body, bytes):
        payload = body
        req_headers.append((b"content-type", b"application/json"))
        req_headers.append((b"content-length", str(len(payload)).encode("ascii")))
    elif body is not None:
        payload = json.dumps(body).encode("utf-8")
        req_headers.append((b"content-type", b"application/json"))
        req_headers.append((b"content-length", str(len(payload)).encode("ascii")))
    if headers:
        for k, v in headers.items():
            req_headers.append((k.lower().encode("ascii"), v.encode("ascii")))

    pure_path, _, query = path.partition("?")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": pure_path,
        "raw_path": pure_path.encode("ascii"),
        "query_string": query.encode("ascii"),
        "headers": req_headers,
        "client": ("198.51.100.25", 54321),
        "server": ("testserver", 8000),
    }
    sent = False
    status_code = None
    resp_headers = {}
    chunks = []

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": payload, "more_body": False}
        await asyncio.sleep(0.05)
        return {"type": "http.disconnect"}

    async def send(msg):
        nonlocal status_code
        if msg["type"] == "http.response.start":
            status_code = msg["status"]
            resp_headers.update({k.decode("latin1").lower(): v.decode("latin1") for k, v in msg.get("headers", [])})
        elif msg["type"] == "http.response.body":
            chunks.append(msg.get("body", b""))

    await app(scope, receive, send)
    return status_code, resp_headers, b"".join(chunks)


def _setup_app(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SHAPE_PACKING_AUTO_SEED", "0")
    db_path = str(tmp_path / "community_test.db")
    monkeypatch.setenv("SHAPE_PACKING_DB_PATH", db_path)
    from shape_packing.server.app import create_app
    from shape_packing.server.database import init_db

    conn = init_db(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO problems (id, inner_token, container_token, n, best_s, reference_s, status, density_rank)
        VALUES ('3_3_in_circle', '3', 'CIRCLE', 3, 3.0, 3.0, 'best_known', 0.85)
        """
    )
    cur.execute(
        """
        INSERT INTO problems (id, inner_token, container_token, n, best_s, reference_s, status, density_rank)
        VALUES ('3_3_in_circle_opt', '3', 'CIRCLE', 3, 3.0, 3.0, 'proved_optimal', 0.99)
        """
    )
    cur.execute(
        """
        INSERT INTO problems (id, inner_token, container_token, n, best_s, reference_s, status, density_rank)
        VALUES ('2_3_in_circle_unsup', '3', 'CIRCLE', 2, 3.0, 3.0, 'unsupported', 0.1)
        """
    )
    conn.commit()
    conn.close()
    return create_app(db_path=db_path), db_path


def _register_web_worker(app, username="ext_researcher"):
    st, _, raw = asyncio.run(
        _asgi_call(app, "POST", "/api/v1/workers/register", {"username": username, "client_type": "web"})
    )
    assert st == 200, raw.decode("utf-8")
    data = json.loads(raw)
    return data["worker_id"], {"Authorization": f"Bearer {data['worker_secret']}"}


def test_web_client_registration_and_proved_optimal_improvement_rejected(tmp_path, monkeypatch):
    app, _ = _setup_app(tmp_path, monkeypatch)
    wid, headers = _register_web_worker(app, "community_user")

    valid_coords = [-2.0, -1.0, 0.0, 0.0, 1.5, 0.0, 2.0, -1.0, 0.0]
    st, _, raw = asyncio.run(
        _asgi_call(
            app,
            "POST",
            "/api/v1/solutions",
            {
                "worker_id": wid,
                "problem": "3_3_in_circle_opt",
                "s": 2.5,
                "coordinates": valid_coords,
                "source_note": "Independent solver run",
                "source_url": "https://erich-friedman.github.io/packing/",
            },
            headers=headers,
        )
    )
    assert st == 400, raw.decode("utf-8")
    body = json.loads(raw)
    assert body["status"] == "rejected"
    assert body["verified"] is False
    assert "closed" in body["message"].lower()


def test_unsupported_problem_still_rejected(tmp_path, monkeypatch):
    app, _ = _setup_app(tmp_path, monkeypatch)
    wid, headers = _register_web_worker(app)

    coords = [-1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    st, _, raw = asyncio.run(
        _asgi_call(
            app,
            "POST",
            "/api/v1/solutions",
            {"worker_id": wid, "problem": "2_3_in_circle_unsup", "s": 2.5, "coordinates": coords},
            headers=headers,
        )
    )
    assert st == 400
    assert json.loads(raw)["status"] == "rejected"


def test_backfill_missing_geometry_and_subsequent_duplicate_rejection(tmp_path, monkeypatch):
    app, db_path = _setup_app(tmp_path, monkeypatch)
    wid, headers = _register_web_worker(app, "archive_helper")

    # 3_3_in_circle has best_s = 3.0 seeded without a solutions row.
    # Submitting matching verified geometry at s = 3.0 should backfill without inflating records_broken.
    valid_coords = [-2.0, -1.0, 0.0, 0.0, 1.5, 0.0, 2.0, -1.0, 0.0]
    st1, _, raw1 = asyncio.run(
        _asgi_call(
            app,
            "POST",
            "/api/v1/solutions",
            {
                "worker_id": wid,
                "problem": "3_3_in_circle",
                "s": 3.0,
                "coordinates": valid_coords,
                "source_note": "Erich Friedman Packing Center archive",
                "source_url": "https://erich-friedman.github.io/packing/",
            },
            headers=headers,
        )
    )
    assert st1 == 200, raw1.decode("utf-8")
    b1 = json.loads(raw1)
    assert b1["status"] == "accepted"
    assert b1["verified"] is True
    assert b1["is_new_record"] is False
    assert b1["backfilled_geometry"] is True

    # Problem detail and recent solutions expose coordinates and attribution
    st_det, _, raw_det = asyncio.run(_asgi_call(app, "GET", "/api/v1/problems/3_3_in_circle"))
    assert st_det == 200
    det = json.loads(raw_det)
    assert len(det["coordinates"]) == 9
    assert det["source_note"] == "Erich Friedman Packing Center archive"
    assert det["source_url"] == "https://erich-friedman.github.io/packing/"

    st_rec, _, raw_rec = asyncio.run(_asgi_call(app, "GET", "/api/v1/recent_solutions"))
    assert st_rec == 200
    rec_list = json.loads(raw_rec)
    assert rec_list[0]["source_note"] == "Erich Friedman Packing Center archive"
    assert rec_list[0]["source_url"] == "https://erich-friedman.github.io/packing/"

    # records_broken should remain 0 after backfill
    conn = sqlite3.connect(db_path)
    rb = conn.execute("SELECT records_broken FROM workers WHERE id = ?", (wid,)).fetchone()[0]
    conn.close()
    assert rb == 0

    # Submitting another matching s=3.0 after geometry exists is rejected pre-SAT as duplicate
    st2, _, raw2 = asyncio.run(
        _asgi_call(
            app,
            "POST",
            "/api/v1/solutions",
            {"worker_id": wid, "problem": "3_3_in_circle", "s": 3.0, "coordinates": valid_coords},
            headers=headers,
        )
    )
    assert st2 == 200
    b2 = json.loads(raw2)
    assert b2["status"] == "duplicate"
    assert b2["verified"] is False


def test_invalid_source_url_rejected(tmp_path, monkeypatch):
    app, _ = _setup_app(tmp_path, monkeypatch)
    wid, headers = _register_web_worker(app)
    valid_coords = [-2.0, -1.0, 0.0, 0.0, 1.5, 0.0, 2.0, -1.0, 0.0]

    for bad_url in ["javascript:alert(1)", "ftp://example.com/a", "https://user:pass@example.com/a"]:
        st, _, _ = asyncio.run(
            _asgi_call(
                app,
                "POST",
                "/api/v1/solutions",
                {
                    "worker_id": wid,
                    "problem": "3_3_in_circle",
                    "s": 2.5,
                    "coordinates": valid_coords,
                    "source_url": bad_url,
                },
                headers=headers,
            )
        )
        assert st == 422, f"Expected 422 for URL {bad_url}, got {st}"
