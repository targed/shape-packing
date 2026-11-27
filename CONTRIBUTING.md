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
