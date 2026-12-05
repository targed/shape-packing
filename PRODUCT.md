# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Co-primary audiences:
1. **Computational geometry researchers and packing enthusiasts** browsing verified 2D bounds across shape families, inspecting candidate SVG/coordinate layouts, and submitting or auditing external packings (`/results`, `/family/*`, `/problem`, `/submit`).
2. **Compute volunteers** donating CPU threads through the in-browser WebAssembly worker (`/contribute`) or downloading the standalone Rust CLI worker (`shape-packing-worker`).

## Product Purpose

Shape Packing is an open-source 2D geometric packing benchmark, verification archive, and distributed volunteer optimization platform. It tracks best-known container sizes (`s`), optimization gaps, and priority targets across benchmark and frontier shape families while making verification and compute contribution accessible without local Python or Rust setup.

## Positioning

Unlike static coordinate tables or unverified solver dumps, Shape Packing verifies every stored candidate in-process using double-precision Separating Axis Theorem (SAT) collision and containment checks, pairs published literature bounds with a live lease-queue distributed solver (browser WASM and native Rust workers), and lets independent researchers validate and submit external packings with attribution.

## Operating Context

- **Web frontend**: Static Astro 5 + Tailwind CSS site (`site/`) hosted on GitHub Pages (`https://targed.github.io/shape-packing`), pre-rendered from `site/src/data/site_data.json` and hydrated client-side from the live coordinator API.
- **Coordinator backend**: FastAPI + SQLite service (`https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net`) managing work leases, heartbeats, worker leaderboards, and solution verification.
- **Community & distribution**: Source and binary releases on GitHub (`targed/shape-packing`) and contributor coordination on Discord.

## Capabilities and Constraints

- **Static-host & CSP constraint**: All web UI must run as a static Astro build compatible with GitHub Pages and the strict `<meta http-equiv="Content-Security-Policy">` in `site/src/layouts/BaseLayout.astro` (`script-src 'self' 'wasm-unsafe-eval'`, restricted `connect-src`, `object-src 'none'`).
- **Verification & epistemic boundary**: Stored packings are reproducible computational artifacts verified by deterministic SAT containment and non-overlap geometry—not formal mathematical proofs of optimality unless independently proved.
- **Domain terminology**: `s` (minimum container scale/side length), Benchmark tier (`3..10`-gons, `CIRCLE`, `TAN`, `DOMINO`, `L`, `SEMICIRCLE`, `QUADRANT`), Frontier tier (`RHOMBUS`, `PARALLELOGRAM`, `TRAPEZOID` pairs), "Previous Best" vs. "Our Best".
- **Undecided**: Formal accessibility compliance target (such as WCAG 2.1 AA) has not been set as a binding policy.

## Brand Commitments

- **Name**: Shape Packing ("Geometric Benchmark & Distributed Solver").
- **Upstream acknowledgments**: Explicitly credits and complements Erich Friedman's *Packing Center* (`https://erich-friedman.github.io/packing/`) and Eckard Specht's *Packomania* (`https://www.packomania.com/`).

## Evidence on Hand

- `site/src/data/site_data.json`: Generated benchmark and frontier dataset covering `N=1..100` problem definitions and verified coordinates.
- `data/packingVerification/*.json` and `data/records/manifest.json`: Reference verification inputs and verified record manifests.
- `site/public/wasm/`: Compiled WebAssembly packing worker used by `/contribute`.
- Live coordinator endpoints (`/api/v1/stats`, `/api/v1/problems`, `/api/v1/leaderboard`) on Azure App Service.
- **Absences not to fabricate**: No formal mathematical optimality certificates/proofs, user testimonials, or commercial SLA metrics exist.

## Product Principles

1. **Geometric truth first**: Display and accept only SAT-verified, reproducible coordinate packings.
2. **Zero-friction participation**: Let visitors inspect geometries, verify external coordinates (`/submit`), or donate CPU threads (`/contribute`) directly in the browser or via single-binary downloads.
3. **Resilient progressive hydration**: Keep the static GitHub Pages build fast and legible standalone while upgrading views with live coordinator metrics when reachable.
4. **Transparent provenance**: Preserve attribution to upstream literature (Friedman, Packomania) and external contributors while clearly distinguishing computational records from formal proofs.
