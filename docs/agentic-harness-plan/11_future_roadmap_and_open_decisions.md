# Deferred Roadmap & Consolidated Open Decisions Log

Every deferred feature from the two input Google Docs lives here with an **explicit trigger condition** so we avoid speculative bloat today without losing good ideas.

---

## 1. MCP Apps Interactive 2D Packing Viewer (`SEP-1865`)
- **What it is:** `ui://shape-packing/viewer.html` (`text/html;profile=mcp-app`) linked via `_meta.ui.resourceUri` on `get_problem_spec` and `verify_packing`, rendering packings and collisions inline in Claude, ChatGPT, VS Code Copilot, Goose, and Postman.
- **Why deferred:** Zero impact on solver discovery throughput; adds sandboxed HTML/CSP bundle maintenance.
- **Trigger:** Recurring conversational requests from chat-host users wanting inline visual inspection.
- **Lean build:** Reuse existing SVG rendering math from `site/` (strict CSP, zero external fonts/CDNs).

## 2. Skills over MCP (`SEP-2640`)
- **What it is:** Serving digest-verified `SKILL.md` manifests via `io.modelcontextprotocol/skills`.
- **Why deferred:** Host adoption still maturing; repo-local `SKILL.md` works across all major coding agents today and preserves frozen-local-instruction security.
- **Trigger:** At least 2 major coding agents natively auto-discover and pin `SEP-2640` skills.

## 3. OAuth 2.1 + RFC 9728 + CIMD (and GitHub-Verified Agent Keys)
- **What it is:** `/.well-known/oauth-protected-resource` (RFC 9728) + Client ID Metadata Documents (CIMD, replacing deprecated DCR) backed by GitHub OAuth.
- **Why deferred:** Existing 256-bit `worker_secret` Bearer auth (`SHA-256` hashed) + `revoked_at` + `secret_hash=NULL` solves Phase 1–2 with zero external IdP cost.
- **Trigger:** Submitting `/mcp` to ChatGPT/Claude hosted connector directories (mandate OAuth 2.1), OR Sybil abuse beyond IP/rate-limit containment.

## 4. Official MCP Registry & GitHub Curated MCP Registry
- **What it is:** Publishing `io.github.targed/shape-packing` to `registry.modelcontextprotocol.io` and GitHub's curated registry (VS Code gallery).
- **Why deferred:** Never advertise before Gate 1 proves stability.
- **Trigger:** 2+ weeks of clean Phase 1 Azure uptime with zero CPU exhaustion incidents.

## 5. Local `stdio` MCP / CLI Verifier Wrapper (`uvx` / Rust `verify`)
- **What it is:** Local stdio MCP server wrapping `scripts/verify_exact.py` or a future `packer_rs verify` subcommand.
- **Why deferred:** Shell-capable agents already run `python3 scripts/verify_exact.py solution.json` directly with zero install.
- **Trigger:** Users running sandboxed IDE clients without shell access, OR `N=100` Python `Decimal` latency remaining slow even after Phase 0's AABB/normal caching.

## 6. WebMCP (`document.modelContext`) for Browser WASM Solver
- **What it is:** Registering `solve_attempt_wasm` via W3C Draft `document.modelContext.registerTool()` inside `site/src/pages/contribute.astro`.
- **Why deferred:** W3C Draft / Chrome Origin Trial (already renamed once when Chrome v152 removed `navigator.modelContext`).
- **Trigger:** W3C WebMCP reaches stable cross-browser recommendation.

