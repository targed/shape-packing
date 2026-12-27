#!/usr/bin/env python3
"""Sandboxed evaluator for local OpenEvolve / ShinkaEvolve packing solver discovery.

NEVER run on Azure or GitHub Actions CI. Execute strictly on a contributor machine,
preferably inside an isolated container (e.g. Docker --pids-limit 32 --network none).
"""
from __future__ import annotations

import importlib.util
import json
import math
import os
import resource
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict


def _load_verify_exact():
    ve_path = Path(__file__).resolve().parents[2] / "scripts" / "verify_exact.py"
    spec = importlib.util.spec_from_file_location("_sp_verify_exact_oe", ve_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load verify_exact.py from {ve_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


_VE = _load_verify_exact()


def _apply_posix_limits() -> None:
    """Apply conservative CPU, virtual memory, and file-size caps inside child process."""
    resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
    mem = 2 * 1024 * 1024 * 1024  # 2 GiB
    resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
    fsize = 10 * 1024 * 1024  # 10 MiB
    resource.setrlimit(resource.RLIMIT_FSIZE, (fsize, fsize))


def evaluate(
    program_path: str,
    *,
    inner_token: str,
    container_token: str,
    n: int,
    lower_bound_s: float,
    timeout_sec: int = 65,
) -> Dict[str, Any]:
    """Run candidate Python solver in a scrubbed temp dir and score with verify_exact.py.

    Returns {"combined_score": float} strictly in [0.0, 1.0].
    """
    src_path = Path(program_path).resolve()
    if not src_path.is_file():
        return {"combined_score": 0.0, "error": "program_path not found"}

    lb = float(lower_bound_s)
    if not math.isfinite(lb) or lb <= 0.0:
        return {"combined_score": 0.0, "error": "invalid lower_bound_s"}

    canon_inner = _VE.normalize_token(inner_token)
    canon_cont = _VE.normalize_token(container_token)

    with tempfile.TemporaryDirectory(prefix="sp_oe_") as tmpdir:
        out_file = Path(tmpdir) / "candidate.json"
        scrubbed_env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
        }
        cmd = [
            sys.executable,
            "-I",
            str(src_path),
            "--inner",
            canon_inner,
            "--container",
            canon_cont,
            "--n",
            str(int(n)),
            "--output",
            str(out_file),
        ]
        try:
            proc = subprocess.run(
                cmd,
                cwd=tmpdir,
                env=scrubbed_env,
                timeout=timeout_sec,
                capture_output=True,
                text=True,
                preexec_fn=_apply_posix_limits if os.name == "posix" else None,
            )
        except subprocess.TimeoutExpired:
            return {"combined_score": 0.0, "error": "timeout"}
        except Exception as exc:
            return {"combined_score": 0.0, "error": f"exec error: {exc}"}

        if proc.returncode != 0 or not out_file.is_file():
            return {"combined_score": 0.0, "error": "solver exited without output"}
        if out_file.stat().st_size > 2_000_000:
            return {"combined_score": 0.0, "error": "output JSON exceeds 2 MB limit"}

        try:
            cand = json.loads(out_file.read_text(encoding="utf-8"))
        except Exception:
            return {"combined_score": 0.0, "error": "invalid output JSON"}

        if not isinstance(cand, dict):
            return {"combined_score": 0.0, "error": "output must be a JSON object"}

        # Overwrite problem identity fields so evolved code cannot spoof an easier instance.
        cand["N"] = int(n)
        cand["inner_token"] = canon_inner
        cand["container_token"] = canon_cont
        cand.pop("n", None)
        cand.pop("nsi", None)
        cand.pop("nsc", None)
        cand.pop("inner_sides", None)
        cand.pop("container_sides", None)

        res = _VE.verify_exact_payload(
            cand,
            tol=Decimal("1e-12"),
            require_final_metric=True,
            run_rational=False,
        )
        if not res.valid_mp60 or not math.isfinite(res.calc_metric) or res.calc_metric <= 0.0:
            return {"combined_score": 0.0, "error": "failed strict-mp60 verification"}

        raw_score = lb / res.calc_metric
        if not math.isfinite(raw_score) or raw_score <= 0.0 or raw_score > 1.0:
            return {"combined_score": 0.0, "error": "score out of (0, 1] bounds"}
        return {"combined_score": float(raw_score), "metric_s": float(res.calc_metric)}
