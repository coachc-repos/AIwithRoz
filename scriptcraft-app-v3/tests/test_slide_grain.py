"""Film grain on chosen slides (user, 2026-12-05: "Are there special effects we can add to the hook section
that gives a slightly grainy effect on those slides? I want to be able to optionally turn on those effects
on certain slides.").

Then, of its first, even speckle: "the grain effect needs to be dispersed and unequal in density across the
scene it can't be too evenly spread. It needs to look like an old movie."

Checks: off unless turned on; light, medium or heavy per slide, off again; the compiled cut carries it
(each slide, and the spans for the page); the page draws the grain over the whole frame only while such
a slide plays, the same marks for the same frame and other ones for the next frame, and nothing on a
slide without it. The look: the grain is thick in places and thin in others (not an even speckle), a
scratch stays for a run of frames in one place, the corners are darker than the middle. A clip the
render lays over the page on such a slide gets the page's own grain for its box and stretch (a plate,
drawn by the same script: the same marks as the page has at that moment), or ffmpeg's plain grain when
no plate can be made; the app's route, state and the slide row's control (with the whole-hook button).
No network.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_slide_grain.py
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="grain-channel-"))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="grain-settings-")) / "settings.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_subscribe_slide as ts  # noqa: E402


def check_old_film(work: Path, comp: dict, html: str, by: dict, chrome) -> None:
    """The look of an old film, and the same marks on the plate that is laid over a clip."""
    import subprocess
    from PIL import Image, ImageStat
    page = work / "grain.html"
    plate = work / "plate.html"
    plate.write_text(xv.grain_plate_html(comp["grain"]), encoding="utf-8")
    mid = (by["s04"]["t0"] + by["s04"]["t1"]) / 2
    n0 = round(mid * 30)
    # In the page: how much light grain each of 8 x 4 parts of the frame holds, the dark there is in a corner and
    # in the middle, a fingerprint of the whole layer, and the scratches of a run of frames.
    probe = """(function () {
        var cv = document.getElementById('grain'), d = cv.getContext('2d').getImageData(0, 0, 1920, 1080).data;
        var cells = [], hash = 2166136261;
        for (var by = 0; by < 4; by++) for (var bx = 0; bx < 8; bx++) {
            var sum = 0;
            for (var y = by * 270; y < by * 270 + 270; y += 3) for (var x = bx * 240; x < bx * 240 + 240; x += 3) {
                var i = (y * 1920 + x) * 4;
                if (d[i] > 200) sum += d[i + 3];
            }
            cells.push(sum);
        }
        for (var k = 0; k < d.length; k += 97) hash = Math.imul(hash ^ d[k], 16777619) >>> 0;
        var dark = function (x0, y0) { var s = 0; for (var y = y0; y < y0 + 40; y++) for (var x = x0; x < x0 + 40; x++) { var i = (y * 1920 + x) * 4; if (d[i] < 60) s += d[i + 3]; } return s / 1600; };
        return JSON.stringify({ cells: cells, hash: hash, corner: dark(4, 4), middle: dark(940, 520) });
    })()"""

    async def go():
        out = {}
        async with xv._Chrome(*chrome) as ch:
            await ch.open(page, 1.0, transparent=False)
            await ch.frame(n0 / 30.0)
            out["page"] = json.loads(await ch.evaluate(probe))
            out["scr"] = json.loads(await ch.evaluate(
                "JSON.stringify((function () { var o = []; for (var n = 0; n < 900; n++) o.push(XVGrain.scratches(n, 0.16)); return o; })())"))
        async with xv._Chrome(*chrome) as ch:
            await ch.open(plate, 1.0, transparent=True)
            png = await ch.frame(n0 / 30.0)
            out["plate"] = json.loads(await ch.evaluate(probe))
            out["plate_png"] = Image.open(io.BytesIO(png))
            await ch.frame(by["s03"]["t0"] + 0.5)                   # (a slide without grain: nothing on the plate)
            out["off"] = json.loads(await ch.evaluate(probe))
        return out
    got = asyncio.run(go())
    cells = got["page"]["cells"]
    mean = sum(cells) / len(cells)
    spread = (sum((c - mean) ** 2 for c in cells) / len(cells)) ** 0.5 / mean
    # Thick in places and thin in others: an even speckle has a spread of about 0.02 here.
    assert spread > 0.3 and max(cells) > 2.5 * max(1, min(cells)), ("uneven across the frame", round(spread, 3), min(cells), max(cells))
    assert got["page"]["corner"] > got["page"]["middle"] + 20, ("darker corners", got["page"]["corner"], got["page"]["middle"])
    # A scratch stays in one place for a run of frames, and most frames have none.
    runs, cur = [], 0
    for fr in got["scr"]:
        cur = cur + 1 if fr else 0
        if not fr and runs and runs[-1] == 0:
            continue
        if fr and cur == 1:
            runs.append(0)
        if fr:
            runs[-1] = cur
    with_scratch = sum(1 for fr in got["scr"] if fr)
    assert runs and max(runs) >= 8 and 20 < with_scratch < 800, ("scratches come and go", runs[:8], with_scratch)
    k = next(i for i, fr in enumerate(got["scr"]) if fr and i + 2 < len(got["scr"]) and got["scr"][i + 1] and got["scr"][i + 2])
    assert got["scr"][k][0][0] == got["scr"][k + 1][0][0] == got["scr"][k + 2][0][0], "a scratch keeps its place while it lasts"
    # The plate is the page's own grain: the same layer, mark for mark, at the same moment; nothing off a grain slide.
    assert got["plate"]["hash"] == got["page"]["hash"] and got["plate"]["cells"] == cells, "the plate has the page's marks"
    assert sum(got["off"]["cells"]) == 0 and got["off"]["corner"] == 0, "no grain on the plate where the page has none"
    assert got["plate_png"].mode == "RGBA" and got["plate_png"].getextrema()[3][0] <= 20, "the plate is see-through around its marks"  # (the frame flicker is a faint even layer)
    # In a render: the plate for a clip's box and stretch is laid over the clip, and the clip's plain grain is off.
    t0 = by["s04"]["t0"] + 0.4
    clip = {"path": str(work / "clip.mp4"), "offset": t0, "show": 0.5, "seconds": 0.5, "w": 240, "h": 270, "src_skip": 0.0,
            "audio": "mute", "place": "right-half", "pane": [960, 0, 960, 1080], "radius": 0, "fill": True,
            "grain": xv.GRAIN_CLIP["heavy"]}
    plates = xv.grain_plates(comp["grain"], [clip], 0.0, 0.25, work, *chrome)
    assert len(plates) == 1 and clip["grain"] == 0, (plates, clip["grain"])
    pl = plates[0]
    assert (pl["x"], pl["y"], pl["w"], pl["h"]) == (240, 0, 240, 270) and abs(pl["t0"] - t0) < 0.002 and abs(pl["t1"] - t0 - 0.5) < 0.002, pl
    for key in ("rgb", "alpha"):
        info = xv.probe_video(Path(pl[key]))
        assert info and (info["w"], info["h"]) == (240, 270) and abs(float(info["seconds"]) - 0.5) < 0.08, (key, info)
    graph = xv.build_overlay_cmd(Path("base.mp4"), Path("o.mp4"), [clip], 480, 270, grains=plates)
    g = graph[graph.index("-filter_complex") + 1]
    assert "alphamerge" in g and "overlay=240:0:eof_action=pass" in g and "noise=" not in g and graph.count("-i") == 4, g
    # A clip on a slide without grain, and a render with no Chrome at hand, are left as they were.
    assert xv.grain_plates(comp["grain"], [{**clip, "grain": 0}], 0.0, 0.25, work, *chrome) == []
    assert xv.grain_plates([], [dict(clip, grain=6)], 0.0, 0.25, work, *chrome) == []
    # For real: a flat grey clip over a flat grey page comes out grainy in its half, and only there.
    dur = t0 + 1.0
    for name, color in (("base.mp4", "0x808080"), ("clip.mp4", "0x808080")):
        size, secs = ("480x270", dur) if name == "base.mp4" else ("240x270", 0.6)
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={color}:s={size}:r=30:d={secs:.3f}",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(work / name)], check=True)
    out = work / "laid.mp4"
    subprocess.run(xv.build_overlay_cmd(work / "base.mp4", out, [clip], 480, 270, crf=12, grains=plates), check=True)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0 + 0.25:.3f}", "-i", str(out), "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", "gray", "-"], capture_output=True).stdout
    frame = Image.frombytes("L", (480, 270), raw)
    left, right = ImageStat.Stat(frame.crop((10, 10, 230, 260))).stddev[0], ImageStat.Stat(frame.crop((250, 10, 470, 260))).stddev[0]
    assert right > 3 and left < 1, ("the grain lies over the clip, not beside it", left, right)
    print(f"ok    the look of an old film: grain thick here and thin there (spread {spread:.2f}), scratches that stay for a run of "
          f"frames, darker corners; the plate laid over a clip has the page's own marks (grain {right:.1f} on the clip, {left:.1f} beside it)")


def main() -> None:
    work = Path(tempfile.mkdtemp(prefix="grain-"))
    p = ts.make_project(work / "proj")
    p.data["film_look"] = "none"
    p.save()
    comp = p.compile()
    assert xv.slide_grain_of(p.data) == {} and comp["grain"] == [] and not any(m.get("grain") for m in comp["slides"]), "off unless turned on"
    assert xv.set_slide_grain(p, ["s02", "s04"], "light") == {"s02": "light", "s04": "light"}
    xv.set_slide_grain(p, ["s04"], "heavy")
    try:
        xv.set_slide_grain(p, ["s02"], "sparkly")
        raise AssertionError("an unknown level was taken")
    except ValueError:
        pass
    comp = p.compile()
    by = {m["id"]: m for m in comp["slides"]}
    assert by["s02"]["grain"] == "light" and by["s04"]["grain"] == "heavy" and "grain" not in by["s03"], "the cut follows the choice"
    spans = {g["id"]: g for g in comp["grain"]}
    assert spans["s02"]["amount"] == xv.GRAIN_LEVELS["light"] and spans["s04"]["amount"] == xv.GRAIN_LEVELS["heavy"]
    assert spans["s02"]["t0"] == round(by["s02"]["t0"], 3) and spans["s02"]["t1"] == round(by["s02"]["t1"], 3)
    html = xv.page_html(comp, mode="render")
    cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert [g["id"] for g in cfg["grain"]] == ["s02", "s04"], cfg["grain"]
    assert xv.open_project(p.dir).data["slide_grain"] == {"s02": "light", "s04": "heavy"}, "kept with the video"
    # A clip laid over the page on such a slide gets its own grain (luma only), and no other clip does.
    item = {"path": "c.mp4", "offset": 1.0, "show": 2.0, "seconds": 2.0, "w": 1920, "h": 1080, "src_skip": 0.0, "audio": "mute"}
    g1 = xv.build_overlay_cmd(Path("base.mp4"), Path("o.mp4"), [{**item, "grain": xv.GRAIN_CLIP["light"]}], 480, 270)
    g0 = xv.build_overlay_cmd(Path("base.mp4"), Path("o.mp4"), [item], 480, 270)
    assert f"noise=c0s={xv.GRAIN_CLIP['light']}:c0f=t+u" in g1[g1.index("-filter_complex") + 1] and "noise=" not in g0[g0.index("-filter_complex") + 1]
    chrome = xv.find_chrome()
    if chrome:
        from PIL import Image, ImageChops, ImageStat
        page = work / "grain.html"
        page.write_text(html, encoding="utf-8")
        # (a time well inside one frame, so the frame after it is the next number)
        t_on = (round((by["s04"]["t0"] + by["s04"]["t1"]) / 2 * 30) + 0.2) / 30.0
        t_off = (by["s03"]["t0"] + by["s03"]["t1"]) / 2
        probe = ("JSON.stringify({g: window.__xvGrain(), shown: !!document.getElementById('grain') && "
                 "getComputedStyle(document.getElementById('grain')).display !== 'none', err: window.__err || ''})")

        async def shoot():
            out = []
            async with xv._Chrome(*chrome) as ch:
                await ch.open(page, 1.0, transparent=False)
                for t in (t_off, t_on, t_on, t_on + 1 / 30.0, t_off):
                    png = await ch.frame(t)
                    out.append((Image.open(io.BytesIO(png)).convert("L"), json.loads(await ch.evaluate(probe))))
            return out
        (off, i0), (a, i1), (b, i2), (c, i3), (off2, i4) = asyncio.run(shoot())
        for info in (i0, i1, i2, i3, i4):
            assert not info["err"], info
        assert not i0["shown"] and i1["shown"] and i1["g"]["on"] and not i4["shown"], (i0, i1, i4)

        # (the grain is thick in places and thin in others, so its roughness is taken where it is thickest)
        BLOCKS = [(x, y, x + 320, y + 160) for x in range(40, 1700, 330) for y in (60, 480, 900)]

        def rough(img) -> float:               # how grainy the grainiest flat part of the frame is
            return max(ImageStat.Stat(img.crop(bx)).stddev[0] for bx in BLOCKS)
        assert rough(a) > rough(off) + 4, ("grain while the slide with grain plays", rough(off), rough(a))
        assert ImageStat.Stat(ImageChops.difference(a, b)).mean[0] < 0.05, "the same frame has the same marks"
        assert max(ImageStat.Stat(ImageChops.difference(a.crop(bx), c.crop(bx))).mean[0] for bx in BLOCKS) > 3, \
            "the next frame has other ones"
        assert rough(off2) < rough(off) + 1, "and none on the slide without it afterwards"
        check_old_film(work, comp, html, by, chrome)
    else:
        print("skip  the page's part of the grain: no Chrome")
    for app in APPS:
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        ui = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        rt = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert '@app.route("/api/explainer/<pid>/grain", methods=["POST"])' in gui and '"slide_grain": _xv.slide_grain_of(d),' in gui, app
        for needle in ("function _xvGrainCell(m, running)", "_xvGrainCell(m, running),", "→ whole hook",
                       "async function xvGrain(ids, level)", "(s.subscribe || {}).photo, s.slide_grain, s.hidden, s.free_scenes]"):
            assert needle in ui, (app, needle)
        assert "function drawGrain(t) {" in rt and "var n = Math.round(t * 30)" in rt, app
        assert "XVGrain.paint(grainCv, n, a);" in rt and "if (window.XVGrain) return XVGrain.amount(GRAIN, t);" in rt, app
    # The page carries the grain's script only where a slide has grain.
    assert "window.XVGrain = {" in html and "window.XVGrain = {" not in xv.page_html({**comp, "grain": []}, mode="render")
    for name in ("explainer_video.py", "web_gui.py", "templates/index.html", "static/explainer/runtime.js", "static/explainer/grain.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    xv.set_slide_grain(p, ["s02", "s04"], "off")
    assert xv.slide_grain_of(p.data) == {} and p.compile()["grain"] == []
    print("ok    film grain: off unless turned on, per slide (light, medium, heavy); grain over the frame only on those "
          "slides, the same for the same frame; a clip laid on gets the page's own; the row's control and the whole-hook button")
    print("PASS  optional film grain on chosen slides")


if __name__ == "__main__":
    main()
