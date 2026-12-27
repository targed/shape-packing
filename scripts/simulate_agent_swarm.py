#!/usr/bin/env python3
"""Local 8-agent concurrent dry-run simulation (Gate 2) against a temp SQLite DB copy.

Never contacts the production Azure coordinator or mutates shape_packing.db.
Usage:
    python3 scripts/simulate_agent_swarm.py --agents 8 --db shape_packing.db
"""
from __future__ import annotations

import argparse
import concurrent.futures
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Ensure importing app.py never opens or mutates the committed shape_packing.db.
os.environ.setdefault("SHAPE_PACKING_DB_PATH", ":memory:")
os.environ.setdefault("SHAPE_PACKING_AUTO_SEED", "0")

from fastapi.testclient import TestClient

from src.shape_packing.server.app import create_app
from src.shape_packing.server.database import init_db
from src.shape_packing.server.service import list_graveyard_entries


def _load_farkas_polish():
    fp_path = ROOT / "templates" / "farkas_nlp" / "farkas_polish.py"
    spec = importlib.util.spec_from_file_location("_sp_fp_sim", fp_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _rpc(client: TestClient, method: str, params=None, headers=None):
    hdrs = {"Content-Type": "application/json", "Accept": "application/json", "Mcp-Method": method}
    if params and isinstance(params, dict) and "name" in params:
        hdrs["Mcp-Name"] = params["name"]
    if headers:
        hdrs.update(headers)
    return client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, headers=hdrs)


