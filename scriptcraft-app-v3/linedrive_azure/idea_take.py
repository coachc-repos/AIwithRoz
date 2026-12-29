"""One pre-built idea, already in the Idea Generator's shape, ready for a brief and a script.

The research agent hands ScriptCraft a single take. Idea generation is not run.
The object is the same JSON one idea card stores. A sample::

    {
      "title": "The AI Tutor Your School Turned On",
      "title_b": "Your Kid's Homework Has a New Reader",
      "angle": "News reaction. A parent opens the app and sees last night's homework. Builds on: a district pilot, Dec 29, 2026.",
      "thumbnail": {"text": "THE TUTOR SAW", "subject": "a parent and a phone"},
      "claim": "Because the tutor is on, a parent now sees the homework and the school's notes.",
      "opposing": {"who": "the district", "why": "they say the notes stay in the school"},
      "cold_open": "A parent opens the app. Last night's worksheet is already marked.",
      "format": "news",
      "sources": [{"title": "District pilot", "url": "https://example.com/schools"}],
      "existing": [{"title": "What is an AI tutor?", "channel": "A small channel"}],
      "gap": "Roz says what changes at the kitchen table.",
      "edge": "The notes leave the building.",
      "why_beat_median": "It is a stake for a parent, not a product launch.",
      "reach": "wide",
      "who_for": "A parent who has never followed AI news.",
      "stakes": "Parents gain a look at the homework. The school loses a private note.",
      "who_wins": "A parent who can see the worksheet",
      "who_loses": "A teacher whose note was only for the school",
      "verdict": "The tutor is a window, not a teacher.",
      "source_url": "https://example.com/schools",
      "source_date": "2026-12-29",
      "hook": "PLACEHOLDER"
    }

``title`` is required. ``angle`` or ``summary`` is required. ``hook`` and
``cold_open`` may be a placeholder or empty. Hooks are written later, so a
placeholder does not reject the take. ``who_wins``, ``who_loses``, ``verdict``,
``source_url``, and ``source_date`` are optional and are carried into the brief.
"""
from __future__ import annotations

# Fields the Idea Generator stores on one idea (see web_gui._idea_package and _PACKAGE_FIELDS).
IDEA_FIELDS = (
    "title", "title_b", "angle", "thumbnail", "claim", "opposing", "cold_open", "format",
    "sources", "existing", "why_beat_median", "distinctive", "gap", "provocative", "edge",
    "trend_evidence", "reach", "who_for", "stakes", "summary",
)
# Extra fields a research take may add. They are not required.
EXTRA_FIELDS = ("who_wins", "who_loses", "verdict", "source_url", "source_date", "hook")


def _line(value, limit: int = 2000) -> str:
    return " ".join(str(value if value is not None else "").split())[:limit]


def validate_idea(raw) -> dict:
    """The take, normalized. Raises ValueError with a sentence the API returns as a 400.

    A placeholder hook is kept and does not fail this check.
    """
    if not isinstance(raw, dict):
        raise ValueError("The idea must be a JSON object with a title and an angle or a summary.")
    title = _line(raw.get("title"), 300)
    angle = _line(raw.get("angle"), 2000)
    summary = _line(raw.get("summary"), 2000)
    if not title:
        raise ValueError("The idea needs a title.")
    if not angle and not summary:
        raise ValueError("The idea needs an angle or a summary.")
    idea = {"title": title, "angle": angle or summary}
    if summary:
        idea["summary"] = summary
    for key in IDEA_FIELDS + EXTRA_FIELDS:
        if key in ("title", "angle", "summary"):
            continue
        if key not in raw or raw.get(key) in (None, ""):
            continue
        idea[key] = raw[key]
    # An empty or placeholder hook is still stored, so the brief can say it is not final.
    if "hook" in raw:
        idea["hook"] = _line(raw.get("hook"), 800)
    return idea


def anchor_url(idea: dict) -> str:
    """The page to fetch and cite first, when the take names one."""
    url = _line(idea.get("source_url"), 500)
    if url:
        return url
    for source in idea.get("sources") or []:
        if isinstance(source, dict):
            found = _line(source.get("url"), 500)
            if found:
                return found
    return ""


def extra_lines(idea: dict) -> str:
    """The take's extra fields, for the creative brief and the script description."""
    lines = []
    for label, key in (
        ("WHO WINS", "who_wins"),
        ("WHO LOSES", "who_loses"),
        ("VERDICT", "verdict"),
        ("SOURCE URL", "source_url"),
        ("SOURCE DATE", "source_date"),
    ):
        text = _line(idea.get(key), 800)
        if text:
            lines.append(f"{label}: {text}")
    hook = idea.get("hook")
    if hook is not None:
        shown = _line(hook, 800) or "(empty placeholder)"
        lines.append(
            "HOOK (placeholder; the real hook is written later and this must not block the script): " + shown)
    return "\n".join(lines)


def script_description(idea: dict, creative_brief: str, source_text: str = "", source_note: str = "") -> str:
    """What the script pipeline reads: the anchor source, the creative brief, the take, the rules."""
    from linedrive_azure.hot_topics import channel_script_rules
    url = anchor_url(idea)
    parts = []
    if url or source_text:
        parts.extend([
            "ANCHOR SOURCE (cite this first; it was fetched before the rest of this brief; do not contradict it)",
            f"URL: {url}",
            f"FETCH: {source_note or 'not fetched'}",
            "TEXT:",
            source_text or "(no page text; the URL above is still the source to cite)",
            "",
        ])
    parts.extend([
        "CREATIVE BRIEF",
        (creative_brief or "").strip() or "(no creative brief)",
        "",
        "THE TAKE",
        f"Title: {idea.get('title') or ''}",
        f"Angle: {idea.get('angle') or ''}",
    ])
    extras = extra_lines(idea)
    if extras:
        parts.append(extras)
    parts.extend(["", channel_script_rules()])
    return "\n".join(parts)
