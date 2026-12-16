"""Words BEHIND the presenter: a caption that sits between her and her background.

The user, 2026-12-16: "are you able to put text that goes behind Roz's head and body in those
clips??" and then "go ahead and build that as an option I can set."

On a slide where the presenter fills the frame, the painted caption (explainer_hostsay.py) can be
set to go behind her. Three things make that:

1. A MATTE for each presenter clip the slide plays: a small grey video, white where she is, made
   once on this Mac by the system's person segmentation (the same one the quote cut-outs use), one
   frame at a time, and kept beside the project.
2. In a RENDER the frame is built in three layers: her footage, the page (with the caption) on
   top of it, and then her again, cut out by the matte, over the caption's box only (so a card
   beside her is never covered). explainer_video._host_filter lays that third layer.
3. In the PREVIEW the same third layer is a small see-through video of her (VP9 with alpha) for
   the slide, played in step with the footage under the page (runtime.js placeBehind).

No paid service is used. Without macOS (the cloud app) nothing can be cut: the caption stays in
front, and the option says so.
"""

import hashlib
import json
import re
import subprocess
import time
from pathlib import Path
from typing import Callable, Optional

FPS = 30
MATTE_W, MATTE_H = 640, 360          # the matte's own size: it is scaled to the footage when used
PRE, POST = 0.4, 0.5                 # the preview clip starts this early and ends this late (seconds)
PAD = 14                             # px round the caption that her cut-out also covers
KEY = "say_behind"                   # project.data[KEY]: the slides whose caption goes behind her
# The matte as used: a firm edge (grey below this is background, above that is her), then a little soft.
MATTE_LUT = "lutyuv=y='clip((val-70)*255/110,0,255)'"


def can_cut() -> bool:
    import explainer_cutout as _cut
    return _cut.can_cut()


def on_ids(data: Optional[dict]) -> list:
    raw = (data or {}).get(KEY)
    return [str(x) for x in raw] if isinstance(raw, (list, tuple)) else []


def set_on(project, slide: str, on: bool) -> bool:
    """Turn a slide's "behind her" on or off. True when it changed."""
    slide = str(slide or "").strip()
    with project.lock:
        ids = on_ids(project.data)
        if bool(on) == (slide in ids) or not slide:
            return False
        ids = [i for i in ids if i != slide] + ([slide] if on else [])
        project.data[KEY] = ids
    project.save()
    return True


def candidates(compiled: dict) -> list:
    """The slides that can have it: the presenter fills the frame and a painted caption is on it."""
    html = (compiled or {}).get("html") or ""
    out = []
    for m in (compiled or {}).get("slides") or []:
        if m.get("host") != "full":
            continue
        a = html.find(f'id="{m["id"]}"')
        b = html.find("</section>", a) if a >= 0 else -1
        if a >= 0 and 'class="host-say' in html[a:b]:
            out.append(str(m["id"]))
    return out


def _windows(compiled: dict, sid: str) -> list:
    """[(wall t0, wall t1, narration lag)] of the full-frame presenter stretches over a slide."""
    m = next((x for x in (compiled or {}).get("slides") or [] if str(x.get("id")) == str(sid)), None)
    if not m:
        return []
    out = []
    for w in (compiled or {}).get("host_windows") or []:
        if w.get("layout") != "full" or w.get("pending") or w.get("insert") or w.get("still") is not None:
            continue
        a, b = max(float(w["t0"]), float(m["t0"])), min(float(w["t1"]), float(m["t1"]) + 0.4)
        if b - a > 0.2:
            out.append((a, b, float(w.get("narr_lag") or 0)))
    return out


def _parts_for(project, compiled: dict, sid: str) -> list:
    """The presenter clips a slide plays, as explainer_video.host_segments gives them (the originals)."""
    import explainer_video as xv
    host = project.host()
    if not host:
        return []
    segs = xv.host_segments(host, originals=True)
    used = []
    for a, b, lag in _windows(compiled, sid):
        for s in segs:
            if s["t0"] < b - lag + POST and s["t1"] > a - lag - PRE and s not in used:
                used.append(s)
    return used


def _resolve(project, name: str) -> Optional[Path]:
    p = Path(name)
    if not p.is_absolute():
        p = project.dir / name
    return p if p.is_file() else None


def matte_path(project, src: Path) -> Path:
    st = src.stat()
    key = hashlib.sha1(f"{src.name}|{st.st_size}|{int(st.st_mtime)}".encode("utf-8")).hexdigest()[:12]
    return project.dir / "host" / "matte" / f"{re.sub(r'[^A-Za-z0-9]+', '_', src.stem)[-40:]}_{key}.mp4"


