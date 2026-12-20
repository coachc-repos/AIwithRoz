"""Interview clips for the explainer: recent interviews by the people the
script is about (Elon Musk, Dario Amodei, Sam Altman, the Dwarkesh Podcast, Lex Fridman…),
with the moments that fit the script's slides.

YouTube is searched for each person's recent interviews, their transcripts are
read (with times), and Claude picks moments that back up a slide's narration:
the exact words, who says them, and where they start and end. A moment's words
are checked against the transcript at those times, so a misquote is dropped.
Only videos from a brand's own channel or a channel with 1M+ subscribers are
read and offered (MIN_SUBSCRIBERS).

The search itself is passed in (the desktop app searches with the channel's
YouTube sign-in when the Google key has no YouTube access). Only the standard
library loads with the module; the transcript library and anthropic load on use.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Callable, Optional

MODEL = "claude-opus-5-5"
EFFORT = "medium"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Lex: user 2026-12-02. All-In: user 2026-12-11 ("the explainer is not pulling clips from the ALL in Podcast":
# no search ever asked YouTube for it).
DEFAULT_PEOPLE = ["Elon Musk", "Dwarkesh Patel", "Dario Amodei", "Sam Altman", "Lex Fridman", "All-In Podcast"]
# The shows searched by name: a clip from the show's own channel is offered whatever its size.
TRUSTED_SHOWS = ["All-In Podcast", "All-In", "Dwarkesh Patel", "Dwarkesh Podcast", "Lex Fridman", "Lex Clips"]
_FIRST_DEFAULTS = ["Elon Musk", "Dwarkesh Patel", "Dario Amodei", "Sam Altman"]                # before 2026-12-02
DEFAULT_DAYS = 90
WEEK_DAYS = 7               # "Last week": the default for a weekly episode (user, 2026-12-19)
PER_PERSON = 3                  # videos read per person
PER_SOURCE = 6                  # videos read per source channel (the topic's first, then its latest)
TRANSCRIPT_PAUSE = 0.6          # seconds between new transcript requests (a burst gets the computer blocked)
SOURCE_DAYS = 365               # a source's own channel is searched further back
TRANSCRIPT_CHARS = 28000        # of each transcript sent to Claude (the start of a long interview)
LINE_SECONDS = 15.0             # transcript lines are grouped into ~15 s rows with a [mm:ss] time
MOMENT_MIN, MOMENT_MAX = 4.0, 60.0
QUOTE_MATCH = 0.62              # how close a moment's words must be to the transcript there
PRICE_IN, PRICE_OUT = 4.0, 20.0


class InterviewError(RuntimeError):
    pass


def queries(people: list) -> list:
    """One YouTube search per person: their interviews, or a podcast by name."""
    out = []
    for p in people or []:
        name = re.sub(r"\s+", " ", str(p or "")).strip()[:60]
        if not name:
            continue
        low = name.lower()
        if "dwarkesh" in low:
            q = "Dwarkesh Podcast"
        elif "fridman" in low or "friedman" in low:
            q = "Lex Fridman Podcast"           # his guests are the interviews
        elif re.search(r"\ball[\s-]?in\b", low):
            q = "All-In Podcast"                # the besties and their guests
        elif re.search(r"\b(podcast|show|interview)\b", low):
            q = name
        else:
            q = f"{name} interview"
        out.append({"person": name, "q": q})
    return out


# Sources (user, 2026-11-30): "find and download clips based on the main topics of
# the script ... we highlight Artificial Analysis as the source of the benchmarks
# so if there are videos specifically FROM them on youtube grab and trim relevant
# parts", e.g. https://www.youtube.com/@ArtificialAnalysisAI. A source is a
# YouTube channel (a link, an @handle) or a name whose channel is looked up.
_HANDLE_RE = re.compile(r"(?:https?://)?(?:www\.|m\.)?youtube\.com/(@[\w.-]{3,40})", re.I)
_CHANNEL_ID_RE = re.compile(r"(?:https?://)?(?:www\.|m\.)?youtube\.com/channel/(UC[\w-]{20,24})", re.I)


def people_for(result: Optional[dict]) -> list:
    """The people box: the last search's people, plus any default added since that
    search (so a project searched before Lex Fridman was added gets him too)."""
    last = (result or {}).get("people")
    if last is None:
        return list(DEFAULT_PEOPLE)
    seen = (result or {}).get("defaults_seen") or _FIRST_DEFAULTS
    return list(last) + [p for p in DEFAULT_PEOPLE if p not in seen and p not in last]


def channel_ref(text: str) -> Optional[dict]:
    """{kind: handle | id | name, value, label} for a source the user typed."""
    raw = re.sub(r"\s+", " ", str(text or "")).strip()[:200]
    if not raw:
        return None
    m = _HANDLE_RE.search(raw)
    if m:
        return {"kind": "handle", "value": m.group(1), "label": m.group(1)}
    m = _CHANNEL_ID_RE.search(raw)
    if m:
        return {"kind": "id", "value": m.group(1), "label": m.group(1)}
    if re.fullmatch(r"@[\w.-]{3,40}", raw):
        return {"kind": "handle", "value": raw, "label": raw}
    if re.match(r"https?://", raw):
        return None                     # a link that is not a channel
    return {"kind": "name", "value": raw[:80], "label": raw[:80]}


def brands_of(data: Optional[dict]) -> list:
    """The organizations the script names (its brand logos: "Artificial Analysis", "Forrester", ...)."""
    out = []
    for rec in ((data or {}).get("logos") or {}).values():
        name = re.sub(r"\s+", " ", str((rec or {}).get("name") or "")).strip()
        if name and name.lower() not in {x.lower() for x in out}:
            out.append(name[:60])
    return out


def suggest_sources(data: Optional[dict]) -> list:
    """The script's brands, as a start for Sources: their own channels may have videos worth clipping."""
    return brands_of(data)[:6]


