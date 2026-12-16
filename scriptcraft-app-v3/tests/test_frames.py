"""Frames for pictures and clips (user, 2026-12-15: "I want different positions to put images, videos,
presenters such as an angled square, different frames").

  - a picture in a spot can be framed plain, angled, as a polaroid, taped on, with a glow, with no frame or
    as a circle; the page gets the frame with the picture's spot (never for a full-screen one);
  - a clip in a framed spot can be plain, angled, a polaroid, glowing or bare; an angled clip carries the
    angle (away from its side of the frame) to the preview and to the render, where the footage is turned
    with its frame; a clip that fills a half, the full screen or a device has no frame;
  - the routes set them, the state lists the choices, the rows in Arrange have the menus.

The presenter's own frames are not part of this yet.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_frames.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv       # noqa: E402
import test_pictures as tp         # noqa: E402
import test_video_slides as tv     # noqa: E402


def check_pictures() -> None:
    p = tp.make_project(Path(tempfile.mkdtemp(prefix="frame-pic-")) / "run" / "explainer" / xv.new_project_id(), "Picture frames")
    xv.save_picture(p, "s01", tp.Upload(tp.post_png()), "post.png")
    xv.set_picture_spot(p, "s01", "middle-right")
    assert "frame" not in p.compile()["spots"]["pictures"][0], "the deck's own frame unless one is picked"
    for frame in xv.PICTURE_FRAMES:
        xv.set_picture_frame(p, "s01", frame)
        mine = [x for x in p.compile()["spots"]["pictures"] if x["slide"] == "s01"]
        assert mine and mine[0]["frame"] == frame and mine[0]["spot"] == "middle-right", mine
    xv.set_picture_spot(p, "s01", "full")
    assert "frame" not in p.compile()["spots"]["pictures"][0], "a full-screen picture has no frame"
    xv.set_picture_spot(p, "s01", "middle-left")
    xv.set_picture_frame(p, "s01", "")
    assert "frame" not in xv.pictures_of(p.data)["s01"]
    for bad in ("gold-leaf", "tilt; x"):
        try:
            xv.set_picture_frame(p, "s01", bad)
        except xv.PhotoError:
            pass
        else:
            raise AssertionError(f"accepted: {bad}")
    try:
        xv.set_picture_frame(p, "s02", "tilt")
    except xv.PhotoError as e:
        assert "Add a picture" in str(e)
    else:
        raise AssertionError("a slide with no picture took a frame")
    js = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    for needle in ("var FR = !full && p.frame ? p.frame : ''", "if (FR === 'tilt') {", "} else if (FR === 'polaroid') {",
                   "} else if (FR === 'taped') {", "} else if (FR === 'glow') {", "} else if (FR === 'bare') {",
                   "} else if (FR === 'circle') {", "+ (d.__turn || '');"):
        assert needle in js, needle
    print(f"ok    a picture in a spot takes one of {len(xv.PICTURE_FRAMES)} frames ({', '.join(xv.PICTURE_FRAMES)}); a full-screen one has none")


def check_clips() -> None:
    pane_r, pane_l = [1296, 386, 544, 306], [80, 386, 544, 306]
    assert xv.clip_frame({"frame": "tilt"}, "middle-right", pane_r, 18) == {"frame": "tilt", "tilt": xv.CLIP_TILT_DEG}
    assert xv.clip_frame({"frame": "tilt"}, "middle-left", pane_l, 18) == {"frame": "tilt", "tilt": -xv.CLIP_TILT_DEG}
    assert xv.clip_frame({"frame": "glow"}, "center-medium", [480, 270, 960, 540], 18) == {"frame": "glow"}
    for case in (({}, "middle-right", pane_r, 18), ({"frame": "tilt"}, "right-half", [960, 0, 960, 1080], 0),
                 ({"frame": "tilt"}, "laptop", pane_r, 6), ({"frame": "tilt"}, "full", None, 0),
                 ({"frame": "tilt"}, "mockup", pane_r, 12), ({"frame": "sparkle"}, "middle-right", pane_r, 18),
                 ({"frame": "tilt"}, xv.SCREEN_SPOT, pane_r, 18)):
        assert xv.clip_frame(*case) == {}, case
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="frame-clip-")) / "run" / "explainer" / xv.new_project_id(), "Clip frames")
    tv.add_clip(p, seconds=2.0, cid="yc_fr")
    with p.lock:
        bundle = xv.load_youtube(p.data)
        bundle["clips"][0]["slide"] = "s01"
        p.data["youtube"] = bundle
        p.save()
    xv.yt_set_place(p, "yc_fr", "middle-left")
    xv.yt_set_frame(p, "yc_fr", "tilt")
    comp = p.compile()
    row = xv.preview_clip_payloads(p, comp, lambda rel: "u")[0]
    assert row["frame"] == "tilt" and row["tilt"] == -xv.CLIP_TILT_DEG and row["pane"], row
    html = xv.page_html(comp, mode="preview", words=xv.load_words(p), clips=[row])
    assert '"frame": "tilt", "tilt": -4.0' in html, "the page gets the frame and its angle"
    xv.yt_set_place(p, "yc_fr", "full")
    assert "frame" not in xv.preview_clip_payloads(p, p.compile(), lambda rel: "u")[0], "a full-screen clip has no frame"
    xv.yt_set_frame(p, "yc_fr", "")
    assert "frame" not in xv.load_youtube(p.data)["clips"][0]
    try:
        xv.yt_set_frame(p, "yc_fr", "sparkle")
    except xv.YoutubeError:
        pass
    else:
        raise AssertionError("an unknown clip frame was accepted")
    src = (ROOT / APPS[0] / "explainer_video.py").read_text(encoding="utf-8")
    for needle in ('chains.append(f"[{lab}]format=yuva420p,rotate={rad:.6f}:ow={rw}:oh={rh}:c=black@0[{lab}t]")',
                   "bx, by = bx - (rw - bw) // 2, by - (rh - bh) // 2", "**clip_frame(c, place, pane, radius),"):
        assert needle in src, needle
    js = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    for needle in ("function clipFrame(d, c, P) {", "clipFrame(paneClip, c, an.dy > 0.05 ?", "turn = c && +c.tilt ? 'rotate(' + (+c.tilt) + 'deg)' : ''"):
        assert needle in js, needle
    print("ok    a clip in a framed spot takes a frame; an angled one carries its angle to the page and the render turns the footage with it; none in a half, full screen or on a device")


def check_routes_and_menus() -> None:
    os.environ.setdefault("SCRIPTCRAFT_SETTINGS_FILE", str(Path(tempfile.mkdtemp(prefix="frame-settings-")) / "settings.json"))
    import web_gui
    title = "Frame routes"
    p = tp.make_project(Path(tempfile.mkdtemp(prefix="frame-route-")) / "run" / "explainer" / xv.new_project_id(), title)
    xv.save_picture(p, "s01", tp.Upload(tp.post_png()), "post.png")
    xv.set_picture_spot(p, "s01", "middle-right")
    run = p.dir.parent.parent
    c = web_gui.app.test_client()
    keep = web_gui._get_run_output_dir
    try:
        web_gui._get_run_output_dir = lambda script_title, create=True: run
        r = c.post(f"/api/explainer/{p.id}/picture", json={"title": title, "slide": "s01", "action": "frame", "frame": "polaroid"})
        d = r.get_json()
        assert r.status_code == 200 and d["pictures"]["s01"]["frame"] == "polaroid", d.get("error")
        assert d["picture_frames"][0] == ["", "Plain"] and ["tilt", "Angled"] in d["picture_frames"] and ["tilt", "Angled"] in d["clip_frames"]
        r = c.post(f"/api/explainer/{p.id}/picture", json={"title": title, "slide": "s01", "action": "frame", "frame": "nope"})
        assert r.status_code == 400
        r = c.post(f"/api/explainer/{p.id}/picture", json={"title": title, "slide": "s01", "action": "frame", "frame": ""})
        assert r.status_code == 200 and not r.get_json()["pictures"]["s01"].get("frame")
    finally:
        web_gui._get_run_output_dir = keep
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("onchange=\"xvPicFrame(this.dataset.id, this.value)\"", "async function xvPicFrame(id, frame)",
                       "onchange=\"xvClipFrame(this.dataset.id, this.value)\"", "async function xvClipFrame(id, frame)",
                       "c.place, c.frame || '', c.file,", "v.in3d || '', v.frame || ''];"):
            assert needle in html, (app, needle)
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert 'elif action == "frame":' in gui and "_xv.yt_set_frame(p, (data.get(\"id\") or \"\").strip(), (data.get(\"frame\") or \"\").strip())" in gui
    for name in ("explainer_video.py", "web_gui.py", "templates/index.html", "static/explainer/runtime.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the routes set the frames, the state lists the choices, the picture and clip rows have a Frame menu")


def main() -> None:
    check_pictures()
    check_clips()
    check_routes_and_menus()
    print("PASS  frames for pictures and clips")


if __name__ == "__main__":
    main()
