"""✂️ Cut-out board: scenes that look hand-edited (user, 2026-12-18: "I also need to look more like it's custom
edited ... chalk-like drawing pointers to people ... a full screenshot of that person in his environment with an
arrow to him, make it more artistic ... have B-roll in the actual slides themselves, and then angle that").

A section with data-style="board" is a desk with paper cut-outs on it at small angles: logo tiles, note and
figure cards, one footage cut-out, a photo, and chalk notes with hand-drawn arrows. Claude lays it out by
BOARD_RULE; the page draws the desk, the paper edges, the arrows (static/explainer/edit.js, design.css). This
module holds what needs files:

- Footage cut-outs: `<div class="cut footage" data-broll="the shot">`. The compiler notes where each one lies
  (tile_of -> compiled["edit_tiles"]); make_tiles films the shot the way a b-roll background is made (a checked
  Grok still, then a Grok clip from it: paid, only when the user presses the button), fits it to the cut-out's
  shape and its slide's length, and clip_records hands it to the clip code, which plays it in that box at that
  angle in the preview and lays it in with ffmpeg in a render. project.data["edit_tiles"] = {key: {file, seconds,
  w, h, shot, check}}.
- A person in their surroundings: `<div class="photo-spot env">`. pointer_parts makes two pictures of the user's
  photo: the surroundings in black and white with a print dot screen, and the person alone in colour (cut out
  on this Mac, explainer_cutout), and says where the person's head is, so a chalk note with data-point="person"
  points at them.
"""
from __future__ import annotations

import base64
import re
import subprocess
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

STAGE_W, STAGE_H = 1920, 1080
TILE_RADIUS = 3            # corners of a footage cut-out's picture (a print on torn paper)
TILE_MIN = 200              # a footage cut-out narrower or lower than this is not filmed
TILE_MAX_TILT = 8.0
TILE_FPS = 30
SLOW_MAX = 3.0              # a clip shorter than its slide plays up to this much slower
ENV_SIDE = 1920             # the surroundings picture's longer side
DOT = 7                     # the print screen's dot pitch, in pixels of that picture
FRAME = 14                  # the white print border the page draws round an angled clip (runtime.js, frame "tilt")

BOARD_RULE = (
    '- CUT-OUT BOARD (only when a slide\'s STYLE or the task asks for a cut-out board; never on your own): a section '
    'with data-kind="slide" data-style="board" looks hand-edited (the creator, 2026-12-18: "look more like it\'s '
    'custom edited"): a few paper cut-outs lying on a desk at small angles, the way an editor builds a frame from '
    "logos, footage, a photo and notes. The app draws the desk (flat paper with a faint grid) and gives every "
    "cut-out its paper edge and hard shadow: you place the cut-outs. Each cut-out is a div with class cut, "
    "absolutely positioned in px on the 1920x1080 frame, directly in the section (no layout classes around "
    "them). 2 to 5 cut-outs, large (no side under 240 px), spread over the frame (x 100-1820, y 100-980), "
    "overlapping by a corner at most and never over each other's words. Give each a small tilt in its style, "
    "transform:rotate(-3deg) (between -5 and 5 degrees, not all the same way; the biggest one nearly level), and "
    'bring each in with data-anim="slap" (it drops onto the desk) on the words that name it; the first is there '
    "at the start. Kinds of cut-out:\n"
    '  - A logo tile, for a company or product the words name: <div class="cut logo-tile" style="left:140px; '
    'top:300px; width:560px; height:320px; background:#c9775a; transform:rotate(-3deg)" data-anim="slap" '
    'data-at="..."><img class="logo" data-logo="claude" alt="Claude"></div>. The background is the brand\'s own '
    "colour (a flat colour). Two rivals: two tiles side by side. Never draw a logo yourself.\n"
    '  - A note: <div class="cut note" style="..."><div class="kicker">LABEL</div><div class="h3">Up to twelve '
    'of the point\'s words</div></div>; "cut note gold" for the one note that carries the point. A figure: '
    '<div class="cut figure" style="..."><div class="huge gold">38.3%</div><div class="lead">what it '
    "measures</div></div> (figures follow the data-ph rules).\n"
    '  - Footage, at most one a board: <div class="cut footage" data-broll="the shot, 15 to 40 words" '
    'style="left:980px; top:240px; width:800px; height:450px; transform:rotate(2deg)"></div>. The app films '
    "the shot as real b-roll and plays it inside the cut-out for the whole slide, so it has no data-at and no "
    "data-anim, it is 16:9 and 640 px wide or more, and nothing lies over it. data-broll is a documentary shot "
    "that could only belong to this story: what is seen, where, the light, one slow camera move. No real, named "
    "person, no logo, no readable words or screens with text in it.\n"
    '  - A photo of the person the words are about: <div class="cut photo" style="left:..px; top:..px; '
    'width:520px; height:620px; transform:rotate(-2deg)"><div class="photo-spot"></div></div> (the user\'s photo '
    "fills it; never draw a likeness). Or the person in their surroundings, filling the frame: "
    '<div class="photo-spot env"></div> as the section\'s first child, with only chalk notes and at most one small '
    "note cut-out on it: the app turns the surroundings black and white with a print dot screen and keeps the "
    "person in colour.\n"
    '  - Chalk notes, hand lettering with a hand-drawn arrow: <div class="chalk" style="left:1240px; top:520px" '
    'data-point="1090 430" data-anim="chalk" data-at="the words that name it">François Chollet</div>. 1 to 4 '
    "words: a name, a year, a role, \"the author\", \"this one\". data-point is the x y on the frame the arrow "
    "points at (the middle of a cut-out's edge, a face in a photo cut-out), and that thing is on the board BEFORE the "
    "arrow: data-at is said at or after the words that bring it in. data-point=\"person\" points at the "
    'person in a photo-spot env. The note stands 150 to 400 px from its point, in free desk. A hand-drawn ring '
    'around a thing is <div class="chalk-ring" style="left:..px; top:..px; width:..px; height:..px" '
    'data-anim="chalk" data-at="..."></div>. At most three chalk marks a board.\n'
    "  A board has no headline of its own, no particles, no scene svg and no cards of the other kinds: the "
    "cut-outs are the picture. The hard rules hold: no mock posts, no drawn likeness, figures as the script "
    "states them. Colours are the deck's (the paper and the ink are set by the app).\n")


