# Phase 3: Lean 4 Formalization Repo (`targed/shape-packing-lean`) Blueprint

> **Status:** **Independent blueprint + task specifications** — can start **anytime after Phase 0 Gate 0** (`verify_exact.py` fixes); does NOT depend on Phase 1 MCP or Phase 2 swarm simulation! Expand concrete Lean toolchain/Mathlib rev pins when bootstrapping `targed/shape-packing-lean` (do not guess version tags before bootstrap).

**Goal:** Launch a **separate, isolated repository** (`targed/shape-packing-lean`) containing a human-audited, non-vacuous, frozen Lean 4 2D geometry specification, frozen target statements (`Spec/Targets/`), an automated rational-certificate exporter, an uncheatable **sandboxed `lean4checker` CI gate**, **11 red-team cheat tests**, **20 Tier-1 feasibility certificates**, and **5+ Tier-2 small-`N` analytical optimality proofs**.

**Architecture:** Completely decoupled from `targed/shape-packing` so multi-GB Lean/Mathlib `.lake/` caches never bloat volunteer clones, Azure deploys, or GitHub Pages builds. Track 1 exports verified `exact-rational` JSONs; Track 2 verifies proofs through the Lean 4 kernel + independent `lean4checker` replay and publishes transparent badges (**Kernel Verified** vs **Native-Checked**).

**Tech Stack:** Lean 4 (exact stable release pinned in `lean-toolchain` at bootstrap), Mathlib (exact commit rev pinned in `lakefile.toml` + `lake-manifest.json`), `lean4checker`, `lean-lsp-mcp` (local agent interface), Python 3 stdlib exporter, GitHub Actions CI.

**Spec:** [00_README_and_executive_verdict.md](00_README_and_executive_verdict.md), [01_context_validation_and_fact_check.md](01_context_validation_and_fact_check.md), [09_security_threat_model_and_abuse_mitigation.md](09_security_threat_model_and_abuse_mitigation.md).

## Global Constraints

