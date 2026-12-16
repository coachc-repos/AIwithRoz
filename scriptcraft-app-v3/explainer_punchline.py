"""⚡ Punch lines: now and then, a punchy spoken sentence shows on screen in big stylized words.

The user (2026-12-15): "if there is not a visual being animated or drawn you can just have the caption of the
scripts being read in stylized words on the screen from time to time (at random). Not very often but when
there is a punchy dialog to read."

The app picks a few short, punchy sentences of the narration (a question, an exclamation, a number, a flat
contrast), far apart, and gives the page each one's words with their times. The page shows a line only where
nothing on its slide is coming in while it is spoken (runtime.js placePunch): the frame dims a little and the
sentence stands in big capitals, each word on as it is said, the key words in the accent colour. The words
are the narration's own, whole and unchanged. No model call.

Only the standard library is imported at load.
"""
from __future__ import annotations

import re
from typing import Optional

OFF_KEY = "punch_lines_off"     # project.data: True turns them off for the video
MIN_WORDS, MAX_WORDS = 3, 9
MAX_SECONDS = 4.4
MIN_GAP = 38.0                  # seconds between two lines
PER_MINUTE = 1.0                # at most this many a minute of video ...
MOST = 8                        # ... and this many in all
MIN_SCORE = 3
TAIL = 0.55                     # a line stays this long after its last word
_STRONG = re.compile(r"^(never|nobody|nothing|no|not|cannot|can't|won't|don't|didn't|isn't|zero|none|every|everyone|everything|always|only|free|wrong|"
                     r"broke|broken|failed|fails|worked|works|wins|won|lost|loses|dead|gone|real|really|"
                     r"exactly|finally|still|again|twice|double|half|first|last|biggest|worst|best|"
                     r"why|how|what|stop|wait|look|listen)$", re.I)
_NUMBER = re.compile(r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|hundred|"
                     r"thousand|million|billion|percent|dollars?)\b", re.I)
_END = re.compile(r"[.!?…][\"”’')\]]*$")


def on(data: Optional[dict]) -> bool:
    return not bool((data or {}).get(OFF_KEY))


def set_on(project, value: bool) -> None:
    with project.lock:
        if on(project.data) != bool(value):
            if value:
                project.data.pop(OFF_KEY, None)
            else:
                project.data[OFF_KEY] = True
            project.save()


def sentences(words: list) -> list:
    """[[word, t], ...] split into sentences at the narration's own stops: [{"words": [[w, t]], "end": mark}]."""
    out, cur = [], []
    for w, t in words or []:
        w = str(w or "").strip()
        if not w:
            continue
        cur.append([w, float(t)])
        if _END.search(w):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def score(sentence: list) -> int:
    """How punchy a sentence is: a question or an exclamation, a number, a flat strong word, and short."""
    text = [w for w, _t in sentence]
    n = len(text)
    if not (MIN_WORDS <= n <= MAX_WORDS):
        return 0
    last = text[-1]
    s = 0
    if "?" in last or "!" in last:
        s += 3
    if any(_NUMBER.search(w) for w in text):
        s += 2
    strong = sum(1 for w in text if _STRONG.match(re.sub(r"[^A-Za-z']", "", w.replace("’", "'"))))
    s += min(3, strong * 2)
    if n <= 7:
        s += 1
    if last.endswith(",") or not _END.search(last):
        return 0                    # not a whole sentence
    return s


def _busy(compiled: dict, t0: float, t1: float) -> bool:
    """A presenter that fills the frame or a half is on screen then: the line would lie over her."""
    for w in compiled.get("host_windows") or []:
        try:
            a, b = float(w.get("t0") or 0), float(w.get("t1") or 0)
        except (TypeError, ValueError):
            continue
        if str(w.get("layout") or "") not in ("pip", "pip-off") and min(b, t1) - max(a, t0) > 0.05:
            return True
    return False


def payload(project, compiled: dict, skip=None) -> list:
    """[{"slide", "t0", "t1", "words": [[word, video seconds]], "score"}] for the lines this video may show,
    in time order: every punchy sentence (the page leaves out the ones whose slide is busy, then keeps the
    punchiest, far apart: see limits and pick). `skip`: slides
    that play something of their own (a clip, a quote with its speaker, a simulated demo, a picture in a spot)."""
    if not on(project.data):
        return []
    import explainer_freescene as _free
    import explainer_video as xv
    skip = {str(x) for x in (skip or ())}
    hidden = set(xv.hidden_slides_of(project.data)) if hasattr(xv, "hidden_slides_of") else set()
    words_all = xv.load_words(project)
    found = []
    for m in compiled.get("slides") or []:
        sid = str(m.get("id"))
        if (sid in skip or sid in hidden or m.get("insert") or m.get("new_slide")
                or m.get("kind") in ("intro", "end", "video", "demo", "hook-card", "credibility")
                or str(m.get("demo") or "").strip()):
            continue
        t0, t1 = float(m["t0"]), float(m["t1"])
        n0 = t0 - xv.narr_lag(compiled.get("clock"), t0)
        for sent in sentences(_free.scene_words(words_all, n0, n0 + (t1 - t0))):
            # (a slide's last sentence ends with the slide: the line leaves with it)
            a, b = t0 + sent[0][1], min(t0 + sent[-1][1] + TAIL, t1 - 0.02)
            sc = score(sent)
            # Whole on its own slide, after the slide has come in, and short enough to read at a glance.
            if sc < MIN_SCORE or a < t0 + 0.9 or b - a < 0.9 or b - a > MAX_SECONDS or _busy(compiled, a, b):
                continue
            found.append({"slide": sid, "t0": round(a, 3), "t1": round(b, 3), "score": sc,
                          "words": [[w, round(t0 + t, 3)] for w, t in sent]})
    return sorted(found, key=lambda c: c["t0"])[:60]


def limits(compiled: dict) -> dict:
    """How many lines a video shows and how far apart: {"most", "gap"}."""
    total = float((compiled or {}).get("duration") or 0)
    return {"most": int(max(1, min(MOST, total / 60.0 * PER_MINUTE))), "gap": MIN_GAP}


def pick(lines: list, most: int, gap: float) -> list:
    """The lines that play, of the ones that may: the punchiest first, at least `gap` seconds apart, `most` in
    all, in time order. (The page does the same after it has left out the lines whose slide is busy.)"""
    picked = []
    for cand in sorted(lines, key=lambda c: (-c["score"], c["t0"])):
        if len(picked) >= most:
            break
        if all(abs(cand["t0"] - p["t0"]) >= gap for p in picked):
            picked.append(cand)
    return sorted(picked, key=lambda c: c["t0"])
