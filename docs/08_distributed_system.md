# Distributed Shape Packing System

This guide explains the architecture, setup, configuration, and execution workflows for the **Distributed Shape Packing** community coordination system.

---

## 1. Overview

The distributed shape packing system coordinates compute across volunteer machines to discover dense 2D packings of regular polygons and polyforms inside geometric containers.

### Key Capabilities
- **Centralized Coordinator**: FastAPI service backed by SQLite in Write-Ahead Logging (WAL) mode.
- **In-Process Geometric SAT Verification**: Every candidate solution is checked in-process via Separating Axis Theorem (SAT) collision detection and container boundary confinement certificates. Invalid solutions or overlapping polygons are rejected with HTTP 400.
- **Multi-Armed Bandit Scheduler**: Balances 90% priority exploitation (targeting low packing density / high void space) with 10% exploration across unattempted families. Automatically excludes proved-optimal configurations.
- **Zero-Dependency Native Worker**: Client daemon written using Python's standard library `urllib` exclusively. Runs unattended at background idle OS priority (`nice 19` / `IDLE_PRIORITY_CLASS`) and integrates with `packer_rs`.

---

## 2. Environment and Prerequisites

### Requirements
- **Python**: Version 3.10 or higher.
- **Rust Toolchain**: `cargo` and `rustc` (required to compile `packer_rs`).
- **Dependencies**:
  - Coordinator Server: `fastapi`, `uvicorn`, `pydantic`.
  - Worker Daemon: Zero external networking dependencies (Python standard library only). Requires `packer_rs` (compiled via `cargo build --release` in `packer_rs/`).

### Python Environment (venv vs System)
You can run directly with system Python or create a dedicated virtual environment:

```bash
# Optional: Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install required dependencies
pip install -r requirements.txt
pip install fastapi uvicorn
```

### Build the Rust Solver
Ensure the native solver extension is compiled in release mode:

```bash
cd packer_rs
cargo build --release
cd ..
```

---

## 3. Running the Coordinator Server

### 1. Initialize and Seed the Database
Seed the SQLite database with the 2,200+ historical benchmarks cataloged in `data/packingVerification/`:

```bash
python -c "
from src.shape_packing.server.database import init_db, seed_problems_from_verification
conn = init_db('shape_packing.db')
count = seed_problems_from_verification(conn, 'data/packingVerification')
print(f'Successfully seeded {count} benchmark problems.')
conn.close()
"
```

### 2. Start the FastAPI Service with Uvicorn

```bash
# Development mode (single worker with auto-reload)
uvicorn src.shape_packing.server.app:app --host 0.0.0.0 --port 8000 --reload

# Production mode (multi-worker)
uvicorn src.shape_packing.server.app:app --host 0.0.0.0 --port 8000 --workers 4
```

The coordinator is now accessible at `http://localhost:8000`. You can explore the interactive OpenAPI documentation at:
- `http://localhost:8000/docs`

---

## 4. Volunteer Worker Clients

Volunteers can contribute compute using either the standalone Rust binary (recommended for non-technical users and headless nodes) or the Python client daemon.

### Standalone Rust Worker (`shape-packing-worker`)

The standalone binary is a self-contained executable (~4 MB) compiled with zero Python runtime dependencies. It runs the native packing solver across all CPU cores using Rayon multithreading.

#### Downloading Pre-Built Releases
Download the archive for your operating system from the repository's GitHub Releases page:
- Windows (x86_64): `shape-packing-worker-windows-x86_64.zip`
- Windows (ARM64): `shape-packing-worker-windows-arm64.zip`
- Linux (x86_64): `shape-packing-worker-linux-x86_64.tar.gz`
- Linux (ARM64): `shape-packing-worker-linux-arm64.tar.gz`
- macOS (Universal binary for Intel and Apple Silicon): `shape-packing-worker-macos-universal.tar.gz`

Extract the archive and run the executable directly.

#### First-Run Setup
Running the executable without prior configuration launches an interactive console wizard:

```text
=============================================
    Distributed Shape Packing Worker Setup
=============================================
[?] Coordinator Server URL [https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net]:
[?] Volunteer Username [username]:
[?] Allocated CPU Cores (1-24) [24]:
[?] Thread Mode (1 = all cores per problem, 2 = one problem per thread) [1]:
```

