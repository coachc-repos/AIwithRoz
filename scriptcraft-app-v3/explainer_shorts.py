"""Shorts from a finished explainer episode.

Two or three vertical 9:16 clips: the hook, then the strongest other
moments. Captions are burned in from the episode's word timing. The last
moments of each file hold an end line that points at the full video.

Planning and cutting never upload. upload_project talks to YouTube only
when confirm is True. A Short must be vertical and under three minutes,
and the description carries #Shorts.

Moment choice uses the hook text (the Hook-and-Summary agent's "hook" /
"hook1", or the opening when that line was not spoken) and, when the
Clips tab has already run, the moments explainer_interviews.pick_moments
saved. Since 2026-12-09 the Plan button asks Claude for the moments
(pick_with_claude) and every cut is placed by where its words are in the
finished file (stretches): see the note above `stretches`.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable, Optional

import explainer_video as xv

END_HOLD = 2.5
MIN_NARRATION = 8.0
TARGET_MIN = 12.0
TARGET_MAX = 36.0
HARD_MAX = 179.0          # under 3 minutes, including the end line
COUNT_MAX = 3
STRONG_SCORE = 3          # a third Short needs a moment at least this strong
END_LINE = "Watch the full video"
HASHTAG = "#Shorts"
_ID_RE = re.compile(r"s[1-3]")
_PRIVACY = {"private", "unlisted", "public"}
_YT_ID = re.compile(r"(?:v=|/shorts/|youtu\.be/|/embed/)([A-Za-z0-9_-]{11})")
_WEAK = re.compile(r"this video covers|in this video|welcome back|hey everyone|thanks for watching", re.I)


class ShortsError(ValueError):
    pass


def layout() -> dict:
    box = xv.clip_panes().get("vertical")
    if not isinstance(box, dict) or box.get("aspect") != "9:16":
        raise ShortsError("The 9:16 layout is missing from clip_panes.")
    return box


def hook_text_of(hook) -> str:
    """Spoken hook text from a string or from the hook agent's result dict."""
    if isinstance(hook, dict):
        for key in ("hook", "hook1", "chosen", "text"):
            val = hook.get(key)
            if isinstance(val, str) and val.strip() and not val.lower().startswith("could not extract"):
                return _clean_hook(val)
        return ""
    if not isinstance(hook, str):
        return ""
    text = hook.strip()
    # A whole script is not a hook line. Only a Hook-and-Summary block, or a
    # short line the caller pasted, is matched against the narration.
    if len(text) > 800 and not re.search(r"HOOK\s+OPTION\s*1\b", text, re.I):
        return ""
    if re.search(r"HOOK\s+OPTION\s*1\b", text, re.I):
        m = re.search(
            r"HOOK\s+OPTION\s*1\b(.*?)(?:HOOK\s+OPTION\s*2\b|OPENING\s+STATEMENT\b|$)",
            text, re.I | re.S)
        body = m.group(1) if m else text
        body = re.split(r"\bANALYSIS\s*:", body, maxsplit=1, flags=re.I)[0]
        return _clean_hook(body)
    return _clean_hook(text)


def _clean_hook(text: str) -> str:
    text = re.sub(r"^\s*\([^)]*\)\s*", "", text or "")
    lines = []
    for line in text.splitlines():
        s = re.sub(r"\s+", " ", line).strip(" -\t")
        if not s or s.startswith("[") or s.startswith("(") or s.lower().startswith("analysis"):
            continue
        lines.append(s)
    return " ".join(lines)[:600]


def strength(text: str) -> int:
    """How well a spoken stretch stands alone as a Short. Higher is stronger."""
    t = text or ""
    score = 0
    if re.search(r"\d", t):
        score += 2
    if "%" in t or re.search(r"\bpercent\b", t, re.I):
        score += 2
    if "?" in t:
        score += 2
    for word in ("never", "only", "wrong", "fail", "secret", "mistake", "stop"):
        if re.search(rf"\b{word}", t, re.I):
            score += 1
    if re.search(r"\b(but|yet)\b", t, re.I):
        score += 1
    if _WEAK.search(t):
        score -= 4
    n = len(t.split())
    if 6 <= n <= 45:
        score += 1
    return score


def narration_as_interview(timeline: xv.Timeline, title: str) -> tuple:
    """This episode's word timing in the shape pick_moments checks.

    pick_moments quotes a video's transcript. Treating the explainer as
    that one video lets the same quote check drop a moment that was not
    actually said.
    """
    rows = []
    for w in timeline.words:
        try:
            start, end = float(w["start"]), float(w["end"])
        except (KeyError, TypeError, ValueError):
            continue
        text = re.sub(r"\s+", " ", str(w.get("text") or "")).strip()
        if text:
            rows.append((round(start, 2), round(max(0.0, end - start), 2), text))
    videos = [{"id": "episode", "title": title or "", "person": "", "channel": "AI with Roz", "published": ""}]
    return videos, {"episode": rows}


def rank_with_picker(client, *, title: str, slides: list, timeline: xv.Timeline,
                     pick: Optional[Callable] = None, cancel=None) -> dict:
    """Ask explainer_interviews.pick_moments which lines of this episode are worth a Short.

    Offline callers pass `pick`. The plan route does not call this, so
    planning never contacts a model.
    """
    import explainer_interviews as xi
    pick = pick or xi.pick_moments
    videos, transcripts = narration_as_interview(timeline, title)
    spoken = []
    for s in slides or []:
        sid = str(s.get("id") or "")
        if not sid:
            continue
        # Its own words first: a compiled slide's t0 / t1 are on the finished video's clock, not the narration's.
        said = str(s.get("spoken") or "")
        if not said and not s.get("insert") and s.get("t0") is not None and s.get("t1") is not None:
            said = timeline.window_text(float(s["t0"]), float(s["t1"]))
        spoken.append({"id": sid, "spoken": said or s.get("text") or ""})
    if not spoken or not transcripts["episode"]:
        return {"moments": [], "usage": {}}
    return pick(client, title=title, slides=spoken, videos=videos, transcripts=transcripts, cancel=cancel)


