"""Daily hot-topics list for the Idea Generator and one-tap scripts.

The research job writes ``latest.json`` on a Linux box. A sync script copies it
to Azure Blob Storage. ScriptCraft reads, in order:

1. blob ``hot_topics/latest.json`` in ``linedrivestorage`` / ``script-artifacts``
2. the file at ``HOT_TOPICS_PATH``
3. ``/workspace/yt-research/hot_topics/latest.json``

The list is fresh only when its date is today or yesterday in America/Chicago.
The date is the ``date`` or ``generated_at`` field, else the newest ``broke_at``,
else the blob's last-modified time.

JSON may be a top-level list, or an object with ``date`` / ``generated_at`` and
a ``topics`` or ``items`` list.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

CHICAGO = ZoneInfo("America/Chicago")
BLOB_ACCOUNT = os.environ.get("FINISHED_VIDEOS_BLOB_ACCOUNT", "linedrivestorage")
BLOB_CONTAINER = os.environ.get("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "script-artifacts")
BLOB_NAME = "hot_topics/latest.json"
LOCAL_LATEST = Path("/workspace/yt-research/hot_topics/latest.json")
ENV_PATH = "HOT_TOPICS_PATH"

# Open and rising lead; crowded is last. Unknown coverage sorts after those.
COVERAGE_ORDER = {"open": 0, "rising": 1, "crowded": 2}
_BLOB_TIMEOUT_S = 4.0


def chicago_today(now: Optional[datetime] = None) -> date:
    moment = now or datetime.now(CHICAGO)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=CHICAGO)
    return moment.astimezone(CHICAGO).date()


def _chicago_date(value) -> Optional[date]:
    """A calendar date in America/Chicago from a date, datetime, or ISO string."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return moment.astimezone(CHICAGO).date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=CHICAGO)
    return moment.astimezone(CHICAGO).date()


def is_fresh(list_date: Optional[date], today: Optional[date] = None) -> bool:
    """True only for today or yesterday in America/Chicago. A future date is not fresh."""
    if list_date is None:
        return False
    day = today or chicago_today()
    return list_date == day or list_date == day - timedelta(days=1)


def _text(value, limit: int = 2000) -> str:
    return " ".join(str(value if value is not None else "").split())[:limit]


def _rank(value) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _coverage(value) -> str:
    return _text(value, 40).lower()


def normalize_item(raw, index: int = 0) -> Optional[dict]:
    """One topic with the fields the rest of the app reads. None when it has no headline."""
    if not isinstance(raw, dict):
        return None
    headline = _text(raw.get("headline") or raw.get("title"), 300)
    if not headline:
        return None
    rank = _rank(raw.get("rank"))
    if rank is None:
        rank = index + 1
    return {
        "rank": rank,
        "headline": headline,
        "broke_at": _text(raw.get("broke_at"), 40),
        "source_url": _text(raw.get("source_url") or raw.get("url"), 500),
        "why_hot": _text(raw.get("why_hot"), 800),
        "yt_coverage": _coverage(raw.get("yt_coverage")),
        "yt_evidence": _text(raw.get("yt_evidence"), 800),
        "roz_title": _text(raw.get("roz_title"), 200),
        "roz_hook": _text(raw.get("roz_hook"), 600),
        "roz_format": _text(raw.get("roz_format"), 80),
    }


def order_topics(topics: list) -> list:
    """Open, then rising, then crowded. Rank order is kept inside each group."""
    def key(item):
        coverage = COVERAGE_ORDER.get((item.get("yt_coverage") or "").lower(), 9)
        rank = item.get("rank")
        return (coverage, rank if isinstance(rank, int) else 10**9)
    return sorted(list(topics or []), key=key)