# Whose clips are offered (user, 2026-12-07): "don't recommend video clips to download and add to the
# video explainer from a podcast or youtube channel that is either not directly tied to the brands
# mentioned e.g. forrester or any regular youtuber with less than 1M subscribers". A video is offered
# when its channel is a brand's own (a company the script names, a source in Sources or one Claude
# finds the script citing) or has a million subscribers or more. A channel only ABOUT a brand ("Tesla
# Daily") is not its own, and a person's name is not a brand (channels named after famous people are
# often fan or fake channels): a person's interviews come from channels of 1M+.
MIN_SUBSCRIBERS = 1_000_000
VETTED = 1                      # the rule's version, saved with each search's result
_OWN_SUFFIXES = ("", "official", "hq", "inc", "research", "ai", "labs", "group", "global")


def _squash(s) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def fmt_subs(n) -> str:
    """Subscribers the way YouTube shows them: 42, 8.1K, 386K, 1.49M."""
    if not isinstance(n, int) or isinstance(n, bool):
        return "?"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.3g}M"
    if n >= 10_000:
        return f"{n / 1000:.0f}K"
    if n >= 1000:
        return f"{n / 1000:.1f}K".replace(".0K", "K")
    return str(n)


def brand_channel(info: Optional[dict], brands: list) -> str:
    """The brand whose own channel this is, or "": the channel's name is the brand's name,
    maybe with Official, Research, AI… ("Forrester Research"), or its @handle is (@forrester,
    @ArtificialAnalysisAI). A brand or source given as an @handle matches that handle."""
    title = _squash((info or {}).get("title"))
    handle = _squash(str((info or {}).get("handle") or "").lstrip("@"))
    for b in brands or []:
        k = _squash(b)
        if len(k) < 3:
            continue
        own = {k + s for s in _OWN_SUFFIXES}
        if title in own or (handle and handle in own):
            return str(b).strip()
    return ""


def channel_verdict(v: dict, channels: Optional[dict], brands: list) -> str:
    """"" when the video's clips may be offered, else why not (a few words). Notes the
    channel's subscribers on the video (v["subs"], None when hidden) and, for a brand's own
    channel, the brand (v["own"])."""
    info = (channels or {}).get(v.get("channel_id") or "")
    if info:
        subs = info.get("subs")
        v["subs"] = subs if isinstance(subs, int) and not info.get("hidden") else None
        if info.get("title") and not v.get("channel"):
            v["channel"] = info["title"]
    if v.get("typed"):
        return ""                                   # a channel given as a link or @handle in Sources
    if not info:
        return "its channel could not be looked up"
    own = brand_channel(info, brands)
    if own:
        v["own"] = own
        return ""
    if v.get("subs") is not None and v["subs"] >= MIN_SUBSCRIBERS:
        return ""
    show = brand_channel(info, TRUSTED_SHOWS)           # a show searched by name, on its own channel
    if show:
        v["own"] = show
        return ""
    if v.get("subs") is None:
        return "subscribers hidden"
    return f"{fmt_subs(v['subs'])} subscribers"


def _left_row(v: dict, why: str) -> dict:
    return {"id": v.get("id", ""), "title": v.get("title", ""), "channel": v.get("channel", ""),
            "subs": v.get("subs"), "why": why}


def left_out_text(rows: list, limit: int = 6) -> str:
    """'Devin Mathis (42), AIM Network (386K) and 3 more channels': each channel once."""
    seen, names = set(), []
    for r in rows or []:
        ch = str(r.get("channel") or "").strip() or "an unknown channel"
        if ch.lower() in seen:
            continue
        seen.add(ch.lower())
        names.append(ch + (f" ({fmt_subs(r['subs'])})" if isinstance(r.get("subs"), int) else ""))
    if not names:
        return ""
    more = len(names) - limit
    return ", ".join(names[:limit]) + (f" and {more} more channel{'s' if more > 1 else ''}" if more > 0 else "")


