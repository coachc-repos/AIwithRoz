"""✂️ Quote slides with the speaker cut out of their photo.

The user (2026-12-15): "have more style with the quotes and pictures of those quoting", with a reference frame:
the speaker cut out of a photo with a white outline, standing at the bottom right, beside the quote in big
bold capitals whose key words are coloured and whose words come on as they are spoken.

A quote slide (class quote-split) whose photo spot has a photo of a person plays that way: the app cuts the
person out of the photo (this Mac's own person segmentation, Core Image: no service, no cost), gives the
cut-out a white outline, and the page slides it up beside the quote. Where the cut-out cannot be made (no
person in the photo, or a computer without Core Image, such as the cloud app's Linux), the slide keeps its
plain photo.

Only the standard library is imported at load.
"""
from __future__ import annotations

import base64
import re
import tempfile
from pathlib import Path
from typing import Optional

OFF_KEY = "quote_cut_off"       # project.data: the slides whose quote keeps its plain photo
MAX_SIDE = 1500                 # the cut-out's longer side, in pixels
MIN_SHARE = 0.04                # less of the photo than this is a person: no cut-out
OUTLINE = 0.013                 # the white outline's width, as a share of the photo's shorter side
_URIS: dict = {}


def can_cut() -> bool:
    """This computer can cut a person out of a photo (macOS with Core Image's person segmentation)."""
    try:
        import Quartz
        return Quartz.CIFilter.filterWithName_("CIPersonSegmentation") is not None
    except Exception:  # noqa: BLE001
        return False


def _person_mask(path: Path):
    """The person in the picture as a greyscale mask the picture's size (white is the person), or None."""
    import Quartz
    from Foundation import NSURL
    from PIL import Image
    img = Quartz.CIImage.imageWithContentsOfURL_(NSURL.fileURLWithPath_(str(path)))
    if img is None:
        return None
    seg = Quartz.CIFilter.filterWithName_("CIPersonSegmentation")
    if seg is None:
        return None
    seg.setValue_forKey_(img, "inputImage")
    seg.setValue_forKey_(0, "inputQualityLevel")                 # 0: the accurate one
    mask = seg.outputImage()
    if mask is None:
        return None
    ext, me = img.extent(), mask.extent()
    if not me.size.width or not me.size.height:
        return None
    mask = mask.imageByApplyingTransform_(Quartz.CGAffineTransformMakeScale(ext.size.width / me.size.width,
                                                                           ext.size.height / me.size.height))
    with tempfile.TemporaryDirectory(prefix="xv-cut-") as d:
        out = Path(d) / "mask.png"
        ctx = Quartz.CIContext.contextWithOptions_(None)
        ok = ctx.writePNGRepresentationOfImage_toURL_format_colorSpace_options_error_(
            mask, NSURL.fileURLWithPath_(str(out)), Quartz.kCIFormatRGBA8, Quartz.CGColorSpaceCreateDeviceRGB(), {}, None)
        if not (ok[0] if isinstance(ok, tuple) else ok) or not out.is_file():
            return None
        return Image.open(out).convert("RGB").split()[0].copy()


TORN_WIDE = 2.7            # the torn sheet reaches this much further than the old even outline
TORN_CUT = 46              # where the sheet ends, on the blurred mask (0-255)
FRAY_REACH = 9             # how far past the edge loose fibres reach, on the same scale