def _limit(timeline: xv.Timeline) -> float:
    if timeline.duration:
        return float(timeline.duration)
    if timeline.words:
        return float(timeline.words[-1]["end"])
    return 0.0


def _cover(sentences: list, anchor: float, lo: float, hi: float, limit: float) -> tuple:
    """A sentence-aligned span from `anchor` that reaches `lo` seconds, capped at `hi`."""
    if limit <= anchor:
        return round(anchor, 3), round(anchor, 3)
    if not sentences:
        return round(anchor, 3), round(min(limit, anchor + lo), 3)
    idx = 0
    for i, (s0, s1, _txt) in enumerate(sentences):
        if s1 > anchor + 0.02:
            idx = i
            break
    a = float(sentences[idx][0])
    if a < anchor - 1.5:
        a = anchor
    b = float(sentences[idx][1])
    j = idx
    while b - a < lo and j + 1 < len(sentences):
        nxt = float(sentences[j + 1][1])
        if nxt - a > hi and b - a >= lo * 0.66:
            break
        if nxt > limit + 0.05:
            break
        j += 1
        b = nxt
        if b - a >= hi:
            break
    if b - a > hi:
        b = a + hi
    b = min(b, limit, a + hi)
    if b <= a:
        b = min(limit, a + min(lo, hi))
    return round(max(0.0, a), 3), round(max(a, b), 3)


def _clusters(sentences: list, lo: float, hi: float, limit: float) -> list:
    out, i, n = [], 0, len(sentences)
    while i < n:
        a = float(sentences[i][0])
        if a >= limit - 4:
            break
        parts = [sentences[i][2]]
        b = float(sentences[i][1])
        j = i
        while j + 1 < n:
            nb = float(sentences[j + 1][1])
            if nb - a > hi and b - a >= lo:
                break
            if nb > limit + 0.05:
                break
            j += 1
            b = nb
            parts.append(sentences[j][2])
            if b - a >= lo:
                break
        if b - a > hi:
            b = a + hi
        b = min(b, limit)
        if b > a + 4 and b - a >= lo * 0.75:
            out.append((round(a, 3), round(b, 3), re.sub(r"\s+", " ", " ".join(parts)).strip()))
            i = j + 1
        else:
            i += 1
    return out


def _overlaps(a0: float, a1: float, b0: float, b1: float) -> bool:
    return a0 < b1 - 0.3 and b0 < a1 - 0.3


def _slide_for(slides: list, t0: float, t1: float) -> str:
    best, best_ov = "", 0.0
    for s in slides or []:
        try:
            a, b = float(s.get("t0")), float(s.get("t1"))
        except (TypeError, ValueError):
            continue
        ov = min(b, t1) - max(a, t0)
        if ov > best_ov:
            best, best_ov = str(s.get("id") or ""), ov
    return best


def _title(text: str) -> str:
    words = re.sub(r"\s+", " ", text or "").strip().split()
    title = " ".join(words[:8]).strip(" .,:;\"'")
    return (title[:80] or "Short")


def _compact_url(url: str) -> str:
    url = (url or "").strip()
    m = _YT_ID.search(url)
    if m:
        return "https://youtu.be/" + m.group(1)
    if len(url) <= 42:
        return url
    return ""


def burn_end(full_url: str) -> str:
    line = END_LINE
    short = _compact_url(full_url)
    if short:
        return line + "\n" + short
    return line


def caption_cues(words: list, t0: float, t1: float, *, max_words: int = 5, max_chars: int = 28) -> list:
    """Burned-in caption lines for [t0, t1), times relative to t0."""
    picked = []
    for w in words or []:
        try:
            start = float(w["start"])
        except (KeyError, TypeError, ValueError):
            continue
        if t0 - 0.01 <= start < t1:
            text = re.sub(r"\s+", " ", str(w.get("text") or "")).strip()
            if text:
                picked.append((start, float(w.get("end") or start), text))
    cues, cur = [], []
    def flush():
        if not cur:
            return
        cues.append({
            "start": round(cur[0][0] - t0, 3),
            "end": round(cur[-1][1] - t0, 3),
            "text": " ".join(x[2] for x in cur),
        })
        cur.clear()
    for start, end, text in picked:
        trial = (" ".join(x[2] for x in cur) + " " + text).strip()
        if cur and (len(cur) >= max_words or len(trial) > max_chars):
            flush()
        cur.append((start, end, text))
    flush()
    for cue in cues:
        if cue["end"] <= cue["start"]:
            cue["end"] = round(cue["start"] + 0.2, 3)
    return cues


# ---- Where the narration is in the finished file (user, 2026-12-09: "the shorts cuts are not good ... words
# are being cut off, they are not top cuts and having it cut where there are video clips doesn't make sense").
# The cuts were chosen on the narration's clock and cut from the finished file at those same seconds. The
# file also holds the intro and the video slides (the narration waits for each) and leaves the hidden scenes
# out, so every Short after the first of those was cut seconds away from its words. A stretch is a run of
# narration the file plays in one piece: {"n0", "n1": narration seconds, "f0": where n0 is in the file}.
# A Short lies inside one stretch, so it never runs across a video slide, the intro or a hidden scene.
EDGE_LEAD = 0.12          # the cut starts this long before its first word (never inside the word before)
EDGE_TAIL = 0.30          # and ends this long after its last word (never inside the next one)
PICK_MIN, PICK_MAX = 12.0, 55.0


def stretches(compiled: Optional[dict], hidden: Optional[list] = None) -> list:
    """The narration stretches of the finished file, in order. `hidden`: the hidden stretches [(from, to)] on
    the video's clock that the file leaves out."""
    clock = (compiled or {}).get("clock") or {}
    first = float((compiled or {}).get("start") or 0)
    last = float((compiled or {}).get("end") or 0) or 1e9
    cuts = sorted((float(a), float(b)) for a, b in hidden or [])
    base = xv.out_time(cuts, first)
    out = []
    for piece in clock.get("pieces") or []:
        if piece.get("kind") != "narr":
            continue
        n0, n1, w0 = float(piece["narr0"]), float(piece["narr1"]), float(piece["wall0"])
        spans, pos = [], max(w0, first)
        end = min(w0 + (n1 - n0), last)
        for h0, h1 in cuts:
            if h1 <= pos or h0 >= end:
                continue
            if h0 > pos:
                spans.append((pos, h0))
            pos = max(pos, h1)
        if end > pos:
            spans.append((pos, end))
        for a, b in spans:
            if b - a < 1.0:
                continue
            out.append({"n0": round(n0 + a - w0, 3), "n1": round(n0 + b - w0, 3),
                        "f0": round(xv.out_time(cuts, a) - base, 3)})
    return out


