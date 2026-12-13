"""Campaign brief retrieval and Markdown parsing."""

from __future__ import annotations

import re
from pathlib import Path

from .models import CampaignBrief


_CAMPAIGN_ID_RE = re.compile(r"\*\*Campaign ID\*\*\s+`([^`]+)`")
_SECTION_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_BULLET_RE = re.compile(r"^-\s+\*\*([^*]+)\*\*\s*(.+)$", re.MULTILINE)


def _extract_sections(markdown_text: str) -> dict[str, str]:
    """Split Markdown content into {section_heading: section_body}."""
    matches = list(_SECTION_RE.finditer(markdown_text))
    sections: dict[str, str] = {}
    for idx, match in enumerate(matches):
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(markdown_text)
        sections[match.group(1).strip().lower()] = markdown_text[start:end].strip()
    return sections


def _extract_bullets(section_text: str) -> dict[str, str]:
    """Extract '- **Label** value' bullets from a section."""
    bullets: dict[str, str] = {}
    for match in _BULLET_RE.finditer(section_text):
        bullets[match.group(1).strip().lower()] = match.group(2).strip()
    return bullets


def parse_campaign_brief(file_path: Path | str) -> CampaignBrief:
    """Parse one campaign brief Markdown file into a CampaignBrief."""
    path = Path(file_path)
    text = path.read_text(encoding="utf-8")
    id_match = _CAMPAIGN_ID_RE.search(text)
    if not id_match:
        raise ValueError(f"Missing Campaign ID in brief: {path}")
    campaign_id = id_match.group(1).strip()

    first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    title = first_line.lstrip("# ").strip()
    sections = _extract_sections(text)

    about = sections.get("what the campaign is about", "")
    criteria_bullets = _extract_bullets(sections.get("success criteria", ""))
    budget_bullets = _extract_bullets(sections.get("budget", ""))

    return CampaignBrief(
        campaign_id=campaign_id,
        title=title,
        file_path=path,
        about=about,
        primary_metric_text=criteria_bullets.get("primary metric", ""),
        qualifying_outcome_text=criteria_bullets.get("qualifying outcome", ""),
        total_budget_text=budget_bullets.get("total budget", ""),
        testing_allowance_text=budget_bullets.get("testing allowance", ""),
        decision_deadline_text=budget_bullets.get("decision deadline", ""),
        raw_markdown=text,
    )


def load_all_campaign_briefs(briefs_dir: Path | str) -> dict[str, CampaignBrief]:
    """Load all campaign briefs from a directory, indexed by campaign_id."""
    directory = Path(briefs_dir)
    briefs: dict[str, CampaignBrief] = {}
    for md_file in sorted(directory.glob("*.md")):
        brief = parse_campaign_brief(md_file)
        briefs[brief.campaign_id] = brief
    return briefs
