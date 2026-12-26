# Phase 0: Verifier, Solver, CI & Security Hardening Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `subagent-driven-development` (recommended) or `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close every confirmed geometric verifier bug (incl. `mp_pi()` precision poisoning, `PARALLELOGRAM` area, alias loopholes, DoS crashes), speed up `verify_exact.py` at `N=100`, ship `farkas_polish.py --polish-only` and automated PR verification CI (`.github/workflows/verify-submissions.yml`), split lean server dependencies (`requirements-server.txt`), repair broken Rust/CLI/scripts, and enforce residual `SEC-05`–`SEC-10` + `strict-mp60` (`run_rational=False`) on new/backfill coordinator records.

**Architecture:** Fix root causes once in shared code (`scripts/verify_exact.py`, `src/shape_packing/geometry.py`, `src/shape_packing/solution_tools.py`, `packer_rs/src/solver.rs`), load `verify_exact.py` safely inside `src/shape_packing/server/app.py` via `importlib.util.spec_from_file_location`, keep `_bootstrap_db()` at import time in Phase 0 (so all ~40 non-lifespan `TestClient` callers keep passing!), and share one `Semaphore(1)` across exact verification calls.

**Tech Stack:** Python 3.12 (`stdlib`, `pytest`, `numpy`, `fastapi`, `pydantic`), Rust 1.75+ (`cargo`, `pyo3`), GitHub Actions YAML.

**Spec:** [00_README_and_executive_verdict.md](00_README_and_executive_verdict.md), [01_context_validation_and_fact_check.md](01_context_validation_and_fact_check.md), [09_security_threat_model_and_abuse_mitigation.md](09_security_threat_model_and_abuse_mitigation.md).

## Global Constraints

- Preserve `RECORD_MIN_IMPROVEMENT = 1e-5` (`packing_config.py:48`, `database.py:35`) and `BACKFILL_METRIC_TOLERANCE = 1e-4` (`database.py:38`).
- `scripts/verify_exact.py` and `templates/farkas_nlp/farkas_polish.py --polish-only` MUST stay **zero third-party imports** (Python stdlib only).
- All **105** existing real record-beating solutions in `shape_packing.db` MUST keep passing `python3 scripts/verify_exact.py --audit-db shape_packing.db --only-records` with `invalid: 0`.
- Keep `VERIFY_SAT_TOLERANCE = 1e-7` for `f64` fast-fail; enforce `DEFAULT_MP_TOL = Decimal("1e-12")` via `strict-mp60` (`run_rational=False`) on new coordinator records and backfills.
- Pre-check prerequisite for `pytest` on coordinator/geometry tests: create/activate `.venv` and install `requirements.txt` (bare host lacks `fastapi`, `numpy`, `pydantic`).

---

## File Structure

- Modify: `scripts/verify_exact.py` (`mp_pi`, `mp_sin_cos`, `PARALLELOGRAM` area, 14 aliases, `N=0` bug, DoS bounds, `tol` guard, `ROUND_UP`/`ROUND_DOWN` quantization, `verify_rational` guards, `run_rational` switch, AABB + cached edge normals, `1e-5` `--only-records`)
- Modify: `src/shape_packing/geometry.py` (`normalize_token`, `L` edge-2 normal, zero-axis skip + all-zero-axis guard)
- Modify: `src/shape_packing/solution_tools.py` (`normalize_token` for `CIRCLE`, forward `tolerance`, `bool` checks on `S`/`final_metric`/`values`/`load_solution` `N`, validate positions-style branch)
- Modify: `packer_rs/src/solver.rs`, `packer_rs/src/main.rs` (`L` edge-2 normal, `config.inner_polygons == 0` guard, `.total_cmp`, `_penalty_tolerance` comment, write-error exit 1)
- Modify: `src/shape_packing/cli.py`, `scripts/verify_all_results.py`, `scripts/autoresearch/run_autoresearch_loop.py` (verified bug fixes)
- Modify: `src/shape_packing/server/database.py` (reject `proved_optimal`/`trivial`/`unsupported` in `update_solution_record` & `commit_backfill_solution`, shared Unicode sanitizer)
- Modify: `src/shape_packing/server/security.py` (Unicode sanitizer helper, LRU eviction on deny, IPv6 `/64` + `:port` normalization, rightmost-untrusted XFF)
- Modify: `src/shape_packing/server/app.py` (reject closed statuses, sanitize error message, `s <= 1e6` cap / SSRF-safe `source_url`, `importlib` `verify_exact` loader with `run_rational=False` + `Semaphore(1)`, separate `problem_cache = TTLCache(10.0, max_items=256)` + `response: Response` on `get_problem_detail`, release matching lease on accepted `work_id`)
- Modify: `src/shape_packing/client/native_worker.py`, `src/shape_packing/client/gui.py` (atomic `0o600` temp write)
- Create: `templates/farkas_nlp/farkas_polish.py` (zero-dep Decimal uniform scaling polisher `--polish-only`, scaling `(S, cx, cy)` together!)
- Create: `requirements-server.txt` (lean production deps without `pytest`/`hypothesis`/`pystray`)
- Create: `.github/workflows/verify-submissions.yml` (least-privilege PR auto-verification of changed `submissions/**/*.json`)
- Modify: `.github/workflows/{main_shape-packing,sync-azure-db,deploy-astro,release}.yml` (SHA-pin Actions, job-level perms + 40 MiB warning on `sync-azure-db.yml`, point `main_shape-packing.yml` at `requirements-server.txt`)
- Modify: `docs/scale_s_and_friedman_metrics.md` (add `2*S` rule, all 17 shapes, fix stale `file:///c:/Users/ltkli/...` links)
- Create: `tests/test_verify_exact_adversarial.py`, `tests/test_server_hardening_phase0.py`