The worker saves your answers to `~/.shape_packing_worker.json`, registers with the coordinator, and begins solving problems. On future runs, it loads this configuration file automatically.

#### Command-Line Flags

```bash
# Run with explicit server, credentials, and per-thread mode
shape-packing-worker --server https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net --username alice --cores 8 --thread-mode per-thread

# Non-interactive mode (uses environment variables or defaults, skips prompts)
shape-packing-worker --no-interactive
```

| Flag | Default | Description |
|---|---|---|
| `-s, --server <URL>` | `https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net` | Coordinator base URL |
| `-u, --username <NAME>` | System username | Volunteer handle for rankings |
| `-c, --cores <N>` | System CPU count | CPU threads allocated to solver work |
| `--thread-mode <MODE>` | `per_problem` | `per_problem` (all cores collaborate on one problem) or `per_thread` (each thread leases its own problem, matching the browser WASM worker) |
| `--tier <TIER>` | `all` | Optional problem tier filter (`all`, `benchmark`, or `frontier`) |
| `--family <SLUG>` | `all` | Optional shape family filter (e.g., `8_in_9`, `circle_in_semicircle`) |
| `--config <PATH>` | `~/.shape_packing_worker.json` | Path to JSON config file |
| `--no-interactive` | Disabled | Use config, environment variables, or defaults without prompting |
| `-h, --help` | | Print usage information |
| `-V, --version` | | Print version |

#### Automatic Startup on Login
The binary can configure itself to start automatically when you log in. This requires no administrator or root privileges:

```bash
# Enable automatic startup
shape-packing-worker autostart enable

# Check current startup status
shape-packing-worker autostart status

# Disable automatic startup
shape-packing-worker autostart disable
```

Platform mechanisms used:
- Windows: `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` registry entry.
- Linux: `~/.config/autostart/shape-packing-worker.desktop` XDG entry.
- macOS: `~/Library/LaunchAgents/com.shapepacking.worker.plist` LaunchAgent.

#### Compiling from Source
To compile the standalone worker locally:

```bash
cargo build --release --bin shape-packing-worker --no-default-features --manifest-path packer_rs/Cargo.toml
```

The resulting executable is located at `packer_rs/target/release/shape-packing-worker` (or `.exe` on Windows).

---

### Python Worker Daemon

Volunteers working within an existing Python development environment can run the Python worker script:

```bash
python -m src.shape_packing.client.native_worker --server https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net --username your_name
```

#### Command-Line Options

| Option | Default | Description |
|---|---|---|
| `--server` | `https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net` | URL of the central coordinator service |
| `--username` | `anonymous` | Volunteer handle for the community leaderboard |
| `--cores` | System CPU count | Number of CPU cores allocated for optimization |
| `--worker-id` | Auto-generated UUID | Optional persistent worker identifier |
| `--poll-interval`| `5.0` | Sleep time (seconds) when all problem leases are currently taken |
| `--max-cycles` | None (infinite) | Exit after completing a set number of work batches |

#### Background Idle Priority
On Linux and macOS, the Python worker calls `os.nice(19)` to yield CPU priority to interactive applications. On Windows, it sets `IDLE_PRIORITY_CLASS`.

#### Graceful Interruption
Pressing `Ctrl+C` (`SIGINT`) or sending `SIGTERM` triggers a clean shutdown:
1. The solver halts the active batch.
2. Completed attempts flush to the coordinator via `/api/v1/heartbeat`.
3. Active problem leases release cleanly via `/api/v1/workers/deregister`.

---

## 5. Configuration Schema (`~/.shape_packing_worker.json`)

All native worker clients share `~/.shape_packing_worker.json` (or the path passed via `--config`). On Unix systems, the Rust worker writes this file with mode `0600` because it stores `worker_secret` credentials. Saving from the Rust CLI preserves any extra desktop GUI fields already present in the file.

```json
{
  "server_url": "https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net",
  "username": "volunteer",
  "worker_id": "550e8400-e29b-41d4-a716-446655440000",
  "worker_secret": "generated-bearer-token",
  "cores": 4,
  "thread_mode": "per_problem",
  "autostart": false,
  "start_minimized": false,
  "minimize_on_close": true,
  "schedule_enabled": false,
  "schedule_start": "22:00",
  "schedule_end": "07:00"
}
```

