"""Photos for a slide's photo spots.

The user uploads a photo from the slide's row. It is stored upright and
scaled down, embedded in the page (the page only allows embedded images),
fills its spot without being squashed, and comes into focus and pushes in
slowly. No Claude and no network; Chrome is used when it is installed.

    python scriptcraft-app-v3/tests/test_photo_spots.py
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import os
import sys
import tempfile
from pathlib import Path

from PIL import Image

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")


def load(name: str, app: str):
    sys.path.insert(0, str(ROOT / app))
    spec = importlib.util.spec_from_file_location(name, ROOT / app / "explainer_video.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def stripes(w: int, h: int) -> bytes:
    """A wide test photo: sharp red and blue stripes, so focus and zoom can be measured."""
    im = Image.new("RGB", (w, h), (220, 40, 40))
    px = im.load()
    for x in range(w):
        if (x // 40) % 2:
            for y in range(h):
                px[x, y] = (40, 90, 230)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


class Upload:
    def __init__(self, data: bytes):
        self.data = data

    def read(self) -> bytes:
        return self.data


def timeline_of(xv):
    sentence = "Markets moved by more than anyone expected today and the index fund paid for the drop".split()
    words, t = [], 0.0
    for _ in range(6):
        for word in sentence:
            words.append({"text": word, "start": round(t, 3), "end": round(t + 0.28, 3)})
            t += 0.32
    return xv.Timeline(words, t + 2), t + 2


RAW = ('<section id="s01" data-at="Markets moved by more" data-kind="slide">'
       '<h1 class="h1">Markets moved</h1>'
       '<div class="photo-spot" style="position:absolute; left:960px; top:240px; width:760px; height:560px;"></div>'
       '</section>')


def check_store(xv) -> None:
    folder = Path(tempfile.mkdtemp(prefix="xv-photo-"))
    p = xv.open_project(folder)
    p.data.update(title="Photo test")
    p.save()
    rec = xv.save_photo(p, "s01", 0, Upload(stripes(4000, 2000)), "Wide.PNG")
    path = folder / rec["file"]
    assert path.is_file() and rec["file"].startswith("working/media/photo_s01_0_") and rec["file"].endswith(".jpg")
    assert max(rec["w"], rec["h"]) == xv.PHOTO_MAX_SIDE and rec["name"] == "Wide.PNG", rec
    assert p.data["photos"]["s01:0"]["file"] == rec["file"]
    uri = xv.photo_payloads(p)["s01"]["0"]
    assert uri.startswith("data:image/jpeg;base64,")
    # A new photo replaces the old file; removing it deletes the copy.
    rec2 = xv.save_photo(p, "s01", 0, Upload(stripes(800, 600)), "small.png")
    assert not path.is_file() and (folder / rec2["file"]).is_file()
    for bad, name in ((b"not an image", "x.jpg"), (stripes(10, 10), "x.gif"), (b"", "x.png")):
        try:
            xv.save_photo(p, "s01", 0, Upload(bad), name)
        except xv.PhotoError:
            pass
        else:
            raise AssertionError(name)
    xv.remove_photo(p, "s01", 0)
    assert not (folder / rec2["file"]).is_file() and not xv.photo_payloads(p) and p.data["photos"] == {}
    # The slide list counts the spots, so the row offers an upload.
    timeline, duration = timeline_of(xv)
    comp = xv.compile_composition(RAW, timeline, duration=duration, plan={"slides": [], "sections": []},
                                  logos={}, values={}, logo_choices={}, host_on=False)
    assert comp["slides"][0]["photo_spots"] == 1, comp["slides"][0]


def check_route(xv) -> None:
    import web_gui
    folder_root = Path(tempfile.mkdtemp(prefix="xv-photo-gui-"))
    title = "Photo route"
    web_gui._get_run_output_dir = lambda script_title, create=True: folder_root / "run"
    pid = xv.new_project_id()
    folder = folder_root / "run" / "explainer" / pid
    folder.mkdir(parents=True)
    p = web_gui._xv.open_project(folder)
    p.data.update(title=title)
    p.save()
    client = web_gui.app.test_client()
    res = client.post(f"/api/explainer/{pid}/photo", data={"title": title, "slide": "s01", "index": "0",
                                                          "file": (io.BytesIO(stripes(900, 600)), "shot.png")},
                      content_type="multipart/form-data")
    body = res.get_json()
    assert res.status_code == 200 and body["success"], body
    assert body["photos"]["s01:0"]["name"] == "shot.png"
    res = client.post(f"/api/explainer/{pid}/photo", data={"title": title, "slide": "s01", "index": "0",
                                                          "file": (io.BytesIO(b"x"), "notes.txt")},
                      content_type="multipart/form-data")
    assert res.status_code == 400
    res = client.post(f"/api/explainer/{pid}/photo", json={"title": title, "slide": "s01", "index": 0, "remove": True})
    assert res.status_code == 200 and res.get_json()["photos"] == {}


def check_render(xv) -> None:
    if not xv.find_chrome():
        print("skip  photo render: Chrome is not installed")
        return
    timeline, duration = timeline_of(xv)
    comp = xv.compile_composition(RAW, timeline, duration=duration, plan={"slides": [], "sections": []},
                                  logos={}, values={}, logo_choices={}, host_on=False)
    s0 = comp["slides"][0]
    folder = Path(tempfile.mkdtemp(prefix="xv-photo-page-"))
    p = xv.open_project(folder)
    xv.save_photo(p, "s01", 0, Upload(stripes(1600, 600)), "wide.png")   # wider than the spot: cropped, not squashed
    page = folder / "page.html"
    page.write_text(xv.page_html(comp, mode="render", photos=xv.photo_payloads(p)), encoding="utf-8")

    async def shoot():
        exe, headless_new = xv.find_chrome()
        async with xv._Chrome(exe, headless_new) as ch:
            await ch.open(page, 1)
            early = await ch.frame(s0["t0"] + 0.15)
            late = await ch.frame(min(s0["t1"] - 0.2, s0["t0"] + 6))
            box = await ch.evaluate("(function () { var r = document.querySelector('#s01 .photo-spot')"
                                    ".getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })()")
            return early, late, box
    early, late, box = asyncio.run(shoot())
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    inner = (x0 + 30, y0 + 30, x1 - 30, y1 - 30)
    a = Image.open(io.BytesIO(early)).convert("RGB").crop(inner)
    b = Image.open(io.BytesIO(late)).convert("RGB").crop(inner)
    out = Path(tempfile.mkdtemp(prefix="xv-photo-shots-"))
    a.save(out / "early.png")
    b.save(out / "late.png")

    def photo_like(px):                      # red, blue, or (blurred edge) a mix of them; not the dark empty spot
        r, g, bl = px
        return max(r, bl) > 110 and max(r, bl) - g > 40
    # The photo fills the spot: corners and middle are photo colours, not the empty spot's panel.
    for im in (a, b):
        w, h = im.size
        for pt in ((4, 4), (w - 5, 4), (4, h - 5), (w - 5, h - 5), (w // 2, h // 2)):
            assert photo_like(im.getpixel(pt)), (pt, im.getpixel(pt))

    def sharpness(im):                       # share of clean red or blue pixels: blur mixes them into purple
        small = im.resize((im.size[0] // 2, im.size[1] // 2))
        px = list(small.getdata())
        return sum(1 for r, g, bl in px if abs(r - bl) > 120) / len(px)

    def stripe_width(im):
        row = [im.getpixel((x, im.size[1] // 2))[0] > im.getpixel((x, im.size[1] // 2))[2] for x in range(im.size[0])]
        runs, n = [], 0
        for k in range(1, len(row)):
            n += 1
            if row[k] != row[k - 1]:
                runs.append(n)
                n = 0
        inner_runs = runs[1:-1] or runs
        return sum(inner_runs) / max(1, len(inner_runs))
    # It comes into focus, and it pushes in (the stripes get wider).
    assert sharpness(b) > 1.15 * sharpness(a), (sharpness(a), sharpness(b))
    assert stripe_width(b) > stripe_width(a) * 1.03, (stripe_width(a), stripe_width(b))
    print(f"ok    photo fills its spot, focuses in and pushes in ({out})")


def check_ui() -> None:
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert "function _xvPhotoCells(" in html and "_xvPhotoCells(m, running)" in html
        assert "async function xvPhotoUpload(" in html and "async function xvPhotoRemove(" in html
        assert "articlesKey, s.emphasis, s.photos," in html
        css = (ROOT / app / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
        assert ".photo-spot.has-photo" in css and "object-fit: cover" in css and "on the Slides tab" in css
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "function photoMotion(" in js and "photoMotion(s, t);" in js


def main() -> None:
    local = load("photo_v3", APPS[0])
    container = load("photo_v3c", APPS[1])
    for xv in (local, container):
        check_store(xv)
    assert local.PHOTO_MAX_SIDE == container.PHOTO_MAX_SIDE
    check_ui()
    check_route(local)
    check_render(local)
    print("PASS  photo spots: upload from the slide row, fill the spot, focus in and push in")


if __name__ == "__main__":
    main()
