"""Clips that fill their spot (user, 2026-12-03).

"The 'right tall' positioning for a clip is not correct as the window is on the right but very small
-- the window should be tall and the clip will just zoom in to fill it"; "demo clips of websites
should be tall as they are portrait when looking at an article so selecting right half should take up
the entire right half of the screen"; and of the demo window: "text should be left aligned and you
can't see the text in the recording demo clip it is way too small. We need an intelligent zoom in
place so text discussed should fill the space".

Checks:
- a tall or a half spot is the clip's pane whole (a half to the frame's edges, square corners) and
  the picture covers it, cropped around the focus; the user's zoom goes in from there; a small spot
  and the older places are as they were;
- a recorded web page: its text column is found in the recording (kept beside the file, measured
  once), fills the pane's width, and the page's colour goes on where the page ends; a filmed video
  is plain cover; a zoom or focus set by hand wins;
- the same numbers reach the preview (fit, bg, radius) and the render (fill, auto), and real frames
  agree: ffmpeg's picture of the page has the text across the pane, and Chrome's preview of a clip
  in a tall spot matches the render;
- the slide (or a 3D scene) still takes the other half;
- the demo window: its parts carry their own class names (the deck's .bar rule shrank the window's
  bar and wrapped its tab), the tab stays on one line, the recording covers the screen, and the
  label starts on the slide's own left edge.

No network, no model. ffmpeg makes the clips; Chrome draws the pages.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_clip_fill.py
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="fill-settings-")) / "settings.json")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = tempfile.mkdtemp(prefix="fill-channel-")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402

WORK = Path(os.environ.get("XV_FILL_SHOTS") or tempfile.mkdtemp(prefix="clip-fill-"))
WORDS = ("Here is the claim about agents and the scores they get on the board today "
         "then the post shows what the authors wrote in the update last month "
         "and last the numbers tell us which one to pick for the job").split()
RAW = ('<section id="s01" data-at="Here is the claim" data-kind="slide"><h1 class="h1" '
       'style="position:absolute;left:140px;top:300px">Agents score high</h1></section>\n'
       '<section id="s02" data-at="then the post shows" data-kind="demo" '
       'data-demo="Scroll the long post about the timelines update on the blog down to the sentence that matters">'
       '<div class="col gap-m" style="position:absolute; left:160px; top:300px; width:640px">'
       '<h2 class="h2">The update</h2><div class="row"><span class="chip gold">Nov 10</span></div></div></section>\n'
       '<section id="s03" data-at="and last the numbers" data-kind="slide"><h1 class="h1">The numbers</h1></section>')


def page_clip(path: Path, seconds: float = 4.0) -> Path:
    """A recorded article: a white page, a site bar across the top, a column of text lines in the
    middle 40% of the frame and thin ticks in the left margin."""
    boxes = ["drawbox=x=0:y=0:w=1920:h=52:color=0xf2f2f2:t=fill", "drawbox=x=30:y=14:w=26:h=26:color=0x222222:t=fill",
             "drawbox=x=1760:y=14:w=120:h=26:color=0xe2733c:t=fill"]
    y = 120
    while y < 1060:
        boxes.append(f"drawbox=x=576:y={y}:w=768:h=12:color=0x303030:t=fill")
        y += 26 if (y // 26) % 6 else 52
    boxes += [f"drawbox=x=14:y={400 + i * 18}:w=10:h=2:color=0x999999:t=fill" for i in range(12)]
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=white:s=1920x1080:r=30:d={seconds}",
                    "-vf", ",".join(boxes), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def film_clip(path: Path, seconds: float = 4.0) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=1920x1080:rate=30:duration={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def make_project(folder: Path):
    words, t = [], 0.0
    for w in WORDS:
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3
    folder.mkdir(parents=True, exist_ok=True)
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.data.update(title="Clip fill", audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(RAW), "build", "first")
    (p.dir / "working" / "media").mkdir(parents=True, exist_ok=True)
    page_clip(p.dir / "working/media/page.mp4")
    film_clip(p.dir / "working/media/film.mp4")
    return p


def clip(cid: str, slide: str, place: str, rel: str, **more) -> dict:
    return {"id": cid, "video": "v_" + cid, "label": cid, "slide": slide, "place": place, "file": rel, "status": "ready",
            "start": 0.0, "end": 4.0, "seconds": 4.0, "width": 1920, "height": 1080, "has_audio": False, "audio": "mute",
            "source": "upload", **more}


def set_clips(p, clips: list) -> None:
    p.data["youtube"] = {"videos": [], "clips": clips}
    p.save()


def check_panes_and_layout() -> None:
    assert xv.CLIP_FILL_SPOTS == ("left-tall", "right-tall", "left-half", "right-half")
    assert xv.clip_pane("right-tall", 1920, 1080) == [1320, 56, 544, 968] == xv.spot_box("right-tall")
    assert xv.clip_pane("left-tall", 1080, 1920) == [56, 56, 544, 968]
    assert xv.clip_pane("right-half", 1920, 1080) == [960, 0, 960, 1080], "the entire right half of the screen"
    assert xv.clip_pane("left-half", 1920, 1080) == [0, 0, 960, 1080]
    assert xv.clip_pane("upper-right", 1920, 1080) == [1320, 56, 544, 306] and xv.clip_pane("full") is None
    assert xv.clip_pane("right") == xv.clip_panes()["right"], "the older framed places stay"
    assert xv.clip_pane_radius("right-half") == 0 and xv.clip_pane_radius("left-half") == 0
    assert xv.clip_pane_radius("right-tall") == xv.CLIP_PANE_RADIUS == xv.clip_pane_radius("upper-left")
    assert xv.clip_fills("right-tall") and xv.clip_fills("left-half") and xv.clip_fills("mockup")
    assert not xv.clip_fills("upper-right") and not xv.clip_fills("right") and not xv.clip_fills("full")
    # A wide clip in the tall spot: scaled to the spot's height, the sides cropped evenly.
    lay = xv.clip_zoom_layout(1920, 1080, 544, 968, fill=True)
    assert lay["scale"] == (1720, 968) and lay["crop"] == (544, 968, 588, 0) and lay["pad"] == (544, 968, 0, 0), lay
    assert lay["rect"] == [-588, 0, 1720, 968] and lay["color"] == "black" and not lay["auto"]
    assert xv.clip_fit_filter(1920, 1080, 544, 968, fill=True) == \
        "scale=1720:968:flags=lanczos,setsar=1,crop=544:968:588:0,pad=544:968:0:0:black"
    # The focus goes to the pane's middle as far as the picture's edges allow.
    assert xv.clip_zoom_layout(1920, 1080, 544, 968, focus=(0.0, 0.5), fill=True)["crop"] == (544, 968, 0, 0)
    assert xv.clip_zoom_layout(1920, 1080, 544, 968, focus=(1.0, 0.5), fill=True)["crop"] == (544, 968, 1720 - 544, 0)
    q = xv.clip_zoom_layout(1920, 1080, 544, 968, focus=(0.25, 0.5), fill=True)
    assert q["crop"][2] == int(0.25 * 1720 - 272) // 2 * 2, q
    # The user's zoom goes in from the filled picture, around the focus.
    z = xv.clip_zoom_layout(1920, 1080, 960, 1080, 1.5, (0.25, 0.5), fill=True)
    assert z["scale"] == (2880, 1620) and z["rect"] == [-240, -270, 2880, 1620] and z["crop"] == (960, 1080, 240, 270), z
    # A tall phone video in a half: the width fills, the top and bottom are cropped.
    t = xv.clip_zoom_layout(1080, 1920, 960, 1080, fill=True)
    assert t["scale"] == (960, 1706) and t["crop"] == (960, 1080, 0, 314), t
    # A clip the pane's own shape: nothing cropped.
    same = xv.clip_zoom_layout(960, 1080, 960, 1080, fill=True)
    assert same["scale"] == (960, 1080) and same["crop"] is None and same["pad"] == (960, 1080, 0, 0)
    # Not filling: the filter a small spot and an older place have always used.
    assert xv.clip_fit_filter(1920, 1080, 544, 306) == "scale=544:306:flags=lanczos,setsar=1,pad=544:306:0:0:black"
    assert xv.clip_fit_filter(1080, 1920, 884, 496) == "scale=278:496:flags=lanczos,setsar=1,pad=884:496:302:0:black"
    old = xv.clip_zoom_layout(1920, 1080, 884, 496, 1.5, (0.5, 0.5))
    assert old["scale"] == (1322, 744) and "rect" not in old, "a zoom in a small spot is unchanged"
    print("ok    a tall or a half spot is the clip's pane whole and the picture covers it around the focus; "
          "zoom goes in from there; small spots and older places are unchanged")


def check_page_zoom(p) -> None:
    page, film = p.dir / "working/media/page.mp4", p.dir / "working/media/film.mp4"
    fit = xv.clip_auto_fit(page, 4.0)
    assert fit and abs(fit["col"][0] - (0.30 - 0.016)) < 0.02 and abs(fit["col"][1] - (0.70 + 0.016)) < 0.02, fit
    assert fit["bg"].lower() in ("#ffffff", "#fefefe", "#fdfdfd", "#fcfcfc"), fit
    side = page.with_name("page.mp4.fit.json")
    assert json.loads(side.read_text())["fit"] == fit, "kept beside the file"
    real = xv._page_column
    try:
        xv._page_column = lambda *a, **k: (_ for _ in ()).throw(AssertionError("measured twice"))
        assert xv.clip_auto_fit(page, 4.0) == fit
    finally:
        xv._page_column = real
    assert xv.clip_auto_fit(film, 4.0) is None, "a filmed video has no page column"
    # A person in front of a plain wall has margins too, but no lines of text: not a page.
    person = p.dir / "working/media/person.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x101418:s=1920x1080:r=30:d=3", "-vf",
                    "drawbox=x=700:y=220:w=520:h=860:color=0x8a6a55:t=fill,drawbox=x=820:y=120:w=280:h=300:color=0xc9a58a:t=fill",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(person)], check=True)
    assert xv.clip_auto_fit(person, 3.0) is None, "a person in front of a plain wall is not a page"
    assert json.loads(film.with_name("film.mp4.fit.json").read_text())["fit"] is None
    assert xv.clip_auto_fit(p.dir / "nothing.mp4") is None
    # The column fills the pane's width. A half: more than the page's height shows nothing new, so
    # the window starts at the top; the demo window: the upper middle; a tall spot: the page whole
    # in width, its own colour above and below.
    half = xv.clip_zoom_layout(1920, 1080, 960, 1080, fill=True, auto=fit)
    colw = (fit["col"][1] - fit["col"][0]) * 1920
    assert half["auto"] and abs(half["scale"][0] - 1920 * 960 / colw) <= 2 and half["color"] == fit["bg"], half
    assert abs(-half["rect"][0] - fit["col"][0] * half["scale"][0]) <= 2, "the column starts at the pane's edge"
    assert half["crop"][3] == 0 and half["scale"][1] > 1080
    shown = 716 / (1080 * 1032 / colw)
    mock = xv.clip_zoom_layout(1920, 1080, 1032, 716, fill=True, auto=fit)
    top = mock["crop"][3] / mock["scale"][1]
    assert 0.45 < shown < 0.6 and 0.05 < top < 0.12 and top + shown > 0.56, (shown, top, mock)
    assert xv.reading_focus(0.5) == 0.335 and xv.reading_focus(0.2) == 0.47 and xv.reading_focus(1.0) == 0.335
    tall = xv.clip_zoom_layout(1920, 1080, 544, 968, fill=True, auto=fit)
    assert tall["scale"][1] < 968 and tall["pad"][3] == (968 - tall["scale"][1]) // 2 // 2 * 2 and tall["crop"][0] == 544, tall
    assert f"pad=544:968:0:{tall['pad'][3]}:0x{fit['bg'][1:].upper()}" in xv.clip_fit_filter(1920, 1080, 544, 968, fill=True, auto=fit)
    # A zoom by hand, a column too wide, a broken record: plain cover.
    assert not xv.clip_zoom_layout(1920, 1080, 960, 1080, 1.5, fill=True, auto=fit)["auto"]
    assert not xv.clip_zoom_layout(1920, 1080, 960, 1080, fill=True, auto={"col": [0.05, 0.95], "bg": "#ffffff"})["auto"]
    assert not xv.clip_zoom_layout(1920, 1080, 960, 1080, fill=True, auto={"col": "x"})["auto"]
    wide = xv.clip_zoom_layout(1920, 1080, 960, 1080, fill=True, auto={"col": [0.45, 0.55], "bg": "#ffffff"})
    assert wide["scale"] == (5760, 3240), "a narrow column: as far in as the strongest zoom by hand, no further"
    # The same picture at every render size (the 4K render is the 1080p one, doubled).
    for box in ((960, 1080), (544, 968), (1032, 716)):
        for au in (fit, None, {"col": [0.45, 0.55], "bg": "#ffffff"}):
            one = xv.clip_zoom_layout(1920, 1080, box[0], box[1], fill=True, auto=au)["rect"]
            two = xv.clip_zoom_layout(1920, 1080, box[0] * 2, box[1] * 2, fill=True, auto=au)["rect"]
            assert all(abs(b - 2 * a) <= 4 for a, b in zip(one, two)), (box, au, one, two)
    # A real frame: ffmpeg's picture of the page in the right half has the text across the pane.
    out = WORK / "page_half.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "1", "-i", str(page), "-vf",
                    xv.clip_fit_filter(1920, 1080, 960, 1080, fill=True, auto=fit), "-frames:v", "1", str(out)], check=True)
    from PIL import Image
    im = Image.open(out).convert("L")
    assert im.size == (960, 1080)
    ink = im.crop((0, 200, 960, 1080)).point(lambda v: 255 if v < 128 else 0).getbbox()
    assert ink and ink[0] < 40 and ink[2] > 920, ("the text column fills the pane's width", ink)
    assert min(im.getpixel((2, 1078)), im.getpixel((957, 1078)), im.getpixel((480, 2))) > 200, "no black bars"
    # A removed clip takes its note along.
    gone = p.dir / "working/media/gone.mp4"
    shutil.copy(page, gone)
    assert xv.clip_auto_fit(gone, 4.0) and gone.with_name("gone.mp4.fit.json").is_file()
    xv._unlink_rel(p, "working/media/gone.mp4")
    assert not gone.exists() and not gone.with_name("gone.mp4.fit.json").exists()
    print(f"ok    a recorded page: its column {fit['col']} is measured once and fills the pane ({out}); "
          "a filmed video and a person in front of a wall are plain cover; a hand zoom wins")


def check_payloads(p) -> None:
    set_clips(p, [clip("c1", "s01", "right-half", "working/media/page.mp4"),
                  clip("c2", "s03", "right-tall", "working/media/film.mp4")])
    comp = p.compile()
    pay = {c["slide"]: c for c in xv.preview_clip_payloads(p, comp, lambda rel: "file:" + rel)}
    a, b = pay["s01"], pay["s03"]
    fit = xv.clip_auto_fit(p.dir / "working/media/page.mp4")
    assert a["pane"] == [960, 0, 960, 1080] and a["fill"] and a["radius"] == 0 and a["bg"] == fit["bg"], a
    assert a["fit"] == xv.clip_zoom_layout(1920, 1080, 960, 1080, fill=True, auto=fit)["rect"]
    assert b["pane"] == [1320, 56, 544, 968] and b["fill"] and b["radius"] == xv.CLIP_PANE_RADIUS, b
    assert b["fit"] == [-588, 0, 1720, 968] and b["bg"] == "#000000"
    s01 = next(m for m in comp["slides"] if m["id"] == "s01")
    plan = xv.clip_render_plan(p, s01["t0"], s01["t1"])
    assert len(plan) == 1 and plan[0]["fill"] and plan[0]["auto"] == fit and plan[0]["radius"] == 0, plan
    cmd = " ".join(xv.build_overlay_cmd(WORK / "base.mp4", WORK / "out.mp4", plan, 1920, 1080))
    assert xv.clip_fit_filter(1920, 1080, 960, 1080, fill=True, auto=fit) in cmd and "alphamerge" not in cmd, \
        "the render crops by the same numbers; a half has square corners"
    s03 = next(m for m in comp["slides"] if m["id"] == "s03")
    plan3 = xv.clip_render_plan(p, s03["t0"], s03["t1"])
    cmd3 = " ".join(xv.build_overlay_cmd(WORK / "base.mp4", WORK / "out.mp4", plan3, 1920, 1080))
    assert plan3[0]["auto"] is None and "crop=544:968:588:0" in cmd3 and "alphamerge" in cmd3, "a tall spot keeps its corners"
    # The slide takes the other half (as beside a presenter in that half), the corner label under the clip hides.
    spots = comp["spots"]
    # (2026-12-21: not shrunk into a 16:9 window there: its contents take the whole half, as large as they fit)
    assert spots["slides"]["s01"] == xv.spot_box("left-half") and spots["cover"]["s01"] == "fit", spots["slides"]
    assert spots["hud"]["s01"] == ["right"] and spots["boxes3d"]["s01"] == xv.spot_box("left-half"), spots
    assert spots["slides"]["s03"] == xv.free_slide_pane([xv.spot_box("right-tall")])
    assert "s03" not in spots["boxes3d"], "a clip in a tall spot floats over the scene"
    # The page: the clip's row carries what the preview needs.
    html = xv.page_html(comp, mode="preview", title="t", clips=list(pay.values()), words=xv.load_words(p))
    cfg = json.loads(html.split("<script>window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0])
    row = next(c for c in cfg["clips"] if c["slide"] == "s01")
    assert row["fill"] is True and row["fit"] == a["fit"] and row["bg"] == a["bg"] and row["radius"] == 0, row
    # By hand: a zoom, or a focus moved off the middle, turns the page zoom off; the middle does not.
    set_clips(p, [clip("c1", "s01", "right-half", "working/media/page.mp4", zoom=1.5, focus=[0.3, 0.5])])
    hand = xv.preview_clip_payloads(p, p.compile(), lambda rel: "")[0]
    assert hand["fit"] == xv.clip_zoom_layout(1920, 1080, 960, 1080, 1.5, (0.3, 0.5), fill=True)["rect"] and hand["bg"] == "#000000"
    assert xv.clip_render_plan(p, s01["t0"], s01["t1"])[0]["auto"] is None
    set_clips(p, [clip("c1", "s01", "right-half", "working/media/page.mp4", zoom=1.0, focus=[0.5, 0.5])])
    assert xv.preview_clip_payloads(p, p.compile(), lambda rel: "")[0]["fit"] == a["fit"]
    # A small spot: whole, in its own shape, no fill.
    set_clips(p, [clip("c1", "s01", "upper-right", "working/media/page.mp4")])
    small = xv.preview_clip_payloads(p, p.compile(), lambda rel: "")[0]
    assert small["pane"] == [1320, 56, 544, 306] and not small["fill"] and small["fit"] is None, small
    assert xv.clip_render_plan(p, s01["t0"], s01["t1"])[0]["fill"] is False
    # The demo window: the recording covers its screen, zoomed to the page's text.
    import explainer_mockup as xm
    set_clips(p, [clip("c3", "s02", "right", "working/media/page.mp4")])
    mock = xv.preview_clip_payloads(p, p.compile(), lambda rel: "")[0]
    assert mock["place"] == "mockup" and mock["pane"] == list(xm.SCREEN) and mock["fill"] and mock["radius"] == xm.SCREEN_RADIUS
    assert mock["fit"] == xv.clip_zoom_layout(1920, 1080, xm.SCREEN[2], xm.SCREEN[3], fill=True, auto=fit)["rect"], mock
    s02 = next(m for m in comp["slides"] if m["id"] == "s02")
    mplan = xv.clip_render_plan(p, s02["t0"], s02["t1"])[0]
    assert mplan["place"] == "mockup" and mplan["fill"] and mplan["auto"] == fit
    print("ok    the preview gets the picture's place (fit, bg, radius) and the render the same crop (fill, auto); "
          "the slide and a 3D scene take the other half; a hand zoom and a small spot are as before")


TAB_TITLE = "Timelines Update: Looks Like It Will Happen After All"


async def _shots(p) -> dict:
    """The preview (Chrome plays the clip) and the render's base frame of s03 (the film in the tall
    spot); the demo window's measures on s02."""
    set_clips(p, [clip("c2", "s03", "right-tall", "working/media/film.mp4"),
                  clip("c3", "s02", "right", "working/media/page.mp4")])
    comp = p.compile()
    # The recorder's run: the page it opened has a long name, which the window's tab shows on one line.
    run = p.dir / "working" / "demo" / "20260101_000000_test"
    run.mkdir(parents=True, exist_ok=True)
    (p.dir / "working" / "demo" / "plan.json").write_text(json.dumps({"start_url": "https://blog.example.org", "steps": []}), encoding="utf-8")
    (run / "events.json").write_text(json.dumps([{"t": 1.0, "kind": "nav", "step": 0, "label": "https://blog.example.org/p/x",
                                                  "title": TAB_TITLE}]), encoding="utf-8")
    (run / "steps.json").write_text(json.dumps([{"slide": "s02", "do": "Open the post", "say": "x", "events": [0], "actions": []}]),
                                    encoding="utf-8")
    s03 = next(m for m in comp["slides"] if m["id"] == "s03")
    s02 = next(m for m in comp["slides"] if m["id"] == "s02")
    t, t2 = float(s03["t0"]) + 1.5, float(s02["t0"]) + 1.2
    pages = {}
    for mode in ("preview", "render"):
        clips = xv.preview_clip_payloads(p, comp, (lambda rel: (p.dir / rel).as_uri()) if mode == "preview" else (lambda rel: ""))
        out = p.dir / "pages" / f"fill_{mode}.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(xv.page_html(comp, mode=mode, title="t", clips=clips, words=xv.load_words(p),
                                    capture=xv._page_capture(p)), encoding="utf-8")
        pages[mode] = out
    exe, hn = xv.find_chrome()
    res = {"t": t, "pane": xv.clip_pane("right-tall")}
    async with xv._Chrome(exe, hn) as ch:
        await ch.open(pages["preview"], 1.0)
        post = "window.postMessage({xv: 'seek', t: %.3f, playing: false, muted: true}, '*')"
        await ch.evaluate(post % t)
        for _ in range(100):
            await asyncio.sleep(0.1)
            if await ch.evaluate("(function(){var v=document.querySelector('#stage video');"
                                 "return !!(v && v.getAttribute('src') && v.readyState >= 2 && !v.seeking);})()"):
                break
        await ch.evaluate(post % t)
        await asyncio.sleep(0.6)
        res["video"] = await ch.evaluate("(function(){var v=document.querySelector('#stage video'), s=v.style, m=v.parentNode.style;"
                                         "return [s.left,s.top,s.width,s.height,s.objectFit,m.left,m.top,m.width,m.height,m.borderRadius].join(' ');})()")
        shot = await ch.call("Page.captureScreenshot", {"format": "png"}, page=True)
        (WORK / "tall_preview.png").write_bytes(base64.b64decode(shot["data"]))
        # The demo window on s02.
        await ch.evaluate(post % t2)
        await asyncio.sleep(0.5)
        res["mock"] = json.loads(await ch.evaluate(
            "(function(){var m=document.querySelector('.sc-mockup'), q=function(s){return m.querySelector(s);};"
            "var v=document.querySelector('#stage video');"
            "return JSON.stringify({shown: getComputedStyle(m).display, bar: q('.mk-bar').offsetWidth, win: q('.mk-win').clientWidth,"
            " tab: q('.mk-tab').offsetHeight, tabw: q('.mk-tab').offsetWidth, dots: q('.mk-dots').offsetHeight,"
            " lab: q('.mk-lab').offsetLeft, text: q('.mk-tab').textContent, old: m.querySelectorAll('.bar, .tab, .dots, .screen, .lab').length,"
            " video: [v.style.left, v.style.top, v.style.width, v.style.height, v.parentNode.style.width, v.parentNode.style.height].join(' '),"
            " err: window.__err || ''});})()"))
        shot = await ch.call("Page.captureScreenshot", {"format": "png"}, page=True)
        (WORK / "mockup_preview.png").write_bytes(base64.b64decode(shot["data"]))
        res["err"] = await ch.evaluate("window.__err || ''")
    async with xv._Chrome(exe, hn) as ch:
        await ch.open(pages["render"], 1.0)
        (WORK / "tall_base.png").write_bytes(await ch.frame(t))
    return res