| Key | Type | Default | Used By | Description |
|---|---|---|---|---|
| `server_url` | string | `https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net` | Rust CLI, Python CLI, Python GUI | Coordinator base URL. |
| `username` | string | `"anonymous"` (CLI) / `"volunteer"` (GUI) | Rust CLI, Python CLI, Python GUI | Public handle shown on `/leaderboard` and recent solutions. |
| `worker_id` | string or `null` | `null` | Rust CLI, Python CLI, Python GUI | Coordinator-assigned UUID for this node. Populated automatically on first registration. |
| `worker_secret` | string or `null` | `null` | Rust CLI, Python CLI, Python GUI | Per-worker Bearer token issued by `/api/v1/workers/register`. Keep private. |
| `cores` | integer | `1` (config default) / detected CPU count (wizard) | Rust CLI, Python GUI | Number of CPU threads to allocate. Values `< 1` clamp to `1`. |
| `thread_mode` | string | `"per_problem"` | Rust CLI | `"per_problem"` splits attempts for one leased problem across all `cores` threads. `"per_thread"` spawns `cores` independent worker threads, each leasing its own problem. |
| `thread_credentials` | object | `{}` | Rust CLI | Map of `"{worker_id}-t{i}"` to per-thread `worker_secret`, populated automatically in `"per_thread"` mode when `cores > 1`. |
| `tier` | string or omitted | omitted (`all`) | Rust CLI | Optional tier filter (`"benchmark"` or `"frontier"`) sent to `/api/v1/work`. |
| `family` | string or omitted | omitted (`all`) | Rust CLI | Optional shape family filter (e.g. `"8_in_9"`) sent to `/api/v1/work`. |
| `autostart` | boolean | `false` | Python GUI | Whether login autostart is enabled for the tray app. |
| `start_minimized` | boolean | `false` | Python GUI | Start the tray app hidden in the system tray instead of opening the window. |
| `minimize_on_close` | boolean | `true` | Python GUI | Closing the window minimizes to the tray instead of exiting. |
| `schedule_enabled` | boolean | `false` | Python GUI | Restrict crunching to the daily `schedule_start`..`schedule_end` window. |
| `schedule_start` | string (`HH:MM`) | `"22:00"` | Python GUI | Local 24-hour start time when scheduling is enabled. |
| `schedule_end` | string (`HH:MM`) | `"07:00"` | Python GUI | Local 24-hour stop time (supports overnight ranges crossing midnight). |

### Headless Environment Variables (Rust CLI `--no-interactive`)

When `~/.shape_packing_worker.json` does not exist and `--no-interactive` is passed, the Rust worker reads these environment variables (overridden by CLI flags if both are provided):

- `SHAPE_PACKING_SERVER`: overrides `server_url`
- `SHAPE_PACKING_USERNAME`: overrides `username`
- `SHAPE_PACKING_CORES`: overrides `cores`
- `SHAPE_PACKING_WORKER_ID`: sets initial `worker_id`
- `SHAPE_PACKING_THREAD_MODE`: sets `thread_mode` (`per_problem` or `per_thread`)
- `SHAPE_PACKING_TIER`: sets `tier` (`benchmark` or `frontier`)
- `SHAPE_PACKING_FAMILY`: sets `family` (e.g., `8_in_9`)

---

## 6. REST API Reference (`/api/v1`)