def parse_payload(raw, blob_last_modified=None) -> Optional[dict]:
    """Parse a hot-topics file. None when the bytes are not a topic list.

    The file the research job writes is ``{"date": "YYYY-MM-DD", "topics": [...]}``.
    That top-level ``date`` (America/Chicago) is the freshness date, even when an
    item's ``broke_at`` is a different day. Older shapes still parse: a
    ``generated_at`` field, an ``items`` list, a top-level list, then the newest
    ``broke_at``, then the blob's last-modified time.

    The returned topics are already in seed order.
    """
    if isinstance(raw, (bytes, bytearray)):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return None
    else:
        data = raw
    date_value = None
    date_from = ""
    rows = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        if data.get("date"):
            date_value = data.get("date")
            date_from = "date"
        elif data.get("generated_at"):
            date_value = data.get("generated_at")
            date_from = "generated_at"
        rows = data.get("topics")
        if not isinstance(rows, list):
            rows = data.get("items")
    if not isinstance(rows, list):
        return None
    topics = []
    for i, row in enumerate(rows):
        item = normalize_item(row, i)
        if item:
            topics.append(item)
    if not topics:
        return None
    list_date = _chicago_date(date_value)
    if list_date is None:
        broke = [d for d in (_chicago_date(t.get("broke_at")) for t in topics) if d]
        if broke:
            list_date = max(broke)
            date_from = "broke_at"
    if list_date is None and blob_last_modified is not None:
        list_date = _chicago_date(blob_last_modified)
        if list_date is not None:
            date_from = "blob_last_modified"
    return {
        "topics": order_topics(topics),
        "date": list_date.isoformat() if list_date else "",
        "list_date": list_date,
        "date_from": date_from,
    }


def coverage_sort_key(idea: dict) -> tuple:
    coverage = COVERAGE_ORDER.get(str(idea.get("yt_coverage") or "").lower(), 9)
    rank = idea.get("hot_rank")
    if not isinstance(rank, int):
        rank = _rank(idea.get("hot_rank"))
    return (coverage, rank if isinstance(rank, int) else 10**9)


def order_ideas(ideas: list) -> list:
    """Same order as the seed: open, rising, crowded, and rank inside each group."""
    indexed = list(enumerate(ideas or []))
    indexed.sort(key=lambda pair: (coverage_sort_key(pair[1]), pair[0]))
    return [idea for _, idea in indexed]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def match_item(topics: list, rank=None, headline: str = "") -> Optional[dict]:
    """The topic with this rank, or a fuzzy case-insensitive headline match.

    A rank that was sent is the only key: a miss does not fall through to the
    headline. With no rank, the closest headline wins when it shares most of
    its words or one string contains the other.
    """
    rows = list(topics or [])
    if rank is not None and str(rank).strip() != "":
        wanted = _rank(rank)
        if wanted is None:
            return None
        for item in rows:
            if item.get("rank") == wanted:
                return item
        return None
    query = _norm(headline)
    if not query:
        return None
    best, best_score = None, 0.0
    q_tokens = set(query.split())
    for item in rows:
        hay = _norm(item.get("headline") or "")
        if not hay:
            continue
        if hay == query:
            return item
        # Word-boundary containment, so "ai" does not match inside "openai".
        if f" {query} " in f" {hay} " or f" {hay} " in f" {query} ":
            score = 0.8 + 0.2 * (min(len(query), len(hay)) / max(len(query), len(hay)))
        else:
            h_tokens = set(hay.split())
            score = (len(q_tokens & h_tokens) / len(q_tokens | h_tokens)) if q_tokens and h_tokens else 0.0
        if score > best_score:
            best, best_score = item, score
    if best is not None and best_score >= 0.5:
        return best
    return None


def _topic_for_text(topics: list, text: str, used: set) -> Optional[dict]:
    """A topic whose headline is clearly inside `text`, skipping ranks already stamped."""
    free = [t for t in topics if t.get("rank") not in used]
    topic = match_item(free, headline=text)
    if topic is None:
        return None
    headline = _norm(topic.get("headline") or "")
    hay = _norm(text)
    if headline and (f" {headline} " in f" {hay} " or f" {hay} " in f" {headline} "):
        return topic
    q_tokens = set(headline.split())
    overlap = (len(q_tokens & set(hay.split())) / len(q_tokens)) if q_tokens else 0
    return topic if overlap >= 0.6 else None