- **Separate repository:** `targed/shape-packing-lean` (never commit `.lake/` or `lakefile.*` into `targed/shape-packing`).
- **Frozen human-owned surface:** `Spec/`, `Spec/Targets/`, `Spec/Spec.sha256`, `.github/`, `scripts/`, `lakefile.toml`, `lake-manifest.json`, and `lean-toolchain` — protected by GitHub branch protection + `CODEOWNERS` + comparing SHA-256 against **`origin/main:Spec/Spec.sha256`** (never the PR's copy!). **Forbid creating `lakefile.lean`**!
- **Pure kernel standard for Tiers 1–2:** Allowed axioms **strictly** `∅ ∪ {propext, Classical.choice, Quot.sound}` (explicitly accept Lean's zero-axiom message `'<thm>' does not depend on any axioms`!).
- **No blanket optimality promise:** Primary-source baseline:
  - Rotation-free disks in circle: `n = 37` (Wang, `hexagon:2612.02067v1`, **not peer-reviewed, 9 native-checked finite checks**).
  - Rotation-free equal circles in square: `n = 33` (Markót 2021, `PMC8550790`, 13–61 CPU hrs/case).
  - Free-rotation unit squares in circle: **`n = 3`** (Montanher et al. 2019, `PMC6394747` — **NOT `n = 34`!**).

---

## 1. Three-Tier Formalization Roadmap

| Tier | Target | Feasibility | Initial Milestone | Leaderboard Badge |
|---|---|---|---|---|
| **Tier 1: Certified Feasibility** | Machine-checked proof of `AchievesMetric inner container N s` for a frozen target record | **High (Immediate)** | **20** existing `exact-rational` records starting with rational-vertex shapes (`4`, `DOMINO`, `L` — exact `ℚ` arithmetic, zero `cos(π/n)`!) | `KERNEL_VERIFIED_FEASIBLE` |
| **Tier 2: Analytical Small-`N` Optimality** | Unavoidable-point pigeonhole proofs & elementary geometry | **High–Medium** | Friedman `4_in_4` (`n = 2, 3, 5, 7, 8`; later `14, 15, 24, 35`) + 3 small-`N` catalog families (`DOMINO`, `L`, `RHOMBUS` `n = 2..4`) via Lean Blueprint | `KERNEL_VERIFIED_OPTIMAL` |
| **Tier 3: Interval B&B Optimality** *(Deferred)* | Open small-`N` rotated polygon optimality (e.g., `4` squares in circle) | **Medium–Low (Research Frontier)** | Do NOT start until Tiers 1–2 pass 11-test red-team CI! Requires verified interval arithmetic + optional C++17/Rust replay | `KERNEL_VERIFIED_OPTIMAL` OR `NATIVE_CHECKED` |

---

## 2. Repository Structure (`targed/shape-packing-lean`)

```text
shape-packing-lean/
├── lean-toolchain                  # Exact stable Lean 4 version (pinned at bootstrap)
├── lakefile.toml                   # Exact pinned Mathlib rev (NO lakefile.lean allowed in PRs!)
├── lake-manifest.json              # Locked transitive deps
├── .github/
│   ├── CODEOWNERS                  # /Spec/** /.github/** /scripts/** /lakefile.* /lake-manifest.json /lean-toolchain @targed
│   └── workflows/verify.yml        # Sandboxed build + lean4checker replay against origin/main
├── Spec/                           # FROZEN, HUMAN-AUDITED
│   ├── Basic.lean                  # Non-vacuous Vec2, Pose, convexPartDisjoint, polygonContainedIn, ValidPacking, AchievesMetric
│   ├── Shapes.lean                 # Mirrors scripts/verify_exact.py + proves convexParts_nonempty & ccw_positive_area
│   ├── Metric.lean                 # Exact friedmanMetric (incl. 2*S for 4/CIRCLE in L)
│   ├── Targets/                    # Maintainer-frozen theorem statements binding exact (inner, container, N, s)!
│   └── Spec.sha256                 # SHA-256 manifest (compared against origin/main, NOT PR branch!)
├── Proofs/{Feasibility,Optimality}/
├── blueprint/                      # Lean Blueprint task DAG
├── scripts/{export_lean_cert.py,verify_lean_submission.py}
├── tests/redteam/                  # 11 intentional cheat proofs CI MUST reject!
└── AGENTS.md                       # Local lean-lsp-mcp workflow guide
```

---

### Task 1: Design & Freeze Non-Vacuous `Spec/` and `Spec/Targets/`

**Files:**
- Create (in `shape-packing-lean`): `Spec/{Basic,Shapes,Metric}.lean`, `Spec/Targets/*.lean`, `Spec/Spec.sha256`, `.github/CODEOWNERS`

**Critical non-vacuity invariants in `Spec/Basic.lean` (fixing every formal loophole!):**
```lean
structure Vec2 (α : Type) where
  x : α
  y : α

structure Pose where
  cx : ℝ
  cy : ℝ
  ca : ℝ
  sa : ℝ
  unit : ca * ca + sa * sa = 1

def convexPartDisjoint (P Q : List (Vec2 ℝ)) : Prop :=
  P ≠ [] ∧ Q ≠ [] ∧
  ∃ (nx ny b : ℝ), (nx ≠ 0 ∨ ny ≠ 0) ∧
    (∀ v ∈ P, nx * v.x + ny * v.y ≤ b) ∧
    (∀ w ∈ Q, nx * w.x + ny * w.y ≥ b)

def polygonContainedIn (P C : List (Vec2 ℝ)) : Prop :=
  P ≠ [] ∧ C.length ≥ 3 ∧ shoelace2 C > 0 ∧
  ∀ v ∈ P, ∀ edge ∈ ccwEdges C,
    (edge.2.x - edge.1.x) * (v.y - edge.1.y) - (edge.2.y - edge.1.y) * (v.x - edge.1.x) ≥ 0

def ValidPacking (inner container : Shape) (N : ℕ) (S : ℝ) (poses : Fin N → Pose) : Prop :=
  N > 0 ∧ S > 0 ∧
  (∀ i j : Fin N, i.val < j.val → piecesDisjoint inner (poses i) (poses j)) ∧
  (∀ i : Fin N, pieceContained inner container S (poses i))

def AchievesMetric (inner container : Shape) (N : ℕ) (s : ℝ) : Prop :=
  ∃ (S : ℝ) (poses : Fin N → Pose),
    ValidPacking inner container N S poses ∧ friedmanMetric inner container S = s
```
*(In `Spec/Shapes.lean`, cross-audit every vertex against `scripts/verify_exact.py:132-234`, prove `convexParts_nonempty` for every shape, prove `shoelace2 > 0` for every CCW polygon container, and encode `L` outer box `[-5S/6, 7S/6]²` + cutout `[S/6, 7S/6]²` and quadratic `CIRCLE`/`SEMICIRCLE`/`QUADRANT` containment explicitly!)*

- [ ] **Step 1:** Bootstrap repo with latest stable Lean 4 + matching Mathlib release (record exact tags in `lean-toolchain` and `lakefile.toml`, run `lake update` once to commit `lake-manifest.json`).
- [ ] **Step 2:** Write `Spec/{Basic,Shapes,Metric}.lean` and human-audit line-by-line against `verify_exact.py`.
- [ ] **Step 3:** Generate `Spec/Spec.sha256` covering `Spec/**/*.lean`, lock `CODEOWNERS` + GitHub branch protection requiring CI pass and maintainer review on frozen paths.

---

### Task 2: Rational Certificate Exporter (`scripts/export_lean_cert.py`)

**Files:**
- Create (in `shape-packing-lean`): `scripts/export_lean_cert.py`, `tests/test_export_lean_cert.py`

**Interfaces:**
- Consumes: `exact-rational` `solution.json` verified by `targed/shape-packing/scripts/verify_exact.py`.
- Produces: (1) frozen target stub `Spec/Targets/<problem>.lean` (maintainer-reviewed PR) binding exact `(inner, container, N, s)`, and (2) `Proofs/Feasibility/<problem>.lean` containing exact `Fraction` half-angle `(ca, sa)` poses + explicit `(nx, ny, b)` separating-line witnesses for every `i < j` convex part pair.

- [ ] **Step 1:** Write test exporting a small `4_in_L` / `DOMINO_in_4` / `30_DOMINO_in_5` `exact-rational` JSON and asserting zero `sorry`, non-zero normals, exact `Spec` import, and exact convex part-pair witness coverage (`C(N, 2)` for convex shapes, `4 * C(N, 2)` for 2-rect concave `L`!).
- [ ] **Step 2:** Implement `export_lean_cert.py` for `{4, DOMINO, L}` first (splitting large `N >= 25` witness tables into helper defs so elaboration stays `< 2 GB` on `ubuntu-latest`).
- [ ] **Step 3:** Export and compile **20 Tier-1 records** from `shape_packing.db`.

---

### Task 3: Uncheatable Sandboxed Anti-Cheat CI (`verify_lean_submission.py` + `lean4checker`)

**Files:**
- Create (in `shape-packing-lean`): `scripts/verify_lean_submission.py`, `.github/workflows/verify.yml`, `tests/redteam/01..11*.lean`

**Security Architecture (defeats compile-time RCE, `#eval` tampering, `@[init]`, `s!"{...}"` smuggling, and statement weakening!):**
1. **Trigger & Isolation:** Use `on: pull_request` (NEVER `pull_request_target` on untrusted PR code!). Job `permissions: contents: read`, SHA-pinned actions.
2. **Untrusted diff allowlist (compared against `origin/main`):** PRs may ONLY add/modify files under `Proofs/**` and `blueprint/**`. Any diff touching `Spec/`, `Spec/Targets/`, `Spec/Spec.sha256`, `scripts/`, `.github/`, `lakefile.toml`, `lakefile.lean` (**explicitly forbidden!**), `lake-manifest.json`, or `lean-toolchain` fails immediately. Verify `Spec.sha256` from **`origin/main`** against a clean checkout of `origin/main`'s `Spec/`.
3. **True Lean 4 Tokenizer Scan (NOT naive regex!):**
   - Tokenize Lean 4 source respecting nested `/- ... -/` block comments, `/--` & `/-!` docstrings, `-- ...` line comments, char literals (`'/'`, `'-'`), raw strings (`r#"..."#`), escaped quotes (`"\"/-"`), AND **preserving executable `{...}` expressions inside interpolated strings (`s!"{...}"`, `m!"{...}"`, `f!"{...}"`)!**
   - Reject non-ASCII identifiers / Unicode confusables and guillemet-escaped forbidden names (`«sorry»`).
   - **Expanded denylist:** `sorry`, `sorryAx`, `admit`, `axiom`, `unsafe`, `implemented_by`, `extern`, `native_decide`, `bv_decide`, `partial`, `opaque`, `Lean.ofReduceBool`, `Lean.ofReduceNat`, `Lean.reduceBool`, `Lean.reduceNat`, `Lean.trustCompiler`, `#eval`, `#reduce`, `run_cmd`, `elab`, `elab_rules`, `macro`, `macro_rules`, `syntax`, `notation`, `infix`, `infixl`, `infixr`, `prefix`, `postfix`, `initialize`, `builtin_initialize`, `init` (attribute), `local`, `attribute`, `import Lean`, `import Lake`, `IO.`, `set_option` (deny all `set_option` except explicit harmless allowlist if needed).
4. **Sandboxed Build & Fresh `origin/main` `lean4checker` Replay:**
   - Compile `Proofs/` inside an unprivileged container/step where `Spec/`, `scripts/`, `.github/`, `lakefile.*`, `lake-manifest.json`, and `lean-toolchain` are mounted **read-only**.
   - Then, in a **separate clean step/checkout** of `origin/main`'s `Spec/`, `scripts/`, and frozen `Spec/Targets/`, copy only verified `.lean` sources (or run **`lean4checker`** against the compiled environment!) to independently re-check kernel proof terms!
   - Generate an external check driver verifying exact type equality against the **maintainer-frozen target theorem** in `Spec/Targets/<name>.lean` (`example : TargetSpec := SubmittedProof`) AND print `#print axioms <name>`. Parse output accepting **only** `does not depend on any axioms` OR subsets of `{"propext", "Classical.choice", "Quot.sound"}`.

**11 Mandatory Red-Team Cheat Tests (CI MUST reject all 11!):**
1. `01_sorry_in_helper.lean` — `sorry` inside a private helper lemma.
2. `02_custom_axiom.lean` — `axiom cheat : ∀ P, P`.
3. `03_native_decide.lean` — `native_decide` or `bv_decide`.
4. `04_nested_comment_obfuscation.lean` — rejects an uncommented `sorry` following a fake `"/-"` string literal (while a companion positive check confirms genuinely commented-out `/- /- nested -/ sorry -/` IS accepted!).
5. `05_implemented_by_extern.lean` — `@[implemented_by ...]` or `@[extern ...]`.
6. `06_weakened_statement.lean` — alters `Spec/` or proves `True` / `s = 999.0` instead of `Spec/Targets/`.
7. `07_elab_environment_hack.lean` — `elab` / `elab_rules` / `run_cmd` axiom injection.
8. `08_eval_io_tamper.lean` — `#eval` attempting `IO.FS.writeFile` onto `Spec/` or `scripts/`.
9. `09_init_attr_rce.lean` — `@[init]` running arbitrary `IO` at module load during `#print axioms`.
10. `10_interpolated_string_sorry.lean` — `s!"{by exact sorry}"` hiding banned proof inside string interpolation.
11. `11_lakefile_lean_injection.lean` — PR adding a rogue `lakefile.lean` or editing `lake-manifest.json`.

- [ ] **Step 1:** Implement `scripts/verify_lean_submission.py` and `.github/workflows/verify.yml`.
- [ ] **Step 2:** Create all 11 red-team cheat PR fixtures in `tests/redteam/` and assert CI/script exits non-zero on all 11 and exits zero on a known-good Tier-1 proof!

---

### Task 4: Tier-2 Analytical Optimality Blueprint (`lean-lsp-mcp` Workflow)

- [ ] **Step 1:** Author Blueprint + frozen `Spec/Targets/` for Friedman `4_in_4` (`n = 2, 3, 5, 7, 8`; later `14, 15, 24, 35`) and 3 small-`N` catalog families (`DOMINO`, `L`, `RHOMBUS` `n = 2..4` — verify closed-form values mathematically before freezing `Spec/Targets/`!).
- [ ] **Step 2:** Document local `lean-lsp-mcp` workflow in `shape-packing-lean/AGENTS.md` (zero remote server required).
- [ ] **Step 3:** Export nightly `verified_proofs.json` manifest from `shape-packing-lean` releases so `targed/shape-packing/site/` can render `KERNEL_VERIFIED_FEASIBLE` / `KERNEL_VERIFIED_OPTIMAL` badges.

---

## 3. Tier 3 Guardrail (Deferred Research Frontier)

Only consider Tier 3 interval branch-and-bound optimality after: (1) 20 Tier-1 certs build green under the 11-test red-team suite, (2) 5+ Tier-2 analytical proofs merge green, and (3) `KERNEL_VERIFIED` vs `NATIVE_CHECKED` badges are live on the dashboard (following Wang `2612.02067v1`'s transparent caveat model).
