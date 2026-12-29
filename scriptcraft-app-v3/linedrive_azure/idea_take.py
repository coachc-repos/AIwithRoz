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

import re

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


def idea_from_hot_topic(topic: dict) -> dict:
    """A hot-topic row as one Idea Generator idea, so Write script uses the same path."""
    title = _line(topic.get("roz_title") or topic.get("headline"), 300)
    angle = _line(topic.get("why_hot") or topic.get("roz_hook") or topic.get("headline"), 2000)
    idea = {
        "title": title or "Hot topic",
        "angle": angle or title or "Hot topic",
        "format": _line(topic.get("roz_format"), 80),
        "source_url": _line(topic.get("source_url"), 500),
        "cold_open": _line(topic.get("roz_hook"), 800),
        "hook": _line(topic.get("roz_hook"), 800),
        "summary": _line(topic.get("headline"), 300),
    }
    if topic.get("yt_coverage"):
        idea["yt_coverage"] = topic.get("yt_coverage")
    return idea


def writer_brief(creative_brief: str, episode_format: str = "") -> str:
    """The description Create Script puts in front of the writer: the creative brief alone.

    Take fields, source excerpts, and the channel rule text stay out of this string.
    They already steer the brief, and the writer's own prompt already has the rules.
    Putting them here is what made a from-idea script open on notes instead of the hook.
    The format line is how the pipeline tells a Power Play from a primer.
    """
    brief = (creative_brief or "").strip()
    fmt = " ".join(str(episode_format or "").split())
    if fmt and fmt.lower() not in ("auto", "pro"):
        line = f"Episode format: {fmt}"
        if line.lower() not in brief.lower():
            brief = line + "\n\n" + brief
    return brief


def script_description(idea: dict, creative_brief: str, source_text: str = "", source_note: str = "") -> str:
    """Backward-compatible name. The writer sees only the creative brief."""
    del source_text, source_note
    return writer_brief(creative_brief, idea.get("format") or "")


def take_notes_markdown(idea: dict, source_text: str = "", source_note: str = "") -> str:
    """Notes that must not sit in the script. Saved beside it as take_notes.md."""
    url = anchor_url(idea)
    lines = [
        f"# Take notes: {idea.get('title') or 'Untitled'}",
        "",
        "These notes fed the brief. They are not part of the script.",
        "",
        f"Angle: {idea.get('angle') or ''}",
    ]
    extra = extra_lines(idea)
    if extra:
        lines.extend(["", extra])
    if url:
        lines.extend(["", f"Source: {url}", f"Fetch: {source_note or 'not fetched'}"])
    if source_text:
        lines.extend(["", "Source text:", "", source_text.strip()])
    return "\n".join(lines).strip() + "\n"


_SCRIPT_START = re.compile(r"(?im)^(?:#{1,6}\s+\S|FINAL HOOK\s*:|Title\s*:)")
_NOTE_LINE = re.compile(
    r"(?i)^(?:ANCHOR SOURCE\b|CREATIVE BRIEF\b|THE TAKE\b|EPISODE BRIEF\b|RULES\b|"
    r"WHO WINS\b|WHO LOSES\b|VERDICT\b|SOURCE URL\b|SOURCE DATE\b|"
    r"HOOK \(placeholder|Primary source\b|Source excerpt\b|"
    r"FETCH\s*:|Session\b|Commit\b|Word count\b|Research notes\b|Production notes\b|"
    r"Episode format\s*:|URL\s*:|TEXT\s*:)"
)


def house_script_text(script: str) -> str:
    """Drop note blocks that landed above the script.

    A normal Create Script file opens on the title or FINAL HOOK. Notes that
    a from-idea brief echoed (the take, the source dump, session ids, word
    counts) are removed from the front. The script body is left as the writer
    made it.
    """
    text = str(script or "").replace("\r\n", "\n")
    if not text.strip():
        return text
    match = _SCRIPT_START.search(text)
    if match and match.start() > 0:
        head = text[:match.start()]
        if _NOTE_LINE.search(head) or "ANCHOR SOURCE" in head or "THE TAKE" in head or "CREATIVE BRIEF" in head:
            text = text[match.start():]
    # A note block stuffed between the title and the hook comes out too.
    lines, skipping = [], False
    for line in text.split("\n"):
        if _NOTE_LINE.match(line.strip()) and not re.match(r"(?i)^Title\s*:", line.strip()):
            skipping = True
            continue
        if skipping:
            if not line.strip():
                skipping = False
            continue
        lines.append(line)
    return "\n".join(lines).strip() + ("\n" if lines else "")


_HOST_LINE = re.compile(r"^\s*(?:\*\*|__)?\s*Host\s*(?:\*\*|__)?\s*:\s*(.*)$", re.I)
_PROD_BEGIN = re.compile(r"\[PRODUCTION\s+BEGIN\]", re.I)
_PROD_END = re.compile(r"\[PRODUCTION\s+END\]", re.I)
_STOP_HOST = re.compile(
    r"(?i)^\s*(?:#{1,6}\s+\S|Heading\s*:|Title\s*:|Script-ID\s*:|Script-Version\s*:|_{5,}|={3,}|FINAL HOOK\s*:)"
)


def host_only_text(script: str) -> str:
    """Title, then each Host block's spoken lines, in order.

    Scene directions, image prompts, and production notes are left out.
    The opening hook is the first Host block, so it leads the spoken text.
    """
    text = house_script_text(script)
    title = ""
    for line in text.splitlines():
        stripped = line.strip()
        heading = re.match(r"^#{1,6}\s+(.*)$", stripped)
        if heading and not re.match(r"(?i)final hook|heading\b", heading.group(1)):
            title = heading.group(1).strip()
            break
        titled = re.match(r"(?i)^Title\s*:\s*(.+)$", stripped)
        if titled:
            title = titled.group(1).strip().strip("*")
            break
    spoken = []
    lines = text.splitlines()
    index = 0
    in_prod = False
    while index < len(lines):
        line = lines[index]
        if _PROD_BEGIN.search(line):
            in_prod = True
            index += 1
            continue
        if in_prod:
            if _PROD_END.search(line):
                in_prod = False
            index += 1
            continue
        host = _HOST_LINE.match(line)
        if not host:
            index += 1
            continue
        chunk = []
        rest = host.group(1).strip()
        if rest and not rest.startswith("["):
            chunk.append(rest)
        index += 1
        while index < len(lines):
            nxt = lines[index]
            if _PROD_BEGIN.search(nxt) or _HOST_LINE.match(nxt) or _STOP_HOST.match(nxt):
                break
            stripped = nxt.strip()
            if stripped.startswith("[") or stripped.startswith("**["):
                index += 1
                continue
            if stripped:
                chunk.append(stripped)
            index += 1
        if chunk:
            spoken.append(" ".join(chunk))
    body = "\n\n".join(spoken)
    if title and body:
        return f"{title}\n\n{body}\n"
    if title:
        return f"{title}\n"
    return (body + "\n") if body else ""
