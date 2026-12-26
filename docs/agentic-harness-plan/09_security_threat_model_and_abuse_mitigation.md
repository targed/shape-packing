# Agentic Security, Threat Model & Abuse Mitigation

This document **extends** [docs/security/shape-packing-threat-model.md](../security/shape-packing-threat-model.md) (`TM-01`–`TM-07`) with the attack surface added by autonomous AI agents, `/mcp`, `llms.txt`/`join.txt`, Phase 2 leases/Graveyard, local evolved solver scripts, and Lean 4 formal-proof PRs.

---

## 1. New Trust Boundaries

```mermaid
flowchart LR
    Internet["Public Internet / Autonomous Agents"] -->|"Untrusted POST /mcp"| Guard["McpGuardMiddleware (POST/OPTIONS, No Dup Headers, 415/413, Origin 403, Host 421, SEP-2243)"]
    Guard --> Rate["Stacked IP + Key Rate Limits + Shared Semaphore(1) + Hourly CPU Cap"]
    Rate --> Auth["Bearer worker_secret (SHA-256, revoked_at) — Header Only"]
    Auth --> Ver["f64 Fast-Fail -> strict-mp60 (run_rational=False, records only)"]
    Ver --> DB[("SQLite DB (< 40.0 MiB warning / 50.0 MiB hard cap)")]
    AgentRead["Other Agents"] <-->|"untrusted: true typed JSON"| DB
    NotePR["PRs: notes/*.md & submissions/*"] -->|"Untrusted Text (PR CI JSON-only!)"| AgentRead
    Evolve["LLM-Evolved Solver Code"] -->|"NEVER on Azure/CI! Scrubbed local sandbox"| Local["Contributor Machine"]
    LeanPR["Community Lean 4 PRs"] -->|"Separate Repo"| LeanCI["Read-Only Spec + origin/main sha256 + Tokenizer + lean4checker"]
```

---

## 2. Agentic Threat Table (`AG-01`–`AG-16`)