def _px(style: str, prop: str) -> Optional[float]:
    m = re.search(r"(?:^|;)\s*" + prop + r"\s*:\s*(-?[\d.]+)px", style or "", re.I)
    return float(m.group(1)) if m else None


def tile_of(sid: str, n: int, attrs: dict) -> Optional[dict]:
    """A footage cut-out's place from its (cleaned) attributes, or None when it has no box in px. Its cue and
    its entrance are taken off: the footage is on the desk for the whole slide."""
    style = attrs.get("style") or ""
    box = [_px(style, p) for p in ("left", "top", "width", "height")]
    attrs.pop("data-at", None)
    attrs.pop("data-anim", None)
    if any(v is None for v in box) or box[2] < TILE_MIN or box[3] < TILE_MIN * 0.5:
        return None
    x, y, w, h = box
    x, y = max(0.0, min(STAGE_W - 40.0, x)), max(0.0, min(STAGE_H - 40.0, y))
    w, h = min(w, STAGE_W - x), min(h, STAGE_H - y)
    m = re.search(r"rotate\(\s*(-?[\d.]+)deg\s*\)", style, re.I)
    tilt = max(-TILE_MAX_TILT, min(TILE_MAX_TILT, float(m.group(1)))) if m else 0.0
    return {"slide": str(sid), "n": int(n), "key": f"{sid}.{int(n)}", "box": [round(x), round(y), round(w), round(h)],
            "tilt": round(tilt, 2), "shot": " ".join(str(attrs.get("data-broll") or "").split())[:600]}


def tiles_of(data: Optional[dict]) -> dict:
    raw = (data or {}).get("edit_tiles")
    return raw if isinstance(raw, dict) else {}


def clip_records(project, compiled: dict) -> list:
    """The footage cut-outs that have their clip, as clip records for the page and the render."""
    store, out = tiles_of(project.data), []
    for t in compiled.get("edit_tiles") or []:
        rec = store.get(t["key"])
        if not rec or not (project.dir / str(rec.get("file") or "-")).is_file():
            continue
        out.append({"id": "tile_" + t["key"].replace(".", "_"), "slide": t["slide"], "file": rec["file"],
                    "seconds": float(rec.get("seconds") or 0), "width": int(rec.get("w") or 1280),
                    "height": int(rec.get("h") or 720), "has_audio": False, "audio": "mute", "status": "ready",
                    # (the clip's frame is a white print border FRAME px wide outside its pane: the pane is the
                    # cut-out less that border, so the framed clip covers the cut-out exactly)
                    "label": "Footage", "place": "tile", "box": [t["box"][0] + FRAME, t["box"][1] + FRAME,
                                                                 t["box"][2] - 2 * FRAME, t["box"][3] - 2 * FRAME],
                    # (square corners: the cut-out is a print on torn paper, user 2026-12-20)
                    "tilt": float(t.get("tilt") or 0), "frame": "tilt", "no_auto": True, "radius": TILE_RADIUS})
    return out


