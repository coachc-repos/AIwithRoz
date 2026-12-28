"""Scene thumbnails for the filmstrip under the explainer's viewer.

User, 2026-12-08: "give me a scene gallery with smaller thumbnail for each scene with a thumbnail image of the
beginning of that scene ... more like a timeline right below the viewer".

One small JPEG per scene, drawn by headless Chrome from the render page a moment after the scene starts (after
its entrance effect), with the presenter and any clip put in where they show. A thumbnail is kept until what
its scene shows changes: each has a signature made from the scene's own section, its spots, picture, clip and
3D payload, and never from its times, so moving a video slide does not redraw the flat slides after it.

The work runs in a background thread, a few scenes at a time, and waits while a job (a build, a render) runs
for the video. Without Chrome (the cloud image) there are no thumbnails and the filmstrip shows plain tiles.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

import explainer_video as xv

THUMB_W, THUMB_H = 320, 180
RENDER_SCALE = 1 / 3          # Chrome draws 640x360; the file is half that, smoothed
THUMB_LEAD = 1.0              # s into the scene, at most (past the entrance effect)
THUMB_SHARE = 0.4             # ... and never past this share of a short scene
CHUNK = 12                    # scenes per Chrome start: the strip fills in steps
VERSION = 1                   # raise to redraw every thumbnail

_LOCK = threading.Lock()
_WORK: dict = {}              # project id -> {"thread", "error", "failed": {id: signature}}
_TIME_KEYS = {"t0", "t1", "w0", "narr_t1", "warnings", "lead", "trail", "hidden", "waits"}
_SECTION = re.compile(r'<section\b[^>]*\bid="([^"]+)"')
_DATA_ATTR = re.compile(r'\sdata-[a-z0-9-]+="[^"]*"')
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def thumb_time(m: dict) -> float:
    """When a scene's thumbnail is taken: just after its start."""
    t0, t1 = float(m.get("t0") or 0), float(m.get("t1") or 0)
    return round(t0 + min(THUMB_LEAD, THUMB_SHARE * max(0.0, t1 - t0)), 3)


def _sig(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]


def _sections(html: str) -> dict:
    """slide id -> its section's markup with the timing attributes taken out."""
    marks = [(m.start(), m.group(1)) for m in _SECTION.finditer(html or "")]
    out = {}
    for k, (at, sid) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else len(html)
        out[sid] = _DATA_ATTR.sub("", html[at:end])
    return out


def _clips(project, compiled: dict) -> list:
    """Every clip that plays, with where it sits; the intro and end clips are whole-frame clips."""
    try:
        out = list(xv.preview_clip_payloads(project, compiled, lambda rel: rel) or [])
    except Exception as e:  # noqa: BLE001 - thumbnails without the clips
        print(f"Thumbnails: clips left out: {e}", file=sys.stderr)
        out = []
    clock = compiled.get("clock") or {}
    for kind, sid in (("intro", "xv-intro"), ("end", "xv-end")):
        span = clock.get(kind)
        if not isinstance(span, dict):
            continue
        try:
            b = xv.resolve_bookend(project.data, kind)
        except Exception:  # noqa: BLE001
            b = None
        if b and b.get("file"):
            out.append({"id": sid, "slide": sid, "src": b["file"], "t0": float(span.get("wall0") or 0),
                        "t1": float(span.get("wall1") or 0), "lead": 0.0, "from": float(b.get("start") or 0),
                        "pane": [0, 0, xv.STAGE_W, xv.STAGE_H], "stamp": b.get("stamp") or b.get("seconds")})
    return out


def _clip_path(project, clip: dict) -> Optional[Path]:
    src = str(clip.get("src") or "")
    if not src:
        return None
    p = Path(src)
    if not p.is_absolute():
        p = project.dir / src
    return p if p.is_file() else None