def vet_result(project_dir: Path, channels: Callable, brands: list) -> dict:
    """A search saved before the rule above, checked once: its videos' channels are looked up,
    the videos that do not pass leave the list (into left_out, so 📥 Read the rest skips them),
    and their moments are marked left_out: kept in the file, not offered."""
    res = load_result(project_dir)
    if not res.get("videos") or res.get("vetted") == VETTED:
        return res
    videos = [dict(v) for v in res["videos"]]
    info = channels(videos) or {}
    names = list(brands or []) + list(res.get("sources") or [])
    kept, out = [], []
    for v in videos:
        why = channel_verdict(v, info, names)
        (out.append(_left_row(v, why)) if why else kept.append(v))
    gone = {o["id"]: o for o in out}
    by_id = {v["id"]: v for v in videos}
    for m in res.get("moments") or []:
        v = by_id.get(m.get("video")) or {}
        m["subs"], m["own"] = v.get("subs"), v.get("own") or ""
        o = gone.get(m.get("video"))
        if o:
            m["left_out"] = f"{o['channel'] or 'its channel'}: {o['why']}"
    res.update(videos=kept, left_out=(list(res.get("left_out") or []) + out)[:80], vetted=VETTED)
    with _LOCK:
        p = result_path(project_dir)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class TranscriptBlocked(RuntimeError):
    """YouTube is refusing transcript requests from this computer for now (too many)."""


# Transcripts are kept for every project on this computer (user 2026-12-01: a second
# search in another project asked YouTube again for all of them and got blocked).
SHARED_CACHE = Path(os.environ.get("SCRIPTCRAFT_TRANSCRIPTS") or (Path.home() / ".scriptcraft" / "transcripts"))
_BLOCK_WORDS = ("ipblocked", "requestblocked", "too many requests", "429", "blocking requests from your ip")


def _cached(video_id: str, places: list) -> Optional[list]:
    for d in places:
        f = Path(d) / f"{video_id}.json"
        if f.is_file():
            try:
                return [tuple(x) for x in json.loads(f.read_text(encoding="utf-8"))]
            except Exception:
                continue
    return None


def _ytdlp_captions(video_id: str) -> list:
    """English captions through yt-dlp (another way in when the transcript API is refused)."""
    import shutil
    import subprocess
    import tempfile
    exe = shutil.which("yt-dlp")
    if not exe:
        raise RuntimeError("yt-dlp is not installed")
    with tempfile.TemporaryDirectory(prefix="xv-subs-") as tmp:
        r = subprocess.run([exe, "--skip-download", "--write-auto-subs", "--write-subs", "--sub-langs", "en.*,en",
                            "--sub-format", "json3", "-o", str(Path(tmp) / "%(id)s"),
                            f"https://www.youtube.com/watch?v={video_id}"], capture_output=True, text=True, timeout=120)
        files = sorted(Path(tmp).glob("*.json3"))
        if not files:
            raise RuntimeError((r.stderr or r.stdout or "no captions")[-300:])
        data = json.loads(files[0].read_text(encoding="utf-8"))
    out = []
    for ev in data.get("events") or []:
        text = "".join(seg.get("utf8", "") for seg in ev.get("segs") or []).strip()
        if text and "tStartMs" in ev:
            out.append({"start": ev["tStartMs"] / 1000.0, "duration": (ev.get("dDurationMs") or 0) / 1000.0, "text": text})
    return out


def fetch_transcript(video_id: str, cache_dir: Optional[Path] = None, fetcher: Optional[Callable] = None,
                     shared: Optional[Path] = None, others: Optional[list] = None) -> list:
    """[(start, duration, text)] of a video's English captions ([] when there
    are none). Cached on disk per video: in the project, in the computer's
    shared cache, and found in `others` (other projects' caches). Raises
    TranscriptBlocked when YouTube refuses requests from this computer."""
    places = [d for d in (cache_dir, shared if shared is not None else (None if fetcher else SHARED_CACHE)) if d]
    have = _cached(video_id, places + list(others or []))
    if have is not None:
        _save(video_id, have, places)
        return have
    try:
        if fetcher is not None:
            raw = fetcher(video_id)
        else:
            from youtube_transcript_api import YouTubeTranscriptApi
            raw = YouTubeTranscriptApi().fetch(video_id, languages=["en", "en-US", "en-GB"])
    except Exception as e:
        msg = f"{type(e).__name__} {e}".lower()
        if not any(w in msg for w in _BLOCK_WORDS):
            return []                                   # no English captions on this one
        if fetcher is not None:
            raise TranscriptBlocked(str(e)[:200]) from e
        try:                                            # refused: try the other way in once
            raw = _ytdlp_captions(video_id)
        except Exception as e2:
            raise TranscriptBlocked(str(e2)[:200]) from e
    rows = []
    for s in raw:
        start = getattr(s, "start", None) if not isinstance(s, dict) else s.get("start")
        dur = getattr(s, "duration", None) if not isinstance(s, dict) else s.get("duration")
        text = getattr(s, "text", None) if not isinstance(s, dict) else s.get("text")
        if start is None or not text:
            continue
        rows.append((round(float(start), 2), round(float(dur or 0), 2), re.sub(r"\s+", " ", str(text)).strip()))
    _save(video_id, rows, places)
    return rows


def _save(video_id: str, rows: list, places: list) -> None:
    if not rows:
        return
    for d in places:
        f = Path(d) / f"{video_id}.json"
        if f.is_file():
            continue
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps([list(r) for r in rows]), encoding="utf-8")
        except OSError:
            pass