def state(project, compiled: Optional[dict] = None, url_of: Optional[Callable] = None) -> dict:
    """For the page: every footage cut-out, whether it has its clip, and what one costs."""
    compiled = compiled or project.compile()
    store, rows = tiles_of(project.data), []
    length = {str(m.get("id")): float(m.get("t1") or 0) - float(m.get("t0") or 0) for m in compiled.get("slides") or []}
    for t in compiled.get("edit_tiles") or []:
        rec = store.get(t["key"]) or {}
        have = bool(rec.get("file")) and (project.dir / str(rec.get("file"))).is_file()
        rows.append({"key": t["key"], "slide": t["slide"], "shot": t["shot"], "made": have,
                     "changed": bool(have and t["shot"] and rec.get("shot") and rec.get("asked") != t["shot"]),
                     "score": (rec.get("check") or {}).get("score"), "seconds": round(length.get(t["slide"], 0), 1),
                     "filmed": str(rec.get("shot") or "") if have else "", "source": str(rec.get("source") or "") if have else "",
                     "url": url_of(rec["file"]) if have and url_of else ""})
    return {"tiles": rows, "todo": [r["key"] for r in rows if not r["made"] and r["shot"]]}


# The footage's own first and last picture lie IN the cut-out (user, 2026-12-27: "the video in the cutout will
# disappear right before the frame moves out of scene so you can see the video player placeholder at the end -- make
# sure the video plays and then either keep playing while the frame move off scene or its still stay while the frame
# goes off screen"). The clip itself is laid over the page, where the frame stands: it cannot move with it, and it
# faded away as the next scene came in. Now the frame comes in with the first picture in it, the clip plays over it
# from when the frame stands still to the scene's last frame, and the frame leaves with the last picture in it.
def head_of(meta: Optional[dict]) -> float:
    """Seconds the board takes to come in: its footage starts to play then."""
    m = meta or {}
    span = float(m.get("t1") or 0) - float(m.get("t0") or 0)
    return round(max(0.0, min(float(m.get("fx_dur") or 0) if m.get("fx") else 0.0, span * 0.4)), 3)


def _still(path: Path, at: float, out: Path) -> bool:
    if out.is_file():
        return True
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.jpg")
    for back in (0.0, 0.1, 0.4):                # (a moment past the last frame gives no picture: a little earlier does)
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, at - back):.3f}", "-i", str(path),
                        "-frames:v", "1", "-vf", "scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=rgb24,format=yuvj444p",
                        "-q:v", "2", str(tmp)], capture_output=True, timeout=60)
        if tmp.is_file() and tmp.stat().st_size > 500:
            tmp.replace(out)
            return True
    return False


def still_parts(project, compiled: dict) -> dict:
    """{cut-out key: {"first", "last" (pictures), "t0", "t1" (when its clip plays)}} for the footage that is there."""
    slides, out = {str(m.get("id")): m for m in compiled.get("slides") or []}, {}
    for t in compiled.get("edit_tiles") or []:
        rec, meta = tiles_of(project.data).get(t["key"]) or {}, slides.get(str(t["slide"]))
        path = project.dir / str(rec.get("file") or "-")
        if not meta or not rec.get("file") or not path.is_file():
            continue
        t0, t1 = float(meta["t0"]) + head_of(meta), float(meta["t1"])
        last = max(0.0, min(float(rec.get("seconds") or 0) or t1 - t0, t1 - t0) - 1.0 / TILE_FPS)
        folder, stem = project.dir / "working" / "cutouts", f"{path.stem}_{int(path.stat().st_mtime)}"
        a, b = folder / f"{stem}_first.jpg", folder / f"{stem}_{int(round(last * 1000))}.jpg"
        try:
            if _still(path, 0.0, a) and _still(path, last, b):
                out[t["key"]] = {"first": _uri(a, "image/jpeg"), "last": _uri(b, "image/jpeg"), "t0": round(t0, 3), "t1": round(t1, 3)}
        except Exception:  # noqa: BLE001 - the clip plays as before
            continue
    return out