def check_frames(p) -> None:
    if not shutil.which("ffmpeg") or not xv.find_chrome()[0]:
        print("skip  real frames: no ffmpeg or no Chrome")
        return
    res = asyncio.run(_shots(p))
    assert not res["err"], res["err"]
    assert res["video"] == "-588px 0px 1720px 968px fill 1320px 56px 544px 968px 18px", res["video"]
    t = res["t"]
    base = WORK / "tall_base.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(xv.FPS), "-i", str(WORK / "tall_base.png"),
                    "-t", "0.5", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(base)], check=True)
    plan = xv.clip_render_plan(p, t, t + 0.5)
    for c in plan:          # a still of time t: no entrance, no fades
        c.update(enter_at=None, head_fade=0, tail=0, exit_at=None, enter_style="", leave_style="")
    out = WORK / "tall_render.mp4"
    done = subprocess.run(xv.build_overlay_cmd(base, out, plan, 1920, 1080), capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-800:]
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-frames:v", "1", str(WORK / "tall_render.png")], check=True)
    from PIL import Image, ImageChops, ImageStat
    x, y, w, h = res["pane"]
    box = (x + 24, y + 24, x + w - 24, y + h - 24)          # inside the rounded corners
    a = Image.open(WORK / "tall_preview.png").convert("RGB").crop(box)
    b = Image.open(WORK / "tall_render.png").convert("RGB").crop(box)
    diff = ImageStat.Stat(ImageChops.difference(a, b).convert("L")).mean[0]
    assert diff < 14, ("the preview and the render show the same picture in the tall spot", diff)
    # The spot is covered in both: no black band at its top or bottom.
    for im in (a, b):
        assert max(ImageStat.Stat(im.crop((0, 0, im.width, 8))).mean) > 40 and \
            max(ImageStat.Stat(im.crop((0, im.height - 8, im.width, im.height))).mean) > 40
    m = res["mock"]
    assert m["shown"] == "block" and not m["err"], m
    assert m["bar"] == m["win"], ("the window's bar runs across the window", m)
    assert m["tab"] == 40 and m["dots"] <= 20 and m["tabw"] <= m["win"] - 130, ("the tab is one line, inside the bar", m)
    assert m["text"] == TAB_TITLE, ("the tab is the page's own name, in the preview too (it read \"Scroll the\")", m)
    assert m["lab"] == 160, ("the label starts on the slide's own left edge", m)
    assert m["old"] == 0, "no plain class names left on the window's parts"
    import explainer_mockup as xm
    fit = xv.clip_auto_fit(p.dir / "working/media/page.mp4")
    r = xv.clip_zoom_layout(1920, 1080, xm.SCREEN[2], xm.SCREEN[3], fill=True, auto=fit)["rect"]
    assert m["video"] == f"{r[0]}px {r[1]}px {r[2]}px {r[3]}px {xm.SCREEN[2]}px {xm.SCREEN[3]}px", m
    print(f"ok    real frames: a clip in the tall spot is the same in the preview and the render (difference {diff:.1f} of 255); "
          f"the demo window's bar is whole, its tab one line, its label on the slide's edge ({WORK})")


