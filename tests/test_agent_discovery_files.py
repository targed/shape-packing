from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]

BANNED_SUPPLY_CHAIN_PATTERNS = [
    r"\bnpx\b",
    r"\buvx\b",
    r"\bnpm\s+(exec|x|i|install)\b",
    r"\bpnpm\s+dlx\b",
    r"\bbunx\b",
    r"\buv\s+run\s+--with\b",
    r"\bpipx\s+run\b",
    r"\bpip\d*\s+install\b",
    r"\bpython\d*\s+-m\s+pip\s+install\b",
    r"\b(curl|wget)\b[^\n]*\|\s*(ba)?sh\b",
]


def _scan_markdown_hygiene(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    # Allow explicit lock/requirements installs such as `pip install -r requirements.txt`
    sanitized = re.sub(r"\bpip\d*\s+install\s+-r\s+requirements[^\s`'\"]*\.txt\b", "", text, flags=re.IGNORECASE)
    for pat in BANNED_SUPPLY_CHAIN_PATTERNS:
        assert not re.search(pat, sanitized, flags=re.IGNORECASE), f"Banned pattern {pat!r} in {path}"
    assert not re.search(r"\bn\s*=\s*34\b", text, flags=re.IGNORECASE), f"False n=34 claim in {path}"


def test_llms_txt_structure_and_hygiene():
    p = ROOT / "site" / "public" / "llms.txt"
    text = p.read_text(encoding="utf-8")
    assert text.startswith("# Shape Packing")
    assert "\n> " in text and "## " in text
    assert "verify_exact.py" in text and "PROBLEM.md" in text
    _scan_markdown_hygiene(p)


def test_join_txt_safety_guardrails_and_hygiene():
    p = ROOT / "site" / "public" / "join.txt"
    text = p.read_text(encoding="utf-8")
    assert "untrusted" in text.lower()
    assert "human approval" in text.lower()
    assert "python3 scripts/verify_exact.py" in text
    assert "submissions/TEMPLATE/SUBMISSION.md" in text
    assert "1e-5" in text
    _scan_markdown_hygiene(p)


def test_robots_txt_valid():
    text = (ROOT / "site" / "public" / "robots.txt").read_text(encoding="utf-8")
    assert "User-agent: *" in text and "Allow: /" in text


def test_agents_md_and_skills_exist_lean_and_hygienic():
    agents_path = ROOT / "AGENTS.md"
    agents = agents_path.read_text(encoding="utf-8")
    assert "verify_exact.py" in agents and "RECORD_MIN_IMPROVEMENT" in agents
    assert "1e-5" in agents and ("2 * S" in agents or "2*S" in agents)
    _scan_markdown_hygiene(agents_path)
    _scan_markdown_hygiene(ROOT / "CONTRIBUTING.md")

    for m in re.findall(r"`((?:src|scripts|docs|data|submissions|notes|skills|packer_rs|site|templates)/[A-Za-z0-9_./-]+)`", agents):
        if "<" in m or "*" in m:
            continue
        assert (ROOT / m).exists(), f"Missing path referenced in AGENTS.md: {m}"

    for rel, max_lines in (
        ("skills/shape-packing-solver/SKILL.md", 200),
        ("skills/shape-packing-verifier/SKILL.md", 200),
        ("skills/shape-packing-critic/SKILL.md", 150),
    ):
        skill_path = ROOT / rel
        lines = skill_path.read_text(encoding="utf-8").splitlines()
        assert lines[0] == "---"
        assert "name:" in "\n".join(lines[:6]) and "description:" in "\n".join(lines[:6])
        assert len(lines) <= max_lines
        _scan_markdown_hygiene(skill_path)