## 7. Hosting & Database Graduation Triggers
- **Azure Free F1 → Basic B1 (~\$13/mo) or Oracle Cloud Always Free VM (`VM.Standard.A1.Flex`):** Trigger if Gate 1 RSS `> 250 MiB`, daily CPU burn routinely `> 40 min/day`, Azure Files SMB/CIFS WAL issues arise, or cold-start sleeps disrupt MCP clients. (See `docs/superpowers/specs/2026-11-27-coordinator-hosting-research.md`.)
- **SQLite git-committed `shape_packing.db` (`30.7 MiB` today) → streaming `.db.gz` / rolling GitHub Release asset:** Trigger at **`40.0 MiB`** (`sync-azure-db.yml:26` hard cap is `50.0 MiB` = `52,428,800 B`; see [Doc 06](06_phase1_api_leases_auth_and_graveyard.md#database-growth-and-500-mib-sync-mitigation)).
- **SQLite → Postgres:** Trigger only if multi-replica scaling or heavy write contention outgrows single-writer SQLite.

---

## 8. Consolidated Open Decisions Log (Sign Off Before Starting Execution)

| ID | Question | Recommended Default (Used Throughout Docs 00–10) | Alternatives | Impacts |
|---|---|---|---|---|
| **OD-1** | Confirm current Azure App Service SKU, DB mount filesystem (`/home/data/` SMB vs local disk), and whether paid upgrade (`B1` ~\$13/mo) or OCI Always Free migration is acceptable. | Stay on **Free F1** with `requirements-server.txt` + `f64`-only public verify + `Semaphore(1)` + `600 s/hr` cap; measure RSS/CPU/mount at Gate 0–1 before spending \$1. | Upgrade to B1 immediately (Always-On, no 60 min/day cap); migrate to OCI Always Free. | Docs 02, 05, 06, 10 |
| **OD-2** | Should `/api/v1/solutions` **hard-reject** candidates failing `strict-mp60` (`1e-12`, `run_rational=False`) even if they pass `f64` `1e-7`? | **YES (hard reject)** — verified `0/105` existing records fail `1e-12`! | Accept as lower `"float-sat"` tier. | Docs 03, 05, 09 |
| **OD-3** | Phase 1 agent write auth model? | **Hybrid:** GitHub PRs (`submissions/`, auto-verified by `verify-submissions.yml`) **+** Bearer `worker_secret` (`client_type="agent"`) for live API/`/mcp`. | **PR-only** until Phase 2; **GitHub OAuth** upfront (heavier). | Docs 03, 05, 06, 09 |
| **OD-4** | Cleanup of **47 unbacked `CIRCLE_in_8` anomalies** and **2 legacy DB-only families** (`ELLIPSE`, `TRIANGLE (ARBITRARY)`)? | Run `python3 scripts/fix_circle_in_8_inversions.py --db <copy.db>` (omitting `--apply` is dry-run — **no `--dry-run` flag exists!**), then apply after review; keep the 2 legacy families as read-only historical rows (hidden by default in `list_problem_families`). | Leave `CIRCLE_in_8` filtered only in SQL; delete legacy rows. | Docs 01, 06 |
| **OD-5** | First target families for Phase 3 Lean 4 (`shape-packing-lean`, independent anytime after Gate 0)? | **Tier 1:** 20 rational-vertex records (`4`, `DOMINO`, `L`). **Tier 2:** Friedman `4_in_4` (`n=2,3,5,7,8`) + 3 small-`N` catalog families (`DOMINO`, `L`, `RHOMBUS`). | Start with `CIRCLE` packs (harder transcendental enclosures). | Doc 08 |
| **OD-6** | Self-host Google Fonts (`IBM Plex` + `Newsreader`) to remove `fonts.googleapis.com` / `fonts.gstatic.com` from `BaseLayout.astro` CSP? | **Separate PR** (keep out of agentic harness scope). | Include in Phase 0. | Doc 03 |
| **OD-7** | When `shape_packing.db` hits `40.0 MiB`, prefer chunked streaming `.db.gz` / rolling GitHub Release asset or archiving superseded `is_current_record = 0` geometry (`7.22 MiB` today)? | **Streaming `.db.gz` + rolling Release asset** (zero data removal, stops daily binary git bloat!). | Archive superseded coordinates to release asset while keeping metadata rows in SQLite. | Docs 06, 10 |
| **OD-8** | Include `"agent"` filter pill on public `/leaderboard` and `verification_tier` badges on `/results` in Phase 1? | **Yes — minimal pill** (`All` / `Grid` / `AI Agent`) via `LeaderboardTable.astro` + `api.ts`, and `verification_tier` via `build_site_data.py` + `results-index.json.ts` + `ResultsTable.astro`. | Defer UI badges until Phase 2. | Doc 06 |
