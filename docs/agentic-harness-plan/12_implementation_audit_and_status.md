# Agentic Harness Implementation Audit & Status (2026-12-27)

> Primary-source audit of `docs/agentic-harness-plan/` (Docs 00-11) against `targed/shape-packing` (`86cd25f50`), `targed/shape-packing-lean` (`28921a7`), live Azure App Service, live GitHub Pages, and GitHub Actions run history.

## 1. Executive Summary

All four planned phases (Phase 0, Phase 1, Phase 2, and Phase 3) have working code live in production or CI, and the Azure CIFS database is confirmed in `DELETE` journal mode (`0` unbacked `CIRCLE_in_8` inverted rows).

This audit also uncovered five real gaps before this sync commit:
1. `site/src/data/site_data.json` is dated Dec 12, 2026, so all `19,755` rows currently carry `verification_tier: null` on `/results`.
2. Website pages (`index.astro`, `contribute.astro`, `submit.astro`, `architecture.mdx`, `verification-and-metrics.mdx`) and `site/public/{llms.txt,join.txt}` / `CONTRIBUTING.md` / `PROBLEM.md` did not link `targed/shape-packing-lean`, `scripts/analyze_contact_graph.py`, `templates/openevolve_packing/`, or `skills/shape-packing-critic/SKILL.md`.
3. `shape-packing-lean` had no `verified_proofs.json` manifest (planned in Doc 08 Task 4 Step 3) and no `lean-lsp-mcp` section in `shape-packing-lean/AGENTS.md`.
4. Live MCP resource `shape-packing://spec/format` omitted `claim_target`, `log_graveyard_attempt`, `/api/v1/graveyard`, solver templates, and `targed/shape-packing-lean`.
5. Two PR CI workflows (`verify-submissions.yml` in `shape-packing` and the `pull_request` `--build-changed` branch of `verify.yml` in `shape-packing-lean`) have zero real PR runs recorded in GitHub Actions.

## 2. Phase-by-Phase Status Matrix