| ID | Threat / Abuse Path | Likelihood | Impact | Severity | Concrete Mitigation | Plan Owner |
|---|---|---|---|---|---|---|
| **AG-01** | **Indirect prompt injection via `notes/*.md`, `submissions/*`, `source_note`, `worker_username`, `graveyard_entries`:** Injected instructions hijack another agent. | High | High | **Critical** | Frozen local instructions (`SKILL.md`, `join.txt`), zero remote prompt prose; `sanitize_untrusted_text()` strips ASCII + C1 + Unicode `Cc`/`Cf` (bidi, zero-width) + Tag block (`U+E0000–U+E007F`); **all** user text wrapped `untrusted: true`; human approval before PRs/installs. | Docs 03, 04, 06 |
| **AG-02** | **Supply-chain hijack via `llms.txt` / `join.txt` / skills / CI:** Unclaimed npm/PyPI packages, unpinned `npx`/`uvx`/`npm exec`/`pip install`, `curl\|sh`, or mutable Action tags. | Medium | Critical | **Critical** | Zero external package installs in `llms.txt`/`join.txt` (`verify_exact.py` is stdlib Python!). `tests/test_agent_discovery_files.py` scans **all** discovery/skill Markdown files for banned case-insensitive install/pipe patterns. All Actions SHA-pinned. | Docs 03, 04 |
| **AG-03** | **Azure Free F1 CPU exhaustion (`verify_packing` / `verify_exact` DoS):** `100_L_in_8` takes **`2.09 s`** (`mp60 + rat`) on fast dev CPU — F1 cold-start resets wipe buckets. | High | High | **High** | Public `verify_packing` defaults to **`f64`-only** (`strict_exact=True` gated to `N <= 40` + `Semaphore(1)` + `600 CPU-s/hr` cap + **stacked** `6/min IP, burst 2` never bypassed by auth key!). Backend commits pass `run_rational=False` + share the **same** `Semaphore(1)`. `requirements-server.txt` cuts Azure RAM/disk bloat. | Docs 02, 03, 05 |
| **AG-04** | **Verifier gaming & DoS bugs:** `mp_pi()` 28-digit poisoning, `PARALLELOGRAM` area wrong by `√2/2`, `"CIRC"`/`"0"` → 32-gon bypass, `"L_TROMINO"` → no 2-rect check, `1e-9` overlap passing `1e-7`, `bool`/`NaN`/`Inf`/`1e99999999` overflow, `1e-5000` `Fraction` DoS, `1e6`-gon loop, negative `S` & extra coords in `verify_rational`, `proved_optimal`/`trivial` overwrite via API or `commit_backfill_solution`. | High | High | **High** | Every bug fixed + fuzz-tested in Doc 03 Tasks 1–2 & 7; `s <= 1e6`; `strict-mp60` (`1e-12`) enforced on all new/backfill records; closed statuses rejected in `app.py`, `update_solution_record`, **and** `commit_backfill_solution`. | Doc 03 |
| **AG-05** | **Sybil lease griefing (Phase 2):** One IP registers 20 workers (`10/min IP`) and locks all `100` `MAX_GLOBAL_AGENT_LEASES`. | Medium | Medium | **Medium** | `MAX_ACTIVE_LEASES_PER_AGENT = 2`, **`MAX_AGENT_LEASES_PER_IP = 4`**, `MAX_GLOBAL_AGENT_LEASES = 100`, `lease_kind='agent'` isolated from `lease_kind='worker'`, kill switch `SHAPE_PACKING_AGENT_CLAIMS_ENABLED=0`. | Doc 06 P2 |
| **AG-06** | **DNS rebinding (`Host` / `Origin`) against `/mcp`:** Forged `Host` (HTTP 421) or browser `Origin` (HTTP 403). | Medium | Medium | **Medium** | Configure `mcp` v2 `TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=...)` + `McpGuardMiddleware` rejecting disallowed present `Origin` with **HTTP 403** (`allow_credentials=False`). | Doc 05 |
| **AG-07** | **HTTP / `SEP-2243` smuggling:** Duplicate `Origin`/`Authorization`/`Mcp-Method`/`Mcp-Name`/`Content-Length`, JSON-RPC batch arrays `[...]`, `Content-Encoding: gzip` bombs, non-JSON `Content-Type`, non-POST/OPTIONS verbs (`PUT`/`PATCH`/`HEAD`), truncated disconnects. | Medium | High | **High** | Hardened `McpGuardMiddleware` parses multi-value header lists (400 on dupes), rejects verbs `not in ("POST","OPTIONS")` (405), rejects `Content-Encoding != identity` / non-JSON (415), rejects batch arrays & mismatched/empty `Mcp-Method`/`Mcp-Name` (400), enforces inline `65_536 B` cap (413), aborts on disconnect (400). | Doc 05 |
| **AG-08** | **Credential leakage & `revoked_at` bypass:** Tool args logged in transcripts, committed `.mcp.json` tokens, or revoked key hitting `/register` / rollback re-enabling revoked keys. | Medium | High | **High** | Bearer secret read **strictly** from HTTP `Authorization` header (extra `worker_secret` tool arg rejected!). `revoked_at` enforced in `verify_worker_secret`, `resolve_worker_id_by_secret`, `register_worker` (403!), `update_solution_record`, and `assign_work`. **Revocation procedure sets BOTH `revoked_at = CURRENT_TIMESTAMP` AND `secret_hash = NULL`!** | Docs 05, 06, 10 |
| **AG-09** | **DB exhaustion / `50.0 MiB` `sync-azure-db.yml` outage:** `shape_packing.db` (`30.7 MiB` today) hits `52,428,800 B` (`sync-azure-db.yml:26`). | High | High | **High** | `40.0 MiB` warning annotation in `sync-azure-db.yml`; Phase 2 Graveyard caps (`50/worker`, `5,000` total, non-blind eviction); streaming `zlib.compressobj` `.db.gz` / rolling Release asset trigger at `40.0 MiB`. | Docs 03, 06, 10 |
| **AG-10** | **Lean 4 reward hacking & compile-time RCE (Phase 3):** `sorry`/`axiom`/`native_decide`/`bv_decide`/`implemented_by`, `#eval` IO tampering, `@[init]` load-time RCE, `s!"{by exact sorry}"` interpolated strings, rogue `lakefile.lean`, `lake-manifest.json` tampering, weakened `Spec/` or target `S=999`. | High | High | **High** | Separate repo; `origin/main` SHA-256 comparison; read-only frozen mounts; true Lean 4 tokenizer preserving `s!"{...}"` + expanded denylist; **`lean4checker`** replay in fresh `origin/main` checkout; frozen `Spec/Targets/`; **11 mandatory red-team cheat tests**. | Doc 08 |
| **AG-11** | **Arbitrary code execution from evolved solver scripts / PR code:** Malicious `generate.py` or OpenEvolve mutation. | Medium | Critical | **High** | `verify-submissions.yml` checks **JSON only** (never executes PR Python!). Local OpenEvolve `evaluator.py` uses scrubbed env (`PATH`, `PYTHONNOUSERSITE=1`), `cwd=tmpdir`, POSIX `setrlimit`, `timeout=65`, and injects authoritative `(N, inner, container)` + `require_final_metric=True`. | Docs 03, 07 |
| **AG-12** | **Graveyard poisoning, fingerprint squatting & FIFO wipe (Phase 2):** Single IP mints Sybils to wipe `5,000` rows or squat canonical `approach_name`. | Medium | Medium | **Medium** | `UNIQUE(worker_id, scope_type, scope_id, approach_name)` (no cross-user squatting!); `scope_id` validated against DB/catalog; shared `10/hr IP` + `5/min worker` transport caps; `50/worker` cap; evict oldest `superseded`/high-volume rows instead of blind FIFO. | Doc 06 P2 |
| **AG-13** | **Metric-boundary dithering (`1e-5` credit theft) & self-reported model spoofing:** Agent nudges best by `1.0001e-5` to gain `records_broken`. | Low | Low | **Low** | **Honest residual risk:** `workers.records_broken` still increments at `RECORD_MIN_IMPROVEMENT = 1e-5` (consistent with benchmark rules); `ai_model`/`ai_harness` (and Phase 2 `discoverer_credit`/`refiner_credit`) are explicitly labeled **self-reported** while `verification_tier` is **server-computed**. | Doc 06 |
| **AG-14** | **Error-message leakage, `read_cache` thrashing & IPv6 `/64` rate-limit bypass:** Raw `str(exc)` leak; 19,755 IDs evict `read_cache`; rotating `10,001` IPv6 addresses evicts throttled buckets. | Medium | Medium | **Medium** | Sanitized error messages; **separate `problem_cache = TTLCache(10.0, max_items=256)`** (never caches 404s); `security.py` fixes deny-path LRU eviction, strips IPv4 `:port`, normalizes IPv6 to `/64`, and uses rightmost-untrusted XFF hop. | Doc 03 |
| **AG-15** | **`source_url` SSRF:** Downstream link-checker/agent fetches `http://169.254.169.254/...` or `http://127.0.0.1:...`. | Low–Med | Medium | **Medium** | `validate_public_source_url()` rejects `localhost`, literal loopback/private/link-local/reserved IPs (`ipaddress.ip_address`), embedded creds, and non-`http`/`https` schemes. | Doc 03 |
| **AG-16** | **SQLite `WAL` over Azure Files SMB/CIFS corruption:** `/home/data/` SMB mount lacks reliable `-shm` mmap locking across remounts. | Medium | High | **High** | Explicitly inspect live Azure `SHAPE_PACKING_DB_PATH` mount before Phase 1; if on SMB/CIFS, evaluate switching production to `PRAGMA journal_mode = DELETE;` + `busy_timeout = 5000` (safe for single-worker app). | Docs 02, 06, 10 |

