"""Article highlight slides, X proof cards, and spoken-emphasis underlines.

An article is a screenshot saved in the project, the same way logos and clips
are. OCR reads lines and boxes. The user keeps the lines that match the
narration. The picture slides in over the wave background and a marker stroke
draws under each chosen line when that sentence is spoken.

An X post (x.com or twitter.com status link) uses that same capture. The
public post is read without an API key and drawn as a proof card. The line
the script cites is the one that gets the stroke, on the slide that says it.
A quote slide keeps the card in its left pane.

Emphasis comes from script markup and, when a narration WAV is on disk, from
words that are louder, higher, or held longer than the rest of the slide.
A stroke is drawn only when that phrase is actually on the slide.

No API key is read from the repo. Azure Document Intelligence is used only
when its endpoint and key are already in the environment.
"""
from __future__ import annotations

import base64
import difflib
import io
import math
import os
import re
import shutil
import subprocess
import uuid
import wave
from pathlib import Path
from typing import Optional

ARTICLE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
ACCENT = "#f5b83d"
ENTRANCE = 0.9          # the sheet has settled by now; strokes start after this
# Reading time (user, 2026-12-04: the highlight "needs to be slower and it needs one brief pause right
# after it is done highlighting"; "the duration of time the article is up is too fast as you can't read
# it enough so if it [is] during the hook scenes which are faster then you may have to carry it forward
# to next scene for a few seconds").
STROKE_S = 1.15         # seconds a highlight takes to draw across its line
STROKE_PAUSE = 0.7      # a beat of stillness after each highlight, before the next one starts
READ_S = 1.6            # after the last highlight (and its pause), time to read it
# The last highlight is DONE this long before the page leaves the screen (user, 2026-12-04: "the
# highlighting of the second line barely finishes and the next scene is moving. We need to pause 1 or 2
# seconds after the highlighting is finished"). Where the page cannot stay longer (a video follows, its
# place ends), the highlights come that much sooner instead: a little ahead of their words, in order.
HOLD_AFTER = 1.5
ARTICLE_MIN = 5.0       # an article is on screen at least this long
CARRY_MAX = 6.0         # how far past its own slide it may stay (over the next scene) to get that time
MAX_BYTES = 20 * 1024 * 1024
MAX_MARKS = 4           # markup plus audio, per slide (found; SPARE_* decides how few are kept)
MAX_AUDIO = 2           # audio-only hits, per slide
# Sparing (user, 2026-12-11: "be much more sparing on the number of underlines there are way too many
# and many don't make sense ... underlining nouns does not usually make sense e.g. labs, them").
SPARE_PER_SLIDE = 1     # one underline on a slide
SPARE_GAP = 20.0        # and at least this many seconds between two underlines
# A single word is underlined only when it is a figure or a word that turns the sentence.
_SPARE_TURN = {"not", "never", "no", "none", "zero", "nobody", "nothing", "only", "every", "all", "any", "always",
               "must", "cannot", "without", "first", "last", "most", "least", "more", "less", "fewer", "half",
               "double", "twice", "free", "secret", "banned", "illegal", "unverified", "unconfirmed", "wrong", "false"}
_SPARE_NUMBER = re.compile(r"^(?:[$€£]?\d[\d,.]*%?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                           r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|"
                           r"trillion|percent|dozen)$", re.I)
LINE_SCORE = 0.62
MAX_SUGGESTED = 4

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z0-9]+)*")
_STOP = {
    "a", "an", "the", "of", "to", "and", "in", "on", "for", "with", "is", "are",
    "was", "were", "be", "been", "being", "it", "its", "this", "that", "these",
    "those", "as", "by", "from", "or", "at", "if", "so", "but", "not", "no",
    "nor", "you", "your", "we", "our", "they", "their", "he", "she", "i", "me",
    "my", "do", "did", "does", "have", "has", "had", "will", "would", "can",
    "could", "should", "may", "might", "just", "than", "then", "very", "into",
    "over", "about", "up", "out", "off", "when", "what", "which", "who", "how",
}
_FUNCTION = _STOP | {"again", "also", "there", "here", "them", "his", "her"}
_PAYWALL = (
    "subscribe to continue",
    "subscribers only",
    "sign in to read",
    "log in to continue",
    "this article is for subscribers",
    "already a subscriber",
    "create a free account",
    "you've reached your limit",
    "you have reached your limit",
    "to continue reading",
    "register to continue",
    "paid subscribers",
)
_PAYWALL_MSG = (
    "That page looks paywalled or behind a sign-in, so it was not captured. "
    "Upload a PNG, JPEG or WebP screenshot instead."
)
_CAPTURE_MISS = (
    "Could not capture that page. Headless Chrome is not installed and Playwright "
    "is not available. Upload a PNG, JPEG or WebP screenshot instead."
)
# Public X posts only. No API key is sent. The wording is what the user sees.
_X_DELETED = "That post is unavailable. It may have been deleted, or the account is suspended."
_X_PRIVATE = "That post is from a private account, so it was not captured."
_X_RATE = "X turned the request away just now (too many requests). Try again in a few minutes."
_X_EMPTY = "That post had no text to show. Upload a screenshot instead."
_X_NET = "Could not reach X to capture that post. Try again in a few minutes, or upload a screenshot."
_X_NOT_POST = "That X link is not a post. Paste the post link (x.com/name/status/...)."
_X_DRAW = "Could not draw that proof card. Upload a screenshot instead."
_X_HOSTS = {
    "x.com", "www.x.com", "mobile.x.com", "m.x.com",
    "twitter.com", "www.twitter.com", "mobile.twitter.com", "m.twitter.com",
}
_STATUS_RE = re.compile(
    r"^/(?:(?P<user>[A-Za-z0-9_]{1,15})/status|i/web/status|statuses)/(?P<id>\d{5,25})"
    r"(?:/(?:video|photo)/\d{1,2})?/?$"
)
_CITE_RE = re.compile(
    r"\[QUOTE(?:\s+CARD)?\s*/\s*RESOLVE\]\s*"
    r"(?P<speaker>[^\n]{0,80}?)\s+[—–-]\s+"
    r"[\"“](?P<phrase>[^\"”\n]{8,200})[\"”]"
    r"(?P<rest>[^\n]{0,300})",
    re.I,
)


class ArticleError(Exception):
    pass


def tokens(text: str) -> list:
    return _TOKEN_RE.findall((text or "").lower().replace("’", "'").replace("‘", "'"))


def norm_phrase(text: str) -> str:
    return " ".join(tokens(text))


def url_problem(url: str) -> Optional[str]:
    """A public http(s) article URL, or a short reason it was refused."""
    import urllib.parse
    raw = (url or "").strip()
    parts = urllib.parse.urlparse(raw)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return "Paste a full http or https article URL."
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return "Paste a full http or https article URL."
    if host in {"localhost", "0.0.0.0", "169.254.169.254"} or host.endswith(".local") or host.endswith(".internal"):
        return "That address is not a public article page. Upload a screenshot instead."
    if host.startswith("127.") or host.startswith("10.") or host.startswith("192.168.") or host.startswith("169.254."):
        return "That address is not a public article page. Upload a screenshot instead."
    if host.startswith("172."):
        bits = host.split(".")
        if len(bits) == 4 and bits[1].isdigit() and 16 <= int(bits[1]) <= 31:
            return "That address is not a public article page. Upload a screenshot instead."
    return None


def paywalled(text: str) -> bool:
    """True when the captured page is a short sign-in or subscription wall."""
    raw = re.sub(r"\s+", " ", (text or "").lower())
    if not any(p in raw[:1800] for p in _PAYWALL):
        return False
    words = re.findall(r"[a-z]{3,}", raw)
    return len(words) < 220 or any(p in raw[:700] for p in _PAYWALL)


