"""Shared declarative shape catalog and capability registry."""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple

CATALOG_PATH = Path(__file__).resolve().parent / "shape_catalog.json"


@lru_cache(maxsize=1)
def load_catalog() -> Dict[str, Any]:
    """Load the declarative shape catalog JSON once per process."""
    with open(CATALOG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def _alias_index() -> Dict[str, str]:
    catalog = load_catalog()
    index: Dict[str, str] = {}
    for canonical, spec in catalog["shapes"].items():
        index[canonical.upper()] = canonical
        for alias in spec.get("aliases", []):
            index[str(alias).strip().upper()] = canonical
    return index


def get_canonical_tokens() -> Set[str]:
    """Return the set of all canonical shape tokens in the catalog."""
    return set(load_catalog()["shapes"].keys())


def normalize_token(token: Any) -> str:
    """Normalize any alias or numeric/string token to its canonical uppercase token."""
    if token is None:
        return ""
    raw = str(token).strip().upper()
    if not raw:
        return ""
    return _alias_index().get(raw, raw)


def canonical_problem_id(n: int, inner_token: Any, container_token: Any) -> str:
    """Return canonical problem ID in '{N}_{INNER}_in_{CONTAINER}' format."""
    return f"{int(n)}_{normalize_token(inner_token)}_in_{normalize_token(container_token)}"


def get_shape_spec(token: Any) -> Optional[Dict[str, Any]]:
    """Return catalog metadata dict for a canonical token or alias, else None."""
    canon = normalize_token(token)
    return load_catalog()["shapes"].get(canon)


def is_curved_circle_container(token: Any) -> bool:
    """Return True if token is a curved container restricted strictly to CIRCLE inner items."""
    spec = get_shape_spec(token)
    return bool(spec and spec.get("kind") == "curved_circle_container")


@lru_cache(maxsize=1)
def _pair_tier_map() -> Dict[Tuple[str, str], str]:
    rules = load_catalog()["pair_rules"]
    pairs: Dict[Tuple[str, str], str] = {}

    base = [normalize_token(t) for t in rules.get("benchmark_base", [])]
    for inner in base:
        for container in base:
            pairs[(inner, container)] = "benchmark"

    for inner, container in rules.get("benchmark_extra_pairs", []):
        pairs[(normalize_token(inner), normalize_token(container))] = "benchmark"

    quads = [normalize_token(t) for t in rules.get("frontier_quads", [])]
    partners = [normalize_token(t) for t in rules.get("frontier_partners", [])]
    for q in quads:
        for p in partners:
            pairs[(q, p)] = "frontier"
            pairs[(p, q)] = "frontier"
        for q2 in quads:
            pairs[(q, q2)] = "frontier"

    for inner, container in rules.get("disabled_pairs", []):
        pairs.pop((normalize_token(inner), normalize_token(container)), None)

    return pairs


@lru_cache(maxsize=1)
def _disabled_problem_ids() -> Set[str]:
    raw_list = load_catalog().get("pair_rules", {}).get("disabled_problems", [])
    return {str(pid).strip().upper() for pid in raw_list if str(pid).strip()}


def is_problem_enabled(problem_id: str, inner_token: Any = None, container_token: Any = None) -> bool:
    """Return True if a specific problem ID and its shape pair are enabled in shape_catalog.json."""
    pid_upper = str(problem_id or "").strip().upper()
    if pid_upper in _disabled_problem_ids():
        return False
    if inner_token is not None and container_token is not None:
        return is_pair_supported(inner_token, container_token)
    return True


def is_pair_supported(inner_token: Any, container_token: Any) -> bool:
    """Return True if (inner, container) is enabled under Option B capabilities."""
    inner = normalize_token(inner_token)
    container = normalize_token(container_token)
    if not inner or not container:
        return False
    return (inner, container) in _pair_tier_map()


def get_pair_tier(inner_token: Any, container_token: Any) -> Optional[str]:
    """Return 'benchmark' or 'frontier' for supported pairs, or None if unsupported."""
    inner = normalize_token(inner_token)
    container = normalize_token(container_token)
    return _pair_tier_map().get((inner, container))


def clear_catalog_caches() -> None:
    """Clear LRU caches for shape_catalog.json helpers (used when catalog config changes in tests)."""
    load_catalog.cache_clear()
    _alias_index.cache_clear()
    _pair_tier_map.cache_clear()
    _disabled_problem_ids.cache_clear()


def _parse_pair_key(raw_key: str) -> Optional[Tuple[str, str]]:
    text = str(raw_key or "").strip()
    if not text:
        return None
    for sep in ("_in_", "_IN_", ":", ","):
        if sep in text:
            left, right = text.split(sep, 1)
            inner = normalize_token(left)
            container = normalize_token(right)
            if inner and container:
                return (inner, container)
    return None


def get_problem_range_config() -> Dict[str, Any]:
    """Return normalized problem_ranges configuration from shape_catalog.json."""
    catalog = load_catalog()
    raw = catalog.get("problem_ranges") or catalog.get("pair_rules", {}).get("problem_ranges") or {}
    raw_defaults = raw.get("default_max_n") if isinstance(raw, dict) else {}
    defaults = {
        "benchmark": max(0, min(200, int((raw_defaults or {}).get("benchmark", 100)))),
        "frontier": max(0, min(200, int((raw_defaults or {}).get("frontier", 100)))),
    }
    pair_overrides: Dict[Tuple[str, str], int] = {}
    raw_pair_max = raw.get("pair_max_n") if isinstance(raw, dict) else {}
    if isinstance(raw_pair_max, dict):
        for k, v in raw_pair_max.items():
            parsed = _parse_pair_key(k)
            if parsed is not None:
                pair_overrides[parsed] = max(0, min(200, int(v)))
    return {"default_max_n": defaults, "pair_max_n": pair_overrides}


def get_pair_max_n(
    inner_token: Any,
    container_token: Any,
    max_n_override: Optional[Dict[str, int]] = None,
) -> int:
    """Return the configured max N for an enabled (inner, container) pair."""
    inner = normalize_token(inner_token)
    container = normalize_token(container_token)
    tier = get_pair_tier(inner, container)
    if tier is None:
        return 0
    cfg = get_problem_range_config()
    if (inner, container) in cfg["pair_max_n"]:
        return cfg["pair_max_n"][(inner, container)]
    if max_n_override and tier in max_n_override:
        return max(0, min(200, int(max_n_override[tier])))
    return cfg["default_max_n"].get(tier, 100)


def iter_catalog_problems(
    max_n_override: Optional[Dict[str, int]] = None,
) -> Iterator[Tuple[str, str, str, int, str]]:
    """Yield (problem_id, inner_token, container_token, n, tier) for all enabled catalog entries."""
    for (inner, container), tier in sorted(_pair_tier_map().items()):
        max_n = get_pair_max_n(inner, container, max_n_override=max_n_override)
        for n in range(1, max_n + 1):
            prob_id = canonical_problem_id(n, inner, container)
            if is_problem_enabled(prob_id, inner, container):
                yield (prob_id, inner, container, n, tier)


def list_frontier_families() -> List[Tuple[str, str, str]]:
    """Return deterministic list of (family_slug, inner_token, container_token) for all Frontier pairs."""
    shapes = load_catalog()["shapes"]
    out: List[Tuple[str, str, str]] = []
    for (inner, container), tier in sorted(_pair_tier_map().items()):
        if tier != "frontier":
            continue
        i_slug = shapes[inner]["slug"]
        c_slug = shapes[container]["slug"]
        out.append((f"{i_slug}_in_{c_slug}", inner, container))
    return out


def list_benchmark_extra_families() -> List[Tuple[str, str, str]]:
    """Return Packomania non-grid benchmark families (cirin7, cirin9, cirin10, cirinsemi, cirinquad)."""
    shapes = load_catalog()["shapes"]
    rules = load_catalog()["pair_rules"]
    out: List[Tuple[str, str, str]] = []
    for inner, container in rules["benchmark_extra_pairs"]:
        i_slug = shapes[inner]["slug"]
        c_slug = shapes[container]["slug"]
        out.append((f"{i_slug}_in_{c_slug}", inner, container))
    return out


def shape_area(token: Any, size: float) -> Optional[float]:
    """Compute exact 2D area of shape at given characteristic metric size (unit=1.0 for inner)."""
    if size is None or size <= 0 or math.isnan(size) or math.isinf(size):
        return None
    canon = normalize_token(token)
    spec = get_shape_spec(canon)
    if spec is not None:
        kind = spec["kind"]
        if kind == "regular_polygon":
            n = int(spec["sides"])
            if n == 4:
                return float(size * size)
            return 0.25 * n * (size ** 2) / math.tan(math.pi / n)
        if canon == "CIRCLE":
            return math.pi * (size ** 2)
        if canon == "SEMICIRCLE":
            return 0.5 * math.pi * (size ** 2)
        if canon == "QUADRANT":
            return 0.25 * math.pi * (size ** 2)
        if canon == "TAN":
            return 0.5 * (size ** 2)
        if canon == "DOMINO":
            return 2.0 * (size ** 2)
        if canon == "L":
            return 3.0 * (size ** 2)
        if canon == "RHOMBUS":
            return (math.sqrt(3.0) / 2.0) * (size ** 2)
        if canon == "PARALLELOGRAM":
            return 1.0 * (size ** 2)
        if canon == "TRAPEZOID":
            return (3.0 * math.sqrt(3.0) / 4.0) * (size ** 2)

    try:
        sides = int(canon)
        if sides == 4:
            return float(size * size)
        if sides >= 3:
            return 0.25 * sides * (size ** 2) / math.tan(math.pi / sides)
    except ValueError:
        pass
    return None


NAMED_POLYGONS = {
    "TRIANGLE": 3,
    "SQUARE": 4,
    "PENTAGON": 5,
    "HEXAGON": 6,
    "HEPTAGON": 7,
    "OCTAGON": 8,
    "NONAGON": 9,
    "DECAGON": 10,
}

_UNIT_SCALE_TOKENS = {
    "CIRCLE",
    "TAN",
    "DOMINO",
    "L",
    "SEMICIRCLE",
    "QUADRANT",
    "RHOMBUS",
    "PARALLELOGRAM",
    "TRAPEZOID",
}

_UNIT_CONTAINER_METRICS = {
    "CIRCLE",
    "TAN",
    "DOMINO",
    "SEMICIRCLE",
    "QUADRANT",
    "RHOMBUS",
    "PARALLELOGRAM",
    "TRAPEZOID",
}


def compute_friedman_metric(S: float, inner_token: str, container_token: str) -> float:
    """Compute the Friedman metric corresponding to the container and inner shapes."""
    container_upper = normalize_token(container_token)
    inner_upper = normalize_token(inner_token)

    if container_upper == "L" and inner_upper == "L":
        return S

    if container_upper in _UNIT_CONTAINER_METRICS:
        c_metric = S
    elif container_upper == "L":
        c_metric = 2.0 * S if inner_upper in {"4", "CIRCLE"} else S
    else:
        nsc = NAMED_POLYGONS.get(container_upper)
        if nsc is None:
            try:
                nsc = int(container_upper)
            except ValueError as exc:
                raise ValueError(f"Unknown container shape token for metric: {container_token!r}") from exc
        if nsc < 3:
            raise ValueError(f"Container polygon sides must be >= 3, got {nsc}")
        c_metric = 2 * S * math.sin(math.pi / nsc)

    if inner_upper in _UNIT_SCALE_TOKENS:
        i_scale = 1.0
    else:
        nsi = NAMED_POLYGONS.get(inner_upper)
        if nsi is None:
            try:
                nsi = int(inner_upper)
            except ValueError as exc:
                raise ValueError(f"Unknown inner shape token for metric: {inner_token!r}") from exc
        if nsi < 3:
            raise ValueError(f"Inner polygon sides must be >= 3, got {nsi}")
        i_scale = 2 * math.sin(math.pi / nsi)

    return c_metric / i_scale


def inverse_friedman_metric(f_metric: float, inner_token: str, container_token: str) -> float:
    """Given a target Friedman metric, compute the corresponding solver S (circumradius)."""
    container_upper = normalize_token(container_token)
    inner_upper = normalize_token(inner_token)

    if container_upper == "L" and inner_upper == "L":
        return f_metric

    if inner_upper in _UNIT_SCALE_TOKENS:
        i_scale = 1.0
    else:
        nsi = NAMED_POLYGONS.get(inner_upper)
        if nsi is None:
            try:
                nsi = int(inner_upper)
            except ValueError as exc:
                raise ValueError(f"Unknown inner shape token for inverse metric: {inner_token!r}") from exc
        if nsi < 3:
            raise ValueError(f"Inner polygon sides must be >= 3, got {nsi}")
        i_scale = 2 * math.sin(math.pi / nsi)

    c_metric = f_metric * i_scale

    if container_upper in _UNIT_CONTAINER_METRICS:
        return c_metric
    elif container_upper == "L":
        return c_metric / 2.0 if inner_upper in {"4", "CIRCLE"} else c_metric
    else:
        nsc = NAMED_POLYGONS.get(container_upper)
        if nsc is None:
            try:
                nsc = int(container_upper)
            except ValueError as exc:
                raise ValueError(f"Unknown container shape token for inverse metric: {container_token!r}") from exc
        if nsc < 3:
            raise ValueError(f"Container polygon sides must be >= 3, got {nsc}")
        return c_metric / (2 * math.sin(math.pi / nsc))