| Endpoint | Method | Auth | Description |
|---|---|---|---|
| `/api/v1/workers/register` | `POST` | Optional Bearer (required to re-claim an existing `worker_id`) | Register a worker handle and receive `worker_id` and `worker_secret` |
| `/api/v1/work` | `GET` | Bearer | Request an assigned work unit (`?worker_id=...&cores=...&tier=benchmark|frontier`) |
| `/api/v1/solutions` | `POST` | Bearer | Submit candidate coordinates for in-process SAT verification |
| `/api/v1/heartbeat` | `POST` | Bearer | Report completed attempts and optionally release a finished lease (`completed: true`) |
| `/api/v1/workers/deregister` | `POST` | Bearer | Mark worker offline and release active leases on shutdown |
| `/api/v1/leaderboard` | `GET` | Public | Retrieve top contributors ranked by records broken |
| `/api/v1/recent_solutions` | `GET` | Public | Retrieve recently verified solutions |
| `/api/v1/stats` | `GET` | Public | Cluster statistics (total problems, attempts, active workers) |
| `/api/v1/problems/{id}` | `GET` | Public | Problem metadata and active record coordinates |
| `/api/v1/open-problems` | `GET` | Public | Ranked open targets excluding closed statuses and unbacked `CIRCLE_in_8` rows (JSON default; supports `Accept: text/markdown`) |
| `/api/v1/targets/{id}` | `GET` | Public | Canonical vertices, `S_to_s_factor`, `two_s_L_rule`, active coordinates, and `attribution_untrusted` |
| `/api/v1/graveyard` | `GET` | Public | Read untrusted dead-end and plateau graveyard entries (`scope_type`, `scope_id`, `limit`; stays online when writes are disabled) |
| `/api/v1/export/db` | `GET` | `SHAPE_PACKING_BACKUP_TOKEN` Bearer | Stream SQLite snapshot backup |

---

## 7. Desktop System Tray GUI & Autostart Background Service

For volunteers who prefer an unattended background application with visual system tray telemetry, the client package includes a cross-platform Tkinter and `pystray` application (`gui.py`) coupled with a zero-elevation autostart manager (`autostart.py`).

### Key Features
- **Zero Framework Bloat**: Powered by built-in Python Tkinter and lightweight `pystray` + `Pillow` (no heavy Qt dependencies).
- **System Tray Integration**: Dynamic colored status dot (Green = Running, Amber = Paused/Snoozed, Blue = Scheduled Sleep, Gray = Stopped, Red = Connection Error) and quick-action context menu.
- **Dynamic Resource Allocation**: Real-time CPU core slider that sets `RAYON_NUM_THREADS` and `OMP_NUM_THREADS` without restarting the process.
- **Flexible Scheduling**: Set active hours (e.g. night crunching from `22:00` to `07:00`, including midnight-crossing ranges).
- **Pause & Snooze Controls**: 1-click manual pause/resume, plus quick snooze timer options (30 min, 1 hour, 2 hours).
- **Zero-Elevation Autostart**: 1-click toggle to run automatically on system boot:
  - **Windows**: `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (`pythonw.exe` for silent startup)
  - **macOS**: `~/Library/LaunchAgents/com.shapepacking.worker.plist`
  - **Linux**: `~/.config/autostart/shape-packing-worker.desktop`

### Launching the Desktop GUI
```bash
# Standard interactive window mode
python -m src.shape_packing.client.gui

# Start directly minimized to the system tray (used by boot autostart)
python -m src.shape_packing.client.gui --minimized
```

### Managing Autostart via CLI
For headless machines, shell scripts, or cron jobs, the service can be configured directly from the command line:
```bash
# Check current autostart status
python -m src.shape_packing.client.autostart status
python -m src.shape_packing.client.autostart status --json

# Enable autostart on user login
python -m src.shape_packing.client.autostart enable

