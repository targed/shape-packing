# ARM Release Feasibility Research (`shape-packing-worker`)

Date: 2026-12-04

## Summary

Adding ARM64 release builds for `shape-packing-worker` is feasible with minimal changes to `.github/workflows/release.yml`:

- **macOS ARM64 (`aarch64-apple-darwin`)** is already built and bundled in `shape-packing-worker-macos-universal.tar.gz`.
- **Linux ARM64 (`aarch64-unknown-linux-gnu`)** and **Windows ARM64 (`aarch64-pc-windows-msvc`)** are both Rust Tier 1 targets and can be built natively on GitHub-hosted ARM64 runners, which are free for public repositories.
- **32-bit ARMv7 (`armv7-unknown-linux-gnueabihf`)** is not recommended for launch because modern SBCs (Raspberry Pi 4/5 64-bit) and cloud ARM instances run 64-bit `aarch64`, and 32-bit adds cross-compilation maintenance for minimal compute return.

---

## 1. Target Matrix & Rust Tier Status

Source: [Rust Platform Support](https://doc.rust-lang.org/nightly/rustc/platform-support.html)

| Platform | Rust Target | Tier | Status in `release.yml` | Recommendation |
| :--- | :--- | :--- | :--- | :--- |
| macOS Apple Silicon | `aarch64-apple-darwin` | Tier 1 (Host Tools) | Already built (`macos-universal`) | Keep as-is |
| Linux ARM64 (glibc) | `aarch64-unknown-linux-gnu` | Tier 1 (Host Tools) | Missing | **Add** (`ubuntu-22.04-arm`) |
| Windows ARM64 | `aarch64-pc-windows-msvc` | Tier 1 (Host Tools) | Missing | **Add** (`windows-11-arm`) |
| Linux ARM64 (musl) | `aarch64-unknown-linux-musl` | Tier 2 | Missing | Skip unless static binary needed (higher multi-thread allocator contention under `rayon`, requires musl toolchain for `ring`) |
| Linux ARMv7 (32-bit) | `armv7-unknown-linux-gnueabihf` | Tier 2 (Host Tools) | Missing | Skip (legacy 32-bit only) |

### Linux glibc compatibility note
Dynamically linked `gnu` binaries depend on the build host's glibc version. Using `ubuntu-22.04-arm` (glibc 2.35) instead of `ubuntu-24.04-arm` (glibc 2.39) ensures the binary runs on Ubuntu 22.04+, Debian 12+, and Raspberry Pi OS Bookworm+ without `GLIBC_2.38`/`2.39` symbol errors.

---

## 2. GitHub Actions ARM64 Runners (Public Repos)

Source: [About GitHub-hosted runners](https://docs.github.com/en/actions/using-github-hosted-runners/about-github-hosted-runners/about-github-hosted-runners)

For public repositories (such as `targed/shape-packing`), GitHub provides standard ARM64 runners at no cost (4 vCPUs, 16 GB RAM, 14 GB SSD):
- **Linux ARM64:** `ubuntu-22.04-arm` / `ubuntu-24.04-arm`
- **Windows ARM64:** `windows-11-arm` (includes native ARM64 MSVC and LLVM/Clang)

---

## 3. Codebase & Dependency Audit (`packer_rs`)

### `#[cfg(...)]` Audit (`packer_rs/src/`)
- `packer_rs/src/solver.rs` and `packer_rs/src/lib.rs` only guard `wasm32` / `python` / `wasm` features. There are no `x86_64`-only intrinsics or inline assembly in `packer_rs/src/`.
- `packer_rs/src/worker/config.rs`, `packer_rs/src/worker/autostart.rs`, and `packer_rs/src/bin/worker.rs` branch strictly on OS (`windows`, `macos`, `unix` / other), not CPU architecture.

### Native Crate Audit (`packer_rs/Cargo.toml` & `packer_rs/Cargo.lock`)
When built with `--no-default-features` (`--bin shape-packing-worker`), the only native C/assembly dependency is:
- `ring 0.17.14` (pulled in by `ureq 2.12.1` → `rustls 0.23.46` → `rustls-webpki 0.103.17`).
  - On **Linux ARM64** (`ubuntu-22.04-arm`): compiles natively with system `gcc` and `strip`.
  - On **Windows ARM64** (`windows-11-arm`): `ring 0.17.x` requires `clang` / `clang-cl` for ARM64 assembly/C files, which is pre-installed on `windows-11-arm` alongside MSVC. Using the native `windows-11-arm` runner avoids cross-compile toolchain path discovery on `windows-latest`.

---

## 4. Proposed Workflow & Docs Scope

1. `.github/workflows/release.yml`:
   - Add `build-linux-arm64` job on `ubuntu-22.04-arm` → `shape-packing-worker-linux-aarch64.tar.gz` (or `linux-arm64.tar.gz`).
   - Add `build-windows-arm64` job on `windows-11-arm` → `shape-packing-worker-windows-aarch64.zip` (or `windows-arm64.zip`).
   - Update `release` job (`needs`, `checksums.sha256`, `attest-build-provenance`, `action-gh-release`).
2. `README.md` & `docs/08_distributed_system.md`:
   - Add the new ARM64 download archives to the release asset lists.
