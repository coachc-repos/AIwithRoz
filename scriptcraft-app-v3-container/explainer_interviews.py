"""Interview clips for the explainer: recent interviews by the people the
script is about (Elon Musk, Dario Amodei, Sam Altman, the Dwarkesh Podcast…),
with the moments that fit the script's slides.

YouTube is searched for each person's recent interviews, their transcripts are
read (with times), and Claude picks moments that back up a slide's narration:
the exact words, who says them, and where they start and end. A moment's words
are checked against the transcript at those times, so a misquote is dropped.

The search itself is passed in (the desktop app searches with the channel's
YouTube sign-in when the Google key has no YouTube access). Only the standard
library loads with the module; the transcript library and anthropic load on use.
"""
from __future__ import annotations

import difflib
import json
import re
import threading
import time
from pathlib import Path
from typing import Callable, Optional

MODEL = "claude-opus-5-5"
EFFORT = "medium"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
DEFAULT_PEOPLE = ["Elon Musk", "Dwarkesh Patel", "Dario Amodei", "Sam Altman"]
DEFAULT_DAYS = 90
PER_PERSON = 3                  # videos read per person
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
        elif re.search(r"\b(podcast|show|interview)\b", low):
            q = name
        else:
            q = f"{name} interview"
        out.append({"person": name, "q": q})
    return out


def clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def fetch_transcript(video_id: str, cache_dir: Optional[Path] = None, fetcher: Optional[Callable] = None) -> list:
    """[(start, duration, text)] of a video's English captions ([] when there
    are none or YouTube refuses). Cached on disk per video."""
    path = Path(cache_dir) / f"{video_id}.json" if cache_dir else None
    if path and path.is_file():
        try:
            return [tuple(x) for x in json.loads(path.read_text(encoding="utf-8"))]
        except Exception:
            pass
    try:
        if fetcher is not None:
            raw = fetcher(video_id)
        else:
            from youtube_transcript_api import YouTubeTranscriptApi
            raw = YouTubeTranscriptApi().fetch(video_id, languages=["en", "en-US", "en-GB"])
    except Exception:
        return []
    rows = []
    for s in raw:
        start = getattr(s, "start", None) if not isinstance(s, dict) else s.get("start")
        dur = getattr(s, "duration", None) if not isinstance(s, dict) else s.get("duration")
        text = getattr(s, "text", None) if not isinstance(s, dict) else s.get("text")
        if start is None or not text:
            continue
        rows.append((round(float(start), 2), round(float(dur or 0), 2), re.sub(r"\s+", " ", str(text)).strip()))
    if path and rows:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows), encoding="utf-8")
    return rows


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

PROMPT = """You find clips for a narrated YouTube explainer. Below are its slides (what the narration says on each) and the transcripts of recent interviews with people the video is about, with [mm:ss] times.

Pick the moments worth cutting into the video: a well-known person saying, in their own words, something that backs up, sharpens or challenges what a slide's narration says. For each moment:
- video: the video id. start and end: seconds in that video; start on the sentence that begins the thought, end after it finishes; 6 to 45 seconds.
- slide: the id of the slide it fits best.
- speaker: who is talking (the guest or host by name when the transcript makes it clear).
- quote: the exact words spoken, copied from the transcript (up to 45 words; trim filler but never change wording).
- why: one line on what it adds to that slide.

Pick 6 to 14 moments, the strongest first, at most 3 per video and 2 per slide. Only real words from these transcripts; never a claim the speaker did not make; no cut that changes what they meant."""


def pick_moments(client, *, title: str, slides: list, videos: list, transcripts: dict,
                 cancel: Optional[threading.Event] = None) -> dict:
    """Claude's moments for `videos` that have a transcript. Returns
    {"moments": [...], "usage": {...}}; each moment is checked against its transcript."""
    import anthropic
    have = [v for v in videos if transcripts.get(v["id"])]
    if not have:
        return {"moments": [], "usage": {}}
    srows = "\n".join(f'<slide id="{s["id"]}">{(s.get("spoken") or "")[:700]}</slide>' for s in slides)
    vrows = []
    for v in have:
        vrows.append(f'<video id="{v["id"]}" person="{v.get("person", "")}" channel="{v.get("channel", "")}" '
                     f'date="{v.get("published", "")[:10]}">\nTitle: {v.get("title", "")}\n'
                     f'{condensed(transcripts[v["id"]])}\n</video>')
    user = f"VIDEO: {title}\n\nSLIDES\n{srows}\n\nINTERVIEWS\n" + "\n\n".join(vrows)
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
                    "published": v.get("published", ""), "url": watch_url(vid, a)})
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


def start_find(project_dir: Path, *, search: Callable, client, title: str, slides: list,
               people: Optional[list] = None, days: int = DEFAULT_DAYS,
               fetcher: Optional[Callable] = None) -> dict:
    """Run a find in the background. `search(person, q, days)` returns
    [{id, title, channel, published, seconds}] (newest interviews first)."""
    key = str(Path(project_dir).resolve())
    with _LOCK:
        if (_JOBS.get(key) or {}).get("state") == "running":
            raise InterviewError("Already looking for interview clips.")
        _JOBS[key] = {"state": "running", "message": "Searching YouTube…", "error": "", "started": time.time()}
    people = [p for p in (people or DEFAULT_PEOPLE) if str(p).strip()][:8]
    days = max(7, min(365, int(days or DEFAULT_DAYS)))

    def say(msg):
        with _LOCK:
            _JOBS[key]["message"] = msg

    def run():
        try:
            videos, seen = [], set()
            for q in queries(people):
                say(f"Searching YouTube for {q['person']}…")
                for v in (search(q["person"], q["q"], days) or [])[:PER_PERSON]:
                    if v["id"] in seen:
                        continue
                    seen.add(v["id"])
                    videos.append({**v, "person": q["person"]})
            if not videos:
                raise InterviewError("YouTube found no recent interviews for those people.")
            cache = Path(project_dir) / "working" / "interviews" / "transcripts"
            transcripts = {}
            for n, v in enumerate(videos, 1):
                say(f"Reading transcripts… {n} of {len(videos)}")
                transcripts[v["id"]] = fetch_transcript(v["id"], cache, fetcher)
                v["transcript"] = bool(transcripts[v["id"]])
            say(f"Claude is picking moments from {sum(1 for v in videos if v['transcript'])} transcripts…")
            got = pick_moments(client, title=title, slides=slides, videos=videos, transcripts=transcripts)
            res = {"people": people, "days": days, "videos": videos, "moments": got["moments"],
                   "cost": usage_cost(got["usage"]), "made": time.time()}
            p = result_path(project_dir)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(res, indent=1), encoding="utf-8")
            with _LOCK:
                _JOBS[key] = {"state": "done", "error": "", "started": _JOBS[key]["started"],
                              "message": f"{len(got['moments'])} moments from {len(videos)} interviews."}
        except Exception as e:  # noqa: BLE001 - shown in the tab
            with _LOCK:
                _JOBS[key] = {"state": "error", "message": "", "error": str(e)[:300],
                              "started": (_JOBS.get(key) or {}).get("started", time.time())}

    threading.Thread(target=run, name="interview-find", daemon=True).start()
    return job_status(project_dir) or {}
