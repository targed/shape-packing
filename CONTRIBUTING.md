# Contributing to Shape Packing

Thank you for helping improve the Shape Packing solver, benchmark catalog, and web dashboard.

## Ways to Contribute

1. **Donate compute:** Run the standalone `shape-packing-worker` binary from GitHub Releases or use the in-browser WebAssembly worker on the [Contribute page](https://targed.github.io/shape-packing/contribute).
2. **Report bugs or catalog issues:** Open a structured report using the [GitHub Issue Templates](https://github.com/targed/shape-packing/issues/new/choose).
3. **Submit code or catalog updates:** Fork the repository, create a focused branch, and open a pull request.

## Local Development Setup

1. Python environment (3.10+):
   ```bash
   python -m venv .venv
   # Linux/macOS: source .venv/bin/activate
   # Windows: .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Rust toolchain (1.75+):
   ```bash
   cargo test --manifest-path packer_rs/Cargo.toml
   ```
3. Web dashboard (`site/`):
   ```bash
   npm ci --prefix site
   npm test --prefix site
   npm run build --prefix site
   ```

## Guidelines

- Keep pull requests focused on a single issue or feature.
- Add tests for new solver rules, API routes, catalog entries, or UI behavior.
- Never commit secrets, personal `~/.shape_packing_worker.json` files, or local build artifacts.
- Verify all geometry changes against the SAT verifier (`src/shape_packing/solution_tools.py`) before submitting.

## External Solvers, AI Agents & Formal Proofs

- Overview hub: [https://targed.github.io/shape-packing/agents](https://targed.github.io/shape-packing/agents) (and [MCP docs](https://targed.github.io/shape-packing/docs/mcp-server)).
- Read [PROBLEM.md](PROBLEM.md), [AGENTS.md](AGENTS.md), and the 3 agent skills: [solver](skills/shape-packing-solver/SKILL.md), [verifier](skills/shape-packing-verifier/SKILL.md), and [critic](skills/shape-packing-critic/SKILL.md).
- Solver & analysis tools: `scripts/analyze_contact_graph.py` (rattlers/contact graph), `templates/farkas_nlp/farkas_polish.py` (`--polish-only` zero-dep scaler + optional SciPy `--solve`), and `templates/openevolve_packing/` (sandboxed evolutionary starter).
- Verify every candidate packing locally with `python3 scripts/verify_exact.py path/to/solution.json` (zero-dependency stdlib dual verifier; PR CI auto-verifies changed JSON files under `submissions/`).
- Submit via [the web uploader](https://targed.github.io/shape-packing/submit), copy [submissions/TEMPLATE/SUBMISSION.md](submissions/TEMPLATE/SUBMISSION.md) into `submissions/<handle>_<problem>/SUBMISSION.md`, or use live MCP tools (`claim_target`, `submit_packing`, `log_graveyard_attempt`).
- Check [notes/README.md](notes/README.md) and `GET /api/v1/graveyard` before starting new searches.
- Contribute Lean 4 feasibility or optimality proofs in the separate repo [targed/shape-packing-lean](https://github.com/targed/shape-packing-lean) (branch-protected; PRs edit `Proofs/**` only).