# Disable autostart
python -m src.shape_packing.client.autostart disable
```
All persistent settings (username, coordinator URL, allocated cores, schedule, autostart preference) are saved to `~/.shape_packing_worker.json`.

---

## 9. Embedded MCP Server (`/mcp`)

The coordinator embeds a stateless Streamable HTTP Model Context Protocol (MCP) server at `/mcp`, built with the official `mcp` Python SDK v2 (`mcp==2.4.1`). It runs in the same FastAPI process as the REST API and shares the service layer (`src/shape_packing/server/service.py`), SQLite database, caches, rate limiters, and single-slot exact verification semaphore.

- **Live endpoint:** `https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/mcp`
- **Transport:** Stateless Streamable HTTP, `POST` only (`GET`, `DELETE`, `PUT`, `PATCH`, and `HEAD` return `405 Method Not Allowed`). `OPTIONS` is allowed for CORS preflight.
- **Measured footprint:** 8 tools (`6,829` characters of `tools/list` JSON) and `155.1 MiB` peak process RSS in local testing, leaving room inside Azure App Service Free F1 (`1 GB RAM`).

### Why It Was Built This Way

Running a separate Node or Rust MCP service would have added another process to maintain and host. Mounting `MCPServer.streamable_http_app()` through an exact-path ASGI route (`_ExactPathAsgiRoute`) inside `src/shape_packing/server/app.py` keeps the stack free on Azure F1, avoids Starlette trailing-slash `307`/`404` redirects on `POST /mcp`, and keeps REST and MCP submissions under the same rate limiters so a client cannot double its quota by alternating endpoints.

Every request passes through `McpGuardMiddleware` before reaching the MCP handler:
- Rejects duplicate singleton headers (`origin`, `authorization`, `mcp-method`, `mcp-name`, `content-length`, `content-encoding`, `content-type`, `transfer-encoding`, `host`, `mcp-protocol-version`) with HTTP `400`.
- Rejects non-identity `Content-Encoding` (such as `gzip`) and non-JSON `Content-Type` with HTTP `415`.
- Rejects bodies larger than `65,536` bytes with HTTP `413` and JSON-RPC batch arrays or non-finite numbers (`NaN`, `Infinity`) with HTTP `400`.
- Enforces `Origin` allowlists (HTTP `403`) and DNS-rebinding `Host` allowlists via `TransportSecuritySettings`.
- Rejects credential-like tool arguments (`worker_secret`, `secret`, `token`, `api_key`, `apikey`, `authorization`, `password`) case-insensitively on any tool call, and rejects unknown extra arguments on `submit_packing`, `verify_packing`, `claim_target`, and `log_graveyard_attempt`.
- Validates `Mcp-Method` and `Mcp-Name` headers against the JSON-RPC body when present.
- Sets `Cache-Control: no-store` on `/mcp` responses.

### Tools and Resource

| Kind | Name | Auth | Purpose |
|---|---|---|---|
| Tool | `list_open_targets` | Public | Ranked open targets (`min_n=4` default; excludes `proved_optimal`, `trivial`, `unsupported`, and unbacked `CIRCLE_in_8` rows). Gap is measured against the area lower bound. |
| Tool | `list_problem_families` | Public | Summary across the 197 active catalog families (`search`, `tier`, `limit`). |
| Tool | `get_problem_spec` | Public | Canonical vertices, `S_to_s_factor`, `two_s_L_rule`, active coordinates, and user fields isolated under `attribution_untrusted` (`untrusted: true`). |
| Tool | `get_recent_activity` | Public | Recent verified solutions, active worker count, and top leaderboard rows. |
| Tool | `verify_packing` | Public (Bearer optional) | Runs `float-sat` by default. Passing `strict_exact: true` runs `strict-mp60` (`<= 1e-12`) only when `N <= 40` and the rolling hourly CPU budget allows it. For `N > 40` or `exact-rational`, run `python3 scripts/verify_exact.py` locally. |
| Tool | `submit_packing` | Required Bearer header | Verifies `f64` then `strict-mp60` (`run_rational=False` for F1 CPU safety), rejects closed problems, enforces `RECORD_MIN_IMPROVEMENT = 1e-5` (or missing-geometry backfill), and stores self-reported `ai_model`/`ai_harness` plus server-computed `verification_tier`. |
| Tool | `claim_target` | Required Bearer header | Claims an exclusive `lease_kind='agent'` target isolated from volunteer worker leases (caps: `2/agent`, `4/IP-hash`, `100` global; expiry clamped to `[300, 3600]` s; excludes unbacked `CIRCLE_in_8` on auto-pick). |
| Tool | `log_graveyard_attempt` | Required Bearer header | Records a dead-end, plateaued, or superseded approach for a valid `problem` or active catalog `family` (rate limits: `5/min worker`, `10/hr IP`; retention: `50/worker`, `5,000` global; returned with `untrusted: true` on `GET /api/v1/graveyard`). |
| Resource | `shape-packing://spec/format` | Public | Markdown summary of the coordinate format, `S` vs `s` rules, and verification tiers. |

### How to Connect an Agent

1. Register an agent worker if you plan to call `submit_packing` (read tools and default `verify_packing` need no credentials):
   ```bash
   curl -X POST https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/api/v1/workers/register \
     -H "Content-Type: application/json" \
     -d '{"username": "your_handle", "client_type": "agent"}'
   ```
   Store the returned `worker_id` and `worker_secret` outside git. To disable a leaked key, set both `revoked_at = CURRENT_TIMESTAMP` and `secret_hash = NULL` in SQLite.