def signatures(project, compiled: dict) -> dict:
    """slide id -> the signature of what its thumbnail shows."""
    d = project.data
    look = xv.project_look(project)
    try:
        s3 = xv.scenes3d_for(project, compiled, look) or []
    except Exception:  # noqa: BLE001
        s3 = []
    # A 3D scene shows the things the scenes before it left in its place: one signature for the whole world.
    s3_all = _sig(s3) if s3 else ""
    s3_ids = {s.get("id") for s in s3 if isinstance(s, dict)} if isinstance(s3, list) else set()
    sections = _sections(compiled.get("html") or "")
    spots, pics, grain = xv.slide_spots_of(d), xv.pictures_of(d), xv.slide_grain_of(d)
    surfaces = xv.slide_surfaces_of(d)
    import explainer_freescene as _free
    free = {k: v for k, v in _free.cards(d).items() if v["on"]}         # (the hook's film is on the card of each of its slides)
    arts = d.get("articles") or []
    if isinstance(arts, dict):
        arts = arts.get("items") or []
    clips = _clips(project, compiled)
    out = {}
    for m in compiled.get("slides") or []:
        sid, t = m.get("id"), thumb_time(m)
        meta = {k: v for k, v in m.items() if k not in _TIME_KEYS and not k.startswith("fx")}
        mine = []
        for c in clips:
            if c.get("slide") == sid or float(c.get("t0") or 0) <= t < float(c.get("t1") or 0):
                p = _clip_path(project, c)
                mine.append([c.get("cid") or c.get("id"), c.get("place"), c.get("zoom"), c.get("focus"), c.get("pane"),
                             c.get("stamp"), int(p.stat().st_mtime) if p else 0])
        hosts = [w.get("layout") for w in compiled.get("host_windows") or [] if w["t0"] <= t < w["t1"]]
        out[sid] = _sig([VERSION, look, xv.surface_key(d), surfaces.get(sid) or "", meta, sections.get(sid, ""), spots.get(sid), pics.get(sid), grain.get(sid),
                         mine, hosts, s3_all if sid in s3_ids or m.get("plays3d") else "",
                         (free.get(sid) or {}).get("made"),
                         sorted((a.get("id"), a.get("spot") or "") for a in arts
                                if isinstance(a, dict) and a.get("slide") == sid)])
    return out


def _folder(project) -> Path:
    return project.dir / "thumbs"


def _index(project) -> dict:
    try:
        got = json.loads((_folder(project) / "index.json").read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def thumb_file(project, sid: str) -> Optional[Path]:
    if not _SAFE_ID.match(sid or ""):
        return None
    p = _folder(project) / f"{sid}.jpg"
    return p if p.is_file() else None


def _grab(src: Path, pos: float, w: int, h: int):
    """One frame of a video file, filling w x h (cropped at the middle)."""
    from PIL import Image
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, pos):.3f}", "-i", str(src),
           "-frames:v", "1", "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}",
           "-f", "image2pipe", "-c:v", "png", "-"]
    try:
        got = subprocess.run(cmd, capture_output=True, timeout=30).stdout
        return Image.open(io.BytesIO(got)).convert("RGBA") if got else None
    except Exception:  # noqa: BLE001 - no frame: the thumbnail goes without the clip
        return None