def attach_and_order(ideas: list, topics: list) -> list:
    """Stamp rank, coverage, headline and source onto ideas, then sort them.

    Match ``hot_rank`` first, then a fuzzy headline inside the title or angle.
    When the model omitted every rank, ideas keep their order and take the
    topics in seed order.
    """
    ordered = order_topics(topics)
    by_rank = {t["rank"]: t for t in ordered}
    used = set()
    out = []
    for idea in ideas or []:
        idea = dict(idea)
        topic = by_rank.get(_rank(idea.get("hot_rank")))
        if topic is not None and topic.get("rank") in used:
            topic = None
        if topic is None:
            blob = " ".join(str(idea.get(k) or "") for k in ("title", "angle", "claim"))
            topic = _topic_for_text(ordered, blob, used)
        if topic is not None:
            _stamp(idea, topic)
            used.add(topic.get("rank"))
        out.append(idea)
    if not used and ordered:
        for idea, topic in zip(out, ordered):
            _stamp(idea, topic)
    return order_ideas(out)


def _stamp(idea: dict, topic: dict) -> None:
    idea["hot_rank"] = topic.get("rank")
    idea["yt_coverage"] = topic.get("yt_coverage") or ""
    idea["hot_source_url"] = topic.get("source_url") or ""
    idea["hot_headline"] = topic.get("headline") or ""
    url = idea["hot_source_url"]
    if not url:
        return
    sources = list(idea.get("sources") or [])
    if not any(isinstance(s, dict) and s.get("url") == url for s in sources):
        sources.insert(0, {"title": topic.get("headline") or url, "url": url})
    idea["sources"] = sources


def seed_prompt(topics: list, list_date: str) -> str:
    """The subject block for a blank Idea Generator request."""
    lines = [
        f"TODAY'S HOT TOPICS (dated {list_date}, America/Chicago). These are the subjects of this batch. "
        "Write exactly one idea per topic, in this order. Open and rising YouTube coverage are listed first; "
        "crowded coverage is last. Rank order is already applied inside each group. "
        'Each object includes "hot_rank" set to that topic\'s rank. Do not invent a different subject and do not skip a topic. '
        "Frame every idea as what changes for someone outside tech: who gains, who loses, and the stake. "
        "The source URL is a real page. Put it first in sources.",
        "",
    ]
    for topic in topics:
        lines.append(
            f"{topic.get('rank')}. [{topic.get('yt_coverage') or 'unknown'}] {topic.get('headline')}\n"
            f"   why_hot: {topic.get('why_hot') or ''}\n"
            f"   source: {topic.get('source_url') or ''}\n"
            f"   roz_title: {topic.get('roz_title') or ''}\n"
            f"   roz_hook: {topic.get('roz_hook') or ''}\n"
            f"   roz_format: {topic.get('roz_format') or ''}\n"
            f"   yt_evidence: {topic.get('yt_evidence') or ''}"
        )
    return "\n".join(lines)


def _blob_auth_possible() -> bool:
    """Skip the blob when this machine has no Azure login and no managed identity.

    A probe with no credential waits on a metadata address ScriptCraft does not have.
    """
    flag = os.environ.get("HOT_TOPICS_DISABLE_BLOB", "").strip().lower()
    if flag in ("1", "true", "yes", "on"):
        return False
    if any(os.environ.get(name) for name in (
            "IDENTITY_ENDPOINT", "MSI_ENDPOINT", "AZURE_CLIENT_ID", "AZURE_TENANT_ID")):
        return True
    return (Path.home() / ".azure").is_dir()


def _read_blob():
    """(bytes, last_modified) or (None, None) when the blob cannot be read."""
    if not _blob_auth_possible():
        return None, None
    try:
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import BlobServiceClient
    except ImportError:
        return None, None
    try:
        account = f"https://{BLOB_ACCOUNT}.blob.core.windows.net"
        service = BlobServiceClient(
            account_url=account,
            credential=DefaultAzureCredential(exclude_interactive_browser_credential=True),
        )
        blob = service.get_blob_client(BLOB_CONTAINER, BLOB_NAME)
        props = blob.get_blob_properties()
        data = blob.download_blob().readall()
        return data, getattr(props, "last_modified", None)
    except Exception as exc:  # noqa: BLE001 - a missing blob is the next source's turn
        logger.info("hot topics blob not read: %s", exc)
        return None, None


