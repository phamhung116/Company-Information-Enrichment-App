from functools import lru_cache
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent / "opportunity_analysis"

_REFERENCE_ROUTING = (
    (
        "evidence-grounding.md",
        "Always: before reading source data and whenever making or citing a claim.",
    ),
    (
        "source-reliability.md",
        "When sources overlap, conflict, differ in recency, or use different reliability levels.",
    ),
    (
        "extraction-rules.md",
        "During factual extraction, normalization, and separation of facts from hypotheses.",
    ),
    (
        "scoring-guidance.md",
        "Only after extraction, when deriving fit, opportunity, budget, timing, and approach.",
    ),
    (
        "output-field-guide.md",
        "Always: while serializing the final JSON and during the final contract self-check.",
    ),
    (
        "mentor-example-notes.md",
        "Only for concise presentation style; never as evidence, criteria, "
        "or a scoring answer key.",
    ),
)


def _read_required(path: Path, display_name: str) -> str:
    if not path.is_file():
        raise RuntimeError(f"Required LLM skill file is missing: {display_name}")
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        raise RuntimeError(f"Required LLM skill file is empty: {display_name}")
    return content


@lru_cache(maxsize=1)
def load_opportunity_analysis_skill() -> str:
    """Load the complete runtime skill with explicit reference-application routing."""

    sections = [_read_required(_SKILL_DIR / "SKILL.md", "SKILL.md")]
    reference_dir = _SKILL_DIR / "references"
    for filename, apply_when in _REFERENCE_ROUTING:
        content = _read_required(reference_dir / filename, filename)
        sections.append(
            f'<skill_reference name="{filename}" apply_when="{apply_when}">\n'
            f"{content}\n"
            "</skill_reference>"
        )
    return "\n\n".join(sections)
