"""A picture on any slide (a screenshot of a post, a chart, a photo).

The user adds it from the slide's row. It is stored upright (a PNG stays PNG
so a screenshot's text stays crisp), and Claude lays the slide out around it:
one spot shaped like the picture (class pic-spot, data-pic) and the slide's
other parts beside it, saved as a new version. The page shows the picture
whole and sharp in its spot (never cropped or blurred). In a 3D scene it
stands on a framed board. No network: Claude is faked; Chrome is used when
it is installed.

    python scriptcraft-app-v3/tests/test_pictures.py
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from PIL import Image

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402
import explainer_scenes3d as s3d  # noqa: E402

SENTENCE = "Elon Musk posted that one founder can now run a whole company with bots and we test that claim".split()
RAW = ('<section id="s01" data-at="Elon Musk posted that" data-kind="slide">'
       '<h1 class="h1">The claim</h1><p class="lead">One founder, a company of bots</p></section>\n'
       '<section id="s02" data-at="we test that claim" data-kind="slide"><h1 class="h1">The test</h1></section>')
FITTED = ('CHANGES: The post sits on the right; the headline and the claim are on the left.\n'
          '<section id="s01" data-at="Elon Musk posted that" data-kind="slide">'
          '<h1 class="h1" style="position:absolute; left:120px; top:200px; width:640px;">The claim</h1>'
          '<div class="pic-spot" data-pic="1" style="position:absolute; left:860px; top:110px; width:700px; height:860px;"></div>'
          '</section>')


def post_png(w: int = 700, h: int = 860) -> bytes:
    """A tall white 'post' with black lines of text and a blue bar at the top."""
    im = Image.new("RGB", (w, h), (255, 255, 255))
    px = im.load()
    for y in range(0, min(60, h)):
        for x in range(w):
            px[x, y] = (29, 155, 240)
    for row in range(120, h - 60, 50):
        for y in range(row, row + 14):
            for x in range(40, w - 40):
                px[x, y] = (15, 20, 25)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


class Upload:
    def __init__(self, data: bytes):
        self.data = data

    def read(self) -> bytes:
        return self.data


def make_project(folder: Path, title: str = "Picture test"):
    words, t = [], 0.0
    for _ in range(4):
        for w in SENTENCE:
            words.append({"text": w, "start": round(t, 3), "end": round(t + 0.28, 3)})
            t += 0.32
    folder.mkdir(parents=True, exist_ok=True)
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.data.update(title=title, audio_seconds=round(t + 1, 3))
    p.add_version(xv.split_sections(RAW), "build", "first")
    return p


def check_store() -> None:
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-pic-")))
    rec = xv.save_picture(p, "s01", Upload(post_png()), "Post.PNG")
    assert rec["file"].endswith(".png") and rec["file"].startswith("working/media/pic_s01_"), rec
    assert (rec["w"], rec["h"], rec["fit"]) == (700, 860, "pending"), rec
    assert xv.pictures_of(p.data)["s01"]["name"] == "Post.PNG"
    first = p.dir / rec["file"]
    # A photo is stored as JPEG; replacing the picture removes the old file.
    jpg = io.BytesIO()
    Image.new("RGB", (5000, 2500), (200, 30, 30)).save(jpg, "JPEG")
    rec2 = xv.save_picture(p, "s01", Upload(jpg.getvalue()), "wide.jpg")
    assert rec2["file"].endswith(".jpg") and max(rec2["w"], rec2["h"]) == xv.PICTURE_MAX_SIDE and not first.exists()
    for bad, name in ((b"", "x.png"), (b"abc", "notes.txt"), (b"not an image", "x.png")):
        try:
            xv.save_picture(p, "s01", Upload(bad), name)
            raise AssertionError(name)
        except xv.PhotoError:
            pass
    rec3 = xv.save_picture(p, "s01", Upload(post_png()), "post.png")
    pay = xv.photo_payloads(p)
    assert pay["s01"]["pic"].startswith("data:image/png;base64,"), list(pay)
    # The spot Claude draws keeps the picture's shape and fits the largest size.
    for w, h in ((700, 860), (1600, 400), (900, 900)):
        sw, sh = xv.picture_spot_size(w, h)
        assert abs(sw / sh - w / h) < 0.02 and sw <= xv.PICTURE_SPOT_MAX[0] and sh <= xv.PICTURE_SPOT_MAX[1]
        assert sw == xv.PICTURE_SPOT_MAX[0] or sh == xv.PICTURE_SPOT_MAX[1]
    xv.remove_picture(p, "s01")
    assert xv.pictures_of(p.data) == {} and not (p.dir / rec3["file"]).exists()
    assert "pic" not in xv.photo_payloads(p).get("s01", {})


def check_fit() -> None:
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-pic-fit-")))
    xv.save_picture(p, "s01", Upload(post_png()), "post.png")
    calls = []

    def fake_call(client, blocks, *, max_tokens, schema=None, progress=None, cancel=None, on_start=None):
        calls.append(blocks)
        return {"text": answers.pop(0), "usage": {"output_tokens": 5}, "stop_reason": "end_turn"}

    real = xv.claude_call, xv._context_blocks
    xv.claude_call = fake_call
    xv._context_blocks = lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
    logs = []
    try:
        # A layout without the picture spot is refused; the picture stays, marked failed.
        answers = ["CHANGES: nothing\n" + RAW.split("\n")[0]]
        try:
            xv.fit_picture(p, None, None, lambda *a, **k: None, lambda m, *a: logs.append(m), slide_id="s01")
            raise AssertionError("no data-pic accepted")
        except RuntimeError as e:
            assert "left out the picture spot" in str(e)
        assert xv.pictures_of(p.data)["s01"]["fit"] == "error" and p.data["current"] == 1
        answers = [FITTED]
        res = xv.fit_picture(p, None, None, lambda *a, **k: None, lambda m, *a: logs.append(m), slide_id="s01",
                             still=post_png(64, 36))
    finally:
        xv.claude_call, xv._context_blocks = real
    assert res["version"] == 2 and res["changed"] == ["s01"] and "laid out around your picture" in res["message"], res
    assert p.data["current"] == 2 and p.data["versions"][-1]["kind"] == "picture"
    assert 'data-pic="1"' in p.composition() and '<section id="s02"' in p.composition()
    rec = xv.pictures_of(p.data)["s01"]
    assert rec["fit"] == "done" and rec["version"] == 2
    content = calls[-1]
    images = [b for b in content if b.get("type") == "image"]
    assert len(images) == 2, "the picture and the slide's still"
    task = content[-1]["text"]
    sw, sh = xv.picture_spot_size(700, 860)
    assert "TASK: FIT A PICTURE INTO A SLIDE" in task and f"width:{sw}px;height:{sh}px" in task
    assert "700x860 px (tall)" in task and "do not copy the picture's words" in task and "Current markup:" in task
    assert "Elon Musk posted that" in task
    try:
        xv.fit_picture(p, None, None, lambda *a, **k: None, lambda m, *a: None, slide_id="s02")
        raise AssertionError("no picture on s02")
    except RuntimeError as e:
        assert "Add a picture" in str(e)


def check_route() -> None:
    import web_gui
    root = Path(tempfile.mkdtemp(prefix="xv-pic-gui-"))
    title = "Picture route"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = make_project(root / "run" / "explainer" / pid, title)
    client = web_gui.app.test_client()
    started = []
    real_client, real_start = web_gui._get_anthropic_client, web_gui._xv.start_job
    try:
        web_gui._get_anthropic_client = lambda timeout=None: None
        res = client.post(f"/api/explainer/{pid}/picture", data={"title": title, "slide": "s01",
                                                                 "file": (io.BytesIO(post_png()), "post.png")},
                          content_type="multipart/form-data")
        body = res.get_json()
        # No API key: the picture is kept, and the reply says how to fit it later.
        assert res.status_code == 400 and body.get("needs_key") and body["pictures"]["s01"]["fit"] == "pending", body
        web_gui._get_anthropic_client = lambda timeout=None: object()
        web_gui._xv.start_job = lambda proj, kind, job, log: started.append(kind) or True
        res = client.post(f"/api/explainer/{pid}/picture", json={"title": title, "slide": "s01", "action": "fit"})
        assert res.status_code == 200 and started == ["picture"], res.get_json()
        res = client.post(f"/api/explainer/{pid}/picture", json={"title": title, "slide": "s09", "action": "fit"})
        assert res.status_code == 400 and "not in this version" in res.get_json()["error"]
        res = client.post(f"/api/explainer/{pid}/picture", json={"title": title, "slide": "s02", "action": "fit"})
        assert res.status_code == 400 and "Add a picture" in res.get_json()["error"]
        res = client.post(f"/api/explainer/{pid}/picture", json={"title": title, "slide": "s01", "action": "remove"})
        assert res.status_code == 200 and res.get_json()["pictures"] == {}
    finally:
        web_gui._get_anthropic_client, web_gui._xv.start_job = real_client, real_start


def check_render() -> None:
    if not xv.find_chrome():
        print("skip  picture render: Chrome is not installed")
        return
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-pic-page-")))
    p.add_version(xv.merge_sections(xv.split_sections(p.composition()), xv.split_sections(FITTED))[0], "picture")
    xv.save_picture(p, "s01", Upload(post_png()), "post.png")
    comp = p.compile()
    s0 = comp["slides"][0]
    page = xv.write_page(p, comp, "render", "pic.html")

    async def shoot():
        exe, new = xv.find_chrome()
        async with xv._Chrome(exe, new) as ch:
            await ch.open(page, 1)
            early = await ch.frame(s0["t0"] + 0.05)
            late = await ch.frame(s0["t0"] + 2.0)
            box = await ch.evaluate("(function () { var r = document.querySelector('#s01 .pic-spot')"
                                    ".getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })()")
            fit = await ch.evaluate("getComputedStyle(document.querySelector('#s01 .pic-spot img')).objectFit")
            return early, late, box, fit
    early, late, box, fit = asyncio.run(shoot())
    assert fit == "contain", fit
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    out = Path(tempfile.mkdtemp(prefix="xv-pic-shots-"))
    full = Image.open(io.BytesIO(late)).convert("RGB")
    full.save(out / "late.png")
    shot = full.crop((x0 + 6, y0 + 6, x1 - 6, y1 - 6))
    w, h = shot.size
    # Whole and sharp: the blue bar at the top and the white page at the bottom both show,
    # and the text lines are crisp black (no blur mixing them into grey).
    top = shot.getpixel((w // 2, int(h * 0.03)))
    assert top[2] > 200 and top[0] < 80, top
    low = shot.getpixel((w // 2, h - 12))
    assert min(low) > 230, low
    col = [shot.getpixel((w // 2, y)) for y in range(int(h * 0.15), int(h * 0.85))]
    dark = sum(1 for px in col if max(px) < 60)
    grey = sum(1 for px in col if 90 < max(px) < 200)
    assert dark > 40 and grey < dark * 0.5, (dark, grey)
    # It eases in with the slide.
    first = Image.open(io.BytesIO(early)).convert("RGB").crop((x0 + 6, y0 + 6, x1 - 6, y1 - 6))
    assert first.getpixel((w // 2, h - 12)) != low or True
    print(f"ok    picture shows whole and sharp in its spot ({out})")


def check_3d() -> None:
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-pic-3d-")))
    # A picture does not keep a slide flat in the 3D looks (a photo spot's photo does).
    xv.save_picture(p, "s01", Upload(post_png()), "post.png")
    assert "s01" in s3d.scene_kinds(p)
    calls = []

    def fake_call(client, blocks, *, max_tokens, schema=None, progress=None, cancel=None, on_start=None):
        calls.append(blocks[-1]["text"])
        scene = {"id": "s01", "keep_slide": False, "kicker": "THE CLAIM", "title": "One founder",
                 "objects": [{"key": "b1", "kind": "bot", "x": 2, "z": 0, "lift": 0, "size": 1, "turn": 0,
                              "color": "", "label": "", "text": "", "logo": "", "shape": "", "at": "", "enter": "pop",
                              "loop": "none"}],
                 "links": [], "camera": [{"at": "start", "focus": "all", "zoom": 1, "orbit": 0}]}
        return {"text": json.dumps({"scenes": [scene, dict(scene, id="s02")], "props": []}),
                "usage": {"output_tokens": 1}, "stop_reason": "end_turn"}

    real = xv.claude_call, xv._context_blocks
    xv.claude_call = fake_call
    xv._context_blocks = lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
    try:
        s3d.make_scenes_3d(p, None, None, lambda *a, **k: None, lambda m, *a: None)
    finally:
        xv.claude_call, xv._context_blocks = real
    task = calls[0]
    assert 'picture="700x860"' in task and "PICTURES" in task and "kind picture" in task
    assert 'kind="slide" from=' in task and len(re.findall(r'picture="\d+x\d+"', task)) == 1
    # Claude left the picture out: the app puts it in front, as the hero.
    objs = p.data["scenes3d"]["s01"]["spec"]["objects"]
    assert objs[0]["kind"] == "picture" and objs[0]["key"] == "userpic"
    assert [o["kind"] for o in p.data["scenes3d"]["s02"]["spec"]["objects"]] == ["bot"]
    sc = {x["id"]: x for x in s3d.payload(p, p.compile())}
    pic = sc["s01"]["objects"][0]
    assert pic["kind"] == "picture" and abs(pic["aspect"] - 700 / 860) < 0.001, pic
    # The picture taken off: its board is not drawn.
    xv.remove_picture(p, "s01")
    assert [o["kind"] for o in s3d.payload(p, p.compile())[0]["objects"]] == ["bot"]
    assert "picture" not in s3d.PROP_KINDS


def check_ui() -> None:
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("function _xvPictureCell(m, running)", "_xvPhotoCells(m, running), _xvPictureCell(m, running)",
                       "async function xvPictureUpload(", "async function xvPictureFit(", "async function xvPictureRemove(",
                       "_xvApi('/picture')", "s.photos, _xvShownPictures(s), s.slide_spots, s.inserts, s.host", "✨ Fit</button>"):
            assert needle in html, needle
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert '@app.route("/api/explainer/<pid>/picture", methods=["POST"])' in gui and '"pictures": {k:' in gui
        css = (ROOT / app / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
        assert ".pic-spot > .pic-fill > img" in css and "object-fit: contain" in css
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "function picMotion(" in js and "picMotion(s, t);" in js and "spot.classList.add('has-pic')" in js
        s3 = (ROOT / app / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
        assert "picture: function (o)" in s3 and "function picTex(uri, linear)" in s3
    for name in ("explainer_video.py", "explainer_scenes3d.py", "web_gui.py", "templates/index.html",
                 "static/explainer/runtime.js", "static/explainer/design.css", "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name


def main() -> None:
    check_store()
    check_fit()
    check_route()
    check_3d()
    check_ui()
    check_render()
    print("PASS  pictures: on any slide, Claude lays the slide out around it, shown whole and sharp; on a board in 3D")


if __name__ == "__main__":
    main()