def _read_blob_bounded(timeout: float = _BLOB_TIMEOUT_S):
    """The blob read, or (None, None) when it does not finish quickly.

    DefaultAzureCredential can wait on a metadata endpoint that this machine
    does not have. The idea generator must not sit on that.
    """
    box = {}

    def run():
        try:
            box["hit"] = _read_blob()
        except Exception as exc:  # noqa: BLE001
            box["err"] = exc

    thread = threading.Thread(target=run, name="hot-topics-blob", daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        logger.info("hot topics blob read timed out")
        return None, None
    if box.get("err"):
        logger.info("hot topics blob not read: %s", box["err"])
        return None, None
    return box.get("hit") or (None, None)


def _read_file(path: Path):
    try:
        if path.is_file():
            return path.read_bytes(), None
    except OSError as exc:
        logger.info("hot topics file not read (%s): %s", path, exc)
    return None, None


def default_readers() -> list:
    """(name, callable returning (bytes|None, last_modified|None)) in read order."""
    readers = [("blob", _read_blob_bounded)]
    env = (os.environ.get(ENV_PATH) or "").strip()
    if env:
        readers.append((ENV_PATH, lambda: _read_file(Path(env).expanduser())))
    readers.append(("local", lambda: _read_file(LOCAL_LATEST)))
    return readers


def load(now: Optional[datetime] = None, readers: Optional[list] = None) -> Optional[dict]:
    """The first readable list, with ``fresh`` set from its date.

    A readable stale list wins over a later file: the earlier source is the
    one ScriptCraft was given. An unreadable source is skipped. None when
    every source is missing or unreadable.
    """
    today = chicago_today(now)
    for name, reader in (readers if readers is not None else default_readers()):
        try:
            raw, modified = reader()
        except Exception as exc:  # noqa: BLE001 - try the next source
            logger.info("hot topics source %s failed: %s", name, exc)
            continue
        if not raw:
            continue
        parsed = parse_payload(raw, blob_last_modified=modified)
        if parsed is None:
            logger.info("hot topics source %s was not a topic list", name)
            continue
        parsed["source"] = name
        parsed["fresh"] = is_fresh(parsed.get("list_date"), today)
        parsed.pop("list_date", None)
        return parsed
    return None


def load_fresh(now: Optional[datetime] = None, readers: Optional[list] = None) -> Optional[dict]:
    """The list when it is fresh. None when it is missing, unreadable, or stale."""
    loaded = load(now=now, readers=readers)
    if not loaded or not loaded.get("fresh"):
        return None
    return loaded


def _strip_html(html: str) -> str:
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html or "")
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_source(url: str, getter: Optional[Callable] = None, limit: int = 8000) -> tuple:
    """(excerpt, note). The URL is still cited when the page cannot be fetched."""
    target = (url or "").strip()
    if not target:
        return "", "no source URL on this topic"
    if getter is None:
        def getter(target_url):  # noqa: F811 - local default
            import requests
            response = requests.get(
                target_url,
                timeout=12,
                headers={"User-Agent": "ScriptCraft hot-topics (research; +https://aiwithroz)"},
            )
            response.raise_for_status()
            return response.text
    try:
        body = getter(target)
    except Exception as exc:  # noqa: BLE001 - the script still cites the URL
        return "", f"could not fetch the page ({type(exc).__name__}); still cite this URL"
    text = body if isinstance(body, str) else ""
    if "<" in text and ">" in text:
        text = _strip_html(text)
    text = text[:limit]
    if not text:
        return "", "the page returned no text; still cite this URL"
    return text, "fetched"


