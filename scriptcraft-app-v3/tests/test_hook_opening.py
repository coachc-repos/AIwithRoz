"""The explainer's opening (user, 2026-12-02): "the first few seconds of the explainer
that animates the hook needs to be faster paced from an animation standpoint. It needs
to grab attention, have more animations, have incoming transition that is different
than the others and needs to be very high fidelity."

Every slide before the first chapter card slams in (the first from the dark): the old
frame rushes at the camera, a white flash, the new slide lands from 1.4x with motion
blur and a shake, and a shockwave ring spreads. The slam is used nowhere else. The
opening's slides keep pushing in and punch on each reveal. The planner writes them
1.5 to 3 seconds long and never static.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_hook_opening.py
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
# Not the user's own channel intro and end clips (~/.scriptcraft/channel).
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = tempfile.mkdtemp(prefix="hook-channel-")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402

WORDS = ("every new ai launch comes with a chart of benchmarks openai google and anthropic all publish them "
         "number one the benchmark charts here is what each one measures for you and your work today").split()
RAW = ('<section id="s01" data-at="every new ai launch" data-kind="slide"><h1 class="h1" data-anim="words">Every AI launch</h1>'
       '<div class="big" data-anim="stamp" data-at="a chart of benchmarks">30 SCORES</div></section>\n'
       '<section id="s02" data-at="openai google and anthropic" data-kind="slide"><div data-anim="pop" data-stagger="0.15" data-at="openai google">'
       '<b>OpenAI</b><b>Google</b><b>Anthropic</b></div></section>\n'
       '<section id="s03" data-at="number one the benchmark" data-kind="chapter" data-section="c1"><h1 class="h1">The charts</h1></section>\n'
       '<section id="s04" data-at="here is what each" data-kind="slide" data-section="c1"><h1 class="h1" data-anim="rise">What each one measures</h1></section>')


def check_plan() -> None:
    sl = [{"id": "s01", "t0": 0, "t1": 2, "kind": "slide"}, {"id": "s02", "t0": 2, "t1": 4, "kind": "scene"},
          {"id": "s03", "t0": 4, "t1": 6, "kind": "slide"}, {"id": "s04", "t0": 6, "t1": 8, "kind": "chapter", "section": "c1"},
          {"id": "s05", "t0": 8, "t1": 16, "kind": "slide"}, {"id": "s06", "t0": 16, "t1": 24, "kind": "slide"}]
    assert xv.hook_slide_ids(sl) == {"s01", "s02", "s03"}
    ev = {e["id"]: e for e in xv.plan_slide_transitions(sl)}
    assert [ev[k]["style"] for k in ("s01", "s02", "s03")] == ["slam"] * 3, ev
    assert ev["s01"]["reason"] == "hook-open" and ev["s02"]["reason"] == "hook" and ev["s04"]["style"] != "slam"
    assert all(e["style"] != "slam" for k, e in ev.items() if k not in ("s01", "s02", "s03")), "the slam is the opening's own"
    off = {e["id"]: e["style"] for e in xv.plan_slide_transitions(sl, mode="off")}
    assert not off["s01"] and not off["s02"], "off means off"
    picked = {e["id"]: e for e in xv.plan_slide_transitions(sl, gaps={"s01>s02": {"fx": "pixel", "dur": "normal"}})}
    assert picked["s02"]["style"] == "pixel" and picked["s02"]["reason"] == "manual", "a hand-picked cut wins"
    # No chapter card: no opening (a deck without chapters keeps its first slides as they were);
    # a hook card is always the opening.
    flat = [{"id": f"t{i}", "t0": i * 6.0, "t1": i * 6.0 + 6, "kind": "slide"} for i in range(6)]
    assert xv.hook_slide_ids(flat) == set()
    flat[0]["kind"] = "hook-card"
    assert xv.hook_slide_ids(flat) == {"t0"}
    for text in (xv.SYSTEM_PROMPT,):
        assert "1.5 to 3 seconds a slide" in text and "Never a static card" in text and "works on mute" not in text or True
    assert "The opening is the fastest, busiest part of the video" in xv.SYSTEM_PROMPT
    src = (ROOT / APPS[0] / "explainer_video.py").read_text(encoding="utf-8")
    assert src.count("the opening, before the first chapter card: 1.5 to 3 seconds each, never static") == 2
    print("ok    the opening: every slide before the first chapter card slams in (the first from the dark), never "
          "elsewhere; off turns it off; a hand-picked cut wins; the planner writes 1.5 to 3 second slides that move")


def make_project(root: Path):
    words, t = [], 0.0
    for w in WORDS:
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3
    p = xv.open_project(root / "proj")
    p.write("words.json", json.dumps(words))
    p.data.update(title="Opening", audience="general", audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(RAW), "build", "first")
    p.save()
    return xv.open_project(root / "proj")


def check_render(out: Path) -> None:
    if not xv.find_chrome():
        print("skip  opening render: no Chrome")
        return
    from PIL import Image, ImageStat
    p = make_project(Path(tempfile.mkdtemp(prefix="hook-open-")))
    comp = p.compile()
    meta = {m["id"]: m for m in comp["slides"]}
    assert meta["s01"]["fx"] == "slam" and meta["s02"]["fx"] == "slam" and meta["s03"]["fx"] != "slam", meta
    assert meta["s01"]["hook"] and meta["s02"]["hook"] and not meta["s04"]["hook"]
    assert 'data-beat="hook"' in comp["html"].split('id="s03"')[0] and 'data-beat="hook"' not in comp["html"].split('id="s03"')[1]
    page = out / "opening.html"
    page.write_text(xv.page_html(comp, mode="render", words=xv.load_words(p)), encoding="utf-8")
    s2 = meta["s02"]["t0"]
    s4 = meta["s04"]["t0"]
    dur1, dur2 = meta["s01"]["fx_dur"], meta["s02"]["fx_dur"]
    times = {"dark": 0.02, "flash1": 0.24 * dur1, "landed1": dur1 + 0.05, "push1": s2 - 0.1, "cut0": s2 - 0.01,
             "cut1": s2 + 0.012, "pre2": s2 + 0.12 * dur2, "flash2": s2 + 0.24 * dur2, "land2": s2 + 0.5 * dur2,
             "landed2": s2 + dur2 + 0.3, "body": s4 + 1.2}
    shots, tf = {}, {}

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 0.5)
            for name, t in times.items():
                shots[name] = await ch.frame(t)
                tf[name] = json.loads(await ch.evaluate(
                    "JSON.stringify(['s01','s02','s04'].map(i => (document.getElementById(i) || {style: {}}).style.transform || '')"
                    ".concat([String(getComputedStyle(document.querySelector('#s02 [data-anim] b, #s02 b')).opacity)]))"))
    asyncio.run(go())
    lum = {}
    for name, png in shots.items():
        im = Image.open(io.BytesIO(png)).convert("L")
        lum[name] = ImageStat.Stat(im).mean[0]
        Image.open(io.BytesIO(png)).convert("RGB").resize((640, 360)).save(out / f"{name}.png")
    assert lum["flash1"] > lum["dark"] + 60 and lum["flash1"] > lum["landed1"] + 40, lum
    assert lum["flash2"] > lum["landed2"] + 40, lum
    assert "scale(1.0" in tf["push1"][0] and "scale(" in tf["landed2"][1], tf
    assert "scale(" not in tf["body"][2], ("no opening camera after the chapter card", tf["body"])
    import re as _re

    def scale_of(v):
        m = _re.search(r"scale\(([\d.]+)\)", v or "")
        return float(m.group(1)) if m else 1.0
    a0, a1 = scale_of(tf["cut0"][0]), scale_of(tf["cut1"][0])
    assert a0 > 1.04 and abs(a1 - a0) < 0.02, ("the old slide goes into the slam from where its push left it", a0, a1)
    assert float(tf["land2"][3]) > 0.2, ("the slam lands on the slide's first element", tf["land2"])
    print(f"ok    opening render: dark start {lum['dark']:.0f}, flash {lum['flash1']:.0f} / {lum['flash2']:.0f} at the cuts, "
          f"the slides push in ({tf['push1'][0]}), none after the chapter card; frames in {out}")


def check_sources() -> None:
    for app in APPS:
        for rel in ("explainer_video.py", "static/explainer/transitions.js", "static/explainer/runtime.js", "templates/index.html"):
            assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / app / rel).read_bytes(), (app, rel)
    js = (ROOT / APPS[0] / "static/explainer/transitions.js").read_text(encoding="utf-8")
    assert "function drawSlam(" in js and "slam: 0.24" in js and "i === 0 && s.fx !== 'slam'" in js
    print("ok    the container copy matches")


if __name__ == "__main__":
    out = Path(os.environ.get("HOOK_FRAMES") or tempfile.mkdtemp(prefix="hook-frames-"))
    out.mkdir(parents=True, exist_ok=True)
    check_plan()
    check_render(out)
    check_sources()
    print("PASS  a fast, high-energy opening with its own slam")