---

## 3. Kill Switches & Env Vars (Azure App Service Settings)

| Env Var | Default | Emergency / Strict Value | Semantics |
|---|---|---|---|
| `SHAPE_PACKING_MCP_ENABLED` | `"1"` *(after Gate 1)* | `"0"` | Unmounts `/mcp` cleanly; all `/api/v1/*` routes unaffected. |
| `SHAPE_PACKING_MCP_ALLOWED_ORIGINS` | Unset (`None` → `default_origins + SHAPE_PACKING_ALLOWED_ORIGINS`) | `""` *(empty string!)* | Explicit `""` blocks **all** browser Origins (CLI/IDE clients without `Origin` unaffected). |
| `SHAPE_PACKING_MCP_ALLOWED_HOSTS` | Azure host + `localhost:*`, `127.0.0.1:*`, `[::1]:*`, `testserver` | Exact Azure hostname only | DNS-rebinding `Host` allowlist (`TransportSecuritySettings`). |
| `SHAPE_PACKING_VERIFY_EXACT_HOURLY_CPU_SEC` | `"600"` | `"0"` | Disables remote `strict-mp60` on public `verify_packing` (agents verify locally). |
| `SHAPE_PACKING_AGENT_CLAIMS_ENABLED` *(P2)* | `"1"` *(after Gate 2)* | `"0"` | HTTP 503 on `claim_target`; native/WASM `GET /api/v1/work` unaffected. |
| `SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED` *(P2)* | `"1"` *(after Gate 2)* | `"0"` | HTTP 503 on Graveyard writes; reads stay online. |

**Revoking a compromised key (rollback-safe!):**
```sql
UPDATE workers SET revoked_at = CURRENT_TIMESTAMP, secret_hash = NULL WHERE id = ?;
```

---

## 4. Incident Response Runbook

1. **Azure CPU-minute spike / 503 throttling:** Set `SHAPE_PACKING_VERIFY_EXACT_HOURLY_CPU_SEC=0` (or `SHAPE_PACKING_MCP_ENABLED=0`), inspect hashed `client_ip_hash` in structured `/mcp` logs, revoke abusive key via SQL above.
2. **Prompt injection in `source_note` or `graveyard_entries`:** Flip `SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED=0`, delete offending row(s), revoke `worker_id`, add regression test.
3. **Invalid packing found in DB:** Run `python3 scripts/verify_exact.py --audit-db shape_packing.db --only-records`, demote bad row, restore clean snapshot if needed, add fuzz case to `tests/test_verify_exact_adversarial.py`.
4. **Nightly `sync-azure-db.yml` fails near `50.0 MiB`:** Enable chunked streaming gzip export (`zlib.compressobj`) or switch nightly snapshot to a rolling GitHub Release asset ([Doc 06](06_phase1_api_leases_auth_and_graveyard.md#database-growth-and-500-mib-sync-mitigation)).
