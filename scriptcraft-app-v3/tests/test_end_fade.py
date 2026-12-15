"""The video's ending: the last scene fades out as one picture, a pause, then the end clip (user,
2026-12-14: "the presenter goes black when its done but the slide still shows -- they need to fade out
together. Also stop adding the slide ... that acts as end card -- get rid of that and make the last
scene (right before the end clip) ... fade out and then just go to the end clip after a pause").

Checks: no end card after the end clip; the clock has the fade (END_FADE, then END_PAUSE, inside the
hold after the last word, so no time moves); no effect is planned into the end clip; the page draws a
veil over the whole frame (over the progress bar too) in the end clip's first colour: off before the
fade, part way in it, whole through the pause; the preview holds the presenter's last frame where her
footage ends before the scene does; the code is the same in both apps. No network.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_end_fade.py
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

_CH = tempfile.mkdtemp(prefix="endfade-channel-")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = _CH
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="endfade-settings-")) / "settings.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_end_screen as es  # noqa: E402
import explainer_video as xv  # noqa: E402
import test_subscribe_slide as ts  # noqa: E402


def clip(path: Path, seconds: float) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x2060ff:s=320x180:r=30:d={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=500:sample_rate=48000:duration={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def main() -> None:
    work = Path(tempfile.mkdtemp(prefix="endfade-"))
    xv.save_channel_bookend("end", clip(work / "end.mp4", 4.0))
    p = ts.make_project(work / "proj")
    p.data["bookends"] = {"end": {"source": "channel"}}
    p.data["film_look"] = "none"
    p.data["end_card"] = {"source": "series"}       # (what every video was stamped with: no card comes of it)
    p.save()
    comp = p.compile()
    ids = [m["id"] for m in comp["slides"]]
    assert ids[-1] == xv.END_ID and es.END_CARD_ID not in ids and not comp.get("end_card"), ids
    clock = comp["clock"]
    end, fade = clock["end"], clock["end_fade"]
    assert abs(comp["end"] - end["wall1"]) < 1e-6, (comp["end"], end)
    assert fade and abs(end["wall0"] - fade["t1"] - xv.END_CLIP_PAUSE) < 1e-6 and abs(fade["t1"] - fade["t0"] - xv.END_FADE) < 1e-6, fade
    # It starts right after the last word (user, 2026-12-14: "just freezes on her face too long -- please fade
    # out much much sooner"), not after the old 1.5 s hold.
    said = max(float(w["end"]) for w in p.timeline().words)
    lag = xv.narr_lag(clock, fade["t0"])
    assert abs(fade["t0"] - lag - (said + xv.END_HOLD)) < 0.02, ("the fade starts right after the last word", fade, said, lag)
    assert xv.END_HOLD <= 0.15 and xv.END_FADE <= 0.5
    last = comp["slides"][-2]
    assert abs(last["t1"] - end["wall0"]) < 1e-6, last
    end_meta = comp["slides"][-1]
    assert not end_meta.get("fx") and not any(ev.get("id") == xv.END_ID for ev in comp["transitions"]), end_meta
    item = xv.bookend_overlay_items(comp, None, xv.resolve_bookend(p.data, "end"))[0]
    assert not item["head_swap"] and not item["head_fade"] and not item["enter_style"], item

    # A video with no end clip: no fade.
    q = ts.make_project(work / "plain")
    q.data["bookends"] = {"end": {"source": "off"}}
    q.save()
    plain = q.compile()
    assert xv.END_ID not in [m["id"] for m in plain["slides"]] and not (plain["clock"] or {}).get("end_fade"), plain["clock"]

    rt = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text()
    assert "narrAt(t) > hostVid.duration + 3.0" in rt and "her last frame holds" in rt

    for rel in ("explainer_video.py", "explainer_end_screen.py", "web_gui.py", "static/explainer/runtime.js", "templates/index.html"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), f"{rel} differs between the apps"

    chrome = xv.find_chrome()
    if not chrome:
        print("skip  the page's part: no Chrome")
        return
    from PIL import Image
    page = xv.write_page(p, comp, "render", "endfade.html")
    f0, f1, w0 = fade["t0"], fade["t1"], end["wall0"]
    times = [f0 - 0.2, (f0 + f1) / 2, f1 + 0.05, w0 - 0.05]
    probe = """JSON.stringify((function () {
        var v = document.querySelector('.xv-end-veil'), hud = document.getElementById('hud');
        return { veil: v ? { shown: v.style.display !== 'none', o: +v.style.opacity, z: +v.style.zIndex,
                             bg: getComputedStyle(v).backgroundColor } : null,
                 hudZ: hud ? +getComputedStyle(hud).zIndex : 0, err: window.__err || '' };
    })())"""

    async def shoot():
        out = []
        async with xv._Chrome(*chrome) as ch:
            await ch.open(page, 1.0, transparent=False)
            for t in times:
                png = await ch.frame(t)
                out.append((Image.open(io.BytesIO(png)).convert("RGB"), json.loads(await ch.evaluate(probe))))
        return out
    (pb, b), (pm, m), (pp, a), (pl, z) = asyncio.run(shoot())
    for info in (b, m, a, z):
        assert not info["err"], info
    assert not (b["veil"] or {}).get("shown"), b
    assert m["veil"]["shown"] and 0.2 < m["veil"]["o"] < 0.8 and m["veil"]["z"] > m["hudZ"], m
    assert a["veil"]["shown"] and a["veil"]["o"] > 0.99 and z["veil"]["o"] > 0.99, (a, z)

    def spread(img):
        px = list(img.resize((32, 18)).getdata())
        return max(max(c[i] for c in px) - min(c[i] for c in px) for i in range(3))
    assert spread(pb) > 40, "the last scene is on the frame before the fade"
    assert spread(pp) < 6 and spread(pl) < 6, ("the frame is one colour through the pause", spread(pp), spread(pl))
    blue = pp.resize((1, 1)).getpixel((0, 0))
    assert blue[2] > blue[0] + 60, ("the pause is in the end clip's first colour", blue)
    print("ok    no end card; the last scene fades out whole (veil over the progress bar), a pause in the end clip's colour, no effect into the end clip")


if __name__ == "__main__":
    main()