---

### Task 1: Fix & Optimize `scripts/verify_exact.py`

**Files:**
- Modify: `scripts/verify_exact.py:38-53,63-119,162,204-205,236-290,480-510,515-699,714-766`
- Test: `tests/test_verify_exact_adversarial.py`

**Interfaces:**
- Consumes: Python stdlib only (`decimal`, `fractions`, `math`, `json`, `sqlite3`).
- Produces:
  - `normalize_token(tok: Any) -> str` (all 14 missing `shape_catalog.json` aliases added)
  - `mp_pi() -> Decimal` (70-digit cached precision, immune to caller's `Decimal` context!)
  - `mp_shape_area(token: str, scale: Decimal = Decimal(1)) -> Decimal` (`PARALLELOGRAM` = `Decimal(1) * s2`)
  - `_rat_sat_disjoint(v1, v2) -> bool` (skips `(0, 0)` axes)
  - `verify_mp60(..., tol=DEFAULT_MP_TOL)` (validates `0 <= tol <= Decimal("1e-6")`, precomputes AABBs + edge normals once before `O(N²)` loop!)
  - `verify_rational(N, inner, container, S_val, values) -> Tuple[bool, List[str]]` (guards `N > 0`, `S > 0`, `len(values) == 3*N`, `in_n == "CIRCLE"` for `SEMICIRCLE`/`QUADRANT`, finite `bool`-free numbers, `abs(x) <= 1e12`, exponent `>= -30`, `math.isfinite(theta)`)
  - `verify_exact_payload(data: Dict[str, Any], tol: Decimal = DEFAULT_MP_TOL, *, require_final_metric: bool = False, run_rational: bool = True) -> ExactVerifyResult`

- [ ] **Step 1: Write failing tests in `tests/test_verify_exact_adversarial.py`**

```python
from decimal import Decimal, localcontext
from fractions import Fraction
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import verify_exact as ve


def test_mp_pi_keeps_full_precision_from_default_context():
    ve.mp_pi.cache_clear()
    pi_val = ve.mp_pi()
    assert len(str(pi_val).replace(".", "")) >= 65


def test_parallelogram_area_matches_shoelace():
    with localcontext() as ctx:
        ctx.prec = 60
        parts = ve.mp_polygon_parts("PARALLELOGRAM")[0]
        area_shoe = Decimal(0)
        for i in range(len(parts)):
            x1, y1 = parts[i]
            x2, y2 = parts[(i + 1) % len(parts)]
            area_shoe += x1 * y2 - x2 * y1
        area_shoe = abs(area_shoe) / Decimal(2)
        area_fn = ve.mp_shape_area("PARALLELOGRAM", Decimal(1))
        assert abs(area_fn - area_shoe) < Decimal("1e-50")
        assert abs(area_fn - Decimal(1)) < Decimal("1e-50")


@pytest.mark.parametrize("alias,expected", [
    ("CIRC", "CIRCLE"), ("0", "CIRCLE"), ("L_TROMINO", "L"),
    ("SEMI", "SEMICIRCLE"), ("SEMIDISK", "SEMICIRCLE"),
    ("QUAD", "QUADRANT"), ("QUARTERCIRCLE", "QUADRANT"), ("CIRCULAR_QUADRANT", "QUADRANT"),
    ("RHOM", "RHOMBUS"), ("DIAMOND", "RHOMBUS"),
    ("PARA", "PARALLELOGRAM"), ("PARALLELOGRAM_TAN", "PARALLELOGRAM"),
    ("TRAP", "TRAPEZOID"), ("TRAPEZIUM", "TRAPEZOID"),
])
def test_token_aliases_match_catalog(alias, expected):
    assert ve.normalize_token(alias) == expected


def test_rat_sat_ignores_zero_length_degenerate_edge():
    sq = [(Fraction(x), Fraction(y)) for x, y in [(0, 0), (0, 0), (1, 0), (1, 1), (0, 1)]]
    assert ve._rat_sat_disjoint(sq, sq) is False


@pytest.mark.parametrize("bad_val", [True, False, float("nan"), float("inf"), float("-inf"), "1e99999999"])
def test_verify_exact_rejects_bool_nonfinite_and_overflow(bad_val):
    res = ve.verify_exact_payload({
        "N": 1, "inner_token": "4", "container_token": "4",
        "S": 1.0, "final_metric": 1.0, "values": [0.0, 0.0, bad_val],
    })
    assert res.valid_mp60 is False and res.valid_rational is False and res.tier == "invalid"


def test_verify_exact_blocks_dos_and_bad_payload_edges():
    assert ve.verify_exact_payload({"N": 0, "inner_token": "4", "container_token": "4", "S": 1.0, "final_metric": 1.0, "values": []}).tier == "invalid"
    assert ve.verify_exact_payload({"N": 1, "inner_token": "1000000", "container_token": "4", "S": 1.0, "final_metric": 1.0, "values": [0, 0, 0]}).tier == "invalid"
    assert ve.verify_exact_payload({"N": 1, "inner_token": "4", "container_token": "4", "S": "bad", "values": [0, 0, 0]}).tier == "invalid"
    assert ve.verify_exact_payload({"N": 1, "inner_token": "4", "container_token": "4", "S": 1.0, "values": [0, 0, 0]}, require_final_metric=True).tier == "invalid"
    assert ve.verify_exact_payload({"N": 1, "inner_token": "4", "container_token": "4", "S": 1.0, "final_metric": 1.0, "values": [0, 0, 0]}, tol=Decimal("2.5")).tier == "invalid"
    assert ve.verify_exact_payload({"N": 1, "inner_token": "4", "container_token": "4", "S": 1.0, "final_metric": 1.0, "values": [0, 0, "1e60"]}).tier == "invalid"


def test_verify_rational_guards_direct_calls():
    assert ve.verify_rational(1, "4", "4", -1.0, [0.0, 0.0, 0.0])[0] is False
    assert ve.verify_rational(1, "CIRCLE", "SEMICIRCLE", 2.0, [0.0, 1.0, 0.0, 999.0, 999.0, 0.0])[0] is False
    assert ve.verify_rational(1, "4", "SEMICIRCLE", 2.0, [0.0, 1.0, 0.0])[0] is False
    assert ve.verify_rational(1, "4", "4", 1.0, [0.0, 0.0, "1e9999"])[0] is False
    assert ve.verify_rational(1, "4", "4", 1.0, ["1e-5000", 0.0, 0.0])[0] is False
    assert ve.verify_rational(1, "4", "4", 1.0, [True, 0.0, 0.0])[0] is False


def test_run_rational_false_skips_engine_b():
    res = ve.verify_exact_payload({
        "N": 1, "inner_token": "4", "container_token": "4",
        "S": 1.0, "final_metric": 1.0, "values": [0.0, 0.0, 0.0],
    }, run_rational=False)
    assert res.valid_mp60 is True and res.valid_rational is False and res.tier == "strict-mp60"


def test_detects_tiny_overlap_at_1e6_1e9_1e11():
    # Penetration depth between diagonal-touching squares is eps / sqrt(2); 1e-11 -> 7.07e-12 > 1e-12 tol.
    for eps in (1e-6, 1e-9, 1e-11):
        res = ve.verify_exact_payload({
            "N": 2, "inner_token": "4", "container_token": "4",
            "S": 5.0, "final_metric": 5.0, "values": [0.0, 0.0, 0.0, 2.0 - eps, 0.0, 0.0],
        }, tol=Decimal("1e-12"), run_rational=False)
        assert res.valid_mp60 is False, f"Failed to catch overlap eps={eps}"


def test_quantize_outward_and_inward_handle_negative_coords():
    neg = Decimal("-1.1234567890123456")
    assert ve._quantize_outward(neg, 15) <= neg   # away from zero (more negative!)
    assert ve._quantize_inward(neg, 15) >= neg    # toward zero (closer to origin!)
```

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m pytest tests/test_verify_exact_adversarial.py -v`  
Expected: FAIL on `mp_pi` length (28), `PARALLELOGRAM` area, missing aliases, zero-length axis, DoS/overflow/`verify_rational` guards, `run_rational`, missing `_quantize_outward`.

- [ ] **Step 3: Implement minimal fixes in `scripts/verify_exact.py`**

1. **`mp_pi()` (`line 83`):** Move `return +pi` **inside** `with localcontext() as ctx:` (`ctx.prec = MP_PREC + 10`) so 70-digit `pi` is cached regardless of caller context!
2. **`TOKEN_ALIASES` (`lines 38-53`):** Add all 14 missing aliases listed in the test above.
3. **`mp_shape_area()` (`line 205`):** Change `PARALLELOGRAM` to `return Decimal(1) * s2`.
4. **Input & DoS guards:**
   - Helper `_parse_bounded_decimal(v, max_abs=Decimal("1e12"))` rejecting `bool`, non-finite, `ConversionSyntax`, and `abs(d) > max_abs`.
   - Cap regular polygon sides `3 <= int(norm) <= 100` (`line 162`).
   - In `mp_sin_cos(x)`: require `abs(x) <= Decimal("1e12")` and set `ctx.prec = max(MP_PREC + 10, max(0, x.adjusted()) + MP_PREC + 10)`.
   - Validate `tol.is_finite() and Decimal(0) <= tol <= Decimal("1e-6")` in `verify_mp60`.
   - Fix `line 715`: `N = data["N"] if "N" in data and data["N"] is not None else data.get("n")` (so `N=0` isn't coerced!).
   - Wrap `line 726` `Decimal(str(S_val))` in `try/except`; add `require_final_metric: bool = False` and `run_rational: bool = True` keyword args.
   - In `verify_rational()`: validate `isinstance(N, int) and not isinstance(N, bool) and N > 0`, `len(values) == 3 * N`, `S > 0`, `in_n == "CIRCLE"` for `SEMICIRCLE`/`QUADRANT`, `math.isfinite(float(theta))`, and reject non-zero values with `adjusted() < -30` before `Fraction(str(...))` conversion!
5. **Directional rounding (`lines 561, 570, 687`):** Add `_quantize_outward(d, places)` (`ROUND_UP` — away from zero!) and `_quantize_inward(d, places)` (`ROUND_DOWN` — toward zero!), replacing `round(..., 15)`. *(Document the circumscribed 64-gon conservatism for `CIRCLE` inner in `verify_rational`.)*
6. **Zero-axis guard in `_rat_sat_disjoint` (`lines 580-592`):** `if nx == 0 and ny == 0: continue`. *(Note `_mp_edge_normals:253` already checks `if length > 0:`.)*
7. **Speed up `_mp_sat_overlap_depth` (`line 258`) / `verify_mp60`:** Precompute per-part `(verts, normals, min_x, max_x, min_y, max_y)` **once** before the `O(N²)` pair loop and skip any pair whose AABBs are separated by `> tol`!
8. **Align `--only-records` (`line 764`):** Change `1e-6` → `1e-5`.

- [ ] **Step 4: Re-run tests + DB baseline audit + benchmark `100_L_in_8`**

Run: `python3 -m pytest tests/test_verify_exact_adversarial.py -v && python3 scripts/verify_exact.py --audit-db shape_packing.db --only-records`  
Expected: All tests PASS; DB audit reports `total: 105, invalid: 0`. Also record new `100_L_in_8` `mp60` latency (expect steep drop from `657 ms`!).

- [ ] **Step 5: Commit**

```bash
git add scripts/verify_exact.py tests/test_verify_exact_adversarial.py
git commit -m "fix(verify_exact): fix mp_pi, area, aliases, DoS guards, AABB cache, and run_rational"
```

---

### Task 2: Fix `geometry.py`, `solution_tools.py`, and `docs/scale_s_and_friedman_metrics.md`

**Files:**
- Modify: `src/shape_packing/geometry.py:98-106,193-194,512-535` *(note `normalize_token` is already imported at `geometry.py:25`!)*
- Modify: `src/shape_packing/solution_tools.py:88-99,117,139-162,266,326,331,345,374,512,530,797,835`
- Modify: `docs/scale_s_and_friedman_metrics.md` (add `2*S` rule, all 17 shapes, fix stale `file:///c:/Users/ltkli/...` links at lines `107, 121-125`)
- Test: `tests/test_verify_exact_adversarial.py`

**Interfaces:**
- Consumes: `src.shape_packing.geometry.{get_shape_geometry,get_shape_convex_parts,polygon_normals,sat_check_overlap}` (note `get_shape_geometry` returns a **4-tuple** `(sides, verts, normals, radii)` and `sat_check_overlap(p1, p2, n1, n2, tolerance=...)` returns `(overlap: bool, depth: float)`!), `src.shape_packing.solution_tools.{Solution,verify_solution_obj,load_solution}`.
- Produces: Normalized aliases everywhere, fixed `L` edge-2 normal `(0.0, 1.0)`, tolerance-forwarding `verify_solution_obj`, `bool`-free validation across both `values` and `positions` branches.

- [ ] **Step 1: Add failing Python SAT parity tests to `tests/test_verify_exact_adversarial.py`**

```python
import math
import numpy as np
from src.shape_packing.geometry import (
    get_shape_geometry,
    get_shape_convex_parts,
    polygon_normals,
    sat_check_overlap,
)
from src.shape_packing.solution_tools import Solution, verify_solution_obj


def test_l_edge2_outward_normal_is_positive_y():
    _, verts, normals, radii = get_shape_geometry("L")
    assert abs(normals[2, 0] - 0.0) < 1e-12
    assert abs(normals[2, 1] - 1.0) < 1e-12
    assert abs(float(np.dot(verts[2], normals[2])) - radii[2]) < 1e-12


def test_l_aliases_use_two_rect_decomposition():
    for tok in ("L", "LTROMINO", "L-TROMINO", "L_TROMINO"):
        assert len(get_shape_convex_parts(tok)) == 2, f"{tok} skipped 2-rect decomposition"


def test_circle_alias_cannot_bypass_analytic_container_check():
    # Square container "4" is diamond-oriented at 45 deg: vertices (+-sqrt(2), 0), (0, +-sqrt(2)) at S=sqrt(2), apothem 1.0.
    # Shifted x=0.004, rot=pi/32: 32-gon max proj along 45 deg edge normal = 0.004/sqrt(2) + cos(pi/32) = 0.998013 <= 1.0
    # (bypasses 32-gon check!), while true unit circle extends to 1.002828 > 1.0 (protrudes 0.002828 past wall!).
    for tok in ("CIRCLE", "CIR", "CIRC", "0"):
        sol = Solution(
            path="<t>", N=1, inner_token=tok, container_token="4",
            S=math.sqrt(2.0), final_metric=2.0,
            values=[0.004, 0.0, math.pi / 32.0],
        )
        assert verify_solution_obj(sol, check_record=False).valid is False, f"{tok} bypassed analytic circle!"


def test_sat_check_overlap_guards_zero_axis_and_respects_zero_tolerance():
    p = np.array([[0.0, 0.0], [0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    np_p = polygon_normals(p)
    assert sat_check_overlap(p, p, np_p, np_p, tolerance=0.0)[0] is True

    a = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    b = np.array([[1.0 - 5e-13, 0.0], [2.0, 0.0], [2.0, 1.0], [1.0 - 5e-13, 1.0]])
    na, nb = polygon_normals(a), polygon_normals(b)
    assert sat_check_overlap(a, b, na, nb, tolerance=0.0)[0] is True


def test_verify_solution_obj_rejects_bool_fields_and_forwards_tolerance():
    for bad_sol in (
        Solution(path="<t>", N=1, inner_token="4", container_token="4", S=2.0, final_metric=2.0, values=[True, 0.0, 0.0]),
        Solution(path="<t>", N=1, inner_token="4", container_token="4", S=True, final_metric=2.0, values=[0.0, 0.0, 0.0]),
        Solution(path="<t>", N=1, inner_token="4", container_token="4", S=2.0, final_metric=True, values=[0.0, 0.0, 0.0]),
    ):
        with pytest.raises(ValueError):
            verify_solution_obj(bad_sol, check_record=False)
    # 5e-13 overlap must fail when caller passes tolerance=0.0 (proves tolerance is forwarded, not dropped!)
    sol_tight = Solution(path="<t>", N=2, inner_token="4", container_token="4", S=5.0, final_metric=5.0, values=[0.0, 0.0, 0.0, 2.0 - 5e-13, 0.0, 0.0])
    assert verify_solution_obj(sol_tight, check_record=False, tolerance=0.0).valid is False
```

- [ ] **Step 2: Run failing tests**

Run: `pytest tests/test_verify_exact_adversarial.py -k "l_edge2 or l_aliases or circle_alias or sat_check_overlap or bool_fields" -v`  
Expected: FAIL.

- [ ] **Step 3: Apply root-cause fixes**
  1. `geometry.py:101`: change `L` edge-2 outward normal `(0.0, -1.0)` → `(0.0, 1.0)`.
  2. `geometry.py:193`: use already-imported `normalize_token(token)`.
  3. `geometry.py:512-535`: skip any normal where `norm_sq == 0.0` (prevents projecting onto `(0, 0)`, which gives `0 <= 0 + tolerance` → false disjoint `(False, 0.0)`); if *all* axes are zero-length (`max_overlap == inf`), return `(True, 0.0)`.
  4. `solution_tools.py:266,345,374,797,835`: replace `.upper() in ("CIRCLE", "CIR")` with `normalize_token(...) == "CIRCLE"`.
  5. `solution_tools.py:326,331,512,530`: pass `tolerance=tolerance` explicitly to `sat_check_overlap(...)`.
  6. `solution_tools.py:93,95,97-99,117,139-162`: reject `bool` for `S`, `final_metric`, `values[idx]` (`sol.N` already checks `bool` at line 89!), reject `bool` in `load_solution` line 117, and call `_validate_solution_fields` in the positions-style branch (`lines 139-162`).
  7. `docs/scale_s_and_friedman_metrics.md`: document `2*S` for `4`/`CIRCLE` in `L`, all 17 shapes, and replace stale `file:///c:/Users/ltkli/...` links with repo-relative links.

- [ ] **Step 4: Re-run tests**

Run: `pytest tests/test_verify_exact_adversarial.py tests/test_solution_tools.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/shape_packing/geometry.py src/shape_packing/solution_tools.py docs/scale_s_and_friedman_metrics.md tests/test_verify_exact_adversarial.py
git commit -m "fix(geometry): normalize aliases, fix L normal, forward SAT tolerance, clean metric docs"
```

---

### Task 3: Fix `packer_rs/src/solver.rs` Parity & Safety Guards (+ Rebuild Stale `.so`)

**Files:**
- Modify: `packer_rs/src/solver.rs:64,96-105,478-486,685,1895`
- Modify: `packer_rs/src/main.rs:70-89`

**Interfaces:**
- Consumes: `SolveConfig`, `SolveResult` (`packer_rs/src/solver.rs:64,96-105`).
- Produces: Safe `SolveResult { success: false, best_s: f64::INFINITY, final_metric: f64::INFINITY, values: Vec::new(), ... }` when `config.inner_polygons == 0`; non-panicking `.total_cmp(...)` sort; corrected `L` edge-2 normal `(0.0, 1.0)`; non-zero exit on `main.rs` write failure.

- [ ] **Step 1: Add failing Rust tests in `packer_rs/src/solver.rs` (`#[cfg(test)] mod tests`)**

```rust
#[test]
fn l_edge2_normal_points_positive_y() {
    let (_, normals, _) = get_shape_geometry("L");
    assert!((normals[2].0 - 0.0).abs() < 1e-12);
    assert!((normals[2].1 - 1.0).abs() < 1e-12);
}

#[test]
fn solve_handles_zero_inner_polygons() {
    let cfg = SolveConfig {
        inner_polygons: 0,
        inner_shape: "4".to_string(),
        container_shape: "4".to_string(),
        attempts: 1,
        tolerance: 1e-15,
        finalstep: 0.001,
        time_limit: Some(1.0),
        initial_positions: None,
        target_s: None,
        seed_offset: None,
        strategy: SolveStrategy::Hybrid,
    };
    let res = solve(&cfg);
    assert!(!res.success);
}
```
*(Match exact `SolveConfig` field names/defaults in `packer_rs/src/solver.rs:64-95` before compiling; also add a test passing `NaN` values into the sweep-and-prune sorter helper at line 1895.)*

- [ ] **Step 2: Run `cargo test --manifest-path packer_rs/Cargo.toml`** — Expected: FAIL on new tests.
- [ ] **Step 3: Apply fixes** (`L` normal `(0.0, 1.0)`, `if config.inner_polygons == 0 { return SolveResult { success: false, best_s: f64::INFINITY, final_metric: f64::INFINITY, values: Vec::new(), inner_token: config.inner_shape.clone(), container_token: config.container_shape.clone() }; }`, `.total_cmp(...)` at line 1895, comment on `_penalty_tolerance` at line 685, `eprintln!` + `std::process::exit(1)` on write error in `main.rs`).
- [ ] **Step 4: Run `cargo test --manifest-path packer_rs/Cargo.toml && cargo build --release --manifest-path packer_rs/Cargo.toml`** — Expected: PASS; `libpacker_rs.so` rebuilt fresh.
- [ ] **Step 5: Commit**

```bash
git add packer_rs/src/solver.rs packer_rs/src/main.rs
git commit -m "fix(packer_rs): fix L normal, guard n==0 and NaN sort, surface write errors"
```

---

### Task 4: Fix `cli.py`, `scripts/verify_all_results.py`, `scripts/autoresearch/run_autoresearch_loop.py`

**Files:**
- Modify: `src/shape_packing/cli.py:163-216`
- Modify: `scripts/verify_all_results.py:17`
- Modify: `scripts/autoresearch/run_autoresearch_loop.py:140-206`
- Test: `tests/test_verify_exact_adversarial.py`

**Interfaces:**
- Consumes: `pathlib.Path`, `src.shape_packing.cli.handle_run`.
- Produces: Failing exit/result when `solution_file` is missing or `not res["success"]`; importable `verify_all_results.py`; initialized counters in `run_autoresearch_loop.py`.

- [ ] **Step 1: Add failing smoke tests to `tests/test_verify_exact_adversarial.py`**

```python
import ast
import importlib.util

def test_verify_all_results_defines_script_dir():
    src = (ROOT / "scripts" / "verify_all_results.py").read_text(encoding="utf-8")
    assert "_SCRIPT_DIR = Path(__file__).resolve().parent" in src

def test_autoresearch_loop_initializes_counters_before_while():
    src = (ROOT / "scripts" / "autoresearch" / "run_autoresearch_loop.py").read_text(encoding="utf-8")
    assert "consecutive_failures = 0" in src
    assert "results_since_commit = 0" in src
```
*(Plus add a mocked `handle_run` test verifying `returncode == 0` with `success=False` returns failure and missing `solution_file` fails instead of silently skipping verification.)*

- [ ] **Step 2: Run failing tests** — `pytest tests/test_verify_exact_adversarial.py -k "verify_all or autoresearch or handle_run" -v`.
- [ ] **Step 3: Fix all three files**
  - `scripts/verify_all_results.py:17`: add `_SCRIPT_DIR = Path(__file__).resolve().parent` (`Path` is already imported on line 13; do NOT use `os`!).
  - `scripts/autoresearch/run_autoresearch_loop.py`: initialize `consecutive_failures = 0` and `results_since_commit = 0` before `while True:`.
  - `src/shape_packing/cli.py:168,177-180,192`: do not return `{"success": True, "score": 0.0}` on failure; fail cleanly if expected `solution_file` does not exist after claimed success.
- [ ] **Step 4: Re-run tests** — Expected: PASS.
- [ ] **Step 5: Commit**

```bash
git add src/shape_packing/cli.py scripts/verify_all_results.py scripts/autoresearch/run_autoresearch_loop.py tests/test_verify_exact_adversarial.py
git commit -m "fix(cli,scripts): repair exit handling, _SCRIPT_DIR NameError, and loop counters"
```

---

### Task 5: Ship Zero-Dep Uniform Scaling Polisher (`templates/farkas_nlp/farkas_polish.py --polish-only`)

**Promoted to Phase 0** (high value immediately for agents & contributors, zero server/MCP dependency!).

**Files:**
- Create: `templates/farkas_nlp/farkas_polish.py`
- Test: `tests/test_verify_exact_adversarial.py`

**Interfaces:**
- Consumes: `scripts/verify_exact.py` via `importlib.util.spec_from_file_location`.
- Produces CLI: `python3 templates/farkas_nlp/farkas_polish.py --polish-only input.json -o output.json [--max-delta 1e-3]`
- **Exact transform (critical!):** Scale **both container `S` AND piece centers `(cx, cy)`** together while keeping unit piece sizes and angles fixed:
  $$S' = S \cdot (1 + \delta), \quad cx'_i = cx_i \cdot (1 + \delta), \quad cy'_i = cy_i \cdot (1 + \delta), \quad a'_i = a_i$$
  Recompute `final_metric = mp_compute_friedman_metric(S', inner, container)` in 60-digit `Decimal`! Check `delta = max_delta` up front before 50-step binary search.

- [ ] **Step 1: Write failing test** feeding a `2_4_in_4` payload overlapping by `1e-8`, running `polish_solution(data, max_delta=Decimal("1e-3"))`, asserting output passes `verify_exact_payload(..., tol=Decimal("1e-12"), run_rational=False)` with `S_out <= S_in * (1 + 1e-7)`.
- [ ] **Step 2: Run test** — Expected: FAIL (`FileNotFoundError`).
- [ ] **Step 3: Implement `templates/farkas_nlp/farkas_polish.py`** (stdlib only for `--polish-only`; Phase 2 adds `README.md` + optional SciPy Farkas NLP guide!).
- [ ] **Step 4: Re-run test** — Expected: PASS.
- [ ] **Step 5: Commit**

```bash
git add templates/farkas_nlp/farkas_polish.py tests/test_verify_exact_adversarial.py
git commit -m "feat(tools): add zero-dep Decimal uniform scaling polisher"
```

---

### Task 6: Add Automated PR Verification Workflow (`.github/workflows/verify-submissions.yml`)

**Promoted to Phase 0** — removes the manual maintainer bottleneck for zero-auth PRs **without ever executing untrusted Python scripts in CI**.

**Files:**
- Create: `.github/workflows/verify-submissions.yml`

- [ ] **Step 1: Create `.github/workflows/verify-submissions.yml`**

```yaml
name: Verify Submission JSONs

on:
  pull_request:
    paths:
      - "submissions/**/*.json"

permissions: {}

jobs:
  verify:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@<PIN_40_CHAR_SHA> # v4
        with:
          fetch-depth: 0
      - uses: actions/setup-python@<PIN_40_CHAR_SHA> # v5
        with:
          python-version: "3.12"
      - name: Verify changed submission JSON files (never executes submitted code)
        env:
          BASE_SHA: ${{ github.event.pull_request.base.sha }}
          HEAD_SHA: ${{ github.event.pull_request.head.sha }}
        run: |
          python3 - <<'PY'
          import json, pathlib, subprocess, sys
          out = subprocess.check_output(
              ["git", "diff", "--name-only", "--diff-filter=AM", f"{__import__('os').environ['BASE_SHA']}...{__import__('os').environ['HEAD_SHA']}", "--", "submissions/"],
              text=True,
          )
          files = [f for f in out.splitlines() if f.endswith(".json") and "verification" not in pathlib.Path(f).name.lower() and "verified" not in pathlib.Path(f).name.lower()]
          if not files:
              print("No candidate solution JSON files changed.")
              sys.exit(0)
          failed = False
          for path in files:
              with open(path, encoding="utf-8") as fh:
                  data = json.load(fh)
              if not isinstance(data, dict) or not ("values" in data or "positions" in data):
                  print(f"SKIP non-solution JSON: {path}")
                  continue
              rc = subprocess.call(["python3", "scripts/verify_exact.py", path])
              if rc != 0:
                  print(f"FAIL: {path}")
                  failed = True
          sys.exit(1 if failed else 0)
          PY
```

*(Replace `<PIN_40_CHAR_SHA>` with exact verified full commit SHAs before committing!)*

- [ ] **Step 2: Validate YAML** via `python3 -c "import yaml, pathlib; yaml.safe_load(pathlib.Path('.github/workflows/verify-submissions.yml').read_text()); print('OK')"`.
- [ ] **Step 3: Commit**

```bash
git add .github/workflows/verify-submissions.yml
git commit -m "ci: auto-verify changed submissions/*.json with scripts/verify_exact.py"
```

---

### Task 7: Residual Server Security & Exact Backend Gate (`SEC-05/06/07`)

**Files:**
- Modify: `src/shape_packing/server/database.py:348-353,385-394,479-488`
- Modify: `src/shape_packing/server/security.py:19-68`
- Modify: `src/shape_packing/server/app.py:134-180,312-321,447-452,497-525,549-552,1104-1138`
- Test: `tests/test_server_hardening_phase0.py`

**Interfaces:**
- Consumes: `scripts/verify_exact.py` loaded ONCE via `importlib.util.spec_from_file_location("_verify_exact", Path(__file__).resolve().parents[3] / "scripts" / "verify_exact.py")`.
- Produces:
  - Shared `sanitize_untrusted_text(value, max_len)` stripping ASCII controls, C1 controls (`U+0080–U+009F`), Unicode `Cc`/`Cf` (bidi overrides, zero-width), and Unicode Tag block (`U+E0000–U+E007F`).
  - `validate_public_source_url(url)` rejecting `localhost`, literal loopback/private/link-local/reserved IPs (`ipaddress.ip_address` check!), embedded creds, and non-`http`/`https` schemes.
  - Both `update_solution_record()` AND `commit_backfill_solution()` (`database.py:479`: update `SELECT best_s, status FROM problems WHERE id = ?`) reject `status in ("proved_optimal", "trivial", "unsupported")`.
  - Shared module/app-level `exact_verify_semaphore = threading.Semaphore(1)` used by `/api/v1/solutions` (and reused by Phase 1 `/mcp`!).
  - Separate `problem_cache = TTLCache(ttl_seconds=10.0, max_items=256)` on `GET /api/v1/problems/{problem_id}` (with explicit `response: Response` param; never caches 404s; cannot evict `read_cache`!).
  - **Keep `_bootstrap_db()` at import time in Phase 0** (do NOT move into `lifespan` until Phase 1 adds lazy fallback!).
  - Release matching `active_leases` row if `req.work_id` is provided and solution is accepted.
  - Hard-cap `SolutionSubmitRequest.s <= 1e6` at **both** `app.py:151` and `app.py:434` (prevents `f64` 1 ULP > `1e-6` metric tol at `1e12`!).

- [ ] **Step 1: Write failing tests in `tests/test_server_hardening_phase0.py`**

```python
import sqlite3
from fastapi.testclient import TestClient
from src.shape_packing.server.app import create_app
from src.shape_packing.server.database import commit_backfill_solution, init_db
from src.shape_packing.server.security import TokenBucketRateLimiter, get_client_ip, sanitize_untrusted_text


def test_rate_limiter_evicts_on_deny_path():
    lim = TokenBucketRateLimiter(rate_per_sec=0.0, capacity=1.0, max_keys=3)
    for i in range(10):
        lim.allow(f"k{i}")
        lim.allow(f"k{i}")
    assert len(lim._buckets) <= 3


def test_sanitize_strips_bidi_and_unicode_tags():
    raw = "hi\u202e\u200b\U000e0041\x9bthere"
    assert sanitize_untrusted_text(raw, 100) == "hithere"


def test_closed_problems_rejected_by_api_and_backfill(tmp_path):
    db_file = str(tmp_path / "t.db")
    app = create_app(db_path=db_file, auto_seed=False)
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    for pid, st in (("1_4_in_4", "proved_optimal"), ("1_3_in_3", "trivial")):
        conn.execute(
            "INSERT INTO problems (id, inner_token, container_token, n, best_s, status, tier) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (pid, pid.split("_")[1], pid.split("_")[3], 1, 1.0, st, "benchmark"),
        )
    conn.commit()
    assert commit_backfill_solution(conn, "1_4_in_4", "w1", "u1", 1.0, [0.0, 0.0, 0.0]) is False
    conn.close()

    with TestClient(app) as client:
        reg = client.post("/api/v1/workers/register", json={"username": "tester", "client_type": "python"}).json()
        headers = {"Authorization": f"Bearer {reg['worker_secret']}"}
        for pid in ("1_4_in_4", "1_3_in_3"):
            r = client.post("/api/v1/solutions", headers=headers, json={
                "worker_id": reg["worker_id"], "problem": pid, "s": 0.99, "coordinates": [0.0, 0.0, 0.0],
            })
            assert r.status_code == 400 and "closed" in r.json()["message"].lower()


def test_solutions_rejects_1e9_overlap_and_ssrf_source_url(tmp_path):
    db_file = str(tmp_path / "t.db")
    app = create_app(db_path=db_file, auto_seed=False)
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO problems (id, inner_token, container_token, n, best_s, status, tier) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2_4_in_4", "4", "4", 2, None, "unattempted", "benchmark"),
    )
    conn.commit()
    conn.close()

    with TestClient(app) as client:
        reg = client.post("/api/v1/workers/register", json={"username": "tester", "client_type": "python"}).json()
        headers = {"Authorization": f"Bearer {reg['worker_secret']}"}
        r = client.post("/api/v1/solutions", headers=headers, json={
            "worker_id": reg["worker_id"], "problem": "2_4_in_4", "s": 5.0,
            "coordinates": [0.0, 0.0, 0.0, 2.0 - 1e-9, 0.0, 0.0],
        })
        assert r.status_code == 400 and r.json()["verified"] is False
        r_ssrf = client.post("/api/v1/solutions", headers=headers, json={
            "worker_id": reg["worker_id"], "problem": "2_4_in_4", "s": 5.0,
            "coordinates": [0.0, 0.0, 0.0, 2.5, 0.0, 0.0],
            "source_url": "http://169.254.169.254/latest/meta-data/",
        })
        assert r_ssrf.status_code == 422


def test_problem_detail_uses_separate_cache_and_404_uncached(tmp_path):
    db_file = str(tmp_path / "t.db")
    app = create_app(db_path=db_file, auto_seed=False)
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO problems (id, inner_token, container_token, n, best_s, status, tier) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("2_4_in_4", "4", "4", 2, 2.0, "best_known", "benchmark"),
    )
    conn.commit()
    conn.close()
    with TestClient(app) as client:
        r = client.get("/api/v1/problems/2_4_in_4")
        assert r.status_code == 200 and "max-age=5" in r.headers.get("cache-control", "")
        assert client.get("/api/v1/problems/does_not_exist").status_code == 404
```

- [ ] **Step 2: Run failing tests** — `pytest tests/test_server_hardening_phase0.py -v`.
- [ ] **Step 3: Implement minimal edits** across `security.py`, `database.py`, `app.py` (using `verify_exact.verify_exact_payload(..., run_rational=False)` with `S` computed in `Decimal` via `mp_compute_friedman_metric(Decimal(1), inner, container)` and verifying `abs(mp60_metric - f64_metric) <= 1e-12`; clearing `problem_cache` alongside `read_cache` on accept!).
- [ ] **Step 4: Also test `verify_exact` loader with `cwd=tmp_path`** so non-repo-root CWDs work cleanly.
- [ ] **Step 5: Re-run server/security tests** — `pytest tests/test_server_hardening_phase0.py tests/test_security_api.py tests/test_server_database.py tests/test_server_scheduler.py tests/test_community_submissions.py -v`.
- [ ] **Step 6: Commit**

```bash
git add src/shape_packing/server/database.py src/shape_packing/server/security.py src/shape_packing/server/app.py tests/test_server_hardening_phase0.py
git commit -m "fix(server): close status/backfill/SSRF/Unicode gaps and add strict-mp60 gate"
```

---

### Task 8: Lean `requirements-server.txt`, Client Atomic `0o600`, & CI Pinning (`SEC-09/10`)

**Files:**
- Create: `requirements-server.txt` (only `fastapi>=0.100.0,<0.142.0`, `uvicorn>=0.20.0`, `pydantic>=2.0.0`, `numpy>=1.24.0`, `-e .` — verify whether `scipy`/`matplotlib`/`numba`/`pillow`/`pystray` are imported at server startup and include ONLY what server imports require!)
- Modify: `src/shape_packing/client/native_worker.py:308-315`, `src/shape_packing/client/gui.py:70-79`
- Modify: `.github/workflows/{main_shape-packing,sync-azure-db,deploy-astro,release}.yml`
- Modify: `uv.lock` (keep synced with `pyproject.toml` for local `uv` users)

- [ ] **Step 1: Verify server-only imports** by creating a clean temp venv with `requirements-server.txt` and running `python3 -c "from src.shape_packing.server.app import create_app; create_app('/tmp/s.db', auto_seed=False)"`. Add any lazy-missing package (`scipy` etc.) only if actually imported.
- [ ] **Step 2: Replace write-then-chmod with atomic `os.open(..., os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)` temp file + `os.replace`** in `native_worker.py` and `gui.py`.
- [ ] **Step 3: Harden all 4 workflows:**
  - Pin every `uses:` tag to its verified full 40-char commit SHA (`# vX.Y.Z` inline comment).
  - Point `main_shape-packing.yml` at `requirements-server.txt`.
  - In `sync-azure-db.yml`: move `permissions: contents: write` to job level (workflow `permissions: {}`) and add a `40 MiB` (`41943040 B`) warning annotation step (noting existing hard cap is line **`26`**, `52428800 B`!).
- [ ] **Step 4: Run client tests + YAML check**

Run: `pytest tests/test_native_worker.py tests/test_client_gui.py tests/test_client_controller.py tests/test_client_autostart.py -v && python3 -c "import yaml, pathlib; [yaml.safe_load(p.read_text()) for p in pathlib.Path('.github/workflows').glob('*.yml')]; print('YAML OK')"`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add requirements-server.txt src/shape_packing/client/native_worker.py src/shape_packing/client/gui.py .github/workflows/ uv.lock
git commit -m "chore(ops,security): slim server deps, atomic 0600 writes, SHA-pin actions, DB warning"
```