def _backup_sqlite(src_path: str, dst_path: str) -> None:
    src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    dst = sqlite3.connect(dst_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def run_simulation(db_source: str, num_agents: int = 8) -> dict:
    fp = _load_farkas_polish()
    prev_claims = os.environ.get("SHAPE_PACKING_AGENT_CLAIMS_ENABLED")
    prev_gy = os.environ.get("SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED")
    try:
        with tempfile.TemporaryDirectory(prefix="sp_swarm_") as tmpdir:
            tmp_db = str(Path(tmpdir) / "sim.db")
            if db_source and Path(db_source).is_file():
                _backup_sqlite(db_source, tmp_db)
            else:
                init_db(tmp_db).close()

            conn = sqlite3.connect(tmp_db)
            conn.execute(
                "INSERT OR REPLACE INTO problems (id, inner_token, container_token, n, best_s, reference_s, status, tier) "
                "VALUES ('2_4_in_4', '4', '4', 2, NULL, NULL, 'unattempted', 'benchmark')"
            )
            conn.commit()
            conn.close()

            os.environ["SHAPE_PACKING_AGENT_CLAIMS_ENABLED"] = "1"
            os.environ["SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED"] = "1"
            app = create_app(db_path=tmp_db, auto_seed=False, enable_mcp=True)

            duplicate_claims = 0
            invalid_accepted = 0
            rate_limit_caught = False
            graveyard_roundtrip = False

            with TestClient(app) as client:
                agents = []
                for i in range(max(8, num_agents)):
                    r = client.post("/api/v1/workers/register", json={"username": f"sim_agent_{i}", "client_type": "agent"})
                    agents.append(r.json())

                # 4 Explorers race to claim the same problem_id simultaneously
                def claim_same(agent):
                    return _rpc(
                        client,
                        "tools/call",
                        {"name": "claim_target", "arguments": {"worker_id": agent["worker_id"], "problem_id": "2_4_in_4"}},
                        headers={"Authorization": f"Bearer {agent['worker_secret']}"},
                    ).json()

                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                    claim_results = list(pool.map(claim_same, agents[:4]))
                claimed_count = sum(1 for res in claim_results if '"status":"claimed"' in json.dumps(res).replace(" ", ""))
                duplicate_claims = max(0, claimed_count - 1)

                # Expired claim must be re-claimable
                conn = sqlite3.connect(tmp_db)
                conn.execute("UPDATE active_leases SET expires_at = '2000-01-01 00:00:00' WHERE lease_kind = 'agent'")
                conn.commit()
                conn.close()
                reclaim = claim_same(agents[3])
                reclaim_ok = '"status":"claimed"' in json.dumps(reclaim).replace(" ", "")

                # Polisher 1 sends 1e-9 overlapping submission (must reject); Polisher 2 runs farkas_polish --polish-only (must accept)
                pol1, pol2 = agents[4], agents[5]
                bad_seed = {"N": 2, "inner_token": "4", "container_token": "4", "S": 5.0, "final_metric": 5.0, "values": [0.0, 0.0, 0.0, 2.0 - 1e-9, 0.0, 0.0]}
                r_bad = _rpc(
                    client,
                    "tools/call",
                    {
                        "name": "submit_packing",
                        "arguments": {
                            "worker_id": pol1["worker_id"],
                            "problem": "2_4_in_4",
                            "s": bad_seed["final_metric"],
                            "coordinates": bad_seed["values"],
                            "ai_model": "sim-polisher",
                            "ai_harness": "simulate_agent_swarm",
                        },
                    },
                    headers={"Authorization": f"Bearer {pol1['worker_secret']}"},
                ).json()
                if r_bad.get("result", {}).get("isError") is not True:
                    invalid_accepted += 1

                polished = fp.polish_solution(bad_seed, max_delta=Decimal("1e-3"))
                r_good = _rpc(
                    client,
                    "tools/call",
                    {
                        "name": "submit_packing",
                        "arguments": {
                            "worker_id": pol2["worker_id"],
                            "problem": "2_4_in_4",
                            "s": polished["final_metric"],
                            "coordinates": polished["values"],
                            "ai_model": "sim-polisher",
                            "ai_harness": "simulate_agent_swarm",
                        },
                    },
                    headers={"Authorization": f"Bearer {pol2['worker_secret']}"},
                ).json()
                good_ok = r_good.get("result", {}).get("isError") is not True

                # Critic 1 logs graveyard entry with bidi/control chars; verify untrusted: true & sanitized via REST GET
                crit1, crit2 = agents[6], agents[7]
                r_crit = _rpc(
                    client,
                    "tools/call",
                    {
                        "name": "log_graveyard_attempt",
                        "arguments": {
                            "worker_id": crit1["worker_id"],
                            "scope_type": "problem",
                            "scope_id": "2_4_in_4",
                            "status": "dead_end",
                            "approach_name": "sim_approach\u202e",
                            "summary": "stalled\x00\U000e0041 at 5.0",
                            "evidence_s": 5.0,
                            "attempt_count": 1000,
                            "ai_model": "sim-critic",
                            "ai_harness": "simulate_agent_swarm",
                        },
                    },
                    headers={"Authorization": f"Bearer {crit1['worker_secret']}"},
                ).json()
                crit_ok = r_crit.get("result", {}).get("isError") is not True

                gy = client.get("/api/v1/graveyard?scope_type=problem&scope_id=2_4_in_4").json()
                if crit_ok and gy.get("untrusted") is True and gy.get("count", 0) >= 1:
                    ent = gy["items"][0]
                    graveyard_roundtrip = ent["approach_name"] == "sim_approach" and ent["summary"] == "stalled at 5.0" and ent["untrusted"] is True

                # Burst across crit1 + crit2 + pol1 (distinct workers, same IP) to verify the 10/hr IP limiter triggers
                for k in range(12):
                    actor = [crit1, crit2, pol1][k % 3]
                    rr = _rpc(
                        client,
                        "tools/call",
                        {
                            "name": "log_graveyard_attempt",
                            "arguments": {
                                "worker_id": actor["worker_id"],
                                "scope_type": "problem",
                                "scope_id": "2_4_in_4",
                                "status": "plateaued",
                                "approach_name": f"burst_{k}",
                                "summary": "burst test",
                            },
                        },
                        headers={"Authorization": f"Bearer {actor['worker_secret']}"},
                    ).json()
                    if rr.get("result", {}).get("isError") is True and "rate limit" in json.dumps(rr).lower():
                        rate_limit_caught = True
                        break

                # Honest read route stays available while graveyard writes are throttled
                honest_read_ok = client.get("/api/v1/graveyard?scope_type=problem&scope_id=2_4_in_4").status_code == 200

            ok = (
                duplicate_claims == 0
                and reclaim_ok
                and invalid_accepted == 0
                and good_ok
                and rate_limit_caught
                and graveyard_roundtrip
                and honest_read_ok
            )
            return {
                "pass": ok,
                "agents": max(8, num_agents),
                "claimed_count_on_race": claimed_count,
                "duplicate_claims": duplicate_claims,
                "reclaim_after_expiry": reclaim_ok,
                "invalid_accepted": invalid_accepted,
                "valid_accepted": good_ok,
                "rate_limit_caught": rate_limit_caught,
                "graveyard_roundtrip": graveyard_roundtrip,
                "honest_read_ok": honest_read_ok,
            }
    finally:
        if prev_claims is None:
            os.environ.pop("SHAPE_PACKING_AGENT_CLAIMS_ENABLED", None)
        else:
            os.environ["SHAPE_PACKING_AGENT_CLAIMS_ENABLED"] = prev_claims
        if prev_gy is None:
            os.environ.pop("SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED", None)
        else:
            os.environ["SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED"] = prev_gy


def main() -> None:
    parser = argparse.ArgumentParser(description="Local 8-agent swarm simulation (Gate 2).")
    parser.add_argument("--agents", type=int, default=8)
    parser.add_argument("--db", default="shape_packing.db")
    args = parser.parse_args()

    result = run_simulation(args.db, num_agents=args.agents)
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["pass"] else 1)


if __name__ == "__main__":
    main()
