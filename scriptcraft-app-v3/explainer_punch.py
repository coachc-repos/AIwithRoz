"""🔎 Zoom punch: a quick push in on the presenter when she makes a point.

The creator, 2026-12-11: "for scenes with Roz full screen I want a quick zoom punch when a point
is emphasized like youtube videos do."

Where the presenter fills the frame, the picture jumps a little closer for the sentence that
carries the point and comes back when it ends. The sentences are picked from the narration:
a word she stresses (louder and higher or longer in the audio), a number, a contrast ("not",
"only", "but"), her own view ("I think"). No model call; the same in the preview and in a render.

Times here are on the narration's clock (seconds into narration.wav).
"""
from __future__ import annotations

import re
from typing import Optional

ZOOM = 1.14                 # how far the picture pushes in
RAMP = 0.12                 # seconds to get there and back (three or four frames: a punch, not a drift)
FOCUS = (0.5, 0.36)         # the point that stays still: her face, a little above the middle
MIN_WINDOW = 5.0            # a full-screen stretch shorter than this gets no punch
MIN_HOLD, MAX_HOLD = 1.1, 7.0
GAP = 1.6                   # seconds at normal size between two punches
LEAD = 1.2                  # the stretch opens at normal size for at least this long
SHARE = 0.5                 # at most this much of a stretch is pushed in
SCORE_MIN = 1.5
_END = re.compile(r"[.!?…][\"'”’)\]*_]*$")
_NUMBER = re.compile(r"\d|\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand|million|billion|"
                     r"trillion|percent|dollars?|half|double|twice)\b", re.I)
_CONTRAST = re.compile(r"\b(not|never|no|nobody|nothing|none|only|but|still|every|always|cannot|wrong|instead|"
                       r"without|worse|better|more|less|most|least|matters)\b", re.I)
_VIEW = re.compile(r"\b(i think|i disagree|i agree|my take|my position|in my (view|opinion)|i (would|will) (not )?|"
                   r"i care|i accept|i object|here is (what|how|the))", re.I)


def punch_on(data: Optional[dict]) -> bool:
    return (data or {}).get("host_punch", True) is not False


def sentences(words: list, t0: float, t1: float) -> list:
    """The whole sentences that start and end inside t0..t1: [{t0, t1, text, i0, i1}]."""
    out, cur = [], []
    for i, w in enumerate(words or []):
        s = float(w.get("start") or 0)
        if s < t0 - 0.02 or (s >= t1 and not cur) or s >= t1 + 1.5:
            cur = [] if s >= t1 + 1.5 else cur
            continue
        cur.append(i)
        if _END.search(str(w.get("text") or "")):
            a, b = float(words[cur[0]]["start"]), float(words[cur[-1]]["end"])
            starts_clean = cur[0] == 0 or _END.search(str(words[cur[0] - 1].get("text") or ""))
            if starts_clean and b <= t1 + 1.5:       # (a sentence the cut lands just inside of still counts)
                out.append({"t0": a, "t1": b, "i0": cur[0], "i1": cur[-1] + 1,
                            "text": " ".join(str(words[k].get("text") or "") for k in cur)})
            cur = []
    return out


def score(sentence: dict, stressed: set) -> float:
    """How much a sentence carries a point."""
    text = re.sub(r"[*_]", "", sentence["text"])
    s = 0.0
    if any(sentence["i0"] <= i < sentence["i1"] for i in stressed):
        s += 2.0
    if _NUMBER.search(text):
        s += 1.5
    if _CONTRAST.search(text):
        s += 1.0
    if _VIEW.search(text):
        s += 1.0
    if s and len(text.split()) <= 8:               # (a short sentence that has a cue lands harder)
        s += 0.5
    return s


