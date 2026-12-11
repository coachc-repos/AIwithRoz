"""Illustrated demo scenes for the explainer.

A demo beat used to be a recording laid over the whole frame, so the title,
the callout and the first moments of the click disappeared under it. This
draws the recording the way the reference demos do: an app window (traffic
lights, a title tab, grey skeleton bars) and one live element, a new picture
every few seconds, one short label, and a cursor that glides to the click.

The picture is driven by a real capture when one exists (the plan steps and
the run's click boxes in explainer_demo). With no capture, the same window is
built from the slide's own demo note, so the final render shows it too.

Only the standard library is imported at load. Pillow is used later, and only
to paint the cursor the renderer lays on top of a recording.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

# The same clocks the recorder uses, so a click on the mockup lands where the
# capture's click lands. Imported lazily below if the module is present; the
# numbers here match explainer_demo and are what the tests lock.
CURSOR_MOVE = 0.65
LAND = 0.35

BEAT_LO = 3.0
BEAT_HI = 4.0
LABEL_LO = 1
LABEL_HI = 6
KINDS = ("bars", "ring", "nodes", "text")

# Stage pixels, 1920x1080. The window owns the right side. The presenter, when
# she is in a corner, is parked at PIP_AWAY (bottom left) for these slides so
# she is not on the demo. PIP_HOME is the corner she uses on every other slide.
PIP_HOME = (1296, 694, 544, 306)
PIP_AWAY = (80, 694, 544, 306)
WINDOW = (720, 128, 1080, 820)     # the illustrated app window
SCREEN = (744, 200, 1032, 716)     # the page inside it, where a recording sits
SCREEN_RADIUS = 12
LABEL_BOX = (120, 148, 540, 96)    # the one label, top left, clear of PIP_AWAY

# Spoken lines that ask for a screen demo. Kept in step with explainer_video._DEMO_HINT.
DEMO_HINT = re.compile(
    r"\b(?:let me show you|here'?s how|i(?:'|’)ll show you|watch this|"
    r"walk you through|step by step|on the screen)\b",
    re.I,
)
# A word keeps what is written inside it ("Q3.5", "AI-driven", "don't", "35%"): cut at every dot, a name read
# "Q3 5" and an address "https duckduckgo com".
_WORD = re.compile(r"[A-Za-z0-9]+(?:[.'’\-][A-Za-z0-9]+)*%?")
_STOP = {"the", "a", "an", "to", "of", "for", "and", "on", "in", "your", "you",
         "it", "is", "this", "that", "with", "from"}


def _clocks() -> "tuple[float, float]":
    """CURSOR_MOVE and LAND from the recorder when that module imports."""
    try:
        import explainer_demo as xd
        return float(xd.CURSOR_MOVE), float(xd.LAND)
    except Exception:
        return CURSOR_MOVE, LAND


def is_demo_slide(slide: Optional[dict]) -> bool:
    """A slide that should be the illustrated demo, not a full-frame recording."""
    if not isinstance(slide, dict):
        return False
    if str(slide.get("kind") or "").lower() == "demo":
        return True
    if str(slide.get("demo") or "").strip():
        return True
    # A slide that plays as a 3D scene is not turned into a demo window by a phrase in its words (user,
    # 2026-12-04, of a 3D scene whose narration says "Later I'll show you that an action did follow it": a
    # browser window lay over its drawing and "the scene doesn't go into 3D when selected").
    if slide.get("plays3d"):
        return False
    return bool(DEMO_HINT.search(str(slide.get("spoken") or "")))


def boxes_clear() -> bool:
    """The window, the label and the parked presenter do not cover each other,
    and the window does sit on the presenter's usual corner (so she has to move)."""
    def hit(a, b) -> bool:
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by

    def inside(inner, outer) -> bool:
        ix, iy, iw, ih = inner
        ox, oy, ow, oh = outer
        return ix >= ox and iy >= oy and ix + iw <= ox + ow and iy + ih <= oy + oh

    return (inside(SCREEN, WINDOW) and not hit(WINDOW, PIP_AWAY) and not hit(LABEL_BOX, PIP_AWAY)
            and not hit(LABEL_BOX, WINDOW) and hit(WINDOW, PIP_HOME))


