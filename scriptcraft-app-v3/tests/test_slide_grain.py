"""Film grain on chosen slides (user, 2026-12-05: "Are there special effects we can add to the hook section
that gives a slightly grainy effect on those slides? I want to be able to optionally turn on those effects
on certain slides.").

Checks: off unless turned on; light, medium or heavy per slide, off again; the compiled cut carries it
(each slide, and the spans for the page); the page draws speckles over the whole frame only while such
a slide plays, the same ones for the same frame and other ones for the next frame, and nothing on a
slide without it; a clip the render lays over the page on such a slide gets ffmpeg's grain (luma only);
the app's route, state and the slide row's control (with the whole-hook button). No network.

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

        def rough(img) -> float:               # how speckled a flat corner of the frame is
            return ImageStat.Stat(img.crop((40, 900, 360, 1060))).stddev[0]
        assert rough(a) > rough(off) + 4, ("speckles while the slide with grain plays", rough(off), rough(a))
        assert ImageStat.Stat(ImageChops.difference(a, b)).mean[0] < 0.05, "the same frame has the same speckles"
        assert ImageStat.Stat(ImageChops.difference(a.crop((40, 900, 360, 1060)), c.crop((40, 900, 360, 1060)))).mean[0] > 3, \
            "the next frame has other ones"
        assert rough(off2) < rough(off) + 1, "and none on the slide without it afterwards"
    else:
        print("skip  the page's part of the grain: no Chrome")
    for app in APPS:
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        ui = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        rt = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert '@app.route("/api/explainer/<pid>/grain", methods=["POST"])' in gui and '"slide_grain": _xv.slide_grain_of(d),' in gui, app
        for needle in ("function _xvGrainCell(m, running)", "_xv3dPickCell(m, running), _xvGrainCell(m, running),", "→ whole hook",
                       "async function xvGrain(ids, level)", "(s.subscribe || {}).photo, s.slide_grain]"):
            assert needle in ui, (app, needle)
        assert "function drawGrain(t) {" in rt and "var n = Math.round(t * 30)" in rt, app
    for name in ("explainer_video.py", "web_gui.py", "templates/index.html", "static/explainer/runtime.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    xv.set_slide_grain(p, ["s02", "s04"], "off")
    assert xv.slide_grain_of(p.data) == {} and p.compile()["grain"] == []
    print("ok    film grain: off unless turned on, per slide (light, medium, heavy); speckles over the frame only on those "
          "slides, the same for the same frame; a clip laid on gets its own; the row's control and the whole-hook button")
    print("PASS  optional film grain on chosen slides")


if __name__ == "__main__":
    main()