def condensed(rows: list, limit: int = TRANSCRIPT_CHARS) -> str:
    """The transcript as [mm:ss] lines of about LINE_SECONDS each."""
    out, cur, t0, size = [], [], None, 0
    for start, _dur, text in rows:
        if t0 is None:
            t0 = start
        cur.append(text)
        if start - t0 >= LINE_SECONDS:
            line = f"[{clock(t0)}] {' '.join(cur)}"
            if size + len(line) > limit:
                break
            out.append(line)
            size += len(line) + 1
            cur, t0 = [], None
    if cur and t0 is not None and size < limit:
        out.append(f"[{clock(t0)}] {' '.join(cur)}")
    return "\n".join(out)


def _norm(s: str) -> list:
    return re.findall(r"[a-z0-9']+", (s or "").lower().replace("’", "'"))


def window_text(rows: list, a: float, b: float) -> str:
    return " ".join(t for s, d, t in rows if s + d >= a and s <= b)


def quote_found(rows: list, quote: str, start: float, end: float) -> bool:
    """Whether `quote` is said between start and end (a little slack either side)."""
    q = _norm(quote)
    if len(q) < 3:
        return False
    w = _norm(window_text(rows, start - 6, end + 6))
    if not w:
        return False
    target = " ".join(q)
    n = len(q)
    best = 0.0
    sm = difflib.SequenceMatcher(autojunk=False)
    sm.set_seq2(target)
    for i in range(0, max(1, len(w) - n + 1)):
        sm.set_seq1(" ".join(w[i:i + n]))
        if sm.real_quick_ratio() < QUOTE_MATCH:
            continue
        best = max(best, sm.ratio())
        if best >= 0.9:
            break
    return best >= QUOTE_MATCH


SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["moments"],
    "properties": {"moments": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["video", "start", "end", "slide", "speaker", "quote", "why"],
        "properties": {"video": {"type": "string"}, "start": {"type": "number"}, "end": {"type": "number"},
                       "slide": {"type": "string"}, "speaker": {"type": "string"}, "quote": {"type": "string"},
                       "why": {"type": "string"}}}}},
}

PROMPT = """You find clips for a narrated YouTube explainer. Below are its slides (what the narration says on each) and the transcripts of videos with [mm:ss] times: recent interviews with people the video is about, videos where leaders and researchers talk about its main topics, and videos from the sources the script cites (their own YouTube channels, marked source="...").

Pick the moments worth cutting into the video: a well-known person saying, in their own words, something that backs up, sharpens or challenges what a slide's narration says; or a source's own video showing or explaining what a slide is about (their method, their numbers, their chart being walked through). For each moment:
- video: the video id. start and end: seconds in that video; start on the sentence that begins the thought, end after it finishes; 6 to 45 seconds.
- slide: the id of the slide it fits best.
- speaker: who is talking (the guest or host by name when the transcript makes it clear; for a source's own video with no name given, the source's name).
- quote: the exact words spoken, copied from the transcript (up to 45 words; trim filler but never change wording).
- why: one line on what it adds to that slide.

Prefer moments on the video's MAIN TOPICS (a leader or a researcher talking about them). A transcript may be only its parts on those topics ("…" between them).

Pick 8 to 20 moments, the strongest first, at most 3 per video and 2 per slide. Only real words from these transcripts; never a claim the speaker did not make; no cut that changes what they meant."""


def pick_moments(client, *, title: str, slides: list, videos: list, transcripts: dict,
                 cancel: Optional[threading.Event] = None, focus: Optional[list] = None) -> dict:
    """Claude's moments for `videos` that have a transcript. Returns
    {"moments": [...], "usage": {...}}; each moment is checked against its transcript."""
    import anthropic
    have = [v for v in videos if transcripts.get(v["id"])]
    if not have:
        return {"moments": [], "usage": {}}
    srows = "\n".join(f'<slide id="{s["id"]}">{(s.get("spoken") or "")[:700]}</slide>' for s in slides)
    vrows = []
    each = max(4000, min(TRANSCRIPT_CHARS, TOTAL_CHARS // max(1, len(have))))
    for v in have:
        src = f' source="{v["source"]}"' if v.get("source") else ""
        vrows.append(f'<video id="{v["id"]}" person="{v.get("person", "")}" channel="{v.get("channel", "")}"{src} '
                     f'date="{v.get("published", "")[:10]}">\nTitle: {v.get("title", "")}\n'
                     f'{focused(transcripts[v["id"]], focus or [], each)}\n</video>')
    topics = f"MAIN TOPICS: {', '.join(focus)}\n\n" if focus else ""
    user = f"VIDEO: {title}\n\n{topics}SLIDES\n{srows}\n\nVIDEOS\n" + "\n\n".join(vrows)
    kwargs = dict(model=MODEL, max_tokens=16000, system=PROMPT, messages=[{"role": "user", "content": user}],
                  thinking={"type": "adaptive"},
                  output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}})
    extra = dict(betas=[FALLBACK_BETA], extra_body={"fallbacks": "default"})
    waits = [15, 45]
    while True:
        try:
            msg = client.beta.messages.create(**kwargs, **extra)
            break
        except anthropic.BadRequestError as e:
            if extra and "fallback" in str(e).lower():
                extra = {}
                continue
            raise
        except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APIConnectionError):
            if not waits or (cancel is not None and cancel.is_set()):
                raise
            time.sleep(waits.pop(0))
    if msg.stop_reason == "refusal":
        raise InterviewError("Claude declined to pick clips from these interviews.")
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    try:
        raw = json.loads(text).get("moments") or []
    except ValueError:
        raise InterviewError("Claude's list of clips was not readable. Try again.")
    u = msg.usage
    usage = {k: int(getattr(u, k, 0) or 0) for k in ("input_tokens", "output_tokens")}
    return {"moments": clean_moments(raw, slides, have, transcripts), "usage": usage}