def make_matte(src: Path, out: Path, cancel=None, progress: Optional[Callable] = None) -> int:
    """Write the matte of one clip: grey frames, white where the person is, FPS frames a second from
    the clip's first frame. Returns the number of frames. Raises RuntimeError when this computer
    cannot cut a person out."""
    if not can_cut():
        raise RuntimeError("This computer cannot cut the presenter out (it needs macOS).")
    import Quartz
    from Foundation import NSData
    W, H = MATTE_W, MATTE_H
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    rd = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(src), "-vf",
                           f"fps={FPS},scale={W}:{H}:flags=bilinear", "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                          stdout=subprocess.PIPE)
    wr = subprocess.Popen(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "gray",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                           "-crf", "18", "-g", str(FPS), "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE)
    ctx = Quartz.CIContext.contextWithOptions_(None)
    rgb = Quartz.CGColorSpaceCreateDeviceRGB()
    seg = Quartz.CIFilter.filterWithName_("CIPersonSegmentation")
    if seg is None:
        rd.kill()
        wr.kill()
        raise RuntimeError("This computer has no person segmentation.")
    seg.setValue_forKey_(1, "inputQualityLevel")                 # 1: the balanced one, made for video
    size, n = W * H * 4, 0
    try:
        while True:
            if cancel is not None and cancel.is_set():
                raise RuntimeError("Stopped.")
            buf = rd.stdout.read(size)
            if len(buf) < size:
                break
            img = Quartz.CIImage.imageWithBitmapData_bytesPerRow_size_format_colorSpace_(
                NSData.dataWithBytes_length_(buf, size), W * 4, Quartz.CGSizeMake(W, H), Quartz.kCIFormatRGBA8, rgb)
            seg.setValue_forKey_(img, "inputImage")
            mask = seg.outputImage()
            me = mask.extent()
            mask = mask.imageByApplyingTransform_(Quartz.CGAffineTransformMakeScale(W / me.size.width, H / me.size.height))
            cg = ctx.createCGImage_fromRect_format_colorSpace_(mask, Quartz.CGRectMake(0, 0, W, H), Quartz.kCIFormatRGBA8, rgb)
            raw = bytes(Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(cg)))
            bpr = Quartz.CGImageGetBytesPerRow(cg)
            wr.stdin.write(raw[0::4][:W * H] if bpr == W * 4 else
                           b"".join(raw[y * bpr:y * bpr + W * 4:4] for y in range(H)))
            n += 1
            if progress and n % 60 == 0:
                progress(n)
    finally:
        try:
            wr.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        wr.wait()
        rd.kill()
        rd.wait()
    if n < 2 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"No frames could be read from {src.name}.")
    tmp.replace(out)
    return n


def matte_for(project, seg_file: str) -> Optional[Path]:
    """The matte made for a presenter clip (given the clip itself or its 4K copy), or None."""
    import explainer_video as xv
    host = project.host() or {}
    for p in host.get("parts") or []:
        if seg_file in (p.get("file"), p.get("orig")) or Path(seg_file).name in (Path(str(p.get("file"))).name,
                                                                                  Path(str(p.get("orig") or "")).name):
            src = _resolve(project, p.get("orig") or p["file"])
            if src is not None:
                m = matte_path(project, src)
                return m if m.is_file() else None
    return None


def _clip_path(project, sid: str, a: float, b: float, files: list) -> Path:
    key = hashlib.sha1(json.dumps([sid, round(a, 2), round(b, 2), files], sort_keys=True).encode("utf-8")).hexdigest()[:12]
    return project.dir / "host" / "behind" / f"{re.sub(r'[^A-Za-z0-9_-]', '', sid)}_{key}.webm"


def _preview_spans(project, compiled: dict, sid: str) -> Optional[dict]:
    """What the slide's see-through preview clip holds: {"n0", "n1" (narration seconds), "pieces"}."""
    wins = _windows(compiled, sid)
    if not wins:
        return None
    n0 = min(a - lag for a, _b, lag in wins) - PRE
    n1 = max(b - lag for _a, b, lag in wins) + POST
    pieces = []
    for s in _parts_for(project, compiled, sid):
        src = _resolve(project, s["file"])
        if src is None:
            continue
        a, b = max(n0, s["t0"]), min(n1, s["t1"])
        if b - a > 0.1:
            pieces.append({"src": src, "matte": matte_path(project, src), "a": a, "b": b,
                           "ss": s["src"] + a - s["t0"], "w": s["w"], "h": s["h"]})
    if not pieces:
        return None
    pieces.sort(key=lambda p: p["a"])
    return {"n0": round(pieces[0]["a"], 4), "n1": round(pieces[-1]["b"], 4), "pieces": pieces}