2. Point your MCP client at the endpoint using an environment variable for the token (never commit secrets in `.mcp.json` or editor configs):
   ```json
   {
     "mcpServers": {
       "shape-packing": {
         "type": "http",
         "url": "https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/mcp",
         "headers": {
           "Authorization": "Bearer ${SHAPE_PACKING_WORKER_SECRET}"
         }
       }
     }
   }
   ```

3. Smoke-test `tools/list` from the shell:
   ```bash
   curl -sS -X POST https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/mcp \
     -H "Content-Type: application/json" \
     -H "Accept: application/json" \
     -H "Mcp-Method: tools/list" \
     -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
   ```

### Environment Variables

| Variable | Default | Effect |
|---|---|---|
| `SHAPE_PACKING_MCP_ENABLED` | `"1"` | Set to `"0"` to disable `/mcp` while leaving `/api/v1/*` running. |
| `SHAPE_PACKING_MCP_ALLOWED_ORIGINS` | REST default origins | Comma-separated browser `Origin` allowlist. An explicit empty string `""` blocks all browser origins while allowing CLI/IDE clients with no `Origin` header. |
| `SHAPE_PACKING_MCP_ALLOWED_HOSTS` | Azure hostname, loopback, `testserver` | Comma-separated `Host` allowlist for DNS-rebinding protection. |
| `SHAPE_PACKING_VERIFY_EXACT_HOURLY_CPU_SEC` | `"600"` | Rolling 1-hour wall-clock budget for remote `strict-mp60` calls inside `verify_packing` (counts passing, failing, and timed-out runs). `"0"` disables remote `strict-mp60` on `verify_packing`. |
| `SHAPE_PACKING_AGENT_CLAIMS_ENABLED` | `"1"` | Set to `"0"` to disable `claim_target` without affecting volunteer worker leases. |
| `SHAPE_PACKING_GRAVEYARD_WRITES_ENABLED` | `"1"` | Set to `"0"` to disable `log_graveyard_attempt` while keeping `GET /api/v1/graveyard` online. |
| `SHAPE_PACKING_SQLITE_JOURNAL_MODE` | `DELETE` on Azure (`WEBSITE_INSTANCE_ID` set), `WAL` locally | Explicit override (`WAL`, `DELETE`, `TRUNCATE`, `PERSIST`, `MEMORY`, `OFF`). Defaults to `DELETE` with `synchronous = FULL` on Azure App Service because `/home/data` is a CIFS mount. |

### Storage Note (Azure App Service)

On the live Azure App Service Free F1 instance, `SHAPE_PACKING_DB_PATH` is `/home/data/shape_packing.db`. `df -T /home/data` reports a `cifs` mount (1 GiB total). When `WEBSITE_INSTANCE_ID` is set, `init_db()` defaults to `PRAGMA journal_mode = DELETE` and `PRAGMA synchronous = FULL` on every connection to avoid WAL `-shm` locking issues across CIFS remounts.

---

## 10. Running the Distributed Test Suite

The distributed engine includes unit tests, concurrency suites, MCP tests, and fleet integration tests:

```bash
# Run MCP server and Phase 1 service tests
pytest tests/test_mcp_server.py \
       tests/test_server_service_phase1.py \
       tests/test_server_hardening_phase0.py -v

```bash
# Run client GUI and background service tests
pytest tests/test_client_controller.py \
       tests/test_client_autostart.py \
       tests/test_client_tray.py \
       tests/test_client_gui.py -v

# Run unit and end-to-end integration tests (177 tests)
pytest tests/test_server_database.py \
       tests/test_server_scheduler.py \
       tests/test_server_api.py \
       tests/test_native_worker.py \
       tests/test_distributed_e2e.py -v

# Run high-concurrency stress and race-condition tests (44 tests)
pytest tests/test_server_database_concurrency.py \
       tests/test_server_scheduler_concurrency.py \
       tests/test_server_api_concurrency.py \
       tests/test_native_worker_concurrency.py \
       tests/test_distributed_fleet_challenge.py -v
```