def check_sources() -> None:
    css = (ROOT / APPS[0] / "static/explainer/design.css").read_text(encoding="utf-8")
    js = (ROOT / APPS[0] / "static/explainer/runtime.js").read_text(encoding="utf-8")
    for old in (".sc-mockup .bar ", ".sc-mockup .tab ", ".sc-mockup .screen ", ".sc-mockup .lab ", ".sc-mockup .ring "):
        assert old not in css, old
    assert ".sc-mockup .mk-bar { position: absolute; left: 0; top: 0; right: 0; width: auto;" in css
    assert "white-space: nowrap; overflow: hidden; text-overflow: ellipsis;" in css.split(".sc-mockup .mk-tab {", 1)[1].split("}", 1)[0]
    assert 'section[data-kind="demo"] .logo, section[data-demo] .logo { object-position: left center; }' in css
    for needle in ("var F = c && c.fill && Array.isArray(c.fit) && c.fit.length === 4 ? c.fit : null;", "function clipRadius(c)",
                   "function boxPane(d, P, fill, o, flat)", "function mockLeft(m)", "'<div class=\"mk-win\"><div class=\"mk-bar\">"):
        assert needle in js, needle
    ui = (ROOT / APPS[0] / "templates/index.html").read_text(encoding="utf-8")
    assert "A tall or a half spot is filled: the clip is cropped around ◎ Focus" in ui
    print("ok    the demo window's parts have their own class names; the preview lays a filled clip by the page's numbers")