def outlined(picture, mask):
    """The person on a clear ground with a sheet of torn white paper round them (an RGBA picture, trimmed to the outline).
    None when the mask holds no person."""
    import random
    from PIL import Image, ImageChops, ImageFilter
    W, H = picture.size
    mask = mask.resize((W, H))
    share = sum(mask.histogram()[128:]) / float(W * H)
    if share < MIN_SHARE:
        return None
    alpha = mask.point(lambda v: 0 if v < 40 else min(255, int((v - 40) * 255 / 150)))      # a firm edge
    cut = picture.convert("RGBA")
    cut.putalpha(alpha)
    r = max(5, int(min(W, H) * OUTLINE * TORN_WIDE))
    pad = r * 3
    # The outline does not run along the bottom when the person is cut off there (they stand on the frame's edge).
    grounded = alpha.crop((0, H - 2, W, H)).getbbox() is not None
    big = Image.new("L", (W + pad * 2, H + pad * (1 if grounded else 2)), 0)
    big.paste(alpha, (pad, pad))
    # The white is a sheet of paper torn round the person, not a glow (user, 2026-12-16: "instead of a glow
    # around the picture have the white part look like torn paper edges"): how far the paper reaches changes
    # along the edge, in large bites and small nicks, and the edge itself is crisp. The same photo always
    # tears the same way.
    field = big.filter(ImageFilter.GaussianBlur(r))
    rnd = random.Random(W * 7919 + H * 104729)

    def noise(cell: float) -> "Image.Image":
        w, h = max(2, int(big.size[0] / cell)), max(2, int(big.size[1] / cell))
        small = Image.frombytes("L", (w, h), bytes(rnd.getrandbits(8) for _ in range(w * h)))
        return small.resize(big.size, Image.BICUBIC)

    # Three sizes of roughness: large bites, small nicks, and the fine tooth of torn fibre.
    rough = ImageChops.add(noise(r * 1.5).point(lambda v: v // 4), noise(r * 0.36).point(lambda v: v // 7), 1.0, 0)
    rough = ImageChops.add(rough, noise(max(1.5, r * 0.1)).point(lambda v: v // 9), 1.0, 0)
    torn = ImageChops.add(field, rough, 1.0, -64)                       # (the noise is 0..127 round its middle, 64)
    near = field.point(lambda v: 255 if v > 12 else 0)                   # no scrap of paper far from the person
    solid = ImageChops.multiply(torn.point(lambda v: 255 if v > TORN_CUT else 0), near)
    # The fray (user, 2026-12-16: "the torn paper edges should have more detail showing the paper fraying a bit
    # more"): past the sheet's solid edge, loose fibres: thin, broken, thinning out, so the edge is feathered
    # with paper and not cut clean.
    hairs = noise(max(1.1, r * 0.055))
    fray = ImageChops.multiply(torn.point(lambda v: 255 if TORN_CUT - FRAY_REACH < v <= TORN_CUT else 0),
                               hairs.point(lambda v: 255 if v > 128 else 0))
    thin = ImageChops.multiply(torn.point(lambda v: 255 if TORN_CUT - FRAY_REACH * 2 < v <= TORN_CUT - FRAY_REACH else 0),
                               hairs.point(lambda v: 150 if v > 178 else 0))
    fray = ImageChops.multiply(ImageChops.lighter(fray.point(lambda v: v * 215 // 255), thin), near)
    ring = ImageChops.lighter(solid, fray).filter(ImageFilter.GaussianBlur(0.55))
    # The paper's torn core: a wide, rough band inside the edge, greyer and speckled, where the top layer
    # pulled away; the smooth sheet starts inside it.
    core = ImageChops.add(torn, hairs.point(lambda v: v // 6), 1.0, -21)
    inner = ImageChops.multiply(core.point(lambda v: 255 if v > TORN_CUT + 24 else 0), near).filter(ImageFilter.GaussianBlur(0.8))
    paper = Image.new("RGBA", big.size, (226, 221, 208, 255))
    speck = hairs.point(lambda v: 255 if v > 150 else 0)                 # (lighter fibres in the torn core)
    paper.paste(Image.new("RGBA", big.size, (241, 237, 227, 255)), (0, 0), speck)
    paper.paste(Image.new("RGBA", big.size, (252, 251, 247, 255)), (0, 0), inner)
    paper.putalpha(ring)
    out = Image.alpha_composite(Image.new("RGBA", big.size, (255, 255, 255, 0)), paper)
    layer = Image.new("RGBA", big.size, (0, 0, 0, 0))
    layer.paste(cut, (pad, pad), cut)
    out = Image.alpha_composite(out, layer)
    box = out.split()[3].getbbox()
    return out.crop(box) if box else None


def person_cutout(src: Path, dest: Path) -> Optional[dict]:
    """Cut the person out of `src` into `dest` (a PNG with a white outline). {"w", "h"} or None when the
    photo has no person or this computer cannot cut."""
    if not can_cut() or not Path(src).is_file():
        return None
    from PIL import Image, ImageOps
    picture = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    if max(picture.size) > MAX_SIDE:
        k = MAX_SIDE / float(max(picture.size))
        picture = picture.resize((max(2, int(picture.size[0] * k)), max(2, int(picture.size[1] * k))))
    with tempfile.TemporaryDirectory(prefix="xv-cut-") as d:
        upright = Path(d) / "photo.png"             # (as it is seen: a phone's sideways photo turned up)
        picture.save(upright)
        mask = _person_mask(upright)
    if mask is None:
        return None
    out = outlined(picture, mask)
    if out is None:
        return None
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    out.save(dest, optimize=True)
    return {"w": out.size[0], "h": out.size[1]}


def off_slides(data: Optional[dict]) -> set:
    return {str(x) for x in ((data or {}).get(OFF_KEY) or [])}


def set_off(project, sid: str, off: bool) -> None:
    """Keep this quote slide's plain photo (off) or cut the speaker out again."""
    with project.lock:
        now = off_slides(project.data)
        want = (now | {str(sid)}) if off else (now - {str(sid)})
        if want != now:
            project.data[OFF_KEY] = sorted(want)
            project.save()


def quote_slides(project) -> list:
    """The ids of the slides that are quote slides with a photo spot (their markup has quote-split)."""
    import explainer_video as xv
    try:
        sections = xv.split_sections(project.composition())
    except Exception:  # noqa: BLE001
        return []
    return [s["id"] for s in sections if "quote-split" in s["raw"] and "photo-spot" in s["raw"]]


def _photo_of(project, sid: str) -> Optional[Path]:
    rec = (project.data.get("photos") or {}).get(f"{sid}:0") or {}
    path = project.dir / str(rec.get("file") or "")
    return path if rec.get("file") and path.is_file() else None


def cutout_file(project, sid: str) -> Optional[Path]:
    """The slide's speaker cut out of their photo (made once per photo file), or None."""
    src = _photo_of(project, sid)
    if src is None:
        return None
    stamp = int(src.stat().st_mtime)
    safe = re.sub(r"[^A-Za-z0-9_-]", "", str(sid))
    dest = project.dir / "working" / "cutouts" / f"{safe}_{stamp}_torn2.png"
    none = dest.with_suffix(".none")
    if dest.is_file():
        return dest
    if none.is_file():
        return None
    try:
        made = person_cutout(src, dest)
    except Exception:  # noqa: BLE001 - the slide keeps its photo
        made = None
    if not made:
        if can_cut():                               # looked, and there is no person: do not look again
            none.parent.mkdir(parents=True, exist_ok=True)
            none.write_text("no person", encoding="utf-8")
        return None
    return dest


def status(project) -> dict:
    """{slide id: "on" | "off" | "none"} for the quote slides that have a photo: cut out, kept plain by the
    user, or no person found (or no Core Image here)."""
    off, out = off_slides(project.data), {}
    for sid in quote_slides(project):
        if _photo_of(project, sid) is None:
            continue
        out[sid] = "off" if sid in off else ("on" if cutout_file(project, sid) else "none")
    return out


def payloads(project, compiled: dict) -> dict:
    """{slide id: {"src", "w", "h", "words"}} for the quote slides that play with the speaker cut out. `words`
    are the narration's words on that slide with their video time ([[word, seconds]]): the page brings the
    quote's words on as each is spoken."""
    off = off_slides(project.data)
    ids = [sid for sid in quote_slides(project) if sid not in off]
    if not ids:
        return {}
    from PIL import Image
    out = {}
    slides = {str(m.get("id")): m for m in compiled.get("slides") or []}
    for sid in ids:
        m = slides.get(sid)
        path = cutout_file(project, sid) if m else None
        if not path:
            continue
        key = (str(path), path.stat().st_mtime)
        if key not in _URIS:
            with Image.open(path) as im:
                size = im.size
            _URIS[key] = ("data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii"), size)
        uri, (w, h) = _URIS[key]
        words = []
        try:
            import explainer_freescene as _free
            t0 = float(m["t0"])
            words = [[w0, round(t0 + float(s), 3)] for w0, s in _free.scene_request(project, compiled, sid)["words"]]
        except Exception:  # noqa: BLE001 - the page spreads the words over the slide
            words = []
        out[sid] = {"src": uri, "w": w, "h": h, "words": words}
    return out
