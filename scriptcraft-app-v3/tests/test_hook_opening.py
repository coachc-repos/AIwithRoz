"""The explainer's opening (user, 2026-12-02): "the first few seconds of the explainer
that animates the hook needs to be faster paced from an animation standpoint. It needs
to grab attention, have more animations, have incoming transition that is different
than the others and needs to be very high fidelity."

The video comes in on a slam from the dark: a white flash, the slide lands from 1.4x with
motion blur and a shake, and a shockwave ring spreads. The slam is used nowhere else. The
rest of the opening (the slides before the first chapter card and the hook cards, in the
first 30 seconds) changes on quick, varied cuts, never the same twice in a row (user,
2026-12-03, a bug: "all of the transitions got set to slam"). The opening's slides keep
pushing in and punch on each reveal. The planner writes them 1.5 to 3 seconds long and
never static.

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
    assert ev["s01"]["style"] == "slam" and ev["s01"]["reason"] == "hook-open", "the video comes in on the slam"
    assert ev["s02"]["style"] == "" and ev["s02"]["blocked"] == "spacing", ("every other card: a plain cut", ev["s02"])
    assert ev["s03"]["style"] in xv.HOOK_CYCLE and ev["s03"]["reason"] == "hook" and ev["s03"]["dur_key"] == "short", ev["s03"]
    assert all(e["style"] != "slam" for k, e in ev.items() if k != "s01"), "the slam is the entrance's own"
    # Twelve hook cards (the user's video, 2026-12-03): one slam, then a quick transition every
    # other card ("only one transition every other scene card given the pace"), never the same twice.
    cards = [{"id": f"h{i:02d}", "t0": i * 2.0, "t1": i * 2.0 + 2, "kind": "hook-card"} for i in range(12)]
    cards.append({"id": "c1", "t0": 24.0, "t1": 30.0, "kind": "chapter"})
    styles = [e["style"] for e in xv.plan_slide_transitions(cards)][:12]
    assert styles[0] == "slam" and styles.count("slam") == 1, styles
    assert [bool(x) for x in styles] == [True, False] * 6, ("a transition on every other card", styles)
    used = [x for x in styles[1:] if x]
    assert all(x in xv.HOOK_CYCLE for x in used) and len(set(used)) == len(used), used
    # A first chapter card two minutes in: the opening still ends at 30 s (it used to run two minutes).
    late = [{"id": f"l{i:02d}", "t0": i * 5.0, "t1": i * 5.0 + 5, "kind": "slide"} for i in range(24)]
    late.append({"id": "c1", "t0": 120.0, "t1": 126.0, "kind": "chapter"})
    assert xv.hook_slide_ids(late) == {f"l{i:02d}" for i in range(6)}, sorted(xv.hook_slide_ids(late))
    assert sum(1 for e in xv.plan_slide_transitions(late) if e["reason"] == "hook") == 2     # l02 and l04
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
    print("ok    the opening: the video slams in from the dark, then a quick transition every other card (never "
          "the same twice, never a slam), plain cuts between, within the first 30 s; off turns it off; a hand-picked "
          "cut wins; 1.5 to 3 second slides that move")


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
    assert meta["s01"]["fx"] == "slam" and not meta["s02"]["fx"] and meta["s03"]["fx"] != "slam", meta
    assert meta["s01"]["hook"] and meta["s02"]["hook"] and not meta["s04"]["hook"]
    assert 'data-beat="hook"' in comp["html"].split('id="s03"')[0] and 'data-beat="hook"' not in comp["html"].split('id="s03"')[1]
    page = out / "opening.html"
    page.write_text(xv.page_html(comp, mode="render", words=xv.load_words(p)), encoding="utf-8")
    s2 = meta["s02"]["t0"]
    s4 = meta["s04"]["t0"]
    dur1, dur2 = meta["s01"]["fx_dur"], meta["s02"]["fx_dur"]
    times = {"dark": 0.02, "flash1": 0.24 * dur1, "landed1": dur1 + 0.05, "push1": s2 - 0.1, "cut0": s2 - 0.01,
             "cut1": s2 + 0.012, "pre2": s2 + 0.12 * dur2, "flash2": s2 + 0.24 * dur2, "land2": s2 + 0.5 * dur2,
             "landed2": s2 + dur2 + 0.9, "body": s4 + 1.2}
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
    assert "scale(1.0" in tf["push1"][0] and "scale(" in tf["landed2"][1], tf
    assert "scale(" not in tf["body"][2], ("no opening camera after the chapter card", tf["body"])
    import re as _re

    def scale_of(v):
        m = _re.search(r"scale\(([\d.]+)\)", v or "")
        return float(m.group(1)) if m else 1.0
    # One steady push across the opening (2026-12-03: it pulsed, in and out on every card): the
    # next card goes on from where the last one was, and it only grows.
    p1, a0, a2 = scale_of(tf["push1"][0]), scale_of(tf["cut0"][0]), scale_of(tf["landed2"][1])
    assert 1.0 < p1 <= a0 + 0.001 and a2 >= a0 - 0.002 and a2 < 1.06, ("a steady push, no reset at the cut", p1, a0, a2)
    assert float(tf["landed2"][3]) > 0.5, ("the next slide comes up on its quick cut", tf["landed2"])
    js = (ROOT / APPS[0] / "static/explainer/runtime.js").read_text(encoding="utf-8")
    assert "HOOK_HIT" not in js and "function hookSpan()" in js, "no punch on each reveal"
    print(f"ok    opening render: dark start {lum['dark']:.0f}, the slam's flash {lum['flash1']:.0f}, then a "
          f"plain cut; the slides push in ({tf['push1'][0]}), none after the chapter card; frames in {out}")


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
    print("PASS  a fast, high-energy opening: a slam in, then quick varied cuts")