def fit_cmd(src: Path, out: Path, w: int, h: int, src_seconds: float, need: float) -> list:
    """ffmpeg: the clip in the cut-out's shape (covered, at twice its size for 4K), no sound, slowed so it lasts
    its slide (up to SLOW_MAX), then held on its last frame."""
    w2, h2 = max(2, int(round(w * 2)) // 2 * 2), max(2, int(round(h * 2)) // 2 * 2)
    slow = max(1.0, min(SLOW_MAX, (need + 0.3) / max(0.5, src_seconds)))
    vf = (f"setpts={slow:.4f}*PTS,scale={w2}:{h2}:force_original_aspect_ratio=increase:flags=lanczos,"
          f"crop={w2}:{h2},fps={TILE_FPS},tpad=stop_mode=clone:stop_duration={max(0.0, need + 0.3 - src_seconds * slow):.3f}")
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-an", "-vf", vf,
            "-t", f"{need + 0.3:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out)]


def _seconds(path: Path) -> float:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=30)
        return float(r.stdout.strip() or 0)
    except Exception:  # noqa: BLE001
        return 0.0


def set_tile(project, tile: dict, src: Path, *, need: float, shot: str = "", source: str = "upload",
             check: Optional[dict] = None, run: Optional[Callable] = None) -> dict:
    """Fit `src` to a cut-out and save it as that cut-out's footage."""
    box = tile["box"]
    rel = f"working/media/tile_{tile['key'].replace('.', '_')}_{uuid.uuid4().hex[:6]}.mp4"
    out = project.dir / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    secs = _seconds(Path(src)) or 6.0
    cmd = fit_cmd(Path(src), out, int(box[2]), int(box[3]), secs, float(need))
    (run or (lambda c: subprocess.run(c, check=True, capture_output=True, timeout=600)))(cmd)
    if not out.is_file():
        raise RuntimeError("The footage could not be fitted to its cut-out.")
    rec = {"file": rel, "seconds": round(float(need) + 0.3, 3), "w": int(box[2]) * 2, "h": int(box[3]) * 2,
           "shot": shot, "asked": tile.get("shot") or "", "source": source, "box": list(box), "made": time.time(),
           **({"check": check} if check else {})}
    with project.lock:
        store = dict(tiles_of(project.data))
        old = (store.get(tile["key"]) or {}).get("file")
        store[tile["key"]] = rec
        project.data["edit_tiles"] = store
    project.save()
    if old and old != rel:
        try:
            project.discard(project.dir / old)
        except Exception:  # noqa: BLE001
            pass
    return rec


def remove_tile(project, key: str) -> bool:
    with project.lock:
        store = dict(tiles_of(project.data))
        rec = store.pop(str(key), None)
        project.data["edit_tiles"] = store
    project.save()
    if rec and rec.get("file"):
        try:
            project.discard(project.dir / rec["file"])
        except Exception:  # noqa: BLE001
            pass
    return bool(rec)