def _stretch_of(parts: Optional[list], a: float, b: float) -> Optional[dict]:
    for st in parts or []:
        if a >= st["n0"] - 0.05 and b <= st["n1"] + 0.05:
            return st
    return None


def _edges(words: list, a: float, b: float, st: Optional[dict]) -> tuple:
    """The cut's edges around its words [a, b]: a little room before the first and after the last, never into
    a neighbouring word and never out of the stretch."""
    prev_end, next_start = None, None
    for w in words or []:
        try:
            ws, we = float(w["start"]), float(w["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if we <= a + 0.01:
            prev_end = we if prev_end is None else max(prev_end, we)
        if ws >= b - 0.01 and next_start is None:
            next_start = ws
    a2 = a - EDGE_LEAD
    if prev_end is not None:
        a2 = max(a2, min(a, prev_end + 0.03))
    b2 = b + EDGE_TAIL
    if next_start is not None:
        b2 = min(b2, max(b, next_start - 0.03))
    if st:
        a2, b2 = max(a2, st["n0"]), min(b2, st["n1"])
    return round(max(0.0, min(a2, a)), 3), round(max(b2, b), 3)


PICK_MODEL = "claude-opus-5-5"
PICK_PROMPT = """You pick the moments of a narrated YouTube explainer that work best as YouTube Shorts.

You get the video's title and its narration as numbered sentences, in groups. A Short is a run of whole,
consecutive sentences from ONE group (the picture between groups is something else, so a run never crosses
a group). Pick the 4 best runs, strongest first.

A strong Short:
- makes sense to a viewer who has seen nothing else: it does not open on "and", "but", "so", "that", "this",
  "it" or "they" pointing at something said earlier, and it does not need a name or a term defined before it;
- opens on its most gripping sentence: a surprising fact, a number, a named company or person, a clear claim;
- finishes its thought: the last sentence lands the point and does not set up the next topic;
- is 15 to 45 seconds long (the seconds are given with each sentence);
- is not the video's opening lines (those are already a Short), a recap, a list of what is coming, a
  subscribe request or a sign-off.

For each run give the first and the last sentence number, a title of at most 8 words for the Short, and one
plain sentence on why it works."""
PICK_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["picks"], "properties": {"picks": {
    "type": "array", "items": {"type": "object", "additionalProperties": False,
                               "required": ["first", "last", "title", "why"],
                               "properties": {"first": {"type": "integer"}, "last": {"type": "integer"},
                                              "title": {"type": "string"}, "why": {"type": "string"}}}}}}


def pick_rows(timeline: xv.Timeline, parts: Optional[list]) -> list:
    """The narration's sentences as the picker sees them: [{"n", "group", "a", "b", "text"}], only those the
    finished file plays whole (inside one stretch)."""
    rows = []
    for s0, s1, text in timeline.sentences():
        st = _stretch_of(parts, float(s0), float(s1)) if parts else {"n0": 0.0}
        if st is None:
            continue
        group = parts.index(st) + 1 if parts else 1
        rows.append({"n": len(rows) + 1, "group": group, "a": float(s0), "b": float(s1), "text": text})
    return rows


def pick_with_claude(client, *, title: str, rows: list, cancel=None) -> dict:
    """Claude's best runs of sentences: {"picks": [{"a", "b", "title", "why"}], "usage": {...}}, strongest
    first; each checked (one group, whole sentences, a sensible length)."""
    if not rows:
        return {"picks": [], "usage": {}}
    lines, group = [], None
    for r in rows:
        if r["group"] != group:
            group = r["group"]
            lines.append(f"\nGROUP {group}")
        lines.append(f'{r["n"]}. [{r["a"]:.0f}s, {r["b"] - r["a"]:.0f}s] {r["text"]}')
    user = f"TITLE: {title}\n" + "\n".join(lines)
    msg = client.messages.create(model=PICK_MODEL, max_tokens=8000, system=PICK_PROMPT,
                                 messages=[{"role": "user", "content": user}], thinking={"type": "adaptive"},
                                 output_config={"effort": "medium",
                                                "format": {"type": "json_schema", "schema": PICK_SCHEMA}})
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    import json
    try:
        raw = json.loads(text).get("picks") or []
    except ValueError:
        raise ShortsError("Claude's list of Shorts was not readable. Try again.")
    by_n = {r["n"]: r for r in rows}
    picks = []
    for x in raw:
        try:
            fa, la = by_n[int(x["first"])], by_n[int(x["last"])]
        except (KeyError, TypeError, ValueError):
            continue
        if la["n"] < fa["n"] or fa["group"] != la["group"]:
            continue
        a, b = fa["a"], la["b"]
        while b - a > PICK_MAX and la["n"] > fa["n"]:          # too long: whole sentences come off the end
            la = by_n[la["n"] - 1]
            b = la["b"]
        if not (PICK_MIN * 0.66 <= b - a <= PICK_MAX + 5):
            continue
        said = " ".join(by_n[n]["text"] for n in range(fa["n"], la["n"] + 1))
        picks.append({"a": a, "b": b, "text": said, "title": re.sub(r"\s+", " ", str(x.get("title") or "")).strip()[:80],
                      "why": re.sub(r"\s+", " ", str(x.get("why") or "")).strip()[:200]})
    u = msg.usage
    return {"picks": picks, "usage": {k: int(getattr(u, k, 0) or 0) for k in ("input_tokens", "output_tokens")}}


def _moment_boosts(moments: list) -> tuple:
    """slide id -> (boost, why). pick_moments returns the strongest first."""
    boost, why = {}, {}
    for i, m in enumerate(moments or []):
        if not isinstance(m, dict):
            continue
        sid = str(m.get("slide") or "")
        if not sid or sid in boost:
            continue
        boost[sid] = max(1, 12 - i)
        if m.get("why"):
            why[sid] = str(m.get("why"))[:200]
    return boost, why


def choose_cuts(timeline: xv.Timeline, slides: Optional[list] = None, *,
                hook=None, moments: Optional[list] = None, full_url: str = "",
                parts: Optional[list] = None, picks: Optional[list] = None) -> dict:
    """Two or three cuts. The first is the hook. Later ones are the strongest
    non-overlapping stretches. A third cut is kept only when it is actually
    strong, or when pick_moments already chose that slide."""
    slides = list(slides or [])
    limit = _limit(timeline)
    if not timeline.words or limit < 3:
        return {"cuts": [], "note": "This episode has no word timing yet."}
    sentences = timeline.sentences()
    if parts:
        # (only the sentences the finished file plays whole; the hook stays inside the stretch it starts in)
        sentences = [x for x in sentences if _stretch_of(parts, float(x[0]), float(x[1]))]
        if not sentences:
            return {"cuts": [], "note": "The finished video has no whole sentence of the narration to cut."}
    hook_text = hook_text_of(hook)
    matched = False
    anchor = 0.0
    if hook_text:
        phrase = " ".join(hook_text.split()[:12])
        hit = timeline.find(phrase, floor=0.0, limit=min(limit, 90.0))
        if hit and hit[0] <= 20:
            anchor = float(hit[0])
            matched = True
    if parts:
        st0 = next((st for st in parts if st["n1"] > anchor + 1.0), parts[0])
        anchor = max(anchor, st0["n0"])
        own = [x for x in sentences if _stretch_of([st0], float(x[0]), float(x[1]))]
        hook_a, hook_b = _cover(own, anchor, TARGET_MIN, TARGET_MAX, min(limit, st0["n1"]))
        ends = [float(x[1]) for x in own if float(x[1]) <= hook_b + 0.02 and float(x[1]) > hook_a]
        if ends:
            hook_b = max(ends)                       # (a whole sentence, never the middle of one)
    else:
        hook_a, hook_b = _cover(sentences, anchor, TARGET_MIN, TARGET_MAX, limit)
        if hook_b - hook_a < MIN_NARRATION and limit - hook_a >= MIN_NARRATION:
            hook_b = min(limit, hook_a + TARGET_MIN)
        hook_b = min(hook_b, hook_a + TARGET_MAX, limit)
    boost, why = _moment_boosts(moments or [])
    hook_slide = _slide_for(slides, hook_a, hook_b)
    hook_txt = timeline.window_text(hook_a, hook_b)
    cuts = [_pack("hook", hook_a, hook_b, hook_txt, hook_slide, timeline,
                  why="Hook" + (" matched the hook line." if matched else " from the opening."),
                  full_url=full_url, parts=parts)]
    hook_note = ""
    if parts and hook_b - hook_a < MIN_NARRATION:
        # A video slide or the intro comes in before the opening has said enough to stand alone: no hook
        # Short (it would be a few seconds long); a strong moment takes its place.
        cuts, hook_a, hook_b = [], -1.0, -1.0
        hook_note = " The opening runs into a video clip after a few seconds, so there is no hook Short."
    candidates = []
    # Claude's picks first, in its order (the strongest first); the word count only fills what is left.
    for k, pk in enumerate(picks or []):
        a, b = float(pk["a"]), float(pk["b"])
        if _overlaps(a, b, hook_a, hook_b) or (parts and not _stretch_of(parts, a, b)):
            continue
        candidates.append({"start": a, "end": b, "text": pk.get("text") or timeline.window_text(a, b),
                           "slide": _slide_for(slides, a, b), "score": 1000 - k, "boost": 1,
                           "why": pk.get("why") or "Picked as a strong moment.", "title": pk.get("title") or "",
                           "long": True})
    clusters = []
    if parts:
        for st in parts:
            own = [x for x in sentences if _stretch_of([st], float(x[0]), float(x[1]))]
            clusters += [c for c in _clusters(own, TARGET_MIN, TARGET_MAX, st["n1"])
                         if any(abs(float(x[1]) - c[1]) < 0.02 for x in own)]      # (ends on a sentence's end)
    else:
        clusters = _clusters(sentences, TARGET_MIN, TARGET_MAX, limit)
    for a, b, text in clusters:
        if _overlaps(a, b, hook_a, hook_b):
            continue
        if b - a < MIN_NARRATION * 0.75:
            continue
        sid = _slide_for(slides, a, b)
        extra = boost.get(sid, 0)
        candidates.append({
            "start": a, "end": b, "text": text, "slide": sid,
            "score": strength(text) + extra, "boost": extra,
            "why": why.get(sid) or "Strongest moment.",
        })
    candidates.sort(key=lambda c: (-c["score"], c["start"]))
    chosen = []
    for c in candidates:
        if any(_overlaps(c["start"], c["end"], x["start"], x["end"]) for x in chosen):
            continue
        if any(_overlaps(c["start"], c["end"], x["start"], x["end"]) for x in cuts):
            continue
        if not chosen:
            chosen.append(c)
            continue
        if len(chosen) >= COUNT_MAX - len(cuts):
            break
        if c["score"] >= STRONG_SCORE or c["boost"] > 0:
            chosen.append(c)
    for c in chosen:
        cuts.append(_pack("moment", c["start"], c["end"], c["text"], c["slide"], timeline,
                          why=c["why"], full_url=full_url, parts=parts, title=c.get("title") or "",
                          cap=PICK_MAX + 5 if c.get("long") else TARGET_MAX))
    cuts.sort(key=lambda c: (c["start"], c["end"]))
    for i, c in enumerate(cuts, start=1):
        c["id"] = f"s{i}"
    note = _note(cuts, matched, bool(hook_text)) if not hook_note else \
        (f"{len(cuts)} Short(s) from the strongest moments." + hook_note)
    return {"cuts": cuts, "note": note}


def _pack(role, a, b, text, slide, timeline, *, why, full_url, parts=None, title="", cap=TARGET_MAX) -> dict:
    a, b = round(float(a), 3), round(float(b), 3)
    if b - a > cap:
        b = round(a + cap, 3)
    hold = END_HOLD
    if (b - a) + hold >= HARD_MAX:
        b = round(a + HARD_MAX - hold - 0.05, 3)
    shift = 0.0
    if parts:
        # The words are [a, b] on the narration's clock; the cut is taken from the finished file, where this
        # stretch of the narration sits `shift` seconds later (or earlier), with a little room round the words.
        st = _stretch_of(parts, a, b)
        words0, words1 = a, b
        a, b = _edges(timeline.words, a, b, st)
        shift = (st["f0"] - st["n0"]) if st else 0.0
        seconds = round(b - a + hold, 3)
        cues = caption_cues(timeline.words, words0, words1)
        for cue in cues:
            cue["start"] = round(cue["start"] + words0 - a, 3)
            cue["end"] = round(cue["end"] + words0 - a, 3)
        hold_at = round(max(0.0, seconds - hold), 3)
        for cue in cues:
            cue["end"] = min(cue["end"], hold_at)
            if cue["end"] <= cue["start"]:
                cue["end"] = round(min(hold_at, cue["start"] + 0.15), 3)
        return {
            "role": role, "start": round(a + shift, 3), "end": round(b + shift, 3), "seconds": seconds, "hold": hold,
            "narr": [a, b], "title": title or _title(text), "text": text[:500], "slide": slide or "",
            "why": why, "end_line": END_LINE, "end_url": (full_url or "").strip(),
            "burn": burn_end(full_url), "cues": cues,
        }
    seconds = round(b - a + hold, 3)
    cues = caption_cues(timeline.words, a, b)
    hold_at = round(max(0.0, seconds - hold), 3)
    for cue in cues:
        if cue["end"] > hold_at:
            cue["end"] = hold_at
        if cue["end"] <= cue["start"]:
            cue["end"] = round(min(hold_at, cue["start"] + 0.15), 3)
    return {
        "role": role, "start": a, "end": b, "seconds": seconds, "hold": hold,
        "title": _title(text), "text": text[:500], "slide": slide or "",
        "why": why, "end_line": END_LINE, "end_url": (full_url or "").strip(),
        "burn": burn_end(full_url), "cues": cues,
    }


def _note(cuts: list, matched: bool, had_hook: bool) -> str:
    if not cuts:
        return "No Short fits this episode."
    if len(cuts) == 1:
        base = "Only one Short fits this episode."
    elif len(cuts) == 2:
        base = "Two Shorts: the hook and the strongest other moment."
    else:
        base = "Three Shorts: the hook and two strong moments."
    if had_hook and not matched:
        base += " The saved hook line was not in the narration, so the opening is used."
    return base


def ass_time(t: float) -> str:
    cs = int(round(max(0.0, t) * 100))
    s, cs = divmod(cs, 100)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def ass_escape(text: str) -> str:
    return (str(text or "").replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")
            .replace("\r", "").replace("\n", r"\N"))


def ass_document(cut: dict, box: Optional[dict] = None) -> str:
    """ASS captions for one Short. PlayRes is the 9:16 canvas."""
    box = box or layout()
    w, h = box["canvas"]
    cap = box["caption"]
    end = box["end_line"]
    cap_margin = max(0, int(h - (cap[1] + cap[3])))
    end_margin = max(0, int(h - (end[1] + end[3])))
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Caption,DejaVu Sans,64,&H00FFFFFF,&H000000FF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4,0,2,72,72,248,1",
        "Style: End,DejaVu Sans,52,&H00FFFFFF,&H000000FF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4,0,2,72,72,56,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for cue in cut.get("cues") or []:
        lines.append(
            f"Dialogue: 0,{ass_time(cue['start'])},{ass_time(cue['end'])},Caption,,0,0,{cap_margin},,{ass_escape(cue['text'])}")
    hold = float(cut.get("hold") or END_HOLD)
    start = max(0.0, float(cut.get("seconds") or 0) - hold)
    lines.append(
        f"Dialogue: 0,{ass_time(start)},{ass_time(cut.get('seconds') or start + hold)},End,,0,0,{end_margin},,"
        f"{ass_escape(cut.get('burn') or END_LINE)}")
    return "\n".join(lines) + "\n"


def _filter_path(path: Path) -> str:
    s = path.resolve().as_posix().replace("\\", r"\\").replace(":", r"\:").replace("'", r"\'")
    return "ass=filename='%s'" % s


def build_cut_cmd(src: Path, dst: Path, cut: dict, ass_path: Path, box: Optional[dict] = None,
                  *, has_audio: bool = True) -> list:
    """ffmpeg command: the episode range, padded to 9:16, captions burned in, end line held."""
    box = box or layout()
    w, h = box["canvas"]
    _x, src_y, src_w, src_h = box["source"]
    span = max(0.1, float(cut["end"]) - float(cut["start"]))
    hold = float(cut.get("hold") or END_HOLD)
    total = span + hold
    if total >= 180:
        raise ShortsError("A Short must be under 3 minutes.")
    video = (
        f"[0:v]scale={src_w}:{src_h}:force_original_aspect_ratio=decrease,"
        f"pad={src_w}:{src_h}:(ow-iw)/2:(oh-ih)/2:black,"
        f"pad={w}:{h}:0:{src_y}:black,"
        f"tpad=stop_mode=clone:stop_duration={hold:.3f},"
        f"{_filter_path(ass_path)}[v]"
    )
    cmd = ["ffmpeg", "-y", "-ss", f"{float(cut['start']):.3f}", "-t", f"{span:.3f}",
           "-i", str(src), "-filter_complex", video]
    if has_audio:
        cmd[-1] = video + f";[0:a]apad=pad_dur={hold:.3f}[a]"
        cmd += ["-map", "[v]", "-map", "[a]", "-c:a", "aac", "-b:a", "128k"]
    else:
        cmd += ["-map", "[v]"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", "-t", f"{total:.3f}", str(dst)]
    return cmd


_ASS_FILTER: Optional[bool] = None


def ffmpeg_has_ass() -> bool:
    """Whether this ffmpeg has the libass `ass` filter. Homebrew's ffmpeg 9 on the
    user's Mac does not (2026-12-01), and that Mac is where explainers render."""
    global _ASS_FILTER
    if _ASS_FILTER is None:
        import subprocess
        try:
            out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True,
                                 timeout=20).stdout
            _ASS_FILTER = bool(re.search(r"^\s*\S*\s+ass\s", out, re.M))
        except Exception:
            _ASS_FILTER = False
    return _ASS_FILTER


_CAPTION_FONTS = ("/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                  "/Library/Fonts/Arial Bold.ttf")


def _caption_font(size: int):
    from PIL import ImageFont
    for f in _CAPTION_FONTS:
        if Path(f).is_file():
            return ImageFont.truetype(f, size)
    here = Path(__file__).resolve().parent / "static" / "explainer" / "fonts" / "Kalam-Bold.ttf"
    return ImageFont.truetype(str(here), size) if here.is_file() else ImageFont.load_default()


def _caption_png(path: Path, text: str, size: int, bottom_margin: int, box: dict) -> None:
    """One caption as a transparent 9:16 image: bold white words with a black
    outline, bottom-centred like the ASS style (72 px side margins)."""
    from PIL import Image, ImageDraw
    w, h = box["canvas"]
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if text:
        d = ImageDraw.Draw(im)
        font = _caption_font(size)
        lines = []
        for para in str(text).split("\n"):
            cur = ""
            for word in para.split():
                trial = (cur + " " + word).strip()
                if d.textlength(trial, font=font) <= w - 144 or not cur:
                    cur = trial
                else:
                    lines.append(cur)
                    cur = word
            lines.append(cur)
        step = int(size * 1.2)
        y = h - bottom_margin - step * len(lines)
        for ln in lines:
            x = (w - d.textlength(ln, font=font)) / 2
            d.text((x, y), ln, font=font, fill=(255, 255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
            y += step
    im.save(path)


def caption_track(cut: dict, folder: Path, box: Optional[dict] = None) -> Path:
    """Without libass: the captions and the end line as transparent images and an
    ffmpeg concat list that shows each for its time (a blank image between)."""
    box = box or layout()
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    w, h = box["canvas"]
    cap, end = box["caption"], box["end_line"]
    cap_margin = max(0, int(h - (cap[1] + cap[3])))           # as ass_document's MarginV
    end_margin = max(0, int(h - (end[1] + end[3])))
    hold = float(cut.get("hold") or END_HOLD)
    total = float(cut.get("seconds") or 0)
    events = [(float(c["start"]), float(c["end"]), c["text"], 64, cap_margin) for c in cut.get("cues") or []]
    events.append((max(0.0, total - hold), total, cut.get("burn") or END_LINE, 52, end_margin))
    blank = folder / "blank.png"
    _caption_png(blank, "", 64, 0, box)
    rows, t = [], 0.0
    for i, (a, b, text, size, margin) in enumerate(sorted(events)):
        if a > t + 0.01:
            rows += [f"file '{blank.name}'", f"duration {a - t:.3f}"]
        png = folder / f"cap{i:03d}.png"
        _caption_png(png, text, size, margin, box)
        rows += [f"file '{png.name}'", f"duration {max(0.04, b - max(a, t)):.3f}"]
        t = max(t, b)
    rows += [f"file '{blank.name}'", "duration 0.040", f"file '{blank.name}'"]
    lst = folder / "captions.txt"
    lst.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return lst


def _overlay_cmd(cmd: list, track: Path) -> list:
    """build_cut_cmd's command with the caption images laid over the picture
    (the overlay filter every ffmpeg has) in place of the `ass` filter."""
    out = list(cmd)
    i = out.index("-filter_complex")
    graph = re.sub(r",ass=filename='(?:[^'\\]|\\.)*'\[v\]", "[base];[1:v]format=rgba[cap];"
                   "[base][cap]overlay=0:0:eof_action=pass:format=auto[v]", out[i + 1])
    out[i + 1] = graph
    src_at = out.index("-i") + 2
    out[src_at:src_at] = ["-f", "concat", "-safe", "0", "-i", str(track)]
    return out


def render_cut(src: Path, dst: Path, cut: dict, *, run: Optional[Callable] = None,
               has_audio: Optional[bool] = None) -> dict:
    """Write one Short. `run` receives the ffmpeg command (tests). The real
    runner never uploads."""
    box = layout()
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    ass_path = dst.with_suffix(".ass")
    ass_path.write_text(ass_document(cut, box), encoding="utf-8")
    if has_audio is None:
        info = xv.probe_video(src)
        has_audio = bool(info and info.get("audio"))
    cmd = build_cut_cmd(Path(src), dst, cut, ass_path, box, has_audio=has_audio)
    if run is None and not ffmpeg_has_ass():
        cmd = _overlay_cmd(cmd, caption_track(cut, dst.with_suffix(""), box))
    if run is None:
        import subprocess
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "ffmpeg failed").strip().splitlines()
            raise ShortsError(tail[-1][:400] if tail else "ffmpeg failed")
    else:
        run(cmd)
    w, h = box["canvas"]
    return {"id": cut.get("id"), "path": str(dst), "ass": str(ass_path),
            "seconds": cut.get("seconds"), "width": w, "height": h}


def episode_source(project) -> str:
    """Newest full-episode render (review cut or 4K final), relative to the project."""
    best, best_t = "", -1
    for rec in project.data.get("renders") or []:
        if not isinstance(rec, dict) or rec.get("kind") not in ("review", "final"):
            continue
        created = float(rec.get("created") or 0)
        for f in rec.get("files") or []:
            if not isinstance(f, dict) or f.get("kind") not in ("review", "final"):
                continue
            rel = str(f.get("path") or "")
            if rel and (project.dir / rel).is_file() and created >= best_t:
                best, best_t = rel, created
    return best


def _saved_moments(project_dir: Path) -> list:
    try:
        import explainer_interviews as xi
        # (a moment that is not offered in the Clips tab, someone else speaking, is not offered for a Short either)
        res = xi.recheck(xi.load_result(project_dir) or {}) or {}
        return [m for m in res.get("moments") or [] if not m.get("left_out")]
    except Exception:
        return []


def _hook_file(project_dir: Path) -> str:
    path = Path(project_dir) / "hook.txt"
    if path.is_file():
        try:
            return path.read_text(encoding="utf-8")[:4000]
        except OSError:
            return ""
    return ""


def _render_hidden(project, source: str) -> Optional[list]:
    """The hidden stretches the finished file `source` was rendered without, or None when its record does
    not say (a file from before 2026-12-09)."""
    for rec in project.data.get("renders") or []:
        if isinstance(rec, dict) and any(isinstance(f, dict) and f.get("path") == source for f in rec.get("files") or []):
            if isinstance(rec.get("hidden"), list):
                return [(float(a), float(b)) for a, b in rec["hidden"]]
    return None


def plan_project(project, *, hook=None, full_url: str = "", moments: Optional[list] = None,
                 client=None, pick: Optional[Callable] = None, picker: Optional[Callable] = None) -> dict:
    """Choose the cuts and save them. Does not render and does not upload.

    `client` is optional. When it is passed, rank_with_picker asks
    pick_moments. The API plan action leaves it empty.
    """
    timeline = project.timeline()
    slides = []
    if project.data.get("current"):
        slides = (project.compile().get("slides") or [])
    if moments is None:
        moments = _saved_moments(project.dir)
    ranked_note = ""
    if client is not None:
        ranked = rank_with_picker(client, title=project.data.get("title") or "", slides=slides,
                                  timeline=timeline, pick=pick)
        fresh = list(ranked.get("moments") or [])
        seen = {str(m.get("slide") or "") for m in fresh}
        moments = fresh + [m for m in moments if str(m.get("slide") or "") not in seen]
        ranked_note = " Moments ranked with the interview picker."
    hook_text = hook_text_of(hook) or hook_text_of(project.data.get("hook")) or hook_text_of(_hook_file(project.dir))
    url = (full_url or project.data.get("youtube_url") or project.data.get("full_video_url") or "").strip()
    source = episode_source(project)
    # Where the narration is in the finished file: its video slides, intro and hidden scenes (those the file
    # was rendered with; a file from before that was recorded is read with the scenes hidden now).
    parts = None
    if project.data.get("current"):
        compiled = project.compile()
        cut = _render_hidden(project, source)
        if cut is None:
            cut = xv.hidden_ranges(compiled, xv.hidden_slides_of(project.data))
        parts = stretches(compiled, cut) or None
    picks, pick_note = [], ""
    if picker is not None and parts:
        try:
            got = picker(title=project.data.get("title") or "", rows=pick_rows(timeline, parts))
            picks = list(got.get("picks") or [])
            pick_note = " Moments picked by Claude." if picks else ""
        except ShortsError as e:
            pick_note = f" Claude's pick failed ({e}); the strongest lines by wording are used."
        except Exception as e:  # noqa: BLE001 - the plan still comes out, by wording
            pick_note = f" Claude's pick failed ({str(e)[:120]}); the strongest lines by wording are used."
    chosen = choose_cuts(timeline, slides, hook=hook_text, moments=moments, full_url=url, parts=parts, picks=picks)
    note = (chosen.get("note") or "") + ranked_note + pick_note
    if not source:
        note = (note + " " if note else "") + "No review cut or 4K final yet, so these can be planned but not cut."
    with project.lock:
        shorts = dict(project.data.get("shorts") or {})
        shorts["plan"] = chosen["cuts"]
        shorts["source"] = source
        shorts["full_url"] = url
        shorts["note"] = note.strip()
        project.data["shorts"] = shorts
        project.save()
    return {"cuts": chosen["cuts"], "note": note.strip(), "source": source, "full_url": url}


def cut_project(project, *, ids: Optional[list] = None, cancel=None, status: Optional[Callable] = None,
                run: Optional[Callable] = None) -> dict:
    """Render the planned Shorts. Never uploads."""
    raw = project.data.get("shorts") or {}
    plan = [c for c in (raw.get("plan") or []) if isinstance(c, dict)]
    if not plan:
        raise ShortsError("Plan the Shorts first.")
    want = None
    if ids:
        want = []
        for i in ids:
            if not _ID_RE.fullmatch(str(i or "")):
                raise ShortsError("Unknown Short.")
            want.append(str(i))
    src_rel = str(raw.get("source") or "") or episode_source(project)
    if not src_rel:
        raise ShortsError("Render a 1080p review cut or the 4K final first.")
    src = project.dir / src_rel
    if not src.is_file():
        raise ShortsError("The finished episode file is missing. Render it again, then cut.")
    todo = [c for c in plan if want is None or c.get("id") in want]
    if want is not None and len(todo) != len(set(want)):
        raise ShortsError("That Short is not in the plan.")
    kept = [f for f in (raw.get("files") or []) if isinstance(f, dict) and (want is None or f.get("id") not in want)]
    # Cutting every Short replaces the whole file list. Cutting one keeps the others.
    if want is None:
        kept = []
    made = []
    for i, cut in enumerate(todo):
        if cancel is not None and cancel.is_set():
            raise xv.Cancelled()
        if status:
            status("shorts", f"Cutting Short {i + 1} of {len(todo)}", i / max(1, len(todo)))
        dst = project.dir / "shorts" / f"{cut['id']}.mp4"
        info = render_cut(src, dst, cut, run=run)
        rec = {"id": cut["id"], "path": f"shorts/{cut['id']}.mp4", "seconds": info["seconds"],
               "width": info["width"], "height": info["height"]}
        kept = [f for f in kept if f.get("id") != cut["id"]]
        kept.append(rec)
        made.append(rec)
    with project.lock:
        shorts = dict(project.data.get("shorts") or {})
        shorts["files"] = kept
        shorts["source"] = src_rel
        project.data["shorts"] = shorts
        project.save()
    return {"message": f"Cut {len(made)} Short(s). Nothing was uploaded.", "files": made}


def describe_upload(cut: dict, *, episode_title: str = "", full_url: str = "", privacy: str = "private") -> dict:
    """Title, description and privacy for one Short. Description includes #Shorts
    and the full-video link. Default privacy is private."""
    title = _title(cut.get("title") or cut.get("text") or "Short")
    if len(title) > 100:
        title = title[:100].rstrip()
    privacy = privacy if privacy in _PRIVACY else "private"
    url = (full_url or cut.get("end_url") or "").strip()
    ep = re.sub(r"\s+", " ", episode_title or "the full episode").strip()[:140]
    lines = [cut.get("end_line") or END_LINE, "", f"From: {ep}"]
    if url:
        lines.append(url)
    lines += ["", HASHTAG]
    return {
        "title": title,
        "description": "\n".join(lines)[:5000],
        "tags": ["Shorts", "AI with Roz"],
        "hashtags": ["Shorts"],
        "privacy_status": privacy,
        "contains_synthetic_media": True,
        "made_for_kids": False,
    }


def upload_blockers(spec: dict, facts: dict) -> list:
    """Why this file must not be uploaded. Empty means it is a vertical Short under 3 minutes."""
    problems = []
    if not facts.get("exists"):
        return ["Cut the Short before uploading it."]
    if not facts.get("probed"):
        problems.append("The Short could not be read. Cut it again before uploading.")
    try:
        w, h = int(facts.get("width") or 0), int(facts.get("height") or 0)
        secs = float(facts.get("seconds") or 0)
    except (TypeError, ValueError):
        w = h = 0
        secs = 0.0
    if h <= w or w < 2:
        problems.append("A Short must be vertical (9:16).")
    elif not 1.7 <= (h / w) <= 1.85:
        problems.append("A Short must be 9:16.")
    if not 0.5 < secs < 180:
        problems.append("A Short must be under 3 minutes.")
    blob = (spec.get("title") or "") + "\n" + (spec.get("description") or "")
    if HASHTAG.lower() not in blob.lower():
        problems.append("The description must include #Shorts.")
    if spec.get("privacy_status") not in _PRIVACY:
        problems.append("Privacy must be private, unlisted, or public.")
    return problems


def file_facts(path: Path, recorded: dict, probe: Optional[Callable] = None) -> dict:
    info = None
    if path.is_file():
        info = probe(path) if probe else xv.probe_video(path)
    facts = {"exists": path.is_file(), "probed": bool(info)}
    if info:
        facts.update(width=info.get("w") or info.get("width"), height=info.get("h") or info.get("height"),
                     seconds=info.get("seconds"))
    else:
        facts.update(width=recorded.get("width") or 0, height=recorded.get("height") or 0,
                     seconds=recorded.get("seconds") or 0)
    return facts


def upload_project(project, cut_id: str, *, confirm=False, privacy: str = "private",
                   upload: Optional[Callable] = None, probe: Optional[Callable] = None) -> dict:
    """Upload one cut Short. Refuses unless confirm is True. Plan and cut never call this."""
    if confirm is not True:
        raise ShortsError("Upload stays off until you confirm it.")
    if not _ID_RE.fullmatch(str(cut_id or "")):
        raise ShortsError("Unknown Short.")
    raw = project.data.get("shorts") or {}
    rec = next((f for f in (raw.get("files") or []) if isinstance(f, dict) and f.get("id") == cut_id), None)
    plan = next((c for c in (raw.get("plan") or []) if isinstance(c, dict) and c.get("id") == cut_id), None)
    if not rec or not plan:
        raise ShortsError("Cut that Short before uploading it.")
    rel = str(rec.get("path") or "")
    path = (project.dir / rel).resolve()
    root = project.dir.resolve()
    if root not in path.parents or not rel.startswith("shorts/"):
        raise ShortsError("That Short file is missing.")
    spec = describe_upload(plan, episode_title=project.data.get("title") or "",
                           full_url=raw.get("full_url") or plan.get("end_url") or "", privacy=privacy)
    facts = file_facts(path, rec, probe=probe)
    problems = upload_blockers(spec, facts)
    if problems:
        raise ShortsError(" ".join(problems))
    upload_id = f"short-{cut_id}-{int(time.time())}"
    result = _call_upload(path, spec, upload_id, upload)
    video_id = (result or {}).get("video_id") or ""
    saved = {"video_id": video_id, "video_url": (result or {}).get("video_url") or "",
             "privacy": spec["privacy_status"], "at": time.time()}
    with project.lock:
        shorts = dict(project.data.get("shorts") or {})
        files = []
        for f in shorts.get("files") or []:
            row = dict(f)
            if row.get("id") == cut_id:
                row["upload"] = saved
            files.append(row)
        shorts["files"] = files
        project.data["shorts"] = shorts
        project.save()
    return {"video_id": video_id, "video_url": saved["video_url"], "privacy": saved["privacy"], "id": cut_id}


def _call_upload(path: Path, spec: dict, upload_id: str, upload: Optional[Callable]):
    if upload is not None:
        return upload({"path": str(path), "metadata": spec, "upload_id": upload_id, "notify_subscribers": False})
    try:
        from youtube_publisher import YouTubeMetadata, upload_video
    except Exception as e:
        raise ShortsError("YouTube upload is not available in this app build.") from e
    meta = YouTubeMetadata(
        title=spec["title"], description=spec["description"], tags=list(spec["tags"]),
        hashtags=list(spec["hashtags"]), privacy_status=spec["privacy_status"],
        contains_synthetic_media=True, made_for_kids=False)
    return upload_video(str(path), meta, upload_id, notify_subscribers=False)


def public_state(project) -> dict:
    raw = project.data.get("shorts") if isinstance(project.data.get("shorts"), dict) else {}
    files = []
    for f in raw.get("files") or []:
        if not isinstance(f, dict):
            continue
        files.append({
            "id": f.get("id"), "path": f.get("path") or "", "seconds": f.get("seconds"),
            "width": f.get("width"), "height": f.get("height"), "upload": f.get("upload") or None,
        })
    plan = []
    for c in raw.get("plan") or []:
        if not isinstance(c, dict):
            continue
        plan.append({k: c.get(k) for k in
                     ("id", "role", "start", "end", "seconds", "title", "why", "slide", "end_line", "end_url")})
    return {
        "plan": plan, "files": files, "source": raw.get("source") or "",
        "full_url": raw.get("full_url") or "", "note": raw.get("note") or "",
    }