def beat_spans(dur: float) -> list:
    """Cuts of `dur` seconds. Each cut is 3 to 4 seconds when the slide is long
    enough to divide that way. A shorter slide is one cut, and a slide that
    cannot be split into pieces of at least 3 seconds is split so no piece is
    longer than 4."""
    dur = max(0.0, float(dur or 0))
    if dur <= 0.05:
        return []
    if dur <= BEAT_HI:
        return [(0.0, round(dur, 3))]
    n = max(1, int(dur // BEAT_LO))
    while dur / n > BEAT_HI + 1e-9:
        n += 1
    while n > 1 and dur / n < BEAT_LO - 1e-9:
        n -= 1
    if dur / n > BEAT_HI + 1e-9:
        n = max(n, int(round(dur / BEAT_HI + 0.499)))
    spans = []
    for i in range(n):
        a = dur * i / n
        b = dur if i == n - 1 else dur * (i + 1) / n
        spans.append((round(a, 3), round(b, 3)))
    return spans


def fit_label(text: str, fallback: str = "") -> str:
    """One to six words of `text`, never a sentence: up to six words stay as written; a longer caption loses
    its filler words first, then its tail. No words: `fallback` ("" by default: no label is shown; words are
    not made up to fill the place, and a one-word caption stays one word)."""
    raw = _WORD.findall(text or "")
    if not raw:
        return " ".join(_WORD.findall(fallback or "")[:LABEL_HI])
    if len(raw) <= LABEL_HI:
        return " ".join(raw)
    words = [w for w in raw if w.lower() not in _STOP]
    return " ".join((words if len(words) >= 2 else raw)[:LABEL_HI])


# What a label may be made from: the words the recorder wrote FOR VIEWERS as it acted (the caption of what it
# clicked, pointed at or highlighted, and the text it typed on camera). Never the step's instruction, the slide's
# production note or the narration: those are written for the recorder, the builder and the ear (user, 2026-12-05,
# of a slide whose label read "Open https duckduckgo com search Progress": "the text shows instructions for the
# demo"; the window's tab had the same fault on 2026-12-03, "Scroll the").
CAPTION_KINDS = ("click", "type", "focus", "read")
_NOT_A_CAPTION = re.compile(r"^(?:https?://|www\.)|^(?:a|div|span|button|input|link|img|svg|li|p)$", re.I)


def step_caption(step: Optional[dict], events: Optional[list]) -> str:
    """What the recording shows during `step`, in the recorder's own caption: the thing it clicked, pointed at
    or highlighted, or the text it typed. "" for a step that only scrolled or opened a page, and for a step
    that was planned but not recorded."""
    events = events or []
    for k in (step or {}).get("events") or []:
        if isinstance(k, bool) or not isinstance(k, int) or k < 0 or k >= len(events):
            continue
        ev = events[k] or {}
        text = re.sub(r"\s+", " ", str(ev.get("label") or "")).strip()
        if ev.get("kind") in CAPTION_KINDS and len(text) >= 3 and not _NOT_A_CAPTION.search(text):
            return text
    return ""


def _clamp(v: float, lo: float = 0.08, hi: float = 0.92) -> float:
    return max(lo, min(hi, float(v)))


def _kind(step: Optional[dict], index: int, prev: str) -> str:
    do = str((step or {}).get("do") or "")
    low = do.lower()
    if re.search(r"\b(type|enter|write|name)\b", low):
        kind = "text"
    elif re.search(r"\bscroll\b", low):
        kind = "bars"
    elif re.search(r"\d\s*%|\bpercent\b|\blimit\b", low):
        kind = "ring"
    elif step and re.search(r"\b(click|press|open|choose|select|tap)\b", low):
        kind = "nodes"
    else:
        kind = KINDS[index % len(KINDS)]
    if kind == prev:
        kind = KINDS[(KINDS.index(kind) + 1) % len(KINDS)]
    return kind


def _value(step: Optional[dict], index: int) -> float:
    do = str((step or {}).get("do") or "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", do)
    if m:
        return max(0.08, min(1.0, float(m.group(1)) / 100.0))
    return round(0.35 + 0.15 * (index % 4), 3)


def _point(step: Optional[dict], events: list, index: int) -> "tuple[float, float]":
    spots = ((0.30, 0.40), (0.70, 0.36), (0.52, 0.64), (0.38, 0.72), (0.76, 0.56))
    if step and events:
        for k in step.get("events") or []:
            if isinstance(k, bool) or not isinstance(k, int) or k < 0 or k >= len(events):
                continue
            ev = events[k] or {}
            box = ev.get("box")
            if ev.get("kind") in ("click", "type", "focus") and isinstance(box, (list, tuple)) and len(box) >= 4:
                return _clamp((float(box[0]) + float(box[2]) / 2) / 1920.0), _clamp(
                    (float(box[1]) + float(box[3]) / 2) / 1080.0)
    return spots[index % len(spots)]


def page_title(slide: dict, steps: Optional[list], events: Optional[list]) -> str:
    """The name of the page the recording is on during `slide`: the page's own title when the
    recorder saved it, else the words of the link that opened it. "" when it never left the
    start page."""
    steps, events = steps or [], events or []
    sid = slide.get("id") or ""
    mine = [i for i, st in enumerate(steps) if (st or {}).get("slide") == sid]
    last = max(mine) if mine else len(steps) - 1
    best = ""
    for ev in events:
        if not isinstance(ev, dict) or ev.get("kind") != "nav":
            continue
        try:
            k = int(ev.get("step"))
        except (TypeError, ValueError):
            continue
        if k > last:
            break
        name = str(ev.get("title") or "").strip()
        if not name and 0 <= k < len(steps):
            clicks = [a for a in (steps[k] or {}).get("actions") or []
                      if isinstance(a, dict) and a.get("tool") == "click" and (a.get("loc") or {}).get("name")]
            if clicks:
                name = str(clicks[-1]["loc"]["name"]).strip()
        if name:
            best = name
    return re.sub(r"\s+", " ", best)[:70]


def _title(slide: dict, plan: Optional[dict], steps: Optional[list] = None, events: Optional[list] = None) -> str:
    """The window's tab (user, 2026-12-03: "Scroll the" was "incorrect"): the page's name, as a
    browser tab shows it; else the site; never words cut from the slide's note."""
    name = page_title(slide, steps, events)
    if name:
        return name
    url = str((plan or {}).get("start_url") or "").strip()
    host = ""
    if url:
        try:
            import explainer_demo as xd
            host = xd._site(url)
        except Exception:
            host = ""
    if host and host != "localhost":
        return host[:40]
    return "Demo"


def _steps_for(slide: dict, steps: list) -> list:
    sid = slide.get("id") or ""
    return [s for s in steps or [] if (s or {}).get("slide") == sid]


def _targets(steps: list, dur: float) -> list:
    """Where each step's click should land, in seconds from the slide start.
    The recorder's own spread is used when it imports; otherwise the steps
    are spaced evenly across the slide."""
    if not steps:
        return []
    try:
        import explainer_demo as xd
        return list(xd.slide_targets(steps, {"t0": 0.0, "t1": dur}))
    except Exception:
        n = len(steps)
        return [dur * (i + 1) / (n + 1) for i in range(n)]


def scene_for_slide(slide: dict, steps: Optional[list] = None, events: Optional[list] = None,
                    plan: Optional[dict] = None) -> dict:
    """One illustrated window for `slide`. `steps` are the capture's steps
    (plan or run); `events` are the run's clicks, with boxes in 1920x1080."""
    t0 = float(slide.get("t0") or 0)
    t1 = float(slide.get("t1") or (t0 + 4))
    dur = max(0.5, t1 - t0)
    move, land = _clocks()
    mine = _steps_for(slide, steps or [])
    targets = _targets(mine, dur)
    spans = beat_spans(dur)
    # A step lands on the beat that contains its click. Empty beats take a
    # step that has not landed yet.
    picked = [None] * len(spans)
    claimed = set()
    for k, tv in enumerate(targets):
        for i, (a, b) in enumerate(spans):
            if picked[i] is None and a - 0.05 <= tv < b + 0.05:
                picked[i] = k
                claimed.add(k)
                break
    for i, (a, b) in enumerate(spans):
        if picked[i] is not None:
            continue
        free = [k for k in range(len(mine)) if k not in claimed]
        if not free:
            continue
        k = min(free, key=lambda j: abs(targets[j] - (a + b) / 2))
        picked[i] = k
        claimed.add(k)
    beats, prev_kind, prev_pt = [], "", (0.18, 0.22)
    for i, (a, b) in enumerate(spans):
        step = mine[picked[i]] if picked[i] is not None else None
        kind = _kind(step, i, prev_kind)
        # The label names what the recording shows (see step_caption); with nothing recorded there is none,
        # and the slide's own words stand alone.
        label = fit_label(step_caption(step, events))
        if kind == "text" and not label:        # (a typed line needs its words: another drawing, not an empty field)
            kind = "bars" if prev_kind != "bars" else "nodes"
        pt = _point(step, events or [], i)
        click = min(b - 0.12, max(a + 0.12, a + land))
        beats.append({
            "t": round(a, 3), "dur": round(b - a, 3), "label": label, "kind": kind,
            "text": label if kind == "text" else "",
            "value": _value(step, i), "live": i % 4,
            "from": [round(prev_pt[0], 3), round(prev_pt[1], 3)],
            "to": [round(pt[0], 3), round(pt[1], 3)],
            "move0": round(max(0.0, click - move), 3),
            "move1": round(click, 3),
            "click": round(click, 3),
        })
        prev_kind, prev_pt = kind, pt
    return {
        "slide": slide.get("id") or "", "t0": round(t0, 3), "t1": round(t1, 3),
        "title": _title(slide, plan, steps, events),
        "window": list(WINDOW), "screen": list(SCREEN), "label_box": list(LABEL_BOX),
        "beats": beats,
    }


def wants_mockup(slide: dict, clips: Optional[list] = None) -> bool:
    """The illustrated window, not the plain slide. A recorder clip counts
    even when the slide was not marked, because that clip is the demo."""
    if is_demo_slide(slide):
        return True
    sid = slide.get("id") or ""
    for c in clips or []:
        if c.get("slide") == sid and c.get("source") == "demo" and c.get("status") in ("ready", "placeholder", None, ""):
            return True
    return False


def mockup_payloads(compiled: dict, clips: Optional[list] = None, capture: Optional[dict] = None,
                    skip=None) -> list:
    """One scene per demo slide, for the preview and the final render. `skip` holds the
    slides set to "No clip": they get no window (user, 2026-12-11: the demo placeholder
    still showed on a scene set to no clip)."""
    skip = set(skip or ())
    cap = capture or {}
    steps = cap.get("steps") or (cap.get("plan") or {}).get("steps") or []
    events = cap.get("events") or []
    plan = cap.get("plan") or {}
    out = []
    for s in (compiled or {}).get("slides") or []:
        if not wants_mockup(s, clips) or s.get("id") in skip:
            continue
        if float(s.get("t1") or 0) - float(s.get("t0") or 0) < 0.3:
            continue
        out.append(scene_for_slide(s, steps, events, plan))
    return out


def cursor_keys(scene: dict) -> list:
    """The cursor tip in stage pixels, one sample at the start of each glide
    and one at the click. `t` is seconds from the slide start."""
    sx, sy, sw, sh = scene.get("screen") or SCREEN
    keys = []
    for b in scene.get("beats") or []:
        x0, y0 = b.get("from") or [0.2, 0.3]
        x1, y1 = b.get("to") or [0.5, 0.5]
        keys.append({"t": float(b.get("move0") or 0), "x": sx + float(x0) * sw, "y": sy + float(y0) * sh,
                     "click": False})
        keys.append({"t": float(b.get("click") or b.get("move1") or 0), "x": sx + float(x1) * sw,
                     "y": sy + float(y1) * sh, "click": True})
    return keys


def move_expr(keys: list, field: str) -> str:
    """An ffmpeg expression (commas inside it, so the caller quotes it) of
    `field` over time. The cursor eases from sample to sample and holds."""
    pts = sorted((float(k["t"]), float(k[field])) for k in keys or [])
    if not pts:
        return "0"
    if len(pts) == 1:
        return f"{pts[0][1]:.2f}"
    expr = f"{pts[-1][1]:.2f}"
    for (t0, v0), (t1, v1) in reversed(list(zip(pts, pts[1:]))):
        span = max(0.05, t1 - t0)
        u = f"clip((t-{t0:.3f})/{span:.3f},0,1)"
        ease = f"({u}*{u}*(3-2*{u}))"
        expr = f"if(lt(t,{t1:.3f}),{v0:.2f}+({v1 - v0:.2f})*{ease},{expr})"
    expr = f"if(lt(t,{pts[0][0]:.3f}),{pts[0][1]:.2f},{expr})"
    return expr


def load_capture(project_dir: Path) -> dict:
    """The demo plan and, for each slide, the steps and clicks of the newest run that recorded
    it, or empty pieces. Missing files are an empty capture, not an error."""
    root = Path(project_dir) / "working" / "demo"
    plan: dict = {}
    try:
        plan = json.loads((root / "plan.json").read_text(encoding="utf-8"))
    except Exception:
        plan = {}
    # Each slide's steps and clicks come from the newest run that recorded that slide (a later run of other
    # slides only, or of one slide again, does not take the rest away: 2026-12-05).
    runs = []
    if root.is_dir():
        for p in root.iterdir():
            if p.is_dir() and (p / "events.json").is_file() and (p / "steps.json").is_file():
                runs.append(p)
    runs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    best = runs[0] if runs else None
    events, steps, seen = [], [], set()
    for run in runs:
        try:
            ev = json.loads((run / "events.json").read_text(encoding="utf-8"))
            st = json.loads((run / "steps.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(ev, list) or not isinstance(st, list):
            continue
        mine = {str((x or {}).get("slide") or "") for x in st if isinstance(x, dict)} - seen - {""}
        if not mine:
            continue
        seen |= mine
        for x in st:
            if not isinstance(x, dict) or str(x.get("slide") or "") not in mine:
                continue
            idx = []
            for k in x.get("events") or []:
                if isinstance(k, int) and 0 <= k < len(ev) and isinstance(ev[k], dict):
                    events.append({**ev[k], "step": len(steps)})
                    idx.append(len(events) - 1)
            steps.append({**x, "events": idx})
    if not isinstance(events, list):
        events = []
    if not isinstance(steps, list) or not steps:
        steps = plan.get("steps") if isinstance(plan.get("steps"), list) else []
    return {"plan": plan if isinstance(plan, dict) else {}, "events": events, "steps": steps,
            "run": best.name if best is not None else ""}


def write_cursor_pngs(folder: Path) -> "tuple[Optional[Path], Optional[Path]]":
    """A small arrow and a click ring, or (None, None) when Pillow is missing."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None, None
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    arrow = folder / "mockup_arrow.png"
    ring = folder / "mockup_ring.png"
    im = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.polygon([(3, 3), (3, 40), (16, 28), (26, 44), (33, 40), (22, 24), (40, 24)], fill=(242, 244, 248, 255))
    d.line([(3, 3), (3, 40), (16, 28), (26, 44), (33, 40), (22, 24), (40, 24), (3, 3)], fill=(9, 12, 18, 255), width=2)
    im.save(arrow)
    im = Image.new("RGBA", (72, 72), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((4, 4, 67, 67), outline=(245, 184, 61, 230), width=6)
    im.save(ring)
    return arrow, ring