def clean_moments(raw: list, slides: list, videos: list, transcripts: dict) -> list:
    ids = {s["id"] for s in slides}
    by_id = {v["id"]: v for v in videos}
    out = []
    for m in raw:
        vid = str(m.get("video") or "")
        if vid not in by_id or str(m.get("slide") or "") not in ids:
            continue
        try:
            a, b = float(m.get("start")), float(m.get("end"))
        except (TypeError, ValueError):
            continue
        if b - a < MOMENT_MIN:
            b = a + MOMENT_MIN
        b = min(b, a + MOMENT_MAX)
        if a < 0 or not quote_found(transcripts.get(vid) or [], str(m.get("quote") or ""), a, b):
            continue
        v = by_id[vid]
        out.append({"video": vid, "start": round(a, 2), "end": round(b, 2), "slide": m["slide"],
                    "speaker": str(m.get("speaker") or "")[:60], "quote": str(m.get("quote") or "")[:400],
                    "why": str(m.get("why") or "")[:200], "title": v.get("title", ""), "channel": v.get("channel", ""),
                    "published": v.get("published", ""), "url": watch_url(vid, a),
                    "subs": v.get("subs"), "own": v.get("own") or ""})
    return out


def watch_url(video_id: str, at: float = 0.0) -> str:
    return f"https://www.youtube.com/watch?v={video_id}" + (f"&t={int(at)}s" if at else "")


def usage_cost(u: dict) -> float:
    return round((u.get("input_tokens", 0) * PRICE_IN + u.get("output_tokens", 0) * PRICE_OUT) / 1e6, 3)


# ---------------------------------------------------------------------------
# A find job per project
# ---------------------------------------------------------------------------

_JOBS: dict = {}
_LOCK = threading.Lock()


def result_path(project_dir: Path) -> Path:
    return Path(project_dir) / "working" / "interviews" / "latest.json"


def load_result(project_dir: Path) -> dict:
    try:
        return json.loads(result_path(project_dir).read_text(encoding="utf-8"))
    except Exception:
        return {}


def job_status(project_dir: Path) -> Optional[dict]:
    with _LOCK:
        j = _JOBS.get(str(Path(project_dir).resolve()))
        return dict(j) if j else None


# A search plan from the script (user 2026-12-01: "why did the video clip downloader NOT
# find videos on youtube from Artificial Analysis ... There must be more videos that have
# a leader talking about benchmarks"): short search phrases for its main topics and the
# sources it cites, so people are searched on the topic too and the topic on its own.
PLAN_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["phrases", "sources"],
    "properties": {"phrases": {"type": "array", "items": {"type": "string"}},
                   "sources": {"type": "array", "items": {"type": "string"}}},
}
PLAN_PROMPT = """You plan YouTube searches for clips to cut into a narrated explainer video. From its title and narration, give:
- phrases: 3 to 6 short YouTube search phrases (2 to 4 words each) for the video's main topics, in the words experts and leaders use when they talk about them (for a video on AI benchmarks: "AI benchmarks", "AI evals", "LLM leaderboard", "SWE-bench"). Most specific and most central first.
- sources: up to 5 organisations or channels the narration cites as a source of its data or claims (for example "Artificial Analysis", "Epoch AI"), as their names. Not the products being compared, not people."""
PER_PERSON_TOPIC = 2            # each person's videos on the top topic phrase
PER_TOPIC = 3                   # videos for a topic phrase from anyone (leaders, podcasts)
TOPIC_SEARCHES = 3              # topic phrases searched on their own
TOTAL_CHARS = 520000            # of all transcripts sent to Claude in one call (focused on the topic)
MAX_NEW_TRANSCRIPTS = 36        # asked of YouTube in one search (saved ones are free)
_STOP = set("a an and are as at be by can do does for from how in is it its of on or our the their this to vs what when "
            "where which who why will with your you real life".split())


def topic_words(phrases: list) -> list:
    """Words to look for in a transcript: the phrases' words (benchmark, eval, leaderboard...)."""
    out = []
    for ph in phrases or []:
        for w in re.findall(r"[a-z0-9][a-z0-9\-']+", str(ph).lower()):
            w = w.rstrip("s") if len(w) > 4 else w
            if w not in _STOP and len(w) >= 3 and w not in out and w != "ai":
                out.append(w)
    return out[:16]


