# Farkas-Lemma NLP & Uniform Scaling Polisher

`farkas_polish.py` has two modes:

1. **`--polish-only` (zero dependencies):** binary-searches the smallest uniform expansion `(1 + delta)` applied to both container scale `S` and centers `(cx, cy)` together while holding piece angles fixed, until `scripts/verify_exact.py` passes `strict-mp60` at `<= 1e-12`.
2. **`--solve` (optional `numpy` + `scipy`):** runs a local SLSQP penalty minimization from an initial placement or grid seed, then automatically passes the result through Stage 2 uniform scaling polish.

## Usage
```bash
# Zero-dependency polish
python3 templates/farkas_nlp/farkas_polish.py --polish-only input.json -o polished.json

# Optional local NLP solve + Stage 2 polish
python3 templates/farkas_nlp/farkas_polish.py --solve input.json -o solved.json
```

Symmetry-breaking constraints default to off (`--symmetry-breaking=false`) because they can restrict valid polygon orientations and slow convergence. For global MINLP solvers (`SCIP`, `FICO Xpress`, `IPOPT`), export `[cx, cy, rad]` JSON in the canonical format from `PROBLEM.md`, run `--polish-only`, and verify with `python3 scripts/verify_exact.py`.
