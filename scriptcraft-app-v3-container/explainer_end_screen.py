"""End card and Watch Next links for session time.

The end card is a picture only. It is appended after the narration, the tail
hold, and any uploaded end clip, so the last 20 seconds of the file are the
card. It does not change the script: the Pro writer still owns the spoken
words and still says not to tease a future video in the final chapter.

Watch Next is four description links (best video, series playlist, latest
video, subscribe). generate_upload_details is the only writer that inserts
them. Series ids live in channel_series.json next to this file.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Optional

END_CARD_ID = "xv-endcard"
END_CLIP_ID = "xv-end"
END_CARD_SECONDS = 20.0
END_CARD_MIN_SECONDS = 5.0
# YouTube only allows an end screen on a video that is at least this long.
YOUTUBE_END_SCREEN_MIN_SECONDS = 25.0
DEFAULT_CHANNEL_URL = "https://www.youtube.com/@AIwithRozChannel"
DEFAULT_CHANNEL_NAME = "AI with Roz"
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{6,80}$")
_YOUTUBE_URL = re.compile(r"^https://(?:www\.)?youtube\.com/\S+$")
_SECRET_KEY = re.compile(r"(password|secret|token|api[_-]?key|credential)", re.I)

DEFAULT_SERIES = {
    "label": "Example series",
    "playlist_id": "PLEXAMPLESERIESPLAYLIST01",
    "playlist_title": "Example series playlist",
    "best_video_id": "EXAMPLEVID1",
    "best_video_title": "Best video for a new viewer",
}


def config_path() -> Path:
    env = os.environ.get("SCRIPTCRAFT_SERIES_CONFIG", "").strip()
    if env:
        return Path(env).expanduser()
    return Path(__file__).resolve().parent / "channel_series.json"


def load_series_config(path: Optional[Path] = None) -> dict:
    """The series map. A missing or broken file falls back to the example."""
    target = Path(path) if path else config_path()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, UnicodeError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    series = raw.get("series") if isinstance(raw.get("series"), dict) else {}
    clean = {}
    for key, rec in series.items():
        if isinstance(rec, dict):
            clean[str(key)] = rec
    if not clean:
        clean = {"example": dict(DEFAULT_SERIES)}
        raw = dict(raw)
        raw["default_series"] = "example"
    raw = dict(raw)
    raw["series"] = clean
    if not str(raw.get("default_series") or "").strip():
        raw["default_series"] = next(iter(clean))
    return raw


def config_stamp(path: Optional[Path] = None) -> str:
    target = Path(path) if path else config_path()
    try:
        st = target.stat()
    except OSError:
        return "missing"
    return f"{st.st_mtime_ns}:{st.st_size}"


def safe_id(value) -> str:
    text = str(value or "").strip()
    return text if _SAFE_ID.match(text) else ""


def safe_channel_url(url) -> str:
    text = " ".join(str(url or "").split())
    if _YOUTUBE_URL.match(text) and " " not in text:
        return text.split("?")[0].rstrip("/")
    return DEFAULT_CHANNEL_URL


def clean_title(text, fallback: str) -> str:
    title = " ".join(str(text or "").split())
    title = re.sub(r"https?://\S+", "", title).strip(" -|")
    title = title[:140].strip()
    return title or fallback


def _channel(cfg: dict) -> dict:
    raw = cfg.get("channel") if isinstance(cfg.get("channel"), dict) else {}
    name = clean_title(raw.get("name"), DEFAULT_CHANNEL_NAME)
    handle = " ".join(str(raw.get("handle") or "@AIwithRozChannel").split())[:40]
    return {"name": name, "handle": handle or "@AIwithRozChannel", "url": safe_channel_url(raw.get("url"))}


def _norm_key(key) -> str:
    text = " ".join(str(key or "").split()).lower()
    return re.sub(r"[^a-z0-9_-]+", "-", text).strip("-")


def find_series(cfg: dict, key: str = "") -> tuple:
    series = cfg.get("series") or {}
    norm = _norm_key(key)
    if norm and isinstance(series.get(norm), dict):
        return norm, series[norm]
    if norm:
        for name, rec in series.items():
            if isinstance(rec, dict) and _norm_key(rec.get("label")) == norm:
                return str(name), rec
    default = str(cfg.get("default_series") or "").strip()
    if isinstance(series.get(default), dict):
        return default, series[default]
    for name, rec in series.items():
        if isinstance(rec, dict):
            return str(name), rec
    return "example", dict(DEFAULT_SERIES)


def _clamp_seconds(value) -> float:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = END_CARD_SECONDS
    if seconds != seconds:  # NaN
        seconds = END_CARD_SECONDS
    return max(END_CARD_MIN_SECONDS, min(END_CARD_SECONDS, seconds))


def _video_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def _playlist_url(playlist_id: str) -> str:
    return f"https://www.youtube.com/playlist?list={playlist_id}"


def _videos_tab(channel_url: str) -> str:
    return channel_url.rstrip("/") + "/videos"


def _subscribe_url(channel_url: str) -> str:
    return channel_url.rstrip("/") + "?sub_confirmation=1"


def resolve_watch_next(series: str = "", *, channel_focus: str = "",
                       latest_video_id: str = "", latest_video_title: str = "",
                       path: Optional[Path] = None) -> dict:
    """Four links for one series. Ids that are not plain YouTube ids are dropped."""
    cfg = load_series_config(path)
    key, rec = find_series(cfg, series or channel_focus or "")
    channel = _channel(cfg)
    best_id = safe_id(rec.get("best_video_id"))
    playlist_id = safe_id(rec.get("playlist_id"))
    latest_id = safe_id(latest_video_id)
    best_title = clean_title(rec.get("best_video_title"), "Best video")
    playlist_title = clean_title(rec.get("playlist_title"), "Series playlist")
    latest_title = clean_title(latest_video_title, "Latest video" if latest_id else "Most recent upload")
    links = [
        {"label": "Best for you", "title": best_title,
         "url": _video_url(best_id) if best_id else channel["url"]},
        {"label": "This series", "title": playlist_title,
         "url": _playlist_url(playlist_id) if playlist_id else channel["url"]},
        {"label": "Latest video", "title": latest_title,
         "url": _video_url(latest_id) if latest_id else _videos_tab(channel["url"])},
        {"label": "Subscribe", "title": channel["name"], "url": _subscribe_url(channel["url"])},
    ]
    return {
        "series_key": key,
        "label": clean_title(rec.get("label"), key or "Series"),
        "channel_name": channel["name"],
        "channel_url": channel["url"],
        "best_video_id": best_id,
        "best_video_title": best_title,
        "playlist_id": playlist_id,
        "playlist_title": playlist_title,
        "end_card_seconds": _clamp_seconds(cfg.get("end_card_seconds")),
        "links": links,
        "block": watch_next_block(links),
    }


def watch_next_block(links: list) -> str:
    lines = ["**WATCH NEXT:**"]
    for link in links[:4]:
        lines.append(f"- {link['label']}: {link['title']} - {link['url']}")
    return "\n".join(lines)


def _prompt_insert(text: str) -> str:
    """Fit a block into the upload-details prompt.

    The prompt line that interpolates this already has the same indent as the
    other section lines, so only the lines after the first are indented here.
    Braces are stripped so a title cannot break the surrounding f-string if a
    caller ever interpolates this text again.
    """
    text = text.replace("{", "").replace("}", "")
    lines = text.strip("\n").splitlines() or [""]
    out = [lines[0]]
    for line in lines[1:]:
        out.append(("        " + line) if line else "")
    return "\n".join(out)


def prompt_inserts(series: str = "", *, channel_focus: str = "",
                   latest_video_id: str = "", latest_video_title: str = "",
                   path: Optional[Path] = None) -> dict:
    """The two prompt pieces this feature owns. Other sections stay untouched."""
    spec = resolve_watch_next(series, channel_focus=channel_focus or "",
                              latest_video_id=latest_video_id or "",
                              latest_video_title=latest_video_title or "", path=path)
    description = _prompt_insert(
        "Paste this block into the description once, verbatim, after the call to action.\n"
        "Do not paste it a second time. Do not invent a video id or a playlist id.\n"
        "Do not tease a future episode; these lines are links only.\n\n"
        + spec["block"]
    )
    section = _prompt_insert(
        "## WATCH NEXT\n"
        "Session-time links for the description. Copy the block below into the\n"
        "description. Use the best video and the playlist for END SCREEN slots 3\n"
        "and 4 when those slots would otherwise say TBD. Do not invent ids.\n\n"
        + spec["block"] + "\n"
        + f"Best video id: {spec['best_video_id'] or 'TBD'}\n"
        + f"Playlist id: {spec['playlist_id'] or 'TBD'}\n"
        + f"Series: {spec['label']}"
    )
    return {"description": description, "section": section, "spec": spec}


def ensure_description_watch_next(upload_details: str, block: str) -> str:
    """Put the Watch Next block inside the description. The same block twice is one."""
    text = upload_details or ""
    block = (block or "").strip()
    if not block:
        return text
    match = re.search(r"(##[^\n]*description[^\n]*\n)(.*?)(?=\n## |\Z)", text, re.I | re.S)
    if not match:
        return text.rstrip() + "\n\n## DESCRIPTION\n\n" + block + "\n"
    body = _place_block(match.group(2), block)
    return text[:match.start(2)] + body + text[match.end(2):]


# A Watch Next header, not a sentence that happens to start with those words.
# The old guard matched only the first "**WATCH NEXT:**" and stopped at the next
# bold header. A second "**WATCH NEXT:**" is itself a bold header, so the first
# match ended before it and the duplicate stayed. A plain "WATCH NEXT:" line
# did not match at all, so the guard appended a second block beside it.
_WATCH_NEXT_HEADER = re.compile(
    r"(?im)^[ \t]*"
    r"(?:"
    r"#{1,6}[ \t]+\**[ \t]*watch[ \t]+next\b[^\n]*"
    r"|"
    r"(?:\*\*|__)?[ \t]*watch[ \t]+next[ \t]*:?[ \t]*(?:\*\*|__)?[ \t]*$"
    r")"
)


def watch_next_header_count(text: str) -> int:
    """How many Watch Next headers are in this text."""
    return len(_WATCH_NEXT_HEADER.findall(text or ""))


def _is_watch_link_line(line: str) -> bool:
    stripped = line.strip()
    if re.match(r"^[-•]\s+", stripped) or re.match(r"^\*\s+", stripped):
        return True
    return "youtube.com/" in stripped or "youtu.be/" in stripped


def _strip_watch_next_blocks(body: str) -> str:
    """Remove every Watch Next block, including a second copy and a plain-text header."""
    lines = (body or "").split("\n")
    out = []
    index = 0
    total = len(lines)
    while index < total:
        if _WATCH_NEXT_HEADER.match(lines[index]):
            index += 1
            while index < total:
                if _is_watch_link_line(lines[index]):
                    index += 1
                    continue
                if lines[index].strip():
                    break
                nxt = index + 1
                while nxt < total and not lines[nxt].strip():
                    nxt += 1
                if nxt < total and (_is_watch_link_line(lines[nxt]) or _WATCH_NEXT_HEADER.match(lines[nxt])):
                    index += 1
                    continue
                break
            continue
        out.append(lines[index])
        index += 1
    return "\n".join(out)


def _insert_watch_block(body: str, block: str) -> str:
    """Put one canonical block after the call to action, or before the hashtags."""
    block = block.strip()
    call = re.search(r"\*\*CALL TO ACTION:\*\*", body, re.I)
    if call:
        nxt = re.search(r"\n\*\*[A-Z]", body[call.end():])
        at = call.end() + nxt.start() if nxt else len(body)
        return body[:at].rstrip() + "\n\n" + block + "\n" + body[at:]
    hashes = re.search(r"\*\*HASHTAGS:\*\*", body, re.I)
    if hashes:
        return body[:hashes.start()].rstrip() + "\n\n" + block + "\n\n" + body[hashes.start():]
    return body.rstrip() + "\n\n" + block + "\n"


def _place_block(body: str, block: str) -> str:
    """One Watch Next block. Existing copies, in any header spelling, are removed first."""
    body = _strip_watch_next_blocks(body)
    placed = _insert_watch_block(body, block)
    if watch_next_header_count(placed) == 1:
        return placed
    placed = _strip_watch_next_blocks(placed).rstrip() + "\n\n" + block.strip() + "\n"
    return placed


def fill_end_screen_slots(upload_details: str, spec: dict) -> str:
    """Fill the existing end-screen slots 3 and 4. Slots 1 and 2 stay as they are."""
    text = upload_details or ""
    spec = spec or {}
    best = next((link for link in spec.get("links") or [] if link.get("label") == "Best for you"), None)
    playlist = next((link for link in spec.get("links") or [] if link.get("label") == "This series"), None)
    if not best or not playlist:
        return text
    slot3 = f"- Slot 3 — Best video: {best['title']} - {best['url']}"
    slot4 = f"- Slot 4 — Playlist: {playlist['title']} - {playlist['url']}"
    match = re.search(r"(##[^\n]*end screen[^\n]*\n)(.*?)(?=\n## |\Z)", text, re.I | re.S)
    if not match:
        extra = "\n\n## END SCREEN RECOMMENDATIONS\n" + slot3 + "\n" + slot4 + "\n"
        return text.rstrip() + extra
    body = _replace_slot(match.group(2), "3", slot3)
    body = _replace_slot(body, "4", slot4)
    return text[:match.start(2)] + body + text[match.end(2):]


def _replace_slot(body: str, number: str, line: str) -> str:
    pattern = re.compile(rf"(?m)^[ \t]*[-*][ \t]*Slot {number}\b.*$")
    if pattern.search(body):
        return pattern.sub(line, body, count=1)
    return body.rstrip() + "\n" + line + "\n"


def _is_off(raw) -> bool:
    if raw is False:
        return True
    if isinstance(raw, str) and raw.strip().lower() in ("off", "0", "false", "no"):
        return True
    if isinstance(raw, dict):
        source = str(raw.get("source") or "").strip().lower()
        if source == "off" or raw.get("enabled") is False:
            return True
    return False


def series_key_from_project(data: Optional[dict]) -> str:
    raw = (data or {}).get("end_card")
    if isinstance(raw, dict):
        return str(raw.get("series") or "").strip()
    if isinstance(raw, str) and raw.strip().lower() not in ("on", "series", "auto", "off", "0", "false", "no"):
        return raw.strip()
    return ""


def should_apply_end_card(data: Optional[dict], *, at_end: bool) -> bool:
    """Only when the project asks for it by name: end_card {"source": "on"} (or
    {"enabled": true}).

    Off for every other video (user, 2026-12-14: "stop adding the slide ...
    that acts as end card -- get rid of that"): the video ends on the script's
    last scene, then the end clip. {"source": "series"}, which every new video
    was stamped with until then, does not ask for the card. A test clip that
    does not reach the real ending never has one. source "off" always wins.
    """
    raw = (data or {}).get("end_card", None)
    if not at_end or _is_off(raw):
        return False
    if isinstance(raw, dict):
        return raw.get("enabled") is True or str(raw.get("source") or "").strip().lower() == "on"
    return isinstance(raw, str) and raw.strip().lower() == "on"


def card_for_project(data: Optional[dict], *, at_end: bool, path: Optional[Path] = None) -> Optional[dict]:
    if not should_apply_end_card(data, at_end=at_end):
        return None
    raw = (data or {}).get("end_card")
    latest_id = latest_title = ""
    seconds = None
    if isinstance(raw, dict):
        latest_id = str(raw.get("latest_video_id") or "")
        latest_title = str(raw.get("latest_video_title") or "")
        if raw.get("seconds") not in (None, ""):
            seconds = raw.get("seconds")
    spec = resolve_watch_next(series_key_from_project(data), latest_video_id=latest_id,
                              latest_video_title=latest_title, path=path)
    spec["seconds"] = _clamp_seconds(seconds if seconds is not None else spec.get("end_card_seconds"))
    return spec


def cache_token(data: Optional[dict], path: Optional[Path] = None) -> str:
    """Invalidates a compiled video when the series map or the end-card choice changes."""
    spec = resolve_watch_next(series_key_from_project(data), path=path)
    raw = (data or {}).get("end_card", None)
    return json.dumps({
        "raw": raw,
        "audio": (data or {}).get("audio_seconds"),
        "best": spec.get("best_video_id"),
        "playlist": spec.get("playlist_id"),
        "best_title": spec.get("best_video_title"),
        "playlist_title": spec.get("playlist_title"),
        "seconds": spec.get("end_card_seconds"),
        "stamp": config_stamp(path),
    }, sort_keys=True, default=str)


def end_card_html(card: dict, t0: float, t1: float) -> str:
    """The end card. Visual only: no spoken line and no tease of a future video."""
    import html as _html
    best = _html.escape(card.get("best_video_title") or "Best video")
    playlist = _html.escape(card.get("playlist_title") or "Series playlist")
    channel = _html.escape(card.get("channel_name") or DEFAULT_CHANNEL_NAME)
    return (
        f'<section class="slide kind-endcard" id="{END_CARD_ID}" data-kind="endcard" '
        f'data-t0="{t0:.3f}" data-t1="{t1:.3f}" data-sidx="-1" data-slabel="" data-hud="off" '
        f'data-transition="cut" data-tracker="">'
        f'<div class="fill" style="background:#090c12;"></div>'
        f'<div class="pad center">'
        f'<div class="kicker">Watch next</div>'
        f'<h2 class="h2" style="margin-top:28px;">Best for you</h2>'
        f'<p class="lead" style="margin-top:16px;">{best}</p>'
        f'<div class="card" style="margin-top:48px;min-width:880px;">'
        f'<div class="kicker">This series</div>'
        f'<p class="h3" style="margin-top:12px;">{playlist}</p>'
        f'</div>'
        f'<p class="small muted" style="margin-top:36px;">Subscribe to {channel}</p>'
        f'</div></section>'
    )


def apply_end_card(compiled: dict, card: Optional[dict], *, at_end: bool = True,
                   tail: float = 1.5) -> dict:
    """Append the end card so the last ~20 seconds of the file are that card.

    The narration, the tail hold, and an uploaded end clip stay where they
    are. The card is a new last slide after them. Nothing in the script is
    rewritten.
    """
    if not at_end or not card or card.get("off") or not compiled.get("slides"):
        return compiled
    slides = [dict(s) for s in compiled.get("slides") or []]
    if any(str(s.get("id") or "") == END_CARD_ID for s in slides):
        compiled["slides"] = slides
        return compiled
    seconds = _clamp_seconds(card.get("seconds"))
    try:
        start = float(compiled.get("end") or 0)
    except (TypeError, ValueError):
        start = 0.0
    if start < 1.0:
        return compiled
    card_t0 = round(start, 3)
    card_t1 = round(start + seconds, 3)
    clock = dict(compiled.get("clock") or {})
    clock["total"] = card_t1
    meta = {
        "id": END_CARD_ID, "kind": "endcard", "t0": card_t0, "t1": card_t1,
        "section": "", "section_key": "endcard", "idea": "End card", "at": "",
        "host": "", "frame": "", "warnings": [], "spoken": "", "voice": "",
        "demo": "", "scene_type": "", "text": "", "has_count": False, "has_stat": False,
        "photo_spots": 0, "media": False, "insert": False, "end_card": True, "sections": [],
    }
    html = compiled.get("html") or ""
    compiled["html"] = html.rstrip() + "\n" + end_card_html(card, card_t0, card_t1) + "\n"
    compiled["slides"] = slides + [meta]
    compiled["clock"] = clock
    compiled["end"] = card_t1
    compiled["duration"] = max(float(compiled.get("duration") or 0), card_t1)
    compiled["end_card"] = {
        "id": END_CARD_ID, "t0": card_t0, "t1": card_t1, "seconds": seconds,
        "tail": max(0.0, float(tail or 0)),
        "best_video_title": card.get("best_video_title") or "",
        "playlist_title": card.get("playlist_title") or "",
    }
    return compiled


def secret_keys(value) -> list:
    """Key names that look like credentials. Values are not returned."""
    found = []

    def walk(node, prefix):
        if isinstance(node, dict):
            for key, item in node.items():
                name = str(key)
                if _SECRET_KEY.search(name):
                    found.append(prefix + name)
                walk(item, prefix + name + ".")
        elif isinstance(node, list):
            for item in node:
                walk(item, prefix)

    walk(value, "")
    return found