def check_column_reach() -> None:
    """The column takes in what reaches beside its lines without a real gap: pictures at the end of some
    lines and the end of a search field in the bar on top (user, 2026-12-04, of a results page cut at the
    frame's edge: "the windows isn't fitting in the window frame"). A thing far across a wide gap stays out."""
    work = Path(tempfile.mkdtemp(prefix="clip-reach-"))
    out = work / "results.mp4"
    W, H = 640, 360
    boxes = []
    for i in range(22):                                  # lines of text, 20% to 55% across
        y = 50 + i * 13
        boxes.append(f"drawbox=x=128:y={y}:w={224 if i % 4 else 150}:h=5:color=0xe0e0e0:t=fill")
    for y in (70, 150, 230):                             # three pictures at the end of their lines, to 63%
        boxes.append(f"drawbox=x=360:y={y}:w=44:h=40:color=0x3060c0:t=fill")
    boxes.append("drawbox=x=128:y=8:w=290:h=16:color=0x505050:t=fill")        # the bar's search field, to 65%
    boxes.append("drawbox=x=590:y=120:w=30:h=120:color=0x808080:t=fill")       # a far side panel, past a wide gap
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x171717:s={W}x{H}:r=10:d=3",
                    "-vf", ",".join(boxes), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
    fit = xv._page_column(out, 3.0)
    assert fit, "a page with a column"
    x0, x1 = fit["col"]
    assert x0 <= 0.21 and 0.64 <= x1 <= 0.75, ("the pictures and the field's end are inside; the far panel is not", fit)
    print(f"ok    a recorded page's column takes in the pictures and the bar's field beside its lines ({x0:.2f} to {x1:.2f}), "
          "not a panel across a wide gap")


def main() -> None:
    if not shutil.which("ffmpeg"):
        print("skip  clips that fill their spot: no ffmpeg")
        return
    check_panes_and_layout()
    p = make_project(WORK / "proj")
    check_page_zoom(p)
    check_payloads(p)
    check_frames(p)
    check_sources()
    check_column_reach()
    for name in ("explainer_video.py", "static/explainer/runtime.js", "static/explainer/design.css"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("PASS  clips fill a tall or a half spot; a recorded page zooms to its text; the demo window is whole")


if __name__ == "__main__":
    main()