def make_preview(project, compiled: dict, sid: str) -> Optional[Path]:
    """The slide's see-through clip of the presenter for the preview (VP9 with alpha, 640 x 360, on the
    narration's clock from n0). None when a matte is missing."""
    import explainer_video as xv
    spans = _preview_spans(project, compiled, sid)
    if not spans or any(not p["matte"].is_file() for p in spans["pieces"]):
        return None
    out = _clip_path(project, sid, spans["n0"], spans["n1"], [p["src"].name for p in spans["pieces"]])
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    W, H = MATTE_W, MATTE_H
    inputs, chains, labels = [], [], []
    for k, p in enumerate(spans["pieces"]):
        dur = p["b"] - p["a"]
        sw, sh, x, y = xv._cover(p["w"], p["h"], W, H)
        inputs += ["-ss", f"{p['ss']:.4f}", "-t", f"{dur + 0.5:.4f}", "-i", str(p["src"]),
                   "-ss", f"{p['ss']:.4f}", "-t", f"{dur + 0.5:.4f}", "-i", str(p["matte"])]
        chains.append(f"[{2 * k}:v]setpts=PTS-STARTPTS,fps={FPS},scale={sw}:{sh}:flags=bicubic:out_range=tv,crop={W}:{H}:{x}:{y},"
                      f"setsar=1,format=yuv420p,trim=duration={dur:.4f},setpts=PTS-STARTPTS[f{k}]")
        chains.append(f"[{2 * k + 1}:v]setpts=PTS-STARTPTS,fps={FPS},scale={W}:{H}:flags=bicubic,setsar=1,format=gray,"
                      f"{MATTE_LUT},gblur=sigma=0.8,trim=duration={dur:.4f},setpts=PTS-STARTPTS[m{k}]")
        chains.append(f"[f{k}][m{k}]alphamerge[a{k}]")
        labels.append(f"a{k}")
    graph = ";".join(chains) + ";" + "".join(f"[{x}]" for x in labels) + f"concat=n={len(labels)}:v=1:a=0[v]"
    tmp = out.with_suffix(".part.webm")
    xv._run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", graph, "-map", "[v]",
             "-an", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "36", "-deadline", "realtime",
             "-cpu-used", "8", "-row-mt", "1", "-auto-alt-ref", "0", "-g", str(FPS), str(tmp)])
    tmp.replace(out)
    return out


def ensure(project, compiled: dict, ids: Optional[list] = None, status: Callable = lambda *a, **k: None,
           cancel=None, log: Callable = lambda *a, **k: None) -> dict:
    """Make what the slides with "behind her" need and do not have yet: a matte per clip, then the
    preview clip per slide. {"made": mattes made, "slides": slides ready, "missing": slides not ready}."""
    want = [i for i in (ids if ids is not None else on_ids(project.data)) if i in candidates(compiled)]
    made, ready, missing = 0, [], []
    for k, sid in enumerate(want):
        try:
            for s in _parts_for(project, compiled, sid):
                src = _resolve(project, s["file"])
                if src is None:
                    continue
                m = matte_path(project, src)
                if not m.is_file():
                    status("behind", f"Cutting the presenter out of her clip for {sid} ({src.name[-36:]}) …",
                           k / max(1, len(want)))
                    t0 = time.time()
                    n = make_matte(src, m, cancel=cancel)
                    made += 1
                    log(f"🪄 Presenter matte for {sid}: {n} frames in {time.time() - t0:.0f} s ({m.name})")
            status("behind", f"Making the preview of {sid} with her in front of the words …", (k + 0.7) / max(1, len(want)))
            if make_preview(project, compiled, sid) is not None:
                ready.append(sid)
            else:
                missing.append(sid)
        except RuntimeError as e:
            missing.append(sid)
            log(f"⚠️ Words behind the presenter on {sid}: {str(e)[:200]}", "warning")
    return {"made": made, "slides": ready, "missing": missing}