def compose(project, png: bytes, t: float, clips: list) -> bytes:
    """A page still with the clips that play at t put in, as a small JPEG."""
    from PIL import Image
    page = Image.open(io.BytesIO(png)).convert("RGBA")
    k = page.width / xv.STAGE_W
    base = Image.new("RGBA", page.size, (5, 8, 14, 255))
    over = []
    for c in clips:
        if not (float(c.get("t0") or 0) <= t < float(c.get("t1") or 0)):
            continue
        src = _clip_path(project, c)
        pane = c.get("pane") or [0, 0, xv.STAGE_W, xv.STAGE_H]
        if not src or len(pane) != 4:
            continue
        x, y, w, h = (max(1, int(round(v * k))) if i > 1 else int(round(v * k)) for i, v in enumerate(pane))
        pos = float(c.get("from") or 0) + max(0.3, t - float(c.get("t0") or 0) - float(c.get("lead") or 0))
        im = _grab(src, pos, w, h)
        if im is None:
            continue
        base.paste(im, (x, y))
        cx, cy = min(page.width - 1, x + w // 2), min(page.height - 1, y + h // 2)
        if page.getpixel((cx, cy))[3] > 200:        # the page is solid there: the clip plays on top of it
            over.append((im, x, y))
    base.alpha_composite(page)
    for im, x, y in over:
        base.paste(im, (x, y))
    buf = io.BytesIO()
    base.convert("RGB").resize((THUMB_W, THUMB_H), Image.LANCZOS).save(buf, "JPEG", quality=82, optimize=True)
    return buf.getvalue()


def render(project, compiled: dict, metas: list) -> dict:
    """slide id -> JPEG bytes for these scenes."""
    page = xv.write_page(project, compiled, "render", "thumbs.html")
    times = [thumb_time(m) for m in metas]
    pngs = xv.project_stills(project, compiled, page, times, RENDER_SCALE)
    clips = _clips(project, compiled)
    return {m["id"]: compose(project, png, t, clips) for m, png, t in zip(metas, pngs, times)}


def _busy(project) -> bool:
    return (xv.job_status(project.id) or {}).get("status") == "running"


def _missing(project, compiled: dict, failed: dict) -> "tuple[list, dict]":
    sigs, have = signatures(project, compiled), _index(project)
    todo = [m for m in compiled.get("slides") or []
            if _SAFE_ID.match(str(m.get("id") or "")) and failed.get(m["id"]) != sigs.get(m["id"])
            and (have.get(m["id"]) != sigs.get(m["id"]) or not thumb_file(project, m["id"]))]
    return todo, sigs


def _work(project, rec: dict) -> None:
    try:
        while True:
            if _busy(project):
                return                                  # a build or a render runs: the page asks again later
            compiled = project.compile()
            todo, sigs = _missing(project, compiled, rec["failed"])
            if not todo:
                return
            chunk = todo[:CHUNK]
            try:
                made = render(project, compiled, chunk)
            except Exception as e:  # noqa: BLE001 - these scenes keep their plain tiles
                rec["error"] = str(e)[:200]
                for m in chunk:
                    rec["failed"][m["id"]] = sigs.get(m["id"])
                print(f"Thumbnails: {e}", file=sys.stderr)
                continue
            folder = _folder(project)
            folder.mkdir(exist_ok=True)
            index = _index(project)
            for sid, jpg in made.items():
                (folder / f"{sid}.jpg").write_bytes(jpg)
                index[sid] = sigs.get(sid)
            live = {m.get("id") for m in compiled.get("slides") or []}
            for sid in [s for s in index if s not in live]:      # scenes that are gone
                index.pop(sid, None)
                try:
                    (folder / f"{sid}.jpg").unlink()
                except OSError:
                    pass
            (folder / "index.json").write_text(json.dumps(index), encoding="utf-8")
            rec["error"] = ""
            rec["made"] = time.time()
    finally:
        with _LOCK:
            rec["thread"] = None


def state(project, start: bool = True) -> dict:
    """What the filmstrip needs: per scene the thumbnail on file (`have`, '' for none), whether it is the
    current one (`ready`) and the moment it shows; starts the background work for the ones that are not."""
    if not project.data.get("current"):
        return {"thumbs": {}, "pending": 0, "chrome": bool(xv.find_chrome()), "working": False, "waiting": False}
    compiled = project.compile()
    chrome = bool(xv.find_chrome())
    with _LOCK:
        rec = _WORK.setdefault(project.id, {"thread": None, "error": "", "failed": {}, "made": 0})
    todo, sigs = _missing(project, compiled, rec["failed"])
    have = _index(project)
    need = {m["id"] for m in todo}
    thumbs = {}
    for m in compiled.get("slides") or []:
        sid = m.get("id")
        on_file = have.get(sid) if thumb_file(project, sid or "") else ""
        thumbs[sid] = {"have": on_file or "", "ready": bool(on_file) and sid not in need, "t": thumb_time(m)}
    busy = _busy(project)
    if start and chrome and todo and not busy:
        with _LOCK:
            if rec["thread"] is None:
                rec["thread"] = threading.Thread(target=_work, args=(project, rec), daemon=True,
                                                 name=f"xv-thumbs-{project.id}")
                rec["thread"].start()
    return {"thumbs": thumbs, "pending": len(todo) if chrome else 0, "chrome": chrome,
            "working": rec["thread"] is not None, "waiting": bool(busy and todo and chrome),
            "error": rec.get("error") or ""}