def make_tiles(project, keys: Optional[list] = None, *, api_key: str = "", cancel=None, status: Optional[Callable] = None,
               log: Optional[Callable] = None, stiller: Optional[Callable] = None, checker: Optional[Callable] = None,
               generator: Optional[Callable] = None, fixer: Optional[Callable] = None, again: bool = False,
               shots: Optional[dict] = None) -> dict:
    """Film the footage cut-outs in `keys` (all that have none, by default): for each a checked still of its
    shot, one Grok clip from that still, fitted to the cut-out. Paid. Returns {"made", "failed": {key: why}}.
    `shots`: {key: the shot the user typed for that cut-out}, used in place of the one Claude wrote."""
    shots = {str(k): " ".join(str(v).split())[:600] for k, v in (shots or {}).items() if str(v or "").strip()}
    import explainer_broll as _xb
    compiled = project.compile()
    by = {str(m.get("id")): m for m in compiled.get("slides") or []}
    have = tiles_of(project.data)
    tiles = [t for t in compiled.get("edit_tiles") or [] if t.get("shot") and t["slide"] in by
             and (t["key"] in keys if keys else (again or t["key"] not in have))]
    if not tiles:
        raise _xb.BrollError("No footage cut-out is waiting for its clip.")
    if generator is None and stiller is None:
        stiller = lambda shot: _xb.still(shot, api_key=api_key)        # noqa: E731
    generator = generator or _xb.generate
    said = {x["slide"]: x["text"] for x in _xb.slide_texts(compiled, [t["slide"] for t in tiles])}
    made, failed = [], {}
    tmp = project.dir / "working" / "media"
    tmp.mkdir(parents=True, exist_ok=True)
    for i, t in enumerate(tiles):
        if cancel is not None and cancel.is_set():
            break
        m, shot = by[t["slide"]], shots.get(t["key"]) or t["shot"]
        need = float(m["t1"]) - float(m["t0"])
        raw = tmp / f"tile_src_{uuid.uuid4().hex[:6]}.mp4"
        try:
            pic, check = None, None
            if stiller is not None:
                if status:
                    status(message=f"Footage {i + 1} of {len(tiles)} ({t['slide']}): a still is drawn and checked…", progress=i / len(tiles))
                pic = _xb.pick_still(shot, "", said.get(t["slide"], ""), stiller=stiller, checker=checker, cancel=cancel,
                                     fixer=fixer, note=(lambda line, _k=t["key"]: log(f"✂️ Footage {_k}: {line}")) if log else None)
                if cancel is not None and cancel.is_set():
                    break
            if pic:
                check = {"score": pic["score"], "why": pic["why"], "tries": pic["tries"]}
                if pic["score"] < _xb.STILL_MIN:
                    raise _xb.BrollError(f"no picture was right after {pic['tries']} tries ({pic['why'] or 'it did not match'}). No clip was made.")
                shot = pic["shot"]
            if status:
                status(message=f"Footage {i + 1} of {len(tiles)} ({t['slide']}): Grok films it…", progress=(i + 0.5) / len(tiles))
            secs = _xb.clip_seconds(need)
            if pic:
                generator(shot, raw, api_key=api_key, cancel=cancel, seconds=secs, image=pic["jpeg"])
            else:
                try:
                    generator(shot, raw, api_key=api_key, cancel=cancel, seconds=secs)
                except TypeError:
                    generator(shot, raw, api_key=api_key, cancel=cancel)
            set_tile(project, t, raw, need=need, shot=shot, source="grok", check=check)
            made.append(t["key"])
        except Exception as e:  # noqa: BLE001 - the others are still made
            failed[t["key"]] = str(e)[:240]
        finally:
            try:
                raw.unlink()
            except OSError:
                pass
    return {"made": made, "failed": failed}


# ---- A person in their surroundings ------------------------------------------------------------------------

_URIS: dict = {}


def env_slides(compiled: dict) -> list:
    """The slides whose first photo spot is a full-frame "env" spot."""
    out = []
    for sec in re.finditer(r'<section\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</section>', compiled.get("html") or "", re.S):
        m = re.search(r'class="([^"]*\bphoto-spot\b[^"]*)"', sec.group(2))
        if m and "env" in m.group(1).split():
            out.append(sec.group(1))
    return out