| Plan Doc | Scope | Status | Primary-Source Evidence |
|---|---|---|---|
| **Doc 03** (Phase 0) | Verifier fixes (`verify_exact.py`), `farkas_polish.py --polish-only`, `requirements-server.txt`, `verify-submissions.yml`, `SEC-05..10`, `strict-mp60` gate | Implemented (PR #7 merged); `verify-submissions.yml` has 0 real PR runs | `gh pr list` (#7), `main_shape-packing.yml` green, `gh run list --workflow="Verify Submission JSONs"` = `[]` |
| **Doc 04** (Phase 0) | `llms.txt`, `join.txt`, `robots.txt`, `AGENTS.md`, `skills/shape-packing-{solver,verifier}/SKILL.md`, `CONTRIBUTING.md` | Implemented & live (updated in this sync for Phase 2-3 links) | `PAGES /llms.txt` 200, `PAGES /join.txt` 200, `tests/test_agent_discovery_files.py` 4/4 |
| **Doc 05** (Phase 1) | Embedded stateless `/mcp` (`mcp==2.4.1`), `McpGuardMiddleware`, 6 Phase-1 tools + 1 resource | Implemented & live (expanded to 8 tools in Phase 2) | Live `POST /mcp` `tools/list`: 8 tools (`6,879` bytes); `GET` 405, bad `Origin` 403, batch 400, `text/plain` 415, cred arg `-32602` |
| **Doc 06 P1** (Phase 1) | `ranker.py` helper, minimal DB migration, `service.py`, `/api/v1/open-problems`, `/api/v1/targets/{id}`, site badges | Implemented & live; `site_data.json` stale (`verification_tier: null` for 19,755 rows) | `GET /api/v1/open-problems?limit=2` 200; `LeaderboardTable.astro` has `AGENT` badge; `site_data.json` Dec 12 |
| **Doc 06 P2** (Phase 2) | CIFS `DELETE` journal mode, `lease_kind='agent'` + `claim_target`, `graveyard_entries` + `log_graveyard_attempt` + `GET /api/v1/graveyard` | Implemented & live (PR #8 merged); Azure DB confirmed `delete` | Live `PRAGMA journal_mode;` = `delete`; `GET /api/v1/graveyard?limit=2` 200 `{"untrusted":true,"count":0,"items":[]}` |
| **Doc 07** (Phase 2) | `analyze_contact_graph.py`, `templates/openevolve_packing/`, `farkas_polish.py --solve`, `skills/shape-packing-critic/SKILL.md`, `simulate_agent_swarm.py` | Implemented (PR #8 merged); now linked from site & discovery files | `ls templates/`, `skills/shape-packing-critic/SKILL.md`, `simulate_agent_swarm.py` |
| **Doc 08** (Phase 3) | Separate `targed/shape-packing-lean` repo, frozen `Spec/`, `export_lean_cert.py`, anti-cheat CI, 11 red-team tests, Tier-1 & Tier-2 proofs | Core implemented & CI green (`28921a7`, run `52075876085` 45s) with branch protection; pure-`Int` `Q` replaces Mathlib; `verified_proofs.json` + `lean-lsp-mcp` docs added in this sync | 26 Tier-1 feasibility + 4 Tier-2 optimality proofs, 9/9 unit tests, 11 red-team fixtures, branch protection active |
| **Doc 08 Deferred** | `lean4checker` external replay, `blueprint/` DAG, Tier-2 `n=2..35` proofs | Not implemented yet | Optional hardening / future proof expansion |
| **Doc 11 Deferred** | MCP Apps `ui://` (`SEP-1865`), Skills over MCP (`SEP-2640`), OAuth 2.1/CIMD, MCP Registry, local `stdio` wrapper, WebMCP, streaming `.db.gz`, Postgres, Lean Tier-3 | Intentionally deferred by trigger criteria | DB is `32,161,792` B (`30.7 MiB`) vs `40 MiB` warning / `50 MiB` cap |

## 3. Live Production Probe Snapshot (2026-12-27)

- `GET /api/v1/stats`: HTTP 200 (`19,755` problems, `6,956` verified solutions, `81,827,000` attempts, `flagged_anomalies: 0`, `598` workers).
- `GET /api/v1/open-problems?limit=2`: HTTP 200 (`gap_basis: area_lower_bound`, `active_catalog_only: true`).
- `GET /api/v1/graveyard?limit=2`: HTTP 200 (`{"untrusted":true,"count":0,"items":[]}`).
- `POST /mcp` (`tools/list`): HTTP 200, 8 tools (`list_open_targets`, `list_problem_families`, `get_problem_spec`, `get_recent_activity`, `verify_packing`, `submit_packing`, `claim_target`, `log_graveyard_attempt`), `6,879` bytes.
- Live negative security checks: `GET /mcp` -> `405`, bad `Origin` -> `403`, JSON batch -> `400`, `text/plain` -> `415`, `worker_secret` tool arg -> `-32602`.
- Azure SSH checks: `PRAGMA journal_mode;` = `delete`; `fix_circle_in_8_inversions.py --db /home/data/shape_packing.db` matched `0` inverted rows.
- GitHub Pages: `/llms.txt`, `/join.txt`, `/docs/mcp-server/` all HTTP 200.
- GitHub Actions (`targed/shape-packing`): last `Sync Azure Coordinator DB to Git` ran `2026-12-26T12:05:07Z` (`success`); `Verify Submission JSONs` has `0` runs.
- GitHub Actions (`targed/shape-packing-lean`): `Verify Lean 4 Submissions` run `52075876085` (`success`, 45s, zero Node.js 20 warnings); `pull_request` branch untested on a real PR.

## 4. Open / Remaining After This Sync

1. Rebuild `site/src/data/site_data.json` after the next `sync-azure-db.yml` run so `/results` displays `verification_tier` badges on newly submitted solutions (existing historical rows have `NULL` unless backfilled).
2. Add optional `lean4checker` replay and `blueprint/` DAG in `targed/shape-packing-lean` once external proof PRs start arriving.
3. Expand Tier-2 Lean optimality proofs (`4_in_4` `n=2,3,5,7,8`, small-`N` `DOMINO`/`L`).
4. Add `docs/06_project_history.md` note documenting the historical `workers` attempt/record delta (`123,000` attempts / `6` records noted in Doc 06).
5. Trigger-gated Doc 11 items stay deferred until usage warrants them (e.g., Official MCP Registry after 2 weeks of clean uptime; streaming `.db.gz` at `40 MiB`).