def window_punches(words: list, t0: float, t1: float, stressed: Optional[set] = None) -> list:
    """The punches of one full-screen stretch (narration seconds): [[a, b], ...]."""
    if t1 - t0 < MIN_WINDOW:
        return []
    sents = [s for s in sentences(words, t0, t1) if s["t0"] >= t0 + LEAD]
    if not sents:
        return []
    ranked = sorted(sents, key=lambda s: (-score(s, stressed or set()), s["t0"]))
    best = [s for s in ranked if score(s, stressed or set()) >= SCORE_MIN]
    if not best and (t1 - t0 >= 12.0 or score(ranked[0], stressed or set()) >= 1.0):
        best = ranked[:1]                           # no clear point: the stretch's strongest sentence
    out, used = [], 0.0
    for s in best:
        a = max(t0 + LEAD, s["t0"] - 0.06)
        b = min(s["t1"] + 0.18, a + MAX_HOLD)
        if b >= t1 - 0.6:                           # it ends with the stretch: stay in until the cut, no pop back before it
            b = t1 + 1.0
        held = min(b, t1) - a
        if held < MIN_HOLD or (out and used + held > SHARE * (t1 - t0) + 0.5):      # (the first one always fits)
            continue
        if any(a < y + GAP and b > x - GAP for x, y in out):
            continue
        out.append([round(a, 3), round(b, 3)])
        used += held
    return sorted(out)


def _stressed(project, words: list, spans: list) -> set:
    """Indexes of the words she stresses inside the full-screen stretches (from the audio; none on any failure)."""
    try:
        import explainer_articles as xa
        wav = project.dir / "narration.wav"
        levels = xa._levels_for(wav, words)
        if not levels:
            return set()
        by_time = {round(float(w.get("start") or 0), 3): i for i, w in enumerate(words)}
        out = set()
        for t0, t1 in spans:
            k = t0
            while k < t1:                           # (a few standouts per ten seconds, not two per stretch)
                for hit in xa.emphasis_from_audio(wav, words, k, min(t1, k + 10.0), levels):
                    i = by_time.get(round(float(hit.get("t") or 0), 3))
                    if i is not None:
                        out.add(i)
                k += 10.0
        return out
    except Exception:  # noqa: BLE001 - the words alone still pick the sentences
        return set()


def full_spans(compiled: dict) -> list:
    """The stretches where the presenter fills the frame, on the narration's clock: [(t0, t1, lag)]."""
    out = []
    for w in (compiled or {}).get("host_windows") or []:
        if w.get("layout") != "full" or w.get("pending") or w.get("insert") or w.get("still") is not None:
            continue
        lag = float(w.get("narr_lag") or 0)
        out.append((float(w["t0"]) - lag, float(w["t1"]) - lag, lag))
    return out


def punches(project, compiled: dict) -> list:
    """Every punch of the video, on the narration's clock: [[a, b], ...]. [] when it is off."""
    if not punch_on(project.data):
        return []
    spans = full_spans(compiled)
    if not spans:
        return []
    import json
    words = json.loads(project.read("words.json") or "[]")
    stressed = _stressed(project, words, [(a, b) for a, b, _lag in spans])
    out = []
    for a, b, _lag in spans:
        out += window_punches(words, a, b, stressed)
    return sorted(out)


def zoom_expr(items: list, origin: float, var: str = "in_time") -> str:
    """An ffmpeg expression for the zoom at a moment of one piece of footage: `items` are the punches
    [[a, b]] in narration seconds, `origin` the narration second the piece's first frame shows."""
    parts = [f"clip(({var}-{a - origin:.3f})/{RAMP},0,1)*clip(({b - origin:.3f}-{var})/{RAMP},0,1)" for a, b in items]
    return f"1+{ZOOM - 1:.3f}*min(1,{'+'.join(parts)})" if parts else "1"


def punch_filter(items: list, origin: float, s: float, e: float, w: int, h: int, fps: int) -> str:
    """The filter that pushes a full-frame piece of footage (shown for narration seconds s..e, decoded
    from `origin`) in and out at its punches; '' when none falls in it."""
    near = [[a, b] for a, b in items if a < e and b > s]
    if not near:
        return ""
    z = zoom_expr(near, origin)
    return (f"zoompan=z='{z}':x='(iw-iw/zoom)*{FOCUS[0]}':y='(ih-ih/zoom)*{FOCUS[1]}':d=1:s={w}x{h}:fps={fps},")