def _dots(gray):
    """A grey picture as a print dot screen on the deck's dark paper: each cell one round dot, larger where the
    picture is lighter."""
    from PIL import Image, ImageDraw, ImageFilter
    w, h = gray.size
    small = gray.resize((max(1, w // DOT), max(1, h // DOT)), Image.BOX)
    big = Image.new("L", (w * 2, h * 2), 0)
    draw = ImageDraw.Draw(big)
    px = small.load()
    for j in range(small.size[1]):
        for i in range(small.size[0]):
            v = px[i, j] / 255.0
            r = DOT * 2 * 0.62 * (v ** 0.8)
            if r < 0.6:
                continue
            cx, cy = (i + 0.5) * DOT * 2, (j + 0.5) * DOT * 2
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    return big.resize((w, h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.4))


def env_pictures(src: Path, back: Path, person: Path) -> Optional[dict]:
    """Make the two pictures of an "env" photo: `back` (the whole photo in black and white, half soft grey and
    half print dots, a little darker) and `person` (the person alone in colour, see-through elsewhere; not
    written when no person is found or this computer cannot cut). Returns {"w", "h", "head": [x, y] | None,
    "person": bool}; head is the top of the person's head, as shares of the picture."""
    from PIL import Image, ImageEnhance, ImageOps
    import explainer_cutout as _cut
    picture = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    if max(picture.size) > ENV_SIDE:
        k = ENV_SIDE / float(max(picture.size))
        picture = picture.resize((max(2, int(picture.size[0] * k)), max(2, int(picture.size[1] * k))), Image.LANCZOS)
    gray = ImageEnhance.Contrast(ImageOps.grayscale(picture)).enhance(1.15)
    soft = ImageEnhance.Brightness(gray).enhance(0.8)
    screen = Image.blend(soft, _dots(gray).point(lambda v: int(v * 0.85)), 0.34)
    back.parent.mkdir(parents=True, exist_ok=True)
    Image.merge("RGB", (screen, screen, screen.point(lambda v: min(255, int(v * 1.06) + 4)))).save(back, "JPEG", quality=88)
    out = {"w": picture.size[0], "h": picture.size[1], "head": None, "person": False}
    mask = None
    if _cut.can_cut():
        import tempfile
        with tempfile.TemporaryDirectory(prefix="xv-env-") as d:
            upright = Path(d) / "photo.png"
            picture.save(upright)
            try:
                mask = _cut._person_mask(upright)
            except Exception:  # noqa: BLE001 - the whole photo stays black and white
                mask = None
    if mask is not None:
        mask = mask.convert("L").resize(picture.size)
        box = mask.point(lambda v: 255 if v > 128 else 0).getbbox()
        share = sum(mask.histogram()[129:]) / float(picture.size[0] * picture.size[1])
        if box and share >= _cut.MIN_SHARE:
            rgba = picture.convert("RGBA")
            rgba.putalpha(mask)
            rgba.save(person, optimize=True)
            # The head: the middle of the mask across its top eighth.
            top = box[1]
            band = mask.crop((box[0], top, box[2], min(box[3], top + max(4, (box[3] - top) // 8))))
            cols = [x for x in range(band.size[0]) if band.crop((x, 0, x + 1, band.size[1])).getextrema()[1] > 128]
            cx = box[0] + (sum(cols) / len(cols) if cols else (box[2] - box[0]) / 2)
            out.update(person=True, head=[round(cx / picture.size[0], 4), round((top + (box[3] - top) * 0.07) / picture.size[1], 4)])
    return out


def _uri(path: Path, mime: str) -> str:
    key = (str(path), path.stat().st_mtime)
    if key not in _URIS:
        _URIS[key] = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    return _URIS[key]


def pointer_parts(project, compiled: dict) -> dict:
    """{slide id: {"back", "person", "w", "h", "head"}} for the "env" photo slides that have their photo."""
    import json
    out = {}
    for sid in env_slides(compiled):
        rec = (project.data.get("photos") or {}).get(f"{sid}:0") or {}
        src = project.dir / str(rec.get("file") or "-")
        if not rec.get("file") or not src.is_file():
            continue
        safe = re.sub(r"[^A-Za-z0-9_-]", "", str(sid))
        base = project.dir / "working" / "cutouts" / f"env_{safe}_{int(src.stat().st_mtime)}_v3"
        back, person, meta = base.with_suffix(".jpg"), base.with_suffix(".png"), base.with_suffix(".json")
        try:
            if not (back.is_file() and meta.is_file()):
                info = env_pictures(src, back, person)
                meta.write_text(json.dumps(info), encoding="utf-8")
            info = json.loads(meta.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - the slide keeps its plain photo
            continue
        out[sid] = {"back": _uri(back, "image/jpeg"), "person": _uri(person, "image/png") if info.get("person") and person.is_file() else "",
                    "w": info["w"], "h": info["h"], "head": info.get("head")}
    return out


def page_parts(project, compiled: dict) -> dict:
    """The page's part for the cut-out boards: {"paper", "pointers"} ({} when the video has no board)."""
    if 'style-board' not in (compiled.get("html") or "") and 'photo-spot env' not in (compiled.get("html") or ""):
        return {}
    import explainer_mix as _mix
    try:
        pointers = pointer_parts(project, compiled) if (project.data.get("photos") or {}) else {}
    except Exception:  # noqa: BLE001
        pointers = {}
    try:
        stills = still_parts(project, compiled)
    except Exception:  # noqa: BLE001
        stills = {}
    return {"paper": _mix.paper_of(project.data), "pointers": pointers, "stills": stills}