def line_score(line: str, narration: str) -> float:
    """How well one OCR line matches a stretch of narration. 0..1."""
    lt = tokens(line)
    nt = tokens(narration)
    content = [t for t in lt if t not in _STOP and len(t) >= 4]
    if len(content) < 2 or not nt:
        return 0.0
    nset = set(nt)
    hit = sum(1 for t in content if t in nset)
    overlap = hit / len(content)
    if hit < 2 or overlap < 0.45:
        return overlap * 0.5
    blob = " ".join(nt)
    pos, ordered = 0, True
    for t in content:
        j = blob.find(t, pos)
        if j < 0:
            ordered = False
            break
        pos = j + len(t)
    if not ordered:
        return overlap * 0.55
    if overlap >= 0.72:
        return 0.55 + 0.45 * overlap
    # A window the same length as the line, so a long narration does not dilute the ratio.
    window = min(len(nt), max(len(lt), len(content) + 2))
    sm = difflib.SequenceMatcher(autojunk=False)
    sm.set_seq2(" ".join(lt))
    best = 0.0
    step = max(1, window // 3)
    for i in range(0, max(1, len(nt) - window + 1), step):
        sm.set_seq1(" ".join(nt[i:i + window]))
        if sm.quick_ratio() < 0.45:
            continue
        best = max(best, sm.ratio())
    return max(overlap, 0.55 + 0.45 * overlap) if best >= 0.45 or overlap >= 0.72 else overlap * 0.7


def suggest_lines(lines: list, narration: str, limit: int = MAX_SUGGESTED) -> list:
    """Ids of the OCR lines that match the narration, best first, few of them."""
    ranked = []
    for line in lines or []:
        score = line_score(line.get("text") or "", narration or "")
        if score >= LINE_SCORE:
            ranked.append((score, line.get("y") or 0, line.get("id")))
    ranked.sort(key=lambda row: (-row[0], row[1]))
    out = []
    for _score, _y, lid in ranked:
        if lid and lid not in out:
            out.append(lid)
        if len(out) >= limit:
            break
    return out


def _word_tokens(words: list, t0: float, t1: float) -> list:
    toks = []
    for w in words or []:
        try:
            start, end = float(w.get("start") or 0), float(w.get("end") or 0)
        except (TypeError, ValueError):
            continue
        if start < t0 - 0.05 or start >= t1 + 0.05:
            continue
        parts = tokens(w.get("text") or "")
        if not parts:
            continue
        span = max(0.01, end - start)
        for i, tok in enumerate(parts):
            a = start + span * i / len(parts)
            b = start + span * (i + 1) / len(parts)
            toks.append((tok, a, b))
    return toks


def phrase_span(phrase: str, words: list, t0: float, t1: float) -> Optional[tuple]:
    """(start, end) of `phrase` inside the slide, from word timestamps. None if it is not spoken there."""
    want = tokens(phrase)
    toks = _word_tokens(words, t0, t1)
    m = len(want)
    if not m or len(toks) < m:
        return None
    for i in range(len(toks) - m + 1):
        if all(toks[i + k][0] == want[k] for k in range(m)):
            return toks[i][1], toks[i + m - 1][2]
    target = " ".join(want)
    sm = difflib.SequenceMatcher(autojunk=False)
    sm.set_seq2(target)
    best, best_i = 0.0, None
    for i in range(len(toks) - m + 1):
        sm.set_seq1(" ".join(toks[i + k][0] for k in range(m)))
        if sm.quick_ratio() < 0.72:
            continue
        ratio = sm.ratio()
        if ratio > best:
            best, best_i = ratio, i
    if best_i is None or best < 0.78:
        return None
    return toks[best_i][1], toks[best_i + m - 1][2]


def narration_lag(t0: float, clock: Optional[dict]) -> float:
    """How far wall time sits ahead of the narration for a slide that starts at wall `t0`.

    The intro (and each video slide) holds the picture and the narration
    waits. Slides that begin after a gap are later on the wall clock by it. Word timestamps
    stay in narration time, so a cue found there is shifted back by this lag.
    """
    clock = clock or {}
    if clock.get("gaps") is not None:
        # Every gap (the intro, a video slide) that ended before the slide starts
        # (the slide after a video slide comes up a beat before the narration goes on: next0).
        try:
            return round(sum(float(g["dur"]) for g in clock["gaps"]
                             if float(t0) >= float(g.get("next0", g["wall1"])) - 0.02), 3)
        except (KeyError, TypeError, ValueError):
            return 0.0
    try:
        intro = float(clock.get("intro_dur") or 0)
        hook = float(clock.get("hook_end") or 0)
        start = float(t0)
    except (TypeError, ValueError):
        return 0.0
    if intro <= 0.001 or start < hook + intro - 0.02:
        return 0.0
    return intro


def to_narration(t0: float, t1: float, clock: Optional[dict] = None) -> tuple:
    """(narration start, narration end, lag back to the wall clock)."""
    lag = narration_lag(t0, clock)
    return float(t0) - lag, float(t1) - lag, lag


def line_cues(lines: list, chosen: list, words: list, t0: float, t1: float) -> list:
    """One cue per chosen line, in reading order.

    A line that matches the timed narration starts when that sentence is spoken,
    and not before the sheet has settled. Lines with no match share the slide
    evenly after the entrance.
    """
    want = set(chosen or [])
    picked = [ln for ln in (lines or []) if ln.get("id") in want]
    picked.sort(key=lambda ln: (float(ln.get("y") or 0), str(ln.get("id"))))
    n = len(picked)
    if not n:
        return []
    t0, t1 = float(t0), float(t1)
    floor = t0 + ENTRANCE
    span = max(0.3, (t1 - t0) - ENTRANCE - 0.15)
    step = span / n
    found = []
    for ln in picked:
        # `cue` is the spoken stretch when the line on the card is longer than
        # the words the narration actually says (a proof card's key phrase).
        hit = phrase_span(ln.get("cue") or ln.get("text") or "", words, t0, t1) if words else None
        found.append(hit[0] if hit else None)
    if any(t is None for t in found):
        times = []
        for i, t in enumerate(found):
            if t is None:
                times.append(floor + step * i)
            else:
                times.append(max(floor, t))
    else:
        times = [max(floor, t) for t in found]
    out = []
    for ln, t in zip(picked, times):
        out.append({
            "id": ln.get("id"),
            "text": ln.get("text") or "",
            "x": float(ln.get("x") or 0),
            "y": float(ln.get("y") or 0),
            "w": float(ln.get("w") or 0),
            "h": float(ln.get("h") or 0),
            "t": round(min(t, max(floor, t1 - 0.05)), 3),
        })
    return out


def _clean_phrase(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip(" *_`")


def markup_phrases(text: str) -> list:
    """Bold, italics, a few CAPS words, and SSML emphasis. A shouted heading is not emphasis."""
    raw = text or ""
    found = []

    def add(phrase: str, kind: str) -> None:
        phrase = _clean_phrase(phrase)
        if not phrase or not tokens(phrase):
            return
        key = (kind, norm_phrase(phrase))
        if any((x["kind"], norm_phrase(x["phrase"])) == key for x in found):
            return
        found.append({"phrase": phrase[:80], "kind": kind})

    for match in re.finditer(r"\*\*([^*\n]{1,80}?)\*\*|__([^_\n]{1,80}?)__", raw):
        add(next(g for g in match.groups() if g), "bold")
    for match in re.finditer(r"<emphasis\b[^>]*>([\s\S]{1,120}?)</emphasis>", raw, re.I):
        add(match.group(1), "ssml")
    without_bold = re.sub(r"\*\*[^*\n]+\*\*|__[^_\n]+__", " ", raw)
    for match in re.finditer(r"(?<!\*)\*([^*\n]{2,80}?)\*(?!\*)|(?<!_)_([^_\n]{2,80}?)_(?!_)", without_bold):
        add(next(g for g in match.groups() if g), "italic")
    for line in raw.splitlines():
        words = re.findall(r"[A-Za-z][A-Za-z0-9']*", line)
        caps = [w for w in words if len(w) >= 4 and w.isupper()]
        if not caps or not words or len(caps) / len(words) > 0.5:
            continue
        for word in caps[:2]:
            add(word, "caps")
    return found


def contains_phrase(text: str, phrase: str) -> bool:
    """True when the phrase's words appear in order in `text`."""
    want = tokens(phrase)
    have = tokens(text)
    if not want or len(have) < len(want):
        return False
    for i in range(len(have) - len(want) + 1):
        if have[i:i + len(want)] == want:
            return True
    return False


def _z(values: list, value: float) -> float:
    if not values:
        return 0.0
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / len(values)
    sd = math.sqrt(var)
    if sd < 1e-6:
        return 0.0
    return (value - mean) / sd


def emphasis_from_audio(wav_path, words: list, t0: float, t1: float, levels: Optional[dict] = None) -> list:
    """At most a couple of words on this slide that stand out in the WAV.

    A word counts when it is clearly louder than the slide and also higher or
    held longer. Function words never count. `levels` maps a word index to
    (rms, zero-crossing rate) when the caller already measured the file.
    """
    indexed = []
    for i, w in enumerate(words or []):
        try:
            start = float(w.get("start") or 0)
            end = float(w.get("end") or 0)
        except (TypeError, ValueError):
            continue
        if start < t0 - 0.02 or start >= t1:
            continue
        parts = tokens(w.get("text") or "")
        if len(parts) != 1 or parts[0] in _FUNCTION or len(parts[0]) < 4:
            continue
        indexed.append((i, w, end - start))
    if len(indexed) < 4:
        return []
    measured = levels if levels is not None else _levels_for(wav_path, words)
    if not measured:
        return []
    rows = []
    for i, w, dur in indexed:
        rms, zcr = measured.get(i, (0.0, 0.0))
        if rms <= 0:
            continue
        rows.append({"i": i, "text": (w.get("text") or "").strip(), "start": float(w["start"]),
                     "end": float(w["end"]), "rms": rms, "zcr": zcr, "dur": max(0.0, dur)})
    if len(rows) < 4:
        return []
    rms_v = [r["rms"] for r in rows]
    zcr_v = [r["zcr"] for r in rows]
    dur_v = [r["dur"] for r in rows]
    ranked = []
    for r in rows:
        zr, zp, zd = _z(rms_v, r["rms"]), _z(zcr_v, r["zcr"]), _z(dur_v, r["dur"])
        loud = zr >= 1.15 and (zp >= 0.55 or zd >= 0.65)
        if not loud and zr < 1.7:
            continue
        score = 0.6 * zr + 0.25 * max(0.0, zp) + 0.15 * max(0.0, zd)
        if score < 1.2:
            continue
        ranked.append((score, r))
    ranked.sort(key=lambda pair: -pair[0])
    if not ranked:
        return []
    picked = [ranked[0][1]]
    if len(ranked) > 1 and ranked[1][0] >= 1.35:
        other = ranked[1][1]
        if abs(other["i"] - picked[0]["i"]) > 1:
            picked.append(other)
    # Adjacent standouts are one phrase, still counting as a single hit.
    if len(ranked) > 1 and abs(ranked[1][1]["i"] - ranked[0][1]["i"]) == 1 and ranked[1][0] >= 1.2:
        a, b = sorted((ranked[0][1], ranked[1][1]), key=lambda r: r["start"])
        return [{"phrase": f"{a['text']} {b['text']}", "t": round(a["start"], 3), "kind": "audio"}]
    return [{"phrase": r["text"], "t": round(r["start"], 3), "kind": "audio"} for r in picked[:MAX_AUDIO]]


def _levels_for(wav_path, words: list) -> dict:
    path = Path(wav_path) if wav_path else None
    if path is None or not path.is_file():
        return {}
    try:
        stat = path.stat()
    except OSError:
        return {}
    key = (str(path), stat.st_mtime, stat.st_size, len(words or []))
    cached = _LEVEL_CACHE.get(key)
    if cached is not None:
        return cached
    out = _read_levels(path, words or [])
    _LEVEL_CACHE[key] = out
    return out


_LEVEL_CACHE: dict = {}


def _read_levels(path: Path, words: list) -> dict:
    """RMS and zero-crossing rate for each word. The file is read once, in order."""
    try:
        handle = wave.open(str(path), "rb")
    except (wave.Error, OSError):
        return {}
    with handle:
        channels, width, rate, nframes = handle.getnchannels(), handle.getsampwidth(), handle.getframerate(), handle.getnframes()
        if width != 2 or rate <= 0 or channels < 1 or nframes < 2:
            return {}
        frame_bytes = width * channels
        out = {}
        for i, w in enumerate(words):
            try:
                start, end = float(w.get("start") or 0), float(w.get("end") or 0)
            except (TypeError, ValueError):
                continue
            a = max(0, min(nframes - 1, int(start * rate)))
            b = max(a + 1, min(nframes, int(end * rate)))
            handle.setpos(a)
            raw = handle.readframes(b - a)
            out[i] = _pcm_stats(raw, channels, frame_bytes)
        return out


def _pcm_stats(raw: bytes, channels: int, frame_bytes: int) -> tuple:
    if not raw:
        return 0.0, 0.0
    usable = raw[:len(raw) - (len(raw) % frame_bytes)]
    if len(usable) < frame_bytes * 8:
        return 0.0, 0.0
    step = frame_bytes * 4
    acc, count, crossings, prev = 0.0, 0, 0, 0
    for offset in range(0, len(usable) - 1, step):
        sample = int.from_bytes(usable[offset:offset + 2], "little", signed=True)
        acc += sample * sample
        if count and (sample >= 0) != (prev >= 0) and abs(sample) > 250:
            crossings += 1
        prev = sample
        count += 1
    if not count:
        return 0.0, 0.0
    return math.sqrt(acc / count) / 32768.0, crossings / count


# The plain words of every slide of one page, read once (the user, 2026-12-21: "the explainer much slower ...
# button clicks are super delayed"). The underline list asked for one slide's words 2,600 times a request on a
# video that cites 24 posts, and each time searched the whole page: 3.8 s of every answer the app gave. The page is
# now split once and kept (the last few pages, by their own text).
_PLAIN_CACHE: dict = {}
_PLAIN_KEEP = 4
_SECTION_RE = re.compile(r'<section\b([^>]*)>([\s\S]*?)</section>', re.I)
_SECTION_ID_RE = re.compile(r'\bid="([^"]*)"')


def _plain_of(body: str) -> str:
    body = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", body, flags=re.I)
    body = re.sub(r"<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", body).strip()


def _slides_plain(html: str) -> dict:
    """{slide id: its plain words} for a page (the first section of an id wins, as a search would find it)."""
    key = (len(html), hash(html))
    got = _PLAIN_CACHE.get(key)
    if got is None:
        got = {}
        for m in _SECTION_RE.finditer(html):
            sid = _SECTION_ID_RE.search(m.group(1))
            if sid and sid.group(1) not in got:
                got[sid.group(1)] = _plain_of(m.group(2))
        while len(_PLAIN_CACHE) >= _PLAIN_KEEP:
            _PLAIN_CACHE.pop(next(iter(_PLAIN_CACHE)))
        _PLAIN_CACHE[key] = got
    return got


def _slide_plain(html: str, slide_id: str) -> str:
    if not html or not slide_id:
        return ""
    return _slides_plain(html).get(slide_id, "")


def emphasis_prefs(data: Optional[dict]) -> dict:
    raw = (data or {}).get("emphasis") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        raw = {}
    slides = raw.get("slides") if isinstance(raw.get("slides"), dict) else {}
    return {
        "enabled": True if "enabled" not in raw else bool(raw.get("enabled")),
        "slides": {str(k): bool(v) for k, v in slides.items()},
        "removed": [x for x in (raw.get("removed") or []) if isinstance(x, dict)],
        "added": [x for x in (raw.get("added") or []) if isinstance(x, dict)],
    }


def slide_enabled(prefs: dict, slide_id: str) -> bool:
    flags = prefs.get("slides") or {}
    if slide_id in flags:
        return bool(flags[slide_id])
    return bool(prefs.get("enabled", True))


def _removed(prefs: dict) -> set:
    return {(str(x.get("slide") or ""), norm_phrase(x.get("phrase") or "")) for x in prefs.get("removed") or []}


def collect_marks(script: str, slides: list, words: list, wav_path=None, prefs: Optional[dict] = None,
                  html: str = "", clock: Optional[dict] = None, proofs: Optional[list] = None) -> list:
    """Every detected phrase, including ones that will not be drawn.

    `proofs` are captured X cards: {slide, phrase, card}. A [QUOTE / RESOLVE]
    line that cites a status URL is included too, on the slide that speaks it.
    A card already showing that phrase does not also underline the slide text.
    """
    prefs = prefs or emphasis_prefs({})
    gone = _removed(prefs)
    phrases = markup_phrases(script or "")
    levels = _levels_for(wav_path, words) if wav_path and slides else {}
    # A full-frame card covers the slide text, so the stroke stays on the card.
    # A quote slide keeps the card in the left pane and can still underline the quote.
    covered = {str(p.get("slide") or "") for p in (proofs or [])
               if p.get("card") and p.get("slide") and not (p.get("place") or "")}
    cited = []
    for cite in cited_x_posts(script or ""):
        sid = _slide_for_phrase(cite.get("phrase") or "", slides, html)
        if sid:
            cited.append({"slide": sid, "phrase": cite["phrase"]})
    marks = []
    for slide in slides or []:
        sid = str(slide.get("id") or "")
        wall0, wall1 = float(slide.get("t0") or 0), float(slide.get("t1") or 0)
        t0, t1, lag = to_narration(wall0, wall1, clock)
        spoken = slide.get("spoken") or ""
        visible = _slide_plain(html, sid) or slide.get("text") or ""
        on = slide_enabled(prefs, sid)
        count = 0
        for phrase in phrases:
            key = (sid, norm_phrase(phrase["phrase"]))
            in_spoken = contains_phrase(spoken, phrase["phrase"])
            in_visible = contains_phrase(visible, phrase["phrase"])
            if not in_spoken and not in_visible:
                continue
            if key in gone or count >= MAX_MARKS:
                continue
            span = phrase_span(phrase["phrase"], words, t0, t1)
            marks.append({
                "slide": sid, "phrase": phrase["phrase"], "kind": phrase["kind"], "source": phrase["kind"],
                "t": round(span[0] + lag, 3) if span else None, "on_slide": in_visible, "enabled": on,
            })
            count += 1
        for phrase_text in _proof_phrases_for(sid, proofs, cited):
            key = (sid, norm_phrase(phrase_text))
            in_spoken = contains_phrase(spoken, phrase_text)
            in_visible = contains_phrase(visible, phrase_text)
            if not in_spoken and not in_visible:
                continue
            # (the list shows a long post's first 80 characters, and Remove sends those back: a removal is found
            # by them too. User, 2026-12-21, with ten post underlines: "I'm not able to remove any underlines now??")
            if key in gone or (sid, norm_phrase(phrase_text[:80])) in gone or count >= MAX_MARKS:
                continue
            if any(m["slide"] == sid and norm_phrase(m["phrase"]) == key[1] for m in marks):
                continue
            span = phrase_span(phrase_text, words, t0, t1)
            marks.append({
                "slide": sid, "phrase": phrase_text[:80], "kind": "proof", "source": "x",
                "t": round(span[0] + lag, 3) if span else None,
                "on_slide": in_visible and sid not in covered, "enabled": on,
            })
            count += 1
        if on and count < MAX_MARKS and levels:
            for hit in emphasis_from_audio(wav_path, words, t0, t1, levels):
                key = (sid, norm_phrase(hit["phrase"]))
                if key in gone or any(norm_phrase(m["phrase"]) == key[1] and m["slide"] == sid for m in marks):
                    continue
                if count >= MAX_MARKS:
                    break
                visible_hit = contains_phrase(visible, hit["phrase"])
                heard = hit.get("t")
                marks.append({
                    "slide": sid, "phrase": hit["phrase"], "kind": "audio", "source": "audio",
                    "t": round(float(heard) + lag, 3) if heard is not None else None,
                    "on_slide": visible_hit, "enabled": on,
                })
                count += 1
    marks = spare_marks(marks)
    for extra in prefs.get("added") or []:
        sid = str(extra.get("slide") or "")
        phrase = _clean_phrase(extra.get("phrase") or "")
        if not sid or not phrase or (sid, norm_phrase(phrase)) in gone:
            continue
        slide = next((s for s in slides or [] if str(s.get("id")) == sid), None)
        if slide is None:
            continue
        if any(m["slide"] == sid and norm_phrase(m["phrase"]) == norm_phrase(phrase) for m in marks):
            continue
        wall0, wall1 = float(slide.get("t0") or 0), float(slide.get("t1") or 0)
        t0, t1, lag = to_narration(wall0, wall1, clock)
        span = phrase_span(phrase, words, t0, t1)
        visible = _slide_plain(html, sid) or slide.get("text") or ""
        marks.append({
            "slide": sid, "phrase": phrase[:80], "kind": "added", "source": "added",
            "t": round(span[0] + lag, 3) if span else None,
            "on_slide": contains_phrase(visible, phrase), "enabled": slide_enabled(prefs, sid),
        })
    return marks


def worth_underlining(mark: dict) -> bool:
    """A phrase the writer marked on purpose (italics, SSML, a proof quote), a phrase of two words or
    more with a figure or a turn word in it, or one word that is a figure or a turn word. A lone
    noun, name or pronoun ("labs", "them", "OpenAI", "rule") is not."""
    kind = mark.get("kind") or ""
    if kind in ("added", "proof", "ssml", "italic"):
        return True
    words = tokens(mark.get("phrase") or "")
    hit = any(w in _SPARE_TURN or _SPARE_NUMBER.match(w) for w in words)
    if len(words) == 1:
        return hit
    return hit or kind == "bold" and len(words) <= 5


def spare_marks(marks: list) -> list:
    """Few underlines, each one worth it: only marks that can be drawn (on the slide, with a spoken
    time), one per slide, a phrase once in a video, and SPARE_GAP seconds between two."""
    out, seen, per, last = [], set(), {}, None
    for m in sorted(marks or [], key=lambda x: (x.get("t") is None, float(x.get("t") or 0))):
        if not m.get("on_slide") or m.get("t") is None or not worth_underlining(m):
            continue
        key, sid, t = norm_phrase(m.get("phrase") or ""), m.get("slide"), float(m["t"])
        if key in seen or per.get(sid, 0) >= SPARE_PER_SLIDE:
            continue
        marked = m.get("kind") in ("proof", "ssml", "italic", "added")     # the writer's own marks keep their place
        if last is not None and t - last < SPARE_GAP and not marked:
            continue
        seen.add(key)
        per[sid] = per.get(sid, 0) + 1
        last = t
        out.append(m)
    return out


def drawable_marks(marks: list, slides: list) -> list:
    """Marks the runtime should stroke: enabled, on the slide, and timed."""
    ends = {str(s.get("id")): float(s.get("t1") or 0) for s in slides or []}
    out = []
    for mark in marks or []:
        if not mark.get("enabled") or not mark.get("on_slide") or mark.get("t") is None:
            continue
        out.append({
            "slide": mark["slide"], "phrase": mark["phrase"],
            "t": float(mark["t"]), "t1": ends.get(mark["slide"], float(mark["t"]) + 1),
        })
    return out


# ---------------------------------------------------------------------------
# OCR
# ---------------------------------------------------------------------------

def _azure_env() -> tuple:
    endpoint = (os.getenv("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
                or os.getenv("AZURE_FORM_RECOGNIZER_ENDPOINT") or "").strip()
    key = (os.getenv("AZURE_DOCUMENT_INTELLIGENCE_KEY")
           or os.getenv("AZURE_DOCUMENT_INTELLIGENCE_API_KEY")
           or os.getenv("AZURE_FORM_RECOGNIZER_KEY") or "").strip()
    return endpoint, key


def _can(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:
        return False


def ocr_status() -> dict:
    endpoint, key = _azure_env()
    return {
        "azure": bool(endpoint and key),
        "tesseract": bool(shutil.which("tesseract")) and _can("pytesseract"),
        "rapidocr": _can("rapidocr_onnxruntime") or _can("rapidocr"),
        "playwright": _can("playwright"),
        "chrome": bool(_chrome_bin()),
    }


def ocr_image(path: Path) -> dict:
    """Lines with normalized boxes. The first configured engine that returns text wins."""
    path = Path(path)
    errors = []
    endpoint, key = _azure_env()
    if endpoint and key:
        try:
            lines = _ocr_azure(path, endpoint, key)
            if lines:
                return {"engine": "azure", "lines": lines, "error": ""}
            errors.append("Azure Document Intelligence returned no text lines.")
        except Exception as exc:
            errors.append("Azure Document Intelligence failed: " + _safe_err(exc))
    if shutil.which("tesseract") and _can("pytesseract"):
        try:
            lines = _ocr_tesseract(path)
            if lines:
                return {"engine": "tesseract", "lines": lines, "error": ""}
            errors.append("Tesseract found no text lines.")
        except Exception as exc:
            errors.append("Tesseract failed: " + _safe_err(exc))
    if _can("rapidocr_onnxruntime") or _can("rapidocr"):
        try:
            lines = _ocr_rapid(path)
            if lines:
                return {"engine": "rapidocr", "lines": lines, "error": ""}
            errors.append("RapidOCR found no text lines.")
        except Exception as exc:
            errors.append("RapidOCR failed: " + _safe_err(exc))
    hint = (
        "No OCR engine is available. Set AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT and "
        "AZURE_DOCUMENT_INTELLIGENCE_KEY (they are not stored in the repo), or install "
        "Tesseract plus pytesseract, or pip install rapidocr-onnxruntime. "
        "The image is saved either way."
    )
    if not errors and not (endpoint or shutil.which("tesseract") or _can("rapidocr_onnxruntime") or _can("rapidocr")):
        errors = []
    return {"engine": "", "lines": [], "error": (" ".join(errors) + " " + hint).strip()}


def _safe_err(exc: Exception) -> str:
    text = str(exc)
    text = re.sub(r"(?i)(key|token|secret)=[^&\s]+", r"\1=…", text)
    return text[:180]


def _norm_box(x: float, y: float, w: float, h: float, width: float, height: float) -> Optional[dict]:
    if width <= 0 or height <= 0 or w <= 1 or h <= 1:
        return None
    return {
        "x": round(max(0.0, min(1.0, x / width)), 4),
        "y": round(max(0.0, min(1.0, y / height)), 4),
        "w": round(max(0.0, min(1.0, w / width)), 4),
        "h": round(max(0.0, min(1.0, h / height)), 4),
    }


def _number_lines(items: list) -> list:
    out = []
    for i, item in enumerate(items):
        text = re.sub(r"\s+", " ", item.get("text") or "").strip()
        if len(text) < 2:
            continue
        out.append({"id": f"l{i}", "text": text[:240], "x": item["x"], "y": item["y"], "w": item["w"], "h": item["h"]})
    return out


def _ocr_tesseract(path: Path) -> list:
    import pytesseract
    from PIL import Image
    image = Image.open(path).convert("RGB")
    width, height = image.size
    data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
    groups: dict = {}
    n = len(data.get("text") or [])
    for i in range(n):
        text = (data["text"][i] or "").strip()
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1
        if not text or conf < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        left, top = int(data["left"][i]), int(data["top"][i])
        groups.setdefault(key, []).append((left, top, int(data["width"][i]), int(data["height"][i]), text))
    items = []
    for key in sorted(groups):
        parts = groups[key]
        text = " ".join(p[4] for p in parts)
        x0 = min(p[0] for p in parts)
        y0 = min(p[1] for p in parts)
        x1 = max(p[0] + p[2] for p in parts)
        y1 = max(p[1] + p[3] for p in parts)
        box = _norm_box(x0, y0, x1 - x0, y1 - y0, width, height)
        if box:
            items.append({"text": text, **box})
    return _number_lines(items)


def _ocr_rapid(path: Path) -> list:
    from PIL import Image
    with Image.open(path) as image:
        width, height = image.size
    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception:
        from rapidocr import RapidOCR
    engine = RapidOCR()
    result, _elapse = engine(str(path))
    items = []
    for row in result or []:
        box, text = row[0], row[1]
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        norm = _norm_box(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys), width, height)
        if norm and (text or "").strip():
            items.append({"text": text, **norm})
    return _number_lines(items)


def _ocr_azure(path: Path, endpoint: str, key: str) -> list:
    import time
    import requests
    suffix = path.suffix.lower()
    mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(suffix, "image/png")
    url = endpoint.rstrip("/") + "/documentintelligence/documentModels/prebuilt-read:analyze?api-version=2024-11-30"
    response = requests.post(url, headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": mime},
                             data=path.read_bytes(), timeout=60)
    if response.status_code not in (200, 202):
        raise ArticleError(f"HTTP {response.status_code}")
    if response.status_code == 200 and response.content:
        body = response.json()
    else:
        op = response.headers.get("Operation-Location") or ""
        if not op:
            raise ArticleError("no operation location")
        body = {}
        for _ in range(30):
            time.sleep(0.6)
            poll = requests.get(op, headers={"Ocp-Apim-Subscription-Key": key}, timeout=30)
            if poll.status_code != 200:
                raise ArticleError(f"HTTP {poll.status_code}")
            body = poll.json()
            if (body.get("status") or "").lower() in {"succeeded", "failed"}:
                break
        if (body.get("status") or "").lower() != "succeeded":
            raise ArticleError(body.get("status") or "did not finish")
    analyze = body.get("analyzeResult") or body
    items = []
    for page in analyze.get("pages") or []:
        width = float(page.get("width") or 0)
        height = float(page.get("height") or 0)
        for line in page.get("lines") or []:
            polygon = line.get("polygon") or []
            if len(polygon) < 8:
                continue
            xs, ys = polygon[0::2], polygon[1::2]
            box = _norm_box(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys), width, height)
            if box and (line.get("content") or "").strip():
                items.append({"text": line["content"], **box})
    return _number_lines(items)


# ---------------------------------------------------------------------------
# X proof cards. Articles, quote slides and posts share capture_url below.
# ---------------------------------------------------------------------------

def parse_status_url(url: str) -> Optional[dict]:
    """A public status link, or None. The query string is dropped (tracking, not a key)."""
    import urllib.parse
    raw = (url or "").strip()
    try:
        parts = urllib.parse.urlparse(raw)
    except Exception:
        return None
    host = (parts.hostname or "").lower()
    if host not in _X_HOSTS:
        return None
    match = _STATUS_RE.match(parts.path or "")
    if not match:
        return None
    user = match.group("user") or ""
    sid = match.group("id")
    canonical = f"https://x.com/{user}/status/{sid}" if user else f"https://x.com/i/web/status/{sid}"
    return {"id": sid, "user": user, "url": canonical}


def x_link_kind(url: str) -> str:
    """'status' for a post, 'other' for some other X page, '' when it is not X."""
    import urllib.parse
    try:
        host = (urllib.parse.urlparse((url or "").strip()).hostname or "").lower()
    except Exception:
        return ""
    if host not in _X_HOSTS:
        return ""
    return "status" if parse_status_url(url) else "other"


def cited_x_posts(script: str) -> list:
    """Status links named on a [QUOTE / RESOLVE] line, with the quoted words."""
    out, seen = [], set()
    for match in _CITE_RE.finditer(script or ""):
        url_match = re.search(r"https?://[^\s<>\]\"']+", match.group("rest") or "")
        if not url_match:
            continue
        status = parse_status_url(url_match.group(0).rstrip(").,;>]"))
        if not status or status["id"] in seen:
            continue
        phrase = _clean_phrase(match.group("phrase") or "")
        if len(tokens(phrase)) < 3:
            continue
        seen.add(status["id"])
        out.append({
            "id": status["id"], "url": status["url"], "phrase": phrase[:200],
            "speaker": _clean_phrase(match.group("speaker") or "")[:60],
        })
    return out


def _cite_for_id(script: str, status_id: str) -> Optional[dict]:
    if not status_id:
        return None
    for cite in cited_x_posts(script or ""):
        if cite.get("id") == status_id:
            return cite
    return None


def key_phrase(post_text: str, narration: str) -> str:
    """The stretch of the post the narration actually says, or its first sentence."""
    words = re.findall(r"\S+", post_text or "")
    if not words:
        return ""
    narr = narration or ""

    def hit(phrase: str) -> bool:
        return bool(narr) and contains_phrase(narr, phrase)

    for n in range(min(18, len(words)), 3, -1):
        for i in range(0, len(words) - n + 1):
            phrase = " ".join(words[i:i + n])
            if hit(phrase):
                return _clean_phrase(phrase)[:80]
    for i in range(max(0, len(words) - 2)):
        phrase = " ".join(words[i:i + 3])
        if hit(phrase):
            return _clean_phrase(phrase)[:80]
    sentence = re.split(r"(?<=[.!?])\s+", (post_text or "").strip())[0]
    return _clean_phrase(" ".join(sentence.split()[:18]))[:80]


def phrase_line_ids(lines: list, phrase: str) -> list:
    """Line ids that carry `phrase`, in order. At most three."""
    want = tokens(phrase)
    if not want:
        return []
    stream = []
    for ln in lines or []:
        for tok in tokens(ln.get("text") or ""):
            stream.append((tok, ln.get("id")))
    m = len(want)
    for i in range(max(0, len(stream) - m + 1)):
        if all(stream[i + k][0] == want[k] for k in range(m)):
            ids = []
            for k in range(m):
                lid = stream[i + k][1]
                if lid and lid not in ids:
                    ids.append(lid)
            return ids[:3]
    best, score = None, 0.0
    for ln in lines or []:
        got = line_score(ln.get("text") or "", phrase)
        if got > score:
            best, score = ln.get("id"), got
    return [best] if best and score >= 0.45 else []


def _mark_key_lines(lines: list, phrase: str) -> list:
    """Set `cue` on the lines that hold the key phrase so the stroke waits for those words."""
    ids = phrase_line_ids(lines, phrase)
    if phrase:
        for ln in lines or []:
            if ln.get("id") in ids:
                ln["cue"] = phrase[:80]
    return ids


def _best_slide(phrase: str, slides: list) -> Optional[dict]:
    best, score = None, 0.0
    for slide in slides or []:
        blob = f"{slide.get('spoken') or ''} {slide.get('text') or ''}"
        if contains_phrase(blob, phrase):
            got = 1.0
        else:
            got = line_score(phrase, blob)
        if got > score:
            best, score = slide, got
    if best is None or score < LINE_SCORE:
        return None
    return best


def _slide_for_phrase(phrase: str, slides: list, html: str = "") -> Optional[str]:
    enriched = []
    for slide in slides or []:
        sid = str(slide.get("id") or "")
        visible = _slide_plain(html, sid) if html else ""
        enriched.append({**slide, "text": f"{slide.get('text') or ''} {visible}".strip()})
    hit = _best_slide(phrase, enriched)
    return str(hit.get("id")) if hit else None


def _quote_slide(slide: dict, phrase: str) -> bool:
    """A quote slide already has the words on screen and a photo pane for the source."""
    try:
        spots = int(slide.get("photo_spots") or 0)
    except (TypeError, ValueError):
        spots = 0
    return spots > 0 and contains_phrase(slide.get("text") or "", phrase)


def _proof_phrases_for(slide_id: str, proofs: Optional[list], cited: list) -> list:
    out, seen = [], set()
    for source in list(proofs or []) + list(cited or []):
        if str(source.get("slide") or "") != slide_id:
            continue
        phrase = _clean_phrase(source.get("phrase") or "")
        key = norm_phrase(phrase)
        if phrase and key not in seen:
            seen.add(key)
            out.append(phrase)
    return out


def _plain_post(text: str) -> str:
    import html as html_mod
    raw = re.sub(r"<br\s*/?>", " ", text or "", flags=re.I)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = html_mod.unescape(raw).replace("\u2019", "'").replace("\u2018", "'")
    raw = re.sub(r"\s+", " ", raw).strip()
    raw = re.sub(r"\s*https://t\.co/\w+\s*$", "", raw).strip()
    return raw[:600]


def _fail_post(reason: str, error: str, authoritative: bool = False) -> dict:
    return {"ok": False, "reason": reason, "error": error, "authoritative": authoritative}


def _tombstone_text(data: dict) -> str:
    tomb = data.get("tombstone") or {}
    if not isinstance(tomb, dict):
        return ""
    text = tomb.get("text")
    if isinstance(text, dict):
        return _plain_post(text.get("text") or "")
    if isinstance(text, str):
        return _plain_post(text)
    return ""


def _note_text(data: dict) -> str:
    note = data.get("note_tweet") or data.get("note_tweet_results") or {}
    if not isinstance(note, dict):
        return ""
    if note.get("text"):
        return _plain_post(note.get("text") or "")
    result = note.get("result") or {}
    if isinstance(result, dict) and result.get("text"):
        return _plain_post(result.get("text") or "")
    return ""


def _classify_status(code: int, body: str) -> Optional[dict]:
    """Rate-limit and sign-in walls, from the status code. Post text is not a wall."""
    low = (body or "")[:400].lower()
    if code == 429 or (code >= 400 and "rate limit" in low):
        return _fail_post("rate", _X_RATE, True)
    if code in (401, 403):
        return _fail_post("private", _X_PRIVATE, True)
    return None


def _parse_syndication(code: int, body: str) -> dict:
    import json
    gated = _classify_status(code, body)
    if gated:
        return gated
    if code == 404:
        return _fail_post("deleted", _X_DELETED, False)
    try:
        data = json.loads(body or "")
    except Exception:
        return _fail_post("empty", _X_EMPTY, False)
    if not isinstance(data, dict):
        return _fail_post("empty", _X_EMPTY, False)
    errors = " ".join(str((err or {}).get("message") or "") for err in (data.get("errors") or []) if isinstance(err, dict)).lower()
    if "rate limit" in errors:
        return _fail_post("rate", _X_RATE, True)
    kind = str(data.get("__typename") or "")
    if "Tombstone" in kind or data.get("tombstone"):
        text = _tombstone_text(data).lower()
        if any(word in text for word in ("protect", "private", "log in", "sign in")):
            return _fail_post("private", _X_PRIVATE, True)
        return _fail_post("deleted", _X_DELETED, True)
    text = _plain_post(data.get("text") or data.get("full_text") or "")
    longer = _note_text(data)
    if len(longer) > len(text):
        text = longer
    if len(tokens(text)) < 3:
        return _fail_post("empty", _X_EMPTY, False)
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    handle = str(user.get("screen_name") or "")[:15]
    name = _plain_post(user.get("name") or "")[:80] or handle or "Post"
    def count(key):
        try:
            return max(0, int(data.get(key) or 0))
        except (TypeError, ValueError):
            return 0
    avatar = str(user.get("profile_image_url_https") or "").replace("_normal.", "_200x200.")
    return {"ok": True, "post": {
        "text": text, "name": name, "handle": handle,
        "created": _short_date(str(data.get("created_at") or "")),
        "created_at": str(data.get("created_at") or "")[:40],
        "verified": bool(user.get("is_blue_verified") or user.get("verified")),
        "avatar": avatar if avatar.startswith("https://pbs.twimg.com/") else "",
        "likes": count("favorite_count"), "replies": count("conversation_count"),
    }}


def _parse_oembed(code: int, body: str) -> dict:
    import json
    gated = _classify_status(code, body)
    if gated:
        return gated
    if code == 404:
        return _fail_post("deleted", _X_DELETED, True)
    if code != 200:
        return _fail_post("empty", _X_EMPTY, False)
    try:
        data = json.loads(body or "")
    except Exception:
        return _fail_post("empty", _X_EMPTY, False)
    if not isinstance(data, dict):
        return _fail_post("empty", _X_EMPTY, False)
    html = data.get("html") or ""
    found = re.search(r"<p[^>]*>(.*?)</p>", html, re.I | re.S)
    text = _plain_post(found.group(1) if found else "")
    if len(tokens(text)) < 3:
        return _fail_post("empty", _X_EMPTY, True)
    handle = ""
    author_url = str(data.get("author_url") or "")
    handle_match = re.search(r"(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})", author_url)
    if handle_match and handle_match.group(1).lower() not in {"i", "intent", "share"}:
        handle = handle_match.group(1)
    name = _plain_post(data.get("author_name") or "")[:80] or handle or "Post"
    return {"ok": True, "post": {"text": text, "name": name, "handle": handle, "created": ""}}


def _short_date(raw: str) -> str:
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", (raw or "").strip())
    if not match:
        return ""
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    month = int(match.group(2))
    if not 1 <= month <= 12:
        return ""
    return f"{int(match.group(3))} {months[month - 1]} {match.group(1)}"


def _syndication_url(status_id: str) -> str:
    return f"https://cdn.syndication.twimg.com/tweet-result?id={status_id}&lang=en"


def _oembed_url(canonical: str) -> str:
    import urllib.parse
    return ("https://publish.twitter.com/oembed?omit_script=true&hide_thread=true&dnt=true&url="
            + urllib.parse.quote(canonical, safe=""))


def _http_get(url: str, timeout: float = 12.0) -> tuple:
    """GET a public URL. No key, no cookie. (status, body). HTTP errors are returned, not raised."""
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, headers={
        "User-Agent": "ScriptCraftExplainer/1.0",
        "Accept": "application/json,text/html;q=0.8,*/*;q=0.5",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read(1_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raw = exc.read(200_000) if exc.fp else b""
        return int(exc.code), raw.decode("utf-8", "replace")


def _load_font(size: int, bold: bool = False):
    from PIL import ImageFont
    names = (("Inter-Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans.ttf") if bold
             else ("Inter-Regular.ttf", "Arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"))
    roots = (
        "/usr/share/fonts/truetype/inter",
        "/usr/share/fonts/truetype/dejavu",
        "/usr/share/fonts/truetype/liberation",
        "/usr/share/fonts/truetype/freefont",
        "/Library/Fonts",
        "/System/Library/Fonts/Supplemental",
        str(Path.home() / "Library" / "Fonts"),
    )
    for root in roots:
        for name in names:
            path = Path(root) / name
            if not path.is_file():
                continue
            try:
                return ImageFont.truetype(str(path), size)
            except Exception:
                continue
    return ImageFont.load_default()


def _text_width(font, text: str) -> float:
    if hasattr(font, "getlength"):
        try:
            return float(font.getlength(text))
        except Exception:
            pass
    box = font.getbbox(text)
    return float(box[2] - box[0])


def _wrap_text(text: str, font, width: float, limit: int = 8) -> list:
    words = (text or "").split()
    if not words:
        return []
    lines, cur = [], ""
    for word in words:
        trial = word if not cur else cur + " " + word
        if _text_width(font, trial) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
        if len(lines) >= limit:
            break
    if cur and len(lines) < limit:
        lines.append(cur)
    elif cur and lines:
        lines[-1] = lines[-1].rstrip(".") + "…"
    return lines


POST_BG = (0, 0, 0)                 # the field a post lies on (X's own dark page)
POST_CARD = (21, 32, 43)            # X's dark card
POST_EDGE = (56, 68, 77)
POST_INK = (247, 249, 249)
POST_MUTED = (139, 152, 165)
POST_BLUE = (29, 155, 240)
POST_W = 1200                       # the drawn card's width, in pixels (the embed's screenshot is as wide)
POST_TAIL = 250                     # the grey stand-in for the next reply under a post, fading out
EMBED_SCALE = 2


def _count(n) -> str:
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        return ""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1_000:
        return f"{n / 1_000:.1f}K".replace(".0K", "K")
    return str(n) if n else ""


def _post_when(post: dict) -> str:
    """"2:50 PM · Mar 21, 2006" from the post's own time (UTC), or the short date."""
    raw = str(post.get("created_at") or "")
    try:
        import datetime
        d = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        hour = d.hour % 12 or 12
        return f"{hour}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'} · {d.strftime('%b')} {d.day}, {d.year}"
    except (ValueError, TypeError):
        return str(post.get("created") or "")[:40]


def _avatar_image(raw: Optional[bytes], size: int):
    """The post's avatar as a circle, or None."""
    if not raw:
        return None
    try:
        from PIL import Image, ImageDraw
        im = Image.open(io.BytesIO(raw)).convert("RGB").resize((size, size), Image.LANCZOS)
        mask = Image.new("L", (size * 2, size * 2), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size * 2 - 1, size * 2 - 1), fill=255)
        im.putalpha(mask.resize((size, size), Image.LANCZOS))
        return im
    except Exception:
        return None


def post_tail(image):
    """The picture with the next reply under it as a grey stand-in that fades to the field (the creator's
    reference, 2026-12-18: a post on black, what follows it fading out). No name and no words: bars only."""
    import random
    from PIL import Image, ImageDraw
    w, h = image.size
    k = w / 1200.0
    tail = int(POST_TAIL * k)
    out = Image.new("RGB", (w, h + tail), POST_BG)
    out.paste(image.convert("RGB"), (0, 0))
    part = Image.new("RGB", (w, tail), POST_BG)
    d = ImageDraw.Draw(part)
    x0, y0 = int(34 * k), int(40 * k)
    d.ellipse((x0, y0, x0 + int(88 * k), y0 + int(88 * k)), fill=(38, 48, 60))
    bx = x0 + int(112 * k)
    for i, (bw, bh) in enumerate(((300, 24), (880, 22), (760, 22), (540, 22))):
        y = y0 + int((6 + i * 44) * k)
        d.rounded_rectangle((bx, y, bx + int(bw * k), y + int(bh * k)), radius=int(10 * k), fill=(38, 48, 60) if i else (52, 64, 78))
    # Fades out row by row, with a little noise so the dark fade does not band after YouTube re-encodes.
    rnd = random.Random(7)
    px = part.load()
    for y in range(tail):
        f = max(0.0, 1.0 - y / (tail * 0.82)) ** 1.6
        for x in range(0, w):
            r, g, b = px[x, y]
            if r or g or b:
                n = rnd.randint(-2, 2)
                px[x, y] = (max(0, int(r * f) + n), max(0, int(g * f) + n), max(0, int(b * f) + n))
    out.paste(part, (0, h))
    return out


def render_proof_card(post: dict, dest: Path, avatar: Optional[bytes] = None) -> dict:
    """Draw the post the way X shows it in the dark: avatar, name, the verified mark, handle, the words, the
    time and date, and the row of actions. Line boxes are the highlight targets.

    The stroke is not painted into the picture. The article runtime draws it
    when the narration reaches the key phrase, the same way an article line is underlined.
    """
    from PIL import Image, ImageDraw
    text = (post.get("text") or "").strip()
    if len(text) > 560:
        text = text[:560].rsplit(" ", 1)[0] + "…"
    name = (post.get("name") or "Post")[:50]
    handle = (post.get("handle") or "")[:15]
    font_name = _load_font(40, bold=True)
    font_handle = _load_font(36, bold=False)
    font_body = _load_font(50, bold=False)
    font_foot = _load_font(34, bold=False)
    font_act = _load_font(32, bold=True)
    font_initial = _load_font(46, bold=True)
    width, pad = POST_W, 38
    text_w = width - pad * 2
    body_lines = _wrap_text(text, font_body, text_w, limit=12) or [text[:80]]
    line_h, header_h, foot_h, act_h = 70, 140, 76, 104
    height = pad + header_h + line_h * len(body_lines) + foot_h + act_h + pad // 2
    image = Image.new("RGB", (width, height), POST_BG)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((1, 1, width - 2, height - 2), radius=26, fill=POST_CARD, outline=POST_EDGE, width=2)
    ax, ay, ad = pad, pad, 100
    face = _avatar_image(avatar, ad)
    if face is not None:
        image.paste(face, (ax, ay), face)
    else:
        draw.ellipse((ax, ay, ax + ad, ay + ad), fill=(52, 64, 78))
        initial = next((ch.upper() for ch in name if ch.isalnum()), "X")
        ib = draw.textbbox((0, 0), initial, font=font_initial)
        draw.text((ax + ad / 2 - (ib[2] - ib[0]) / 2 - ib[0], ay + ad / 2 - (ib[3] - ib[1]) / 2 - ib[1]),
                  initial, fill=POST_INK, font=font_initial)
    nx = ax + ad + 16
    draw.text((nx, ay + 4), name, fill=POST_INK, font=font_name)
    if post.get("verified"):
        vx = nx + int(_text_width(font_name, name)) + 12
        vy = ay + 10
        draw.ellipse((vx, vy, vx + 36, vy + 36), fill=POST_BLUE)
        draw.line((vx + 9, vy + 19, vx + 16, vy + 26, vx + 27, vy + 11), fill=(255, 255, 255), width=5, joint="curve")
    draw.text((nx, ay + 52), ("@" + handle) if handle else "Post on X", fill=POST_MUTED, font=font_handle)
    # The X mark, top right: two crossed strokes.
    xx, xy = width - pad - 44, pad + 6
    draw.line((xx, xy, xx + 40, xy + 44), fill=POST_INK, width=7)
    draw.line((xx + 40, xy, xx, xy + 44), fill=POST_INK, width=3)
    lines = []
    y = pad + header_h
    for i, line in enumerate(body_lines):
        origin = (pad, y)
        draw.text(origin, line, fill=POST_INK, font=font_body)
        box = draw.textbbox(origin, line, font=font_body)
        lines.append({"id": f"l{i}", "text": line, "box": [box[0], box[1], box[2] - box[0], box[3] - box[1]]})
        y += line_h
    when = _post_when(post)
    draw.text((pad, y + 10), when or "Post on X", fill=POST_MUTED, font=font_foot)
    ry = y + foot_h
    draw.line((pad, ry, width - pad, ry), fill=POST_EDGE, width=2)
    # The row of actions: a heart with the likes, a bubble with the replies, a link.
    cy = ry + act_h // 2
    hx = pad + 4
    draw.ellipse((hx, cy - 16, hx + 20, cy + 4), fill=(249, 24, 128))
    draw.ellipse((hx + 16, cy - 16, hx + 36, cy + 4), fill=(249, 24, 128))
    draw.polygon(((hx + 1, cy - 2), (hx + 35, cy - 2), (hx + 18, cy + 18)), fill=(249, 24, 128))
    likes = _count(post.get("likes"))
    draw.text((hx + 52, cy - 20), likes or "Like", fill=POST_MUTED, font=font_act)
    bx = hx + 52 + int(_text_width(font_act, likes or "Like")) + 60
    draw.rounded_rectangle((bx, cy - 17, bx + 38, cy + 11), radius=14, fill=POST_BLUE)
    draw.polygon(((bx + 6, cy + 6), (bx + 4, cy + 20), (bx + 18, cy + 9)), fill=POST_BLUE)
    replies = _count(post.get("replies"))
    draw.text((bx + 54, cy - 20), (replies + " replies") if replies else "Reply", fill=POST_MUTED, font=font_act)
    final = post_tail(image)
    fw, fh = final.size
    for ln in lines:
        x, yy, w, h = ln.pop("box")
        ln.update(x=round(max(0.0, x / fw), 4), y=round(max(0.0, yy / fh), 4),
                  w=round(min(1.0, max(0.01, w / fw)), 4), h=round(min(1.0, max(0.01, h / fh)), 4))
    dest.parent.mkdir(parents=True, exist_ok=True)
    final.save(dest, "PNG")
    return {"width": fw, "height": fh, "lines": lines, "text": text, "shot": "card"}


def embed_url(status_id: str) -> str:
    """X's own public embed page for one post, dark. It needs no sign-in: it is the page X gives every site
    that embeds a post."""
    return f"https://platform.twitter.com/embed/Tweet.html?id={status_id}&theme=dark&dnt=true&hideThread=true&lang=en"


def _embed_shot(chrome: str, status_id: str, dest: Path) -> bool:
    """One headless Chrome screenshot of the embed page. True when a picture was written."""
    flags = [chrome, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage", "--hide-scrollbars",
             "--virtual-time-budget=9000", f"--force-device-scale-factor={EMBED_SCALE}",
             "--default-background-color=000000ff", "--window-size=600,2400", f"--screenshot={dest}"]
    try:
        subprocess.run(flags + [embed_url(status_id)], capture_output=True, text=True, timeout=30, cwd=str(dest.parent))
    except (subprocess.TimeoutExpired, OSError):
        return False
    return dest.is_file() and dest.stat().st_size > 800


def _trim_post(path: Path) -> Optional[tuple]:
    """Cut the screenshot to the post's own card. (width, height), or None when the page showed no card
    (X did not serve the post there: the drawn card is used, and nothing is worked around)."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    box = im.point(lambda v: 255 if v > 10 else 0).getbbox()
    if not box:
        return None
    w, h = box[2] - box[0], box[3] - box[1]
    if w < 500 or h < 200 or h > im.size[1] - 8:          # no card, or one that runs off the page
        return None
    im = im.crop(box)
    if im.size[0] != POST_W:
        im = im.resize((POST_W, max(2, round(im.size[1] * POST_W / im.size[0]))), Image.LANCZOS)
    im.save(path, "PNG")
    return im.size


def post_lines(found: list, text: str) -> list:
    """Of the lines read off a post's screenshot, the ones that are the post's own words (not the name, the
    date or the buttons), in order."""
    want = set(tokens(text))
    out = []
    for ln in found or []:
        got = tokens(ln.get("text") or "")
        if len(got) >= 2 and sum(1 for g in got if g in want) / len(got) >= 0.7:
            out.append(ln)
    return out


def capture_post_shot(post: dict, dest: Path, shooter=None, reader=None) -> Optional[dict]:
    """A real screenshot of the post from X's public embed page, cut to its card, with the next reply's
    stand-in under it. None when Chrome is missing, X shows no card there, or the words on the picture are
    not this post's (then the drawn card is used). `shooter(status_id, dest) -> bool` and
    `reader(path) -> {"lines": [...]}` are for tests."""
    from PIL import Image
    if shooter is None:
        chrome = _chrome_bin()
        if not chrome:
            return None
        shooter = lambda sid, out: _embed_shot(chrome, sid, out)            # noqa: E731
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        if not shooter(str(post.get("id") or ""), dest) or not _trim_post(dest):
            dest.unlink(missing_ok=True)
            return None
        read = (reader or ocr_image)(dest)
        lines = post_lines(read.get("lines") or [], post.get("text") or "")
        # The picture must be this post: when the words can be read, most of the post's are on it.
        seen = set(tokens(" ".join(ln.get("text") or "" for ln in read.get("lines") or [])))
        want = tokens(re.sub(r"(?:https?://|pic\.twitter\.com/|t\.co/)\S+", " ", post.get("text") or ""))
        if read.get("lines") and want and sum(1 for w in want if w in seen) / len(want) < 0.5:
            dest.unlink(missing_ok=True)
            return None
        card = Image.open(dest).convert("RGB")
        final = post_tail(card)
        k = card.size[1] / final.size[1]
        final.save(dest, "PNG")
        fixed = [{**ln, "y": round(float(ln.get("y") or 0) * k, 4), "h": round(float(ln.get("h") or 0) * k, 4)} for ln in lines]
        return {"width": final.size[0], "height": final.size[1], "lines": fixed, "text": post.get("text") or "", "shot": "embed"}
    except Exception:
        dest.unlink(missing_ok=True)
        return None


def _capture_status(url: str, dest: Path, fetch=None, shooter=None, reader=None) -> dict:
    """Read one public post and make its picture: a screenshot of X's public embed of it, or the drawn card.
    A deleted, private or limited post does not fall through to a screenshot."""
    status = parse_status_url(url)
    if not status:
        return {"ok": False, "error": _X_NOT_POST, "kind": "x", "reason": "not-post"}
    live = fetch is None                       # (a test passes its own fetch: then nothing touches the network)
    fetch = fetch or _http_get
    endpoints = (
        (_syndication_url(status["id"]), "syndication"),
        (_oembed_url(status["url"]), "oembed"),
    )
    post = None
    last = _fail_post("empty", _X_EMPTY)
    for endpoint, kind in endpoints:
        try:
            got = fetch(endpoint)
            code, body = int(got[0]), got[1] if isinstance(got[1], str) else (got[1] or b"").decode("utf-8", "replace")
        except Exception:
            last = _fail_post("network", _X_NET)
            continue
        parsed = _parse_syndication(code, body) if kind == "syndication" else _parse_oembed(code, body)
        if parsed.get("ok"):
            post = parsed["post"]
            post["id"] = status["id"]
            post["url"] = status["url"]
            if not post.get("handle"):
                post["handle"] = status.get("user") or ""
            break
        last = parsed
        # (X's syndication host turns some clients away with a bare 401/403: that says nothing about the
        # post, so the public oEmbed endpoint is still asked; a tombstone in a 200 reply is the post's own state)
        refused = kind == "syndication" and code in (401, 403)
        if parsed.get("authoritative") and not refused:
            break
    if not post:
        return {"ok": False, "error": last.get("error") or _X_EMPTY, "kind": "x", "reason": last.get("reason") or "empty"}
    drawn = capture_post_shot(post, dest, shooter, reader) if (live or shooter) else None
    if not drawn:
        try:
            drawn = render_proof_card(post, dest, _http_bytes(post.get("avatar") or "") if live else None)
        except Exception:
            dest.unlink(missing_ok=True)
            return {"ok": False, "error": _X_DRAW, "kind": "x", "reason": "draw"}
    return {"ok": True, "kind": "x", "post": post, **drawn}


def _http_bytes(url: str, limit: int = 400_000) -> Optional[bytes]:
    """A small public picture (the post's avatar, from X's own picture host). None when it cannot be had."""
    if not url.startswith("https://pbs.twimg.com/"):
        return None
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ScriptCraftExplainer/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read(limit + 1)
        return raw if 0 < len(raw) <= limit else None
    except Exception:
        return None


def _proof_label(post: dict) -> str:
    name = (post.get("name") or "").strip()
    handle = (post.get("handle") or "").strip()
    if name and handle:
        return f"{name} (@{handle})"[:120]
    if handle:
        return f"@{handle}"[:120]
    return "X post"


def _public_post(post: dict) -> dict:
    return {
        "id": str(post.get("id") or "")[:25],
        "name": (post.get("name") or "")[:80],
        "handle": (post.get("handle") or "")[:15],
        "created": (post.get("created") or "")[:40],
    }


def _quote_media_box(w: int, h: int) -> list:
    """The card fitted into a quote slide's left pane (the same box as a left clip)."""
    pane = [56, 292, 884, 496]
    try:
        from explainer_video import clip_panes, fit_in
        pane = list(clip_panes()["left"])
        return fit_in(pane, max(1, int(w)), max(1, int(h)))
    except Exception:
        return _fit_pane(pane, max(1, int(w)), max(1, int(h)))


def _fit_pane(box: list, w: int, h: int) -> list:
    bx, by, bw, bh = box
    scale = min(bw / max(1, w), bh / max(1, h))
    fw = min(bw, max(2, int(round(w * scale)) // 2 * 2))
    fh = min(bh, max(2, int(round(h * scale)) // 2 * 2))
    return [int(bx + (bw - fw) // 2) // 2 * 2, int(by + (bh - fh) // 2) // 2 * 2, fw, fh]


def _slides_for(project, slides: Optional[list]) -> list:
    if slides is not None:
        return slides
    compile_ = getattr(project, "compile", None)
    data = getattr(project, "data", None) or {}
    if not compile_ or not data.get("current"):
        return []
    try:
        got = compile_() or {}
    except Exception:
        return []
    return got.get("slides") or []


def _captured_proofs(project) -> list:
    out = []
    for item in _items(project):
        if item.get("source") != "x" or not item.get("slide"):
            continue
        phrase = _clean_phrase(item.get("key_phrase") or "")
        if not phrase:
            chosen = set(item.get("chosen") or [])
            phrase = _clean_phrase(" ".join(
                ln.get("text") or "" for ln in item.get("lines") or [] if ln.get("id") in chosen))
        if phrase:
            out.append({"slide": item.get("slide"), "phrase": phrase[:80],
                        "url": item.get("url") or "", "card": True, "place": item.get("place") or ""})
    return out


def _bind_proof(project, aid: str, slides: list, phrase: str) -> dict:
    """Put the card on the slide that says `phrase`. A quote slide uses the left pane."""
    items, index = _find(project, aid)
    item = items[index]
    phrase = _clean_phrase(phrase or item.get("key_phrase") or "")
    slide = _best_slide(phrase, slides) if phrase else None
    if slide is None:
        _save_items(project, items)
        return item
    sid = str(slide.get("id") or "")
    for other in items:
        if other.get("slide") == sid and other.get("id") != aid:
            other["slide"] = ""
            other.pop("place", None)
    item["slide"] = sid
    if phrase:
        item["key_phrase"] = phrase[:80]
    if _quote_slide(slide, phrase):
        item["place"] = "quote-media"
    else:
        item.pop("place", None)
    ids = _mark_key_lines(item.get("lines") or [], phrase)
    if ids:
        item["chosen"] = ids
        item["touched"] = True
    _save_items(project, items)
    return item


# ---------------------------------------------------------------------------
# Capture
# ---------------------------------------------------------------------------

def _chrome_bin() -> str:
    env = os.getenv("SCRIPTCRAFT_CHROME", "").strip()
    if env and Path(env).is_file():
        return env
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    # On a Mac, Chrome is an app, not on the PATH (user 2026-11-30: "Headless Chrome is
    # not installed" while the explainer renders with it): use the renderer's finder.
    try:
        from explainer_video import find_chrome
        hit = find_chrome()
    except Exception:
        hit = None
    return hit[0] if hit else ""


def capture_url(url: str, dest: Path, *, fetch=None, shooter=None, reader=None) -> dict:
    """Save a picture for a public URL. Articles, quote slides and X posts share this.

    A status link is read from the public syndication and oEmbed endpoints
    (no API key) and drawn as a proof card. Any other public page is a
    screenshot. `fetch`, when passed, is `(url) -> (status, body)` so a test
    never touches the network. On failure, `error` says what to do instead.
    """
    problem = url_problem(url)
    if problem:
        return {"ok": False, "error": problem}
    kind = x_link_kind(url)
    if kind == "other":
        return {"ok": False, "error": _X_NOT_POST, "kind": "x", "reason": "not-post"}
    if kind == "status":
        return _capture_status(url, Path(dest), fetch=fetch, shooter=shooter, reader=reader)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    playwright_error = ""
    if _can("playwright"):
        try:
            shot = _capture_playwright(url, dest)
            if shot.get("ok") or shot.get("paywalled"):
                return shot
            playwright_error = shot.get("error") or ""
        except Exception as exc:
            playwright_error = _safe_err(exc)
    chrome = _chrome_bin()
    if not chrome:
        return {"ok": False, "error": playwright_error or _CAPTURE_MISS}
    shot = _capture_chrome(chrome, url, dest)
    if not shot.get("ok") and playwright_error and not shot.get("paywalled"):
        shot["error"] = shot.get("error") or playwright_error
    return shot


def _capture_playwright(url: str, dest: Path) -> dict:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as play:
        browser = play.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1100, "height": 1500})
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
            page.wait_for_timeout(600)
            text = page.inner_text("body")[:8000]
            if paywalled(text):
                return {"ok": False, "error": _PAYWALL_MSG, "paywalled": True}
            page.screenshot(path=str(dest), full_page=False)
        finally:
            browser.close()
    if not dest.is_file() or dest.stat().st_size < 800:
        return {"ok": False, "error": "The capture was empty. Upload a screenshot instead."}
    return {"ok": True}


def _capture_chrome(chrome: str, url: str, dest: Path) -> dict:
    flags = [chrome, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
             "--hide-scrollbars", "--virtual-time-budget=8000"]
    try:
        dom = subprocess.run(flags + ["--dump-dom", url], capture_output=True, text=True, timeout=25)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "The page took too long to load. Upload a screenshot instead."}
    except OSError as exc:
        return {"ok": False, "error": "Headless Chrome could not start. Upload a screenshot instead. " + _safe_err(exc)}
    text = re.sub(r"<[^>]+>", " ", dom.stdout or "")
    if paywalled(text):
        return {"ok": False, "error": _PAYWALL_MSG, "paywalled": True}
    work = dest.parent
    try:
        subprocess.run(flags + ["--window-size=1100,1500", f"--screenshot={dest}", url],
                       capture_output=True, text=True, timeout=25, cwd=str(work))
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "The page took too long to capture. Upload a screenshot instead."}
    if not dest.is_file():
        fallback = work / "screenshot.png"
        if fallback.is_file():
            fallback.replace(dest)
    if not dest.is_file() or dest.stat().st_size < 800:
        return {"ok": False, "error": "The capture was empty. The page may have blocked the screenshot. Upload one instead."}
    return {"ok": True}


# ---------------------------------------------------------------------------
# Project storage
# ---------------------------------------------------------------------------

def _items(project) -> list:
    raw = project.data.get("articles")
    if isinstance(raw, dict):
        raw = raw.get("items")
    return raw if isinstance(raw, list) else []


def _save_items(project, items: list) -> None:
    with project.lock:
        project.data["articles"] = items
        project.save()


def _read_image(raw: bytes, filename: str) -> tuple:
    ext = Path(filename or "").suffix.lower()
    if ext not in ARTICLE_EXTS:
        raise ArticleError("Upload a PNG, JPEG or WebP screenshot.")
    if not raw or len(raw) < 32:
        raise ArticleError("That file is empty.")
    if len(raw) > MAX_BYTES:
        raise ArticleError("That image is over 20 MB. Export a smaller screenshot.")
    try:
        from PIL import Image
        image = Image.open(io.BytesIO(raw))
        image.load()
        width, height = image.size
    except ArticleError:
        raise
    except Exception:
        raise ArticleError("That file is not a PNG, JPEG or WebP image.")
    if width < 16 or height < 16:
        raise ArticleError("That image is too small to read.")
    return ext, width, height


def _store(project, raw: bytes, ext: str) -> tuple:
    folder = project.dir / "articles"
    folder.mkdir(parents=True, exist_ok=True)
    aid = uuid.uuid4().hex[:8]
    name = aid + ext
    (folder / name).write_bytes(raw)
    return aid, name


def _record(project, *, aid: str, name: str, label: str, source: str, url: str, width: int, height: int,
            lines: Optional[list] = None, engine: str = "", key_phrase_text: str = "",
            post: Optional[dict] = None) -> dict:
    if lines is None:
        ocr = ocr_image(project.dir / "articles" / name)
        line_list, engine, err = ocr["lines"], ocr["engine"], ocr["error"]
    else:
        line_list, err = lines, ""
        engine = engine or "card"
    spoken = ""
    try:
        spoken = project.read("spoken.txt") or project.read("script.txt")
    except Exception:
        spoken = ""
    phrase = _clean_phrase(key_phrase_text)
    if phrase:
        chosen = phrase_line_ids(line_list, phrase) or suggest_lines(line_list, spoken)
    else:
        chosen = suggest_lines(line_list, spoken)
    item = {
        "id": aid, "file": name, "name": (label or name)[:120], "source": source, "url": (url or "")[:500],
        "width": width, "height": height, "ocr": engine, "ocr_error": err,
        "lines": line_list, "chosen": chosen, "slide": "", "touched": False,
    }
    if phrase:
        item["key_phrase"] = phrase[:80]
    if post:
        item["post"] = _public_post(post)
    # ✂️ How it shows (2026-12-18): a new post lies sharp on a black field; a new article page is shown as
    # excerpt strips cut out of it over the blurred page. One saved before has no style: the sheet, as it was.
    item["style"] = "peek" if source == "x" else "clips"         # (a post on X peeks up as its scene starts)
    items = _items(project)
    items.append(item)
    _save_items(project, items)
    return item


def add_upload(project, raw: bytes, filename: str, source: str = "upload") -> dict:
    ext, width, height = _read_image(raw, filename)
    if source not in ("upload", "clipboard", "url"):
        source = "upload"
    aid, name = _store(project, raw, ext)
    return _record(project, aid=aid, name=name, label=Path(filename or name).name, source=source,
                   url="", width=width, height=height)


def add_captured(project, url: str, slides: Optional[list] = None, *, fetch=None) -> dict:
    """Capture an article page or an X post. Both use `capture_url`.

    When the script cites that post, the card is placed on the slide that
    says the line. A quote slide keeps it in the left pane.
    """
    problem = url_problem(url)
    if problem:
        raise ArticleError(problem)
    dest_name = uuid.uuid4().hex[:8] + ".png"
    dest = project.dir / "articles" / dest_name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shot = capture_url(url.strip(), dest, fetch=fetch)
    if not shot.get("ok"):
        dest.unlink(missing_ok=True)
        raise ArticleError(shot.get("error") or "Could not capture that page. Upload a screenshot instead.")
    raw = dest.read_bytes()
    try:
        _ext, width, height = _read_image(raw, dest.name)
    except ArticleError:
        dest.unlink(missing_ok=True)
        raise
    if shot.get("kind") == "x":
        post = shot.get("post") or {}
        script = _script(project)
        try:
            spoken = project.read("spoken.txt") or ""
        except Exception:
            spoken = ""
        cite = _cite_for_id(script, post.get("id") or "")
        phrase = (cite or {}).get("phrase") or key_phrase(post.get("text") or "", (script + "\n" + spoken).strip())
        lines = shot.get("lines") or []
        _mark_key_lines(lines, phrase)
        item = _record(project, aid=dest_name[:-4], name=dest_name, label=_proof_label(post), source="x",
                       url=(post.get("url") or url.strip())[:500], width=width, height=height,
                       lines=lines, engine="card", key_phrase_text=phrase, post=post)
        return _bind_proof(project, item["id"], _slides_for(project, slides), phrase)
    return _record(project, aid=dest_name[:-4], name=dest_name, label=url.strip()[:120], source="url",
                   url=url.strip(), width=width, height=height)


def _find(project, aid: str) -> tuple:
    items = _items(project)
    for i, item in enumerate(items):
        if item.get("id") == aid:
            return items, i
    raise ArticleError("That article is no longer in this project.")


def set_chosen(project, aid: str, chosen: list) -> dict:
    items, index = _find(project, aid)
    known = {ln.get("id") for ln in items[index].get("lines") or []}
    items[index]["chosen"] = [c for c in chosen if c in known]
    items[index]["touched"] = True
    _save_items(project, items)
    return items[index]


def assign_article(project, aid: str, slide: str, slides: Optional[list] = None) -> dict:
    items, index = _find(project, aid)
    slide = (slide or "").strip()
    if slide and slides is not None and slide not in {s.get("id") for s in slides}:
        raise ArticleError("That slide is not in this version.")
    for item in items:
        if item.get("slide") == slide and slide and item.get("id") != aid:
            item["slide"] = ""
            item.pop("place", None)
    items[index]["slide"] = slide
    if items[index].get("source") == "x":
        target = next((s for s in slides or [] if s.get("id") == slide), None) if slide else None
        phrase = items[index].get("key_phrase") or ""
        if target and _quote_slide(target, phrase):
            items[index]["place"] = "quote-media"
        else:
            items[index].pop("place", None)
    if slide and not items[index].get("touched"):
        spoken = ""
        for s in slides or []:
            if s.get("id") == slide:
                spoken = s.get("spoken") or ""
                break
        items[index]["chosen"] = suggest_lines(items[index].get("lines") or [], spoken)
    _save_items(project, items)
    return items[index]


STYLES = ("sheet", "clips", "post", "peek")
STYLE_LABELS = {"sheet": "Whole page with highlighter", "clips": "Excerpts cut out of the page", "post": "Post on black",
                "peek": "Peeks up from the bottom"}
# 👀 The post peeks up (user, 2026-12-19: "during the scenes that begin the explanation of the tweet I want the image
# of the X post to peek up from the bottom to show the actual tweet while starting to explain it"). The real post
# rises from the bottom edge as its scene starts, its top (who posted, the first lines) in view over the scene, and
# sinks again after a few seconds. The scene under it plays on: nothing is hidden, in any scene style.
PEEK_S = 7.0                # how long the post stays up
PEEK_IN = 0.35              # after its scene starts
STRIP_MAX = 3               # excerpt strips on screen for one article
STRIP_CONTEXT = 2           # lines of the same paragraph kept above and below the chosen ones
STRIP_LINES = 7             # a strip is at most this many lines tall
BACK_W = 960                # the blurred page behind the strips is kept this wide


def style_of(item: Optional[dict]) -> str:
    """sheet (the whole page, tilted in, highlighter strokes: every article saved before 2026-12-18),
    clips (excerpt strips cut out of the page, over the page blurred and dark) or post (the picture sharp
    in the middle of a black field)."""
    style = (item or {}).get("style") or "sheet"
    return style if style in STYLES else "sheet"


def set_article_style(project, aid: str, style: str) -> dict:
    if style not in STYLES:
        raise ArticleError("Pick how the article shows: the whole page, excerpts, a post on black, or peeking up from the bottom.")
    items, index = _find(project, aid)
    items[index]["style"] = style
    _save_items(project, items)
    return items[index]


def _paragraphs(lines: list) -> list:
    """The page's lines in reading order, grouped where one follows the other closely in the same column."""
    rows = sorted((ln for ln in lines or [] if float(ln.get("h") or 0) > 0),
                  key=lambda ln: (float(ln.get("y") or 0), float(ln.get("x") or 0)))
    if not rows:
        return []
    hs = sorted(float(ln["h"]) for ln in rows)
    lh = hs[len(hs) // 2]
    groups = []
    for ln in rows:
        x0, x1, y0 = float(ln["x"]), float(ln["x"]) + float(ln["w"]), float(ln["y"])
        home = None
        for g in reversed(groups):
            last = g[-1]
            lx0, lx1 = float(last["x"]), float(last["x"]) + float(last["w"])
            gap = y0 - (float(last["y"]) + float(last["h"]))
            over = min(x1, lx1) - max(x0, lx0)
            if -0.5 * lh <= gap <= 1.1 * lh and over > 0.3 * min(x1 - x0, lx1 - lx0):
                home = g
                break
        if home is None:
            groups.append([ln])
        else:
            home.append(ln)
    return groups


def clip_strips(lines: list, cues: list) -> list:
    """✂️ The excerpt strips of a page: [{x, y, w, h (of the picture, 0..1), t, lines: [cue...], ctx: [{x,y,w,h}]}].
    Chosen lines that follow each other in a paragraph share a strip; a few lines of the paragraph around them
    come along so the strip reads as a passage (they are greyed while the chosen ones are lit). At most
    STRIP_MAX strips, in the order they are spoken."""
    cue_of = {c.get("id"): c for c in cues or []}
    if not cue_of:
        return []
    strips = []
    for para in _paragraphs(lines):
        hits = [i for i, ln in enumerate(para) if ln.get("id") in cue_of]
        if not hits:
            continue
        # runs of chosen lines no more than one line apart
        runs, cur = [], [hits[0]]
        for i in hits[1:]:
            if i - cur[-1] <= 2:
                cur.append(i)
            else:
                runs.append(cur)
                cur = [i]
        runs.append(cur)
        for run in runs:
            a, b = run[0], run[-1]
            room = max(0, STRIP_LINES - (b - a + 1))
            a = max(0, a - min(STRIP_CONTEXT, room // 2))
            b = min(len(para) - 1, b + min(STRIP_CONTEXT, room - (run[0] - a)))
            part = para[a:b + 1]
            lh = sorted(float(ln["h"]) for ln in part)[len(part) // 2]
            x0 = min(float(ln["x"]) for ln in para)
            x1 = max(float(ln["x"]) + float(ln["w"]) for ln in para)
            y0 = min(float(ln["y"]) for ln in part)
            y1 = max(float(ln["y"]) + float(ln["h"]) for ln in part)
            px, py = 0.022, lh * 0.75
            box = [max(0.0, x0 - px), max(0.0, y0 - py), min(1.0, x1 + px), min(1.0, y1 + py)]
            mine = [cue_of[ln["id"]] for ln in part if ln.get("id") in cue_of]
            strips.append({"x": round(box[0], 4), "y": round(box[1], 4), "w": round(box[2] - box[0], 4),
                           "h": round(box[3] - box[1], 4), "t": min(float(c.get("t") or 0) for c in mine),
                           "lines": mine,
                           "ctx": [{k: float(ln.get(k) or 0) for k in ("x", "y", "w", "h")} for ln in part
                                   if ln.get("id") not in cue_of]})
    strips.sort(key=lambda sp: (sp["t"], sp["y"]))
    return strips[:STRIP_MAX]


def _strip_tone(image, strip: dict) -> str:
    """The paper colour of a strip (its most common colour), as #rrggbb: context lines are veiled with it."""
    w, h = image.size
    box = (int(strip["x"] * w), int(strip["y"] * h), max(int(strip["x"] * w) + 2, int((strip["x"] + strip["w"]) * w)),
           max(int(strip["y"] * h) + 2, int((strip["y"] + strip["h"]) * h)))
    small = image.crop(box).convert("RGB").resize((48, 24)).quantize(8).convert("RGB")
    colours = small.getcolors(48 * 24) or [(1, (255, 255, 255))]
    r, g, b = max(colours)[1]
    return f"#{r:02x}{g:02x}{b:02x}"


def blurred_back(path: Path) -> str:
    """The page behind its excerpts: small, blurred, dark, with a little noise so the soft picture does not
    band after YouTube re-encodes. A data URI (kept beside the page as <name>.back.jpg)."""
    import random
    from PIL import Image, ImageFilter
    out = path.with_suffix(".back.jpg")
    if not out.is_file() or out.stat().st_mtime < path.stat().st_mtime:
        im = Image.open(path).convert("RGB")
        im = im.resize((BACK_W, max(2, round(im.size[1] * BACK_W / im.size[0]))), Image.LANCZOS)
        im = im.filter(ImageFilter.GaussianBlur(7))
        im = Image.blend(im, Image.new("RGB", im.size, (7, 10, 16)), 0.80)
        rnd = random.Random(11)
        noise = Image.frombytes("L", im.size, bytes(rnd.randint(0, 6) for _ in range(im.size[0] * im.size[1])))
        from PIL import ImageChops
        im = ImageChops.add(im, Image.merge("RGB", [noise, noise, noise]))
        im.save(out, "JPEG", quality=82)
    return _data_uri(out)


def phrase_part(line: dict, phrase: str) -> dict:
    """The line with its box narrowed to the words of `phrase` on it (by their place in the line's text), so a
    post's highlighter marks the cited words and not the whole line. The line as it is when they are not found."""
    text = line.get("text") or ""
    spans = [(m.group(0).lower(), m.start(), m.end()) for m in _TOKEN_RE.finditer(text.lower())]
    want = tokens(phrase)
    best = None
    for i in range(len(spans)):
        for j in range(len(want)):
            n = 0
            while i + n < len(spans) and j + n < len(want) and spans[i + n][0] == want[j + n]:
                n += 1
            # the whole phrase, its start at the end of the line, or its end at the start of the line
            whole = n == len(want)
            head = j == 0 and i + n == len(spans)
            tail = i == 0 and j + n == len(want)
            if n and (whole or head or tail) and (best is None or n > best[0]):
                best = (n, i)
    if not best or not text:
        return line
    a, b = spans[best[1]][1], spans[best[1] + best[0] - 1][2]
    x, w = float(line.get("x") or 0), float(line.get("w") or 0)
    return {**line, "x": round(x + w * a / len(text), 4), "w": round(max(0.01, w * (b - a) / len(text)), 4)}


def style_parts(item: dict, path: Path, cues: list) -> dict:
    """What the page needs to draw an article in its style ({} for the sheet): {"style", "free", ...}."""
    style = style_of(item)
    if style == "post":
        phrase = item.get("key_phrase") or ""
        return {"style": "post", "free": True, "lines": [phrase_part(c, phrase) for c in cues]}
    if style != "clips":
        return {}
    strips = clip_strips(item.get("lines") or [], cues)
    if not strips:
        return {}                                   # nothing chosen to cut out: the whole page, as before
    try:
        from PIL import Image
        image = Image.open(path)
        for sp in strips:
            sp["bg"] = _strip_tone(image, sp)
            r, g, b = (int(sp["bg"][i:i + 2], 16) for i in (1, 3, 5))
            sp["dark"] = (r * 299 + g * 587 + b * 114) / 1000 < 110
        back = blurred_back(path)
    except Exception:
        return {}
    return {"style": "clips", "free": True, "strips": strips, "back": back}


def set_article_spot(project, aid: str, spot: str) -> dict:
    """📐 Arrange (user, 2026-11-30): where the article shows on its slide: a spot
    (shown whole there, the slide beside it), or "" for the middle of the frame
    (the slide's own words hidden while it shows, as before)."""
    from explainer_video import SPOT_BOXES
    spot = (spot or "").strip()
    if spot and spot not in SPOT_BOXES:
        raise ArticleError("Pick one of the spots for the article.")
    items, index = _find(project, aid)
    if spot:
        items[index]["spot"] = spot
    else:
        items[index].pop("spot", None)
    _save_items(project, items)
    return items[index]


def remove_article(project, aid: str) -> None:
    items, index = _find(project, aid)
    file_name = items[index].get("file") or ""
    del items[index]
    _save_items(project, items)
    if file_name:
        page = project.dir / "articles" / Path(file_name).name
        if hasattr(project, "discard"):
            project.discard(page)                    # (kept for the step's ↶ Undo)
        else:
            page.unlink(missing_ok=True)


def reocr(project, aid: str) -> dict:
    items, index = _find(project, aid)
    # A proof card's lines come from the layout, not from OCR. Re-read keeps
    # those boxes and picks the cited line again.
    if items[index].get("source") == "x" and items[index].get("lines"):
        spoken = ""
        try:
            spoken = project.read("spoken.txt") or project.read("script.txt") or ""
        except Exception:
            spoken = ""
        phrase = items[index].get("key_phrase") or key_phrase(
            " ".join(ln.get("text") or "" for ln in items[index]["lines"]), spoken)
        ids = _mark_key_lines(items[index]["lines"], phrase)
        if ids:
            items[index]["chosen"] = ids
        if phrase:
            items[index]["key_phrase"] = _clean_phrase(phrase)[:80]
        items[index]["touched"] = False
        _save_items(project, items)
        return items[index]
    path = project.dir / "articles" / Path(items[index].get("file") or "").name
    if not path.is_file():
        raise ArticleError("The image file is missing.")
    ocr = ocr_image(path)
    items[index]["lines"] = ocr["lines"]
    items[index]["ocr"] = ocr["engine"]
    items[index]["ocr_error"] = ocr["error"]
    items[index]["touched"] = False
    spoken = ""
    try:
        spoken = project.read("spoken.txt") or ""
    except Exception:
        spoken = ""
    items[index]["chosen"] = suggest_lines(ocr["lines"], spoken)
    _save_items(project, items)
    return items[index]


def _words(project) -> list:
    import json
    try:
        return json.loads(project.read("words.json") or "[]")
    except Exception:
        return []


def _script(project) -> str:
    try:
        return project.read("script.txt") or ""
    except Exception:
        return ""


def public_articles(project, slides: Optional[list] = None) -> list:
    out = []
    by_id = {s.get("id"): s for s in slides or []}
    for item in _items(project):
        slide = item.get("slide") or ""
        narration = (by_id.get(slide) or {}).get("spoken") or ""
        if not narration:
            try:
                narration = project.read("spoken.txt") or ""
            except Exception:
                narration = ""
        out.append({
            "id": item.get("id"), "name": item.get("name") or "", "file": f"articles/{item.get('file')}",
            "source": item.get("source") or "upload", "url": item.get("url") or "",
            "width": item.get("width") or 0, "height": item.get("height") or 0,
            "ocr": item.get("ocr") or "", "ocr_error": item.get("ocr_error") or "",
            "lines": item.get("lines") or [], "chosen": item.get("chosen") or [],
            "suggested": suggest_lines(item.get("lines") or [], narration),
            "slide": slide, "spot": item.get("spot") or "",
            "place": item.get("place") or "", "key_phrase": item.get("key_phrase") or "",
            "style": style_of(item),
        })
    return out


def _data_uri(path: Path) -> str:
    mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(path.suffix.lower(), "image/png")
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def fit_cues(times: list, first: float, leave: float, stroke: float = STROKE_S, hold: float = HOLD_AFTER) -> list:
    """When each highlight starts, so that all of them fit the page's time on screen. `times`: when
    their words are spoken, in order. Each stays as near its words as it can; none starts before
    `first` (the sheet has settled); they keep their order with room between them; and the last one
    is fully drawn `hold` seconds before the page leaves at `leave`. A page that is up too briefly
    for all of that shares the time it has: the room between the highlights gives way first (down
    to half a second from one start to the next), then the pause (to a third of it, no less)."""
    if not times:
        return []
    n = len(times)
    limit = leave - stroke - hold                    # the last highlight starts by then
    close = first + 0.5 * (n - 1)                    # the earliest it can start with the others still one after another
    if limit < close:
        limit = max(first, min(close, leave - stroke - hold / 3.0))
    out = [min(max(float(t), first), limit) for t in times]
    gap = stroke + STROKE_PAUSE
    if n > 1 and limit - first < gap * (n - 1):
        gap = max(0.0, (limit - first) / (n - 1))
    for i in range(n - 2, -1, -1):
        out[i] = max(first, min(out[i], out[i + 1] - gap))
    return [round(t, 3) for t in out]


def article_runtime(project, slides: list, clock: Optional[dict] = None) -> list:
    """What the page draws. The image is embedded so the renderer's file page can show it.

    Cue times are wall-clock times. Word timestamps are narration times, so a
    slide after the intro is searched without the pause and the hit is shifted back.
    """
    by_id = {s.get("id"): s for s in slides or []}
    words = _words(project)
    out = []
    taken = {item.get("slide") for item in _items(project)}       # slides with an article of their own
    for item in _items(project):
        slide = by_id.get(item.get("slide") or "")
        path = project.dir / "articles" / Path(item.get("file") or "").name
        if not slide or not path.is_file():
            continue
        wall0, wall1 = float(slide.get("t0") or 0), float(slide.get("t1") or 0)
        narr0, narr1, lag = to_narration(wall0, wall1, clock)
        cues = line_cues(item.get("lines") or [], item.get("chosen") or [], words, narr0, narr1)
        last = None
        for cue in cues:
            # On its words, never before the highlight before it is drawn and has had its pause.
            t = max(cue["t"] + lag, wall0 + ENTRANCE)
            if last is not None:
                t = max(t, last + STROKE_S + STROKE_PAUSE)
            cue["t"] = round(t, 3)
            last = cue["t"]
        # Long enough to read: at least ARTICLE_MIN, and past its last highlight. On a short slide
        # (a hook card) it stays up over the next scene for a few seconds, but never over a video.
        need = max(wall0 + ARTICLE_MIN, (last + STROKE_S + STROKE_PAUSE + READ_S) if last is not None else 0.0)
        stop = wall1 + CARRY_MAX
        for other in slides or []:
            o0 = float(other.get("t0") or 0)
            if o0 >= wall1 - 0.01 and (other.get("kind") in ("intro", "end", "video", "demo") or other.get("id") in taken):
                stop = min(stop, o0)
                break
        show1 = max(wall1, min(need, stop))
        for cue, t in zip(cues, fit_cues([c["t"] for c in cues], wall0 + ENTRANCE, show1)):
            cue["t"] = t
        spot = item.get("spot") or ""
        box = None
        if not spot and style_of(item) == "peek":       # 👀 up from the bottom as the scene starts, then down again
            t0 = wall0 + min(PEEK_IN, max(0.0, (wall1 - wall0) / 4))
            out.append({"id": item.get("id"), "slide": slide.get("id"), "src": _data_uri(path),
                        "w": int(item.get("width") or 0), "h": int(item.get("height") or 0),
                        "t0": round(t0, 3), "t1": round(max(t0 + 1.5, min(wall1, t0 + PEEK_S)), 3),
                        "lines": [], "accent": ACCENT, "spot": "", "box": None, "style": "peek", "peek": True, "free": True})
            continue
        if spot:
            from explainer_video import SPOT_BOXES, spot_fit
            if spot in SPOT_BOXES:
                box = spot_fit(spot, int(item.get("width") or 1) or 1, int(item.get("height") or 1) or 1)
        elif (item.get("place") or "") == "quote-media":
            box = _quote_media_box(int(item.get("width") or 1) or 1, int(item.get("height") or 1) or 1)
        out.append({
            "id": item.get("id"), "slide": slide.get("id"), "src": _data_uri(path),
            "w": int(item.get("width") or 0), "h": int(item.get("height") or 0),
            "t0": float(slide.get("t0") or 0), "t1": round(show1, 3),
            # read1: when it has been read (its highlights drawn, a pause, time to read): a 3D scene's
            # camera stays on the page until then (explainer_scenes3d.stand_articles).
            "read1": round(min(show1, need), 3),
            # own1: where its own slide ends (after that it is carried over the next scene).
            "own1": float(slide.get("t1") or 0), "stroke": STROKE_S,
            "lines": cues, "accent": ACCENT,
            # In a spot: [x, y, w, h] (whole, the slide stays beside it); None: the middle, over the slide.
            "spot": spot if box else "", "box": box,
            # ✂️ In the middle of the frame (no spot): excerpt strips over the blurred page, or a post on black.
            **({} if box else style_parts(item, path, cues)),
        })
    return out


def public_emphasis(project, slides: list, html: str = "", clock: Optional[dict] = None) -> dict:
    prefs = emphasis_prefs(project.data)
    wav = project.dir / "narration.wav"
    marks = collect_marks(_script(project), slides, _words(project), wav if wav.is_file() else None, prefs, html, clock,
                          _captured_proofs(project))
    return {"enabled": prefs["enabled"], "slides": prefs["slides"], "marks": marks}


def emphasis_runtime(project, slides: list, html: str = "", clock: Optional[dict] = None) -> dict:
    prefs = emphasis_prefs(project.data)
    wav = project.dir / "narration.wav"
    marks = collect_marks(_script(project), slides, _words(project), wav if wav.is_file() else None, prefs, html, clock,
                          _captured_proofs(project))
    return {"marks": drawable_marks(marks, slides), "accent": ACCENT}


def page_layers(project, compiled: dict) -> tuple:
    slides = compiled.get("slides") or []
    html = compiled.get("html") or ""
    clock = compiled.get("clock") or {}
    return article_runtime(project, slides, clock), emphasis_runtime(project, slides, html, clock)


def _mutate_prefs(project, fn) -> dict:
    with project.lock:
        prefs = emphasis_prefs(project.data)
        fn(prefs)
        project.data["emphasis"] = prefs
        project.save()
        return prefs


def set_emphasis_global(project, enabled: bool) -> dict:
    return _mutate_prefs(project, lambda prefs: prefs.__setitem__("enabled", bool(enabled)))


def set_emphasis_slide(project, slide: str, enabled: bool) -> dict:
    slide = (slide or "").strip()
    if not slide:
        raise ArticleError("Pick a slide.")

    def apply(prefs, _slide=slide, _enabled=bool(enabled)):
        prefs["slides"][_slide] = _enabled

    return _mutate_prefs(project, apply)


def remove_emphasis(project, slide: str, phrase: str) -> dict:
    slide, phrase = (slide or "").strip(), _clean_phrase(phrase)
    if not slide or not phrase:
        raise ArticleError("Pick the emphasis to remove.")

    def apply(prefs, _slide=slide, _phrase=phrase):
        key = (_slide, norm_phrase(_phrase))
        prefs["removed"] = [x for x in prefs["removed"]
                            if (str(x.get("slide") or ""), norm_phrase(x.get("phrase") or "")) != key]
        prefs["removed"].append({"slide": _slide, "phrase": _phrase[:80]})
        prefs["added"] = [x for x in prefs["added"]
                          if not (str(x.get("slide") or "") == _slide and norm_phrase(x.get("phrase") or "") == key[1])]

    return _mutate_prefs(project, apply)


def add_emphasis(project, slide: str, phrase: str, known: Optional[set] = None) -> dict:
    slide, phrase = (slide or "").strip(), _clean_phrase(phrase)
    if not slide or not tokens(phrase):
        raise ArticleError("Type the word or phrase and pick its slide.")
    if known is not None and slide not in known:
        raise ArticleError("That slide is not in this version.")

    def apply(prefs, _slide=slide, _phrase=phrase[:80]):
        key = (_slide, norm_phrase(_phrase))
        prefs["removed"] = [x for x in prefs["removed"]
                            if (str(x.get("slide") or ""), norm_phrase(x.get("phrase") or "")) != key]
        if not any(str(x.get("slide") or "") == _slide and norm_phrase(x.get("phrase") or "") == key[1]
                   for x in prefs["added"]):
            prefs["added"].append({"slide": _slide, "phrase": _phrase})

    return _mutate_prefs(project, apply)