def search_plan(client, title: str, slides: list, topic: str = "") -> dict:
    """{phrases, sources} from the script (one small Claude call); the typed topic first.
    Without Claude, the topic's (or title's) own words."""
    typed = [topic] if topic else []
    fallback = typed + ([" ".join(topic_words([title])[:3])] if not topic else [])
    if client is None:
        return {"phrases": [p for p in fallback if p], "sources": [], "usage": {}}
    narration = " ".join((s.get("spoken") or "") for s in slides)[:9000]
    try:
        msg = client.beta.messages.create(
            model=MODEL, max_tokens=2000, system=PLAN_PROMPT,
            messages=[{"role": "user", "content": f"TITLE: {title}\n\nNARRATION:\n{narration}"}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": PLAN_SCHEMA}})
        text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
        got = json.loads(text)
        u = msg.usage
        usage = {k: int(getattr(u, k, 0) or 0) for k in ("input_tokens", "output_tokens")}
    except Exception:
        return {"phrases": [p for p in fallback if p], "sources": [], "usage": {}}
    phrases, seen = [], set()
    for ph in typed + list(got.get("phrases") or []):
        ph = re.sub(r"\s+", " ", str(ph or "")).strip()[:60]
        if ph and ph.lower() not in seen:
            seen.add(ph.lower())
            phrases.append(ph)
    sources = [re.sub(r"\s+", " ", str(x or "")).strip()[:60] for x in got.get("sources") or []]
    return {"phrases": phrases[:6], "sources": [x for x in sources if x][:5], "usage": usage}


def focused(rows: list, words: list, limit: int) -> str:
    """The transcript's [mm:ss] lines where the topic comes up (with the lines
    around them), else its start; at most `limit` characters."""
    lines = []
    cur, t0 = [], None
    for start, _dur, text in rows:
        if t0 is None:
            t0 = start
        cur.append(text)
        if start - t0 >= LINE_SECONDS:
            lines.append((t0, " ".join(cur)))
            cur, t0 = [], None
    if cur and t0 is not None:
        lines.append((t0, " ".join(cur)))
    if words:
        pat = re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")", re.I)
        hits = [i for i, (_t, tx) in enumerate(lines) if pat.search(tx)]
    else:
        hits = []
    if not hits:
        return condensed(rows, limit)
    keep = sorted({j for i in hits for j in range(max(0, i - 2), min(len(lines), i + 3))})
    out, size, last = [], 0, None
    for i in keep:
        line = f"[{clock(lines[i][0])}] {lines[i][1]}"
        if last is not None and i != last + 1:
            line = "…\n" + line
        if size + len(line) > limit:
            break
        out.append(line)
        size += len(line) + 1
        last = i
    return "\n".join(out)


def _read_transcripts(project_dir: Path, videos: list, fetcher: Optional[Callable], say: Callable) -> int:
    """Each video's transcript into v["rows"] (saved ones first, then YouTube, gently;
    after a refusal no more are asked). Returns how many were refused."""
    cache = Path(project_dir) / "working" / "interviews" / "transcripts"
    # Other projects' saved transcripts count too (the same interviews come up again).
    others = [d for d in Path(project_dir).parent.glob("*/working/interviews/transcripts") if d != cache]
    shared = None if fetcher is not None else SHARED_CACHE      # tests bring their own transcripts
    places = [d for d in (cache, shared) if d] + others
    blocked, asked = 0, 0
    for n, v in enumerate(videos, 1):
        say(f"Reading transcripts… {n} of {len(videos)}" + (f" (YouTube is refusing; {blocked} skipped)" if blocked else ""))
        if _cached(v["id"], places) is not None:            # saved before (any project): no request
            rows = fetch_transcript(v["id"], cache, fetcher, shared=shared, others=others)
        elif blocked or asked >= MAX_NEW_TRANSCRIPTS:        # refused once (or enough asked): no more this time
            blocked += 1
            rows = []
        else:
            if asked and fetcher is None:
                time.sleep(TRANSCRIPT_PAUSE)                  # gently: a burst gets the computer blocked
            asked += 1
            try:
                rows = fetch_transcript(v["id"], cache, fetcher, shared=shared, others=others)
            except TranscriptBlocked:
                blocked, rows = 1, []
        v["rows"] = rows
        v["transcript"] = bool(rows)
    return blocked


def _pick_and_save(project_dir: Path, key: str, client, title: str, slides: list, videos: list,
                   blocked: int, info: dict, plan_usage: Optional[dict] = None) -> None:
    transcripts = {v["id"]: v.pop("rows", []) for v in videos}
    have = sum(1 for v in videos if v.get("transcript"))
    if not have and blocked:
        raise InterviewError("YouTube is refusing transcript requests from this computer right now (too many in a "
                             "short time), and none of these videos has a saved transcript. Try again in about an hour "
                             "with 📥 Read the rest.")
    with _LOCK:
        _JOBS[key]["message"] = f"Claude is picking moments from {have} transcripts…"
    got = pick_moments(client, title=title, slides=slides, videos=videos, transcripts=transcripts,
                       focus=topic_words(info.get("phrases") or []))
    cost = usage_cost(got["usage"]) + usage_cost(plan_usage or {})
    res = {**info, "blocked": blocked, "videos": videos, "moments": got["moments"], "cost": round(cost, 3),
           "made": time.time()}
    p = result_path(project_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(res, indent=1), encoding="utf-8")
    gone = info.get("left_out") or []
    with _LOCK:
        _JOBS[key] = {"state": "done", "error": "", "started": _JOBS[key]["started"],
                      "message": f"{len(got['moments'])} moments from {have} of {len(videos)} videos with transcripts."
                                 + (f" YouTube refused transcripts for {blocked} (too many requests from this computer):"
                                    " press 📥 Read the rest in about an hour for those." if blocked else "")
                                 + (f" Not offered: {len(gone)} video{'s' if len(gone) != 1 else ''} from channels that"
                                    " are neither a brand's own nor 1M+ subscribers." if gone else "")}


def _begin(project_dir: Path, message: str) -> str:
    key = str(Path(project_dir).resolve())
    with _LOCK:
        if (_JOBS.get(key) or {}).get("state") == "running":
            raise InterviewError("Already looking for interview clips.")
        _JOBS[key] = {"state": "running", "message": message, "error": "", "started": time.time()}
    return key


def _fail(key: str, e: Exception) -> None:
    with _LOCK:
        _JOBS[key] = {"state": "error", "message": "", "error": str(e)[:300],
                      "started": (_JOBS.get(key) or {}).get("started", time.time())}


def start_find(project_dir: Path, *, search: Callable, client, title: str, slides: list,
               people: Optional[list] = None, days: int = DEFAULT_DAYS,
               fetcher: Optional[Callable] = None, sources: Optional[list] = None, topic: str = "",
               channel_search: Optional[Callable] = None, source_days: int = SOURCE_DAYS,
               plan_client=None, channels: Optional[Callable] = None, brands: Optional[list] = None) -> dict:
    """Run a find in the background. `search(person, q, days)` returns
    [{id, title, channel, channel_id, published, seconds}] (newest interviews first).
    `sources` are channels (links, @handles or names): `channel_search(ref,
    phrase, days)` returns that channel's videos, the phrase's first.
    `plan_client` (Claude) turns the script into search phrases and its cited
    sources: each person is searched on the top phrase too, the top phrases on
    their own (anyone talking about them), and the sources' channels.
    `channels(videos)` looks up the videos' channels ({channel id: {title, handle,
    subs, hidden}}): only videos from a brand's own channel (`brands`, the sources)
    or a channel of MIN_SUBSCRIBERS+ are read; each search then gives its first ones."""
    people = [p for p in (DEFAULT_PEOPLE if people is None else people) if str(p).strip()][:8]
    if not people and not sources and not plan_client and not topic:
        raise InterviewError("Name at least one person or source to search.")
    key = _begin(project_dir, "Working out what to search for…")
    days = max(7, min(365, int(days or DEFAULT_DAYS)))
    # (🗓 "Last week", for the weekly episodes: the sources' own channels are searched over that week too)
    source_days = days if days <= WEEK_DAYS else max(30, min(1825, int(source_days or SOURCE_DAYS)))
    topic = re.sub(r"\s+", " ", str(topic or "")).strip()[:120]

    def say(msg):
        with _LOCK:
            _JOBS[key]["message"] = msg

    def run():
        try:
            plan = search_plan(plan_client, title, slides, topic) if (plan_client or topic) else \
                {"phrases": [], "sources": [], "usage": {}}
            phrases = plan["phrases"]
            refs, seen_ref, typed = [], set(), set()       # typed: channels given as a link or @handle in Sources
            for n, x in enumerate(list(sources or []) + list(plan["sources"])):
                r = channel_ref(x)
                if r and r["value"].lower() not in seen_ref and channel_search:
                    seen_ref.add(r["value"].lower())
                    refs.append(r)
                    if n < len(sources or []):
                        typed.add(r["label"])
            refs = refs[:8]
            if not people and not refs and not phrases:
                raise InterviewError("Name at least one person or source to search.")
            groups = []                     # each search's videos and how many it gives, in order

            def add(found, limit, **extra):
                groups.append(([{**v, **extra} for v in (found or []) if v.get("id")], limit))
            # The topic first (people on it, then anyone on it), then the sources, then people's other interviews.
            if phrases:
                for person in people:
                    say(f"Searching YouTube for {person} on {phrases[0]}…")
                    add(search(person, f"{person} {phrases[0]}", days), PER_PERSON_TOPIC, person=person, why=phrases[0])
                for ph in phrases[:TOPIC_SEARCHES]:
                    say(f"Searching YouTube for {ph}…")
                    add(search(ph, ph, days), PER_TOPIC, person="", why=ph)
            for ref in refs:
                say(f"Looking through {ref['label']}'s YouTube channel…")
                try:
                    found = channel_search(ref, phrases[0] if phrases else topic, source_days) or []
                except Exception as e:  # noqa: BLE001 - one source missing does not stop the rest
                    say(f"{ref['label']}: {str(e)[:120]}")
                    found = []
                add([{**v, "person": v.get("channel") or ref["label"]} for v in found], PER_SOURCE, source=ref["label"],
                    **({"typed": True} if ref["kind"] in ("handle", "id") and ref["label"] in typed else {}))
            for q in queries(people):
                say(f"Searching YouTube for {q['person']}…")
                add(search(q["person"], q["q"], days), PER_PERSON, person=q["person"])
            # Whose clips are offered (see MIN_SUBSCRIBERS): every channel found is looked up once, before
            # any transcript is read; each search then gives its first videos from channels that pass.
            verdict, firsts, left_out = {}, {}, []
            for g, _limit in groups:
                for v in g:
                    firsts.setdefault(v["id"], v)
            if channels is not None and firsts:
                say(f"Checking the channels of {len(firsts)} videos (a brand's own, or 1M+ subscribers)…")
                try:
                    info = channels(list(firsts.values())) or {}
                except Exception as e:  # noqa: BLE001 - without the check nothing is offered
                    raise InterviewError("Could not look up the channels on YouTube, so no clips are offered (only "
                                         "a brand's own channel or one with 1M+ subscribers is): " + str(e)[:160])
                names = list(brands or []) + [r["label"] for r in refs]
                for vid, v in firsts.items():
                    verdict[vid] = channel_verdict(v, info, names)
                    if verdict[vid]:
                        left_out.append(_left_row(v, verdict[vid]))
            videos, seen = [], set()
            for g, limit in groups:
                for v in [x for x in g if not verdict.get(x["id"])][:limit]:
                    if v["id"] not in seen:
                        seen.add(v["id"])
                        f = firsts[v["id"]]
                        videos.append({**v, **{k: f[k] for k in ("channel_id", "channel", "subs", "own") if k in f}})
            for v in videos:
                if not v.get("person"):
                    v["person"] = v.get("channel") or ""
            if not videos and left_out:
                raise InterviewError(f"YouTube found {len(firsts)} videos, but none is from a brand's own channel or a "
                                     f"channel with 1M+ subscribers (left out: {left_out_text(left_out)}). Add a "
                                     "brand's channel in Sources, or search further back.")
            if not videos:
                raise InterviewError("YouTube found no recent videos for those people, sources or topics.")
            blocked = _read_transcripts(project_dir, videos, fetcher, say)
            _pick_and_save(project_dir, key, client, title, slides, videos, blocked,
                           {"people": people, "sources": [r["label"] for r in refs], "topic": topic,
                            "phrases": phrases, "days": days, "defaults_seen": list(DEFAULT_PEOPLE),
                            **({"left_out": left_out[:80], "vetted": VETTED} if channels is not None else {})},
                           plan.get("usage"))
        except Exception as e:  # noqa: BLE001 - shown in the tab
            _fail(key, e)

    threading.Thread(target=run, name="interview-find", daemon=True).start()
    return job_status(project_dir) or {}


def start_more(project_dir: Path, *, client, title: str, slides: list, fetcher: Optional[Callable] = None,
               channels: Optional[Callable] = None, brands: Optional[list] = None) -> dict:
    """📥 Read the rest: the last search's videos whose transcripts YouTube refused
    are read now (saved ones are free), and Claude picks again from all of them.
    A search saved before the channel rule (MIN_SUBSCRIBERS) is checked first."""
    last = load_result(project_dir)
    videos = [dict(v) for v in last.get("videos") or []]
    if not videos:
        raise InterviewError("Search first.")
    key = _begin(project_dir, "Reading the rest of the transcripts…")

    def say(msg):
        with _LOCK:
            _JOBS[key]["message"] = msg

    def run():
        nonlocal videos
        try:
            info = {k: last.get(k) for k in ("people", "sources", "topic", "phrases", "days", "defaults_seen",
                                             "left_out", "vetted") if k in last}
            if channels is not None and last.get("vetted") != VETTED:
                say(f"Checking the channels of {len(videos)} videos (a brand's own, or 1M+ subscribers)…")
                try:
                    found = channels(videos) or {}
                except Exception as e:  # noqa: BLE001 - without the check nothing is offered
                    raise InterviewError("Could not look up the channels on YouTube, so no clips are offered (only "
                                         "a brand's own channel or one with 1M+ subscribers is): " + str(e)[:160])
                names = list(brands or []) + list(last.get("sources") or [])
                kept, out = [], []
                for v in videos:
                    why = channel_verdict(v, found, names)
                    (out.append(_left_row(v, why)) if why else kept.append(v))
                videos = kept
                info.update(left_out=(list(last.get("left_out") or []) + out)[:80], vetted=VETTED)
                if not videos:
                    raise InterviewError("None of the last search's videos is from a brand's own channel or a channel "
                                         f"with 1M+ subscribers (left out: {left_out_text(out)}). Search again.")
            blocked = _read_transcripts(project_dir, videos, fetcher, say)
            _pick_and_save(project_dir, key, client, title, slides, videos, blocked, info)
        except Exception as e:  # noqa: BLE001
            _fail(key, e)

    threading.Thread(target=run, name="interview-more", daemon=True).start()
    return job_status(project_dir) or {}