def _visual_rules() -> str:
    """The writer's literal-image rules, cut from the prompt that already has them."""
    try:
        from linedrive_azure.agents.pro_script_writer import SCRIPT_WRITER_PRO_SYSTEM
    except Exception as exc:  # noqa: BLE001
        logger.info("visual rules not loaded: %s", exc)
        return ""
    start = SCRIPT_WRITER_PRO_SYSTEM.find("VISUAL RULES")
    if start < 0:
        return ""
    end = SCRIPT_WRITER_PRO_SYSTEM.find("FIDELITY", start)
    return SCRIPT_WRITER_PRO_SYSTEM[start:end if end > start else None].strip()


def _intro_line() -> str:
    """Intro off, spoken disclosure on: the explainer defaults, not a second copy of the policy."""
    try:
        from explainer_video import (
            INCLUDE_DISCLOSURE_DEFAULT,
            INCLUDE_INTRO_DEFAULT,
            INTRO_DISCLOSURE_DEFAULT,
        )
    except Exception as exc:  # noqa: BLE001
        logger.info("intro defaults not loaded: %s", exc)
        return ""
    intro = "on" if INCLUDE_INTRO_DEFAULT else "off"
    disclosure = "on" if INCLUDE_DISCLOSURE_DEFAULT else "off"
    return (
        f"CHANNEL INTRO: the music intro is {intro} by default. "
        f"The spoken AI disclosure is {disclosure} by default"
        + (f' ("{INTRO_DISCLOSURE_DEFAULT}").' if INTRO_DISCLOSURE_DEFAULT else ".")
        + " Do not write a standalone bumper or intro."
    )


def channel_script_rules() -> str:
    """The channel's current script rules, shared by a hot topic and a pre-built idea.

    The sentences come from the modules that already own them (story, the opening,
    the hosts' passage, payoff promises, money, literal visuals, intro and disclosure).
    """
    from linedrive_azure.agents.channel_performance import (
        CREDIBILITY_IN_BODY_RULE,
        HOSTS_LINE,
        PAYOFF_PROMISE_RULE,
        avatar_placement_rule,
        channel_promise_rule,
        idea_point_rules,
        money_advice_rule,
        one_story_rule,
        script_rules,
    )
    parts = [
        "RULES (the channel's current script rules; they win over a conflicting example):",
        channel_promise_rule(),
        one_story_rule(),
        idea_point_rules(),
        "STORY FIRST: research who gains and who loses before the hook is chosen. The hook opens on that consequence.",
        avatar_placement_rule(),
        "OPENING: one Host: block for the hook (FINAL HOOK, then a single Host: block). "
        "Do not add a second Host block, a bumper, or a welcome before Chapter 1.",
        PAYOFF_PROMISE_RULE,
        CREDIBILITY_IN_BODY_RULE,
        "The app inserts this approved passage itself, after the hook. Do not write it again: " + HOSTS_LINE,
        money_advice_rule(),
        _intro_line(),
        script_rules(),
        _visual_rules(),
    ]
    return "\n".join(part for part in parts if part)


def script_brief(topic: dict, source_text: str = "", source_note: str = "") -> str:
    """The creative brief for one hot topic.

    The anchor source is first. The episode fields follow. The rules are
    ``channel_script_rules()``.
    """
    url = topic.get("source_url") or ""
    parts = [
        "ANCHOR SOURCE (cite this first; it was fetched before the rest of this brief; do not contradict it)",
        f"URL: {url}",
        f"FETCH: {source_note or 'not fetched'}",
        "TEXT:",
        source_text or "(no page text; the URL above is still the source to cite)",
        "",
        "EPISODE BRIEF",
        f"Title: {topic.get('roz_title') or topic.get('headline') or ''}",
        f"Opening hook: {topic.get('roz_hook') or ''}",
        f"Format: {topic.get('roz_format') or ''}",
        f"Why it is hot: {topic.get('why_hot') or ''}",
        f"Headline: {topic.get('headline') or ''}",
        f"YouTube coverage: {topic.get('yt_coverage') or ''}",
        f"YouTube evidence: {topic.get('yt_evidence') or ''}",
        f"Broke at: {topic.get('broke_at') or ''}",
        "",
        channel_script_rules(),
    ]
    return "\n".join(part for part in parts if part)