def state(project, compiled: dict) -> dict:
    """For the dialog: {"can": this computer can cut, "slides": {id: "on" | "off" | "making"}}."""
    on = set(on_ids(project.data))
    out = {}
    for sid in candidates(compiled):
        if sid not in on:
            out[sid] = "off"
            continue
        spans = _preview_spans(project, compiled, sid)
        ok = bool(spans) and all(p["matte"].is_file() for p in spans["pieces"]) and \
            _clip_path(project, sid, spans["n0"], spans["n1"], [p["src"].name for p in spans["pieces"]]).is_file()
        out[sid] = "on" if ok else "making"
    return {"can": can_cut(), "slides": out}


def payload(project, compiled: dict, url_of: Callable) -> dict:
    """For the page: {slide id: {"src": the see-through clip's URL ("" in a render), "n0": its first
    narration second}} of every slide whose words go behind the presenter and whose mattes are made."""
    out = {}
    on = set(on_ids(project.data))
    for sid in candidates(compiled):
        if sid not in on:
            continue
        spans = _preview_spans(project, compiled, sid)
        if not spans or any(not p["matte"].is_file() for p in spans["pieces"]):
            continue
        clip = _clip_path(project, sid, spans["n0"], spans["n1"], [p["src"].name for p in spans["pieces"]])
        out[sid] = {"src": (url_of(str(clip.relative_to(project.dir))) or "") if clip.is_file() else "", "n0": spans["n0"]}
    return out


def render_plan(project, compiled: dict, boxes: dict) -> dict:
    """What _host_filter needs: {"behind": [{"slide", "t0", "t1" (wall seconds), "box": [x, y, w, h] in
    1920 x 1080 px}], "mattes": {footage file: matte file}}. `boxes`: {slide id: [x, y, w, h]} of each
    caption as the page lays it out (measure)."""
    behind, mattes = [], {}
    on = set(on_ids(project.data))
    host = project.host() or {}
    for sid in candidates(compiled):
        box = boxes.get(sid)
        if sid not in on or not box:
            continue
        m = next((x for x in compiled["slides"] if str(x["id"]) == sid), None)
        x, y, w, h = box
        x0, y0 = max(0, int(x - PAD)), max(0, int(y - PAD))
        x1, y1 = min(1920, int(x + w + PAD)), min(1080, int(y + h + PAD))
        if x1 - x0 < 8 or y1 - y0 < 8:
            continue
        behind.append({"slide": sid, "t0": float(m["t0"]), "t1": float(m["t1"]) + 0.4, "box": [x0, y0, x1 - x0, y1 - y0]})
    if behind:
        for p in host.get("parts") or []:
            src = _resolve(project, p.get("orig") or p["file"])
            if src is None:
                continue
            m = matte_path(project, src)
            if m.is_file():
                for name in (p.get("file"), p.get("orig")):
                    if name:
                        mattes[str(name)] = str(m)
                        full = _resolve(project, name)
                        if full is not None:
                            mattes[str(full)] = str(m)
    return {"behind": behind, "mattes": mattes}


MEASURE_JS = ("(function(ids){var out={};ids.forEach(function(id){var s=document.getElementById(id);if(!s)return;"
              "var el=s.querySelector('.host-say');if(!el)return;var was=s.classList.contains('on');s.classList.add('on');"
              "var st=document.getElementById('stage').getBoundingClientRect(),k=st.width/1920,r=el.getBoundingClientRect();"
              "var x0=r.left,y0=r.top,x1=r.right,y1=r.bottom;Array.prototype.forEach.call(el.querySelectorAll('.hw'),function(w){"
              "var q=w.getBoundingClientRect();x0=Math.min(x0,q.left);y0=Math.min(y0,q.top);x1=Math.max(x1,q.right);y1=Math.max(y1,q.bottom);});"
              "if(!was)s.classList.remove('on');out[id]=[(x0-st.left)/k,(y0-st.top)/k,(x1-x0)/k,(y1-y0)/k];});return JSON.stringify(out);})")


def measure(page: Path, ids: list) -> dict:
    """{slide id: [x, y, w, h]} of each slide's caption on the page, in 1920 x 1080 px."""
    if not ids:
        return {}
    import asyncio
    import explainer_video as xv

    async def go():
        async with xv._Chrome(*xv.find_chrome()) as ch:
            await ch.open(page, 0.5)
            return await ch.evaluate(MEASURE_JS + "(" + json.dumps(list(ids)) + ")")
    try:
        return {k: [float(v) for v in box] for k, box in json.loads(asyncio.run(go()) or "{}").items()}
    except Exception:  # noqa: BLE001 - the words stay in front
        return {}
