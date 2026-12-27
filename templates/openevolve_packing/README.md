# OpenEvolve Packing Starter Template

Run evolved solver scripts strictly on your local machine, preferably inside an unprivileged container (`docker run --rm --network none --pids-limit 32 ...`). Do not run evolved code on Azure or GitHub Actions.

## Files
- `evaluator.py`: scrubs environment variables (`PATH`, `PYTHONNOUSERSITE=1`, `PYTHONDONTWRITEBYTECODE=1`), runs the candidate in a temporary directory with POSIX `setrlimit` caps (`RLIMIT_CPU=60`, `RLIMIT_AS=2 GiB`, `RLIMIT_FSIZE=10 MiB`), overwrites `(N, inner_token, container_token)` before calling `scripts/verify_exact.py`, and returns `combined_score` in `[0.0, 1.0]`.
- `initial_program.py`: valid non-overlapping grid baseline.
- `config.yaml`: starter island/population settings for a two-phase exploration then exploitation loop.

## Local Smoke Test
```bash
python3 -c "from templates.openevolve_packing.evaluator import evaluate; print(evaluate('templates/openevolve_packing/initial_program.py', inner_token='4', container_token='4', n=4, lower_bound_s=2.0))"
```

Before submitting any discovered packing, run `python3 scripts/verify_exact.py path/to/solution.json` and check that it beats the current best by at least `1e-5`.
