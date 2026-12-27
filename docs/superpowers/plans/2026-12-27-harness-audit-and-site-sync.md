# Harness Audit, Discovery Sync & Website Update Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Close every real documentation, Lean manifest, MCP resource, and website visibility gap uncovered by the 2026-12-27 audit, and verify live workflows end-to-end.

**Architecture:** Zero database schema changes and zero mutation of `shape_packing.db`. `targed/shape-packing-lean` exports a static `verified_proofs.json` manifest (30 proofs), copied into `site/src/data/verified_proofs.json` so Astro builds static Lean badges and an `/agents` hub with zero runtime calls to GitHub. The `/agents` page reads `GET /api/v1/graveyard` live using `textContent` escaping and marks every row `UNTRUSTED`.

**Tech Stack:** Python 3 stdlib, FastAPI MCP resource, Astro/TypeScript/Tailwind, GitHub Actions.

**Spec:** `docs/agentic-harness-plan/12_implementation_audit_and_status.md`

## Tasks
1. Write `docs/agentic-harness-plan/12_implementation_audit_and_status.md` (done).
2. Add `scripts/export_verified_manifest.py`, `verified_proofs.json`, and `lean-lsp-mcp` notes in `targed/shape-packing-lean`; test `export_verified_manifest.py`.
3. Sync `src/shape_packing/server/service.py` (`format_spec_markdown`), `site/public/{llms.txt,join.txt}`, `CONTRIBUTING.md`, `PROBLEM.md`, and `README.md`.
4. Update Astro website: `architecture.mdx`, `verification-and-metrics.mdx`, `mcp-server.mdx`, new `/agents` hub page (`site/src/pages/agents.astro`), Lean badges in `results-index.json.ts` + `ResultsTable.astro`, nav/footer/page cross-links (`BaseLayout.astro`, `index.astro`, `contribute.astro`, `submit.astro`, `about.astro`).
5. Run pytest, site tests + build, local `verify-submissions.yml` replay, test `shape-packing-lean` PR CI, commit/push both repos, and verify live URLs.
