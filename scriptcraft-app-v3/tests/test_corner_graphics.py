"""📊 Corner graphics on 3D scenes.

User, 2026-12-04: "I want to be able to see graphics overlays on the corner that show counters,
meters, numbers, bars, timelines, dollars, etc ... a solid graphic on top of the 3D scene."

A section's `overlays` are solid cards the page draws in a corner of the 3D picture:
counter, money, number, meter, progress, bars, timeline. Each reads its figure as a person
writes it ("$2.5M", "12 -> 40%", "Claude 72, GPT 61"), comes in on its spoken words and moves
(a count runs up, a dial and a bar fill, bars grow, dates come one by one). The same key and
kind in the next section keeps the card up. A card takes a corner that no presenter, clip or
picture covers. Claude writes them when a figure is stated, and Revise with Claude adds, moves
or removes them from a note.

No Claude and no network; Chrome is used when it is installed.

    python scriptcraft-app-v3/tests/test_corner_graphics.py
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
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = tempfile.mkdtemp(prefix="gfx-channel-")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_revise_3d as tr  # noqa: E402

xv, s3d = tr.xv, tr.s3d


def ov(key, kind, value, title="", at="+0.5", corner="auto", note="", color=""):
    return {"key": key, "kind": kind, "corner": corner, "at": at, "title": title, "value": value, "note": note, "color": color}


def check_values() -> None:
    d = s3d.gfx_data
    assert d("counter", "40%") == {"from": 0.0, "to": 40.0, "prefix": "", "suffix": "%", "dec": 0, "group": False, "set": False}
    assert d("counter", "12 -> 40%")["from"] == 12.0 and d("counter", "12 -> 40%")["set"], "from -> to"
    assert d("counter", "12 to 40%")["from"] == 12.0 and d("counter", "12 → 40%")["to"] == 40.0
    big = d("counter", "1,200,000 users")
    assert big["to"] == 1200000.0 and big["group"] and big["suffix"] == "users"
    assert not d("counter", "2027")["group"], "a year is not written with a comma"
    assert d("counter", "3.25x")["dec"] == 2 and d("counter", "3.25x")["suffix"] == "x"
    assert d("money", "$2.5M") == {"from": 0.0, "to": 2.5, "prefix": "$", "suffix": "M", "dec": 1, "group": False, "set": False}
    assert d("money", "120000")["prefix"] == "$" and d("money", "120000")["group"], "money has a sign; a long amount is grouped"
    assert d("money", "€40")["prefix"] == "€" and d("money", "40 dollars")["prefix"] == ""
    assert d("money", "$1B -> $4B")["from"] == 1.0 and d("money", "$1B -> $4B")["suffix"] == "B"
    assert d("number", "#1") == {"text": "#1"}
    assert d("meter", "72%") == {"value": 72.0, "max": 100.0, "prefix": "", "suffix": "%", "dec": 0, "group": False}
    assert d("meter", "72 / 100")["max"] == 100.0 and d("progress", "3 of 5")["max"] == 5.0 and d("progress", "3 of 5")["suffix"] == " / 5"
    assert d("progress", "0.4")["max"] == 1.0 and d("meter", "140")["max"] == 140.0, "a level is never over its full"
    rows = d("bars", "Claude 72, GPT 61, Gemini 68")["rows"]
    assert [(r["label"], r["value"], r["text"]) for r in rows] == [("Claude", 72.0, "72"), ("GPT", 61.0, "61"), ("Gemini", 68.0, "68")]
    assert [r["text"] for r in d("bars", "OpenAI 1,200, Anthropic 900")["rows"]] == ["1,200", "900"], "a comma inside a figure does not split"
    assert d("bars", "2024 $1.2B | 2025 $3.4B")["rows"] == [{"label": "2024", "value": 1.2, "text": "$1.2B"}, {"label": "2025", "value": 3.4, "text": "$3.4B"}]
    assert len(d("bars", "a 1, b 2, c 3, d 4, e 5, f 6")["rows"]) == 5
    assert d("timeline", "2024: Chatbots | 2025: Agents | 2027: AGI?")["stops"] == [
        {"when": "2024", "what": "Chatbots"}, {"when": "2025", "what": "Agents"}, {"when": "2027", "what": "AGI?"}]
    for kind, bad in (("counter", "lots"), ("money", ""), ("meter", "high"), ("bars", "Claude 72"), ("bars", "x"), ("timeline", "2027"),
                      ("number", ""), ("pie", "40%")):
        assert d(kind, bad) is None, (kind, bad)
    got = s3d.clean_overlays([ov("share", "counter", "40%", "SHARE", "forty percent", "nowhere", color="red"),
                              ov("share", "bars", "x"), ov("share", "money", "$2M", color="#3cc878"),
                              ov("late", "number", "#1"), "junk", {"kind": "pie", "value": "1"}])
    assert [(g["key"], g["kind"], g["corner"], g["color"]) for g in got] == [("share", "counter", "auto", ""), ("sharex", "money", "auto", "#3cc878")], got
    assert s3d.MAX_GFX == 2 and s3d.clean_overlays(None) == [] and s3d.clean_overlays("x") == []
    print("ok    a card's value is read as a person writes it (a count from -> to, money with its sign, a level of a full, "
          "bars, dated steps); one that does not read is dropped; two cards a section at most")


def check_spec_and_prompts() -> None:
    sp = s3d.clean_spec(tr.spec(tr.things(), overlays=[ov("share", "counter", "12 -> 40%", "MARKET SHARE", "then the index fund paid", "top-right", "up from 12%")]))
    assert sp["overlays"] == [{"key": "share", "kind": "counter", "corner": "top-right", "at": "then the index fund paid",
                               "title": "MARKET SHARE", "value": "12 -> 40%", "note": "up from 12%", "color": ""}]
    assert s3d.clean_spec(tr.spec(tr.things()))["overlays"] == [] and s3d._full({"objects": []})["overlays"] == []
    scene = s3d.SCHEMA["properties"]["scenes"]["items"]
    assert "overlays" in scene["required"]
    item = scene["properties"]["overlays"]["items"]
    assert item["properties"]["kind"]["enum"] == list(s3d.GFX_KINDS) == ["counter", "money", "number", "meter", "progress", "bars", "timeline"]
    assert item["properties"]["corner"]["enum"] == ["auto", "top-left", "top-right", "bottom-left", "bottom-right"]
    # The page: each card on its words, with what it shows already read.
    p = tr._project()
    p.data["scenes3d"]["s03"]["spec"] = tr.stored(sp)
    sc = {x["id"]: x for x in s3d.payload(p, p.compile())}
    card = sc["s03"]["overlays"][0]
    said = next(w["start"] for i, w in enumerate(p.words) if [x["text"] for x in p.words[i:i + 5]] == "then the index fund paid".split())
    assert abs(card["t"] - said) < 0.05 and card["data"]["from"] == 12.0 and card["data"]["to"] == 40.0, card
    assert card["corner"] == "top-right" and card["title"] == "MARKET SHARE" and sc["s02"]["overlays"] == []
    # A part in a spot covers its corner: the page tells the stage which regions are taken.
    spots = xv.arrangement({}, {"host_on": True, "slides": [{"id": "a", "host": "upper-right"}, {"id": "b"}]})
    assert spots["taken"] == {"a": [list(xv.spot_inner("upper-right"))]}, spots["taken"]
    comp = p.compile()
    comp["spots"] = {"taken": {"s03": [[1320, 56, 544, 306]], "s02": [[1320, 56, 544, 306]]}}
    html = xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=list(sc.values()))
    film = json.loads(html.split("<script>window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0])["film"]
    by = {x["id"]: x for x in film["scenes"]}
    assert by["s03"]["taken"] == [[1320, 56, 544, 306]] and "taken" not in by["s02"], "only a scene with a card needs to know"
    assert "#s3d-gfx .gfx {" in html and "body.look-model-world #s3d-gfx .gfx {" in html
    # What Claude is told, when building and when editing.
    for look in ("model-world", "tilt"):
        ref = s3d._reference(look)
        assert "CORNER GRAPHICS" in ref and "a flat, solid card the app draws in a corner of the frame, on top of the 3D scene" in ref
        for kind in s3d.GFX_KINDS:
            assert f"  - {kind}: " in ref, kind
        assert "Never invent a figure" in ref and "[] in a section that states no figure" in ref
        assert "overlays: the section's corner graphics (see CORNER GRAPHICS); [] for none." in ref
    assert "A CORNER GRAPHIC (overlays)" in s3d._EDIT_MODEL_WORLD and "A CORNER GRAPHIC (overlays)" in s3d._EDIT_PLAIN
    assert "the same key and kind in each" in s3d._EDIT_MODEL_WORLD
    # An edit that only adds a card is a change (and can be undone).
    reply = [dict(tr.spec(tr.things()[:2], overlays=[ov("share", "counter", "40%", "SHARE")]), id="s02", keep_slide=False)]
    p = tr._project()
    with tr.Claude(reply) as c:
        res = s3d.revise_scenes_3d(p, None, None, *tr.quiet, ids=["s02"], feedback="Add a counter that goes to 40%")
    assert res["changed"] == ["s02"] and p.data["scenes3d"]["s02"]["spec"]["overlays"][0]["value"] == "40%"
    assert '"overlays": []' in c.task() and s3d.undo_edit(p)["undone"] == ["s02"]
    assert p.data["scenes3d"]["s02"]["spec"].get("overlays", []) == []
    print("ok    a section's cards are part of its 3D description: cleaned, required of Claude, sent to the page on their "
          "words with the regions other parts cover; the build and the edit are told what they are; adding one is an edit")


def check_app() -> None:
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("var gfxEl = null, GFX = [], GFX_IN = 0.5, GFX_RUN = 1.3, GFX_OUT = 0.4, GFX_STEP = 0.55;",
                   "var GFX_ORDER = ['top-right', 'top-left', 'bottom-right', 'bottom-left'];",
                   "function gfxMake(g) {", "function gfxRect(d, corner, w, h) {", "function gfxCovered(d, corner) {",
                   "function gfxDraw(q, u, t) {", "function updateGfx(t, cur) {", "window.__s3dGfx = function () {",
                   "updateGfx(t, cur);",
                   # the same card in the next section stays up; its count goes on from where it stood
                   "if (nx) { q.next = nx; nx.prev = q; }", "var from = P && !D.set ? +P.to : +D.from;",
                   "function gfxFit(q) {", "var GFX_MIN = 4.0;", "function gfxStay(g) {",
                   "window.__s3dSfx = function () {",
                   "q.el.style.setProperty('--when', Math.min(190, Math.ceil(wide) + 10) + 'px');"):
        assert needle in js, needle
    # A card that stays up over a cut is not hidden while the cut's effect plays (it went away and came back).
    draw = js[js.index("function updateGfx(t, cur) {"):js.index("window.__s3dGfx = function () {")]
    assert "FX_VEIL" not in draw.replace("FX_VEIL;", "").split("var world")[1].split("el.style.opacity")[0].replace("// (not hidden", "") \
        or "* world;" in draw, "the card's opacity does not take the effect's veil"
    assert "* world;" in draw and "* world * (1 - FX_VEIL)" not in draw
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert "“Add a counter top right that goes to 40% when I say forty percent”" in ui
    for name in ("explainer_scenes3d.py", "explainer_video.py", "explainer_styles.py", "templates/index.html", "static/explainer/scene3d.js",
                 "static/explainer/runtime.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the app: the stage builds, places and moves the cards; the Revise box shows a card as an example; both apps the same")


def check_render() -> None:
    if not xv.find_chrome():
        print("skip  corner graphics render: no Chrome")
        return
    from PIL import Image, ImageStat
    p = tr._project()
    p.data["scenes3d"]["s02"]["spec"] = tr.stored(tr.spec(tr.things()[:2], overlays=[
        ov("share", "counter", "12 -> 40%", "Market share", "+0.5", note="up from 12%")]))
    p.data["scenes3d"]["s03"]["spec"] = tr.stored(tr.spec(tr.things(), overlays=[
        ov("share", "counter", "90%", "Market share", "+0.5"), ov("rank", "bars", "Claude 72, GPT 61, Gemini 68", "Scores", "+0.3", "bottom-right")]))
    comp = p.compile()
    comp["spots"] = {"taken": {"s02": [[1320, 56, 544, 306]]}}          # something sits in the upper right spot on s02
    sc = s3d.payload(p, comp)
    folder = Path(tempfile.mkdtemp(prefix="gfx-"))
    page = folder / "page.html"
    page.write_text(xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc), encoding="utf-8")
    s2, s3 = next(x for x in sc if x["id"] == "s02"), next(x for x in sc if x["id"] == "s03")
    g2, g3 = s2["overlays"][0], s3["overlays"][0]
    times = {"before": g2["t"] - 0.1, "in": g2["t"] + 0.12, "mid": g2["t"] + 0.2 + 0.25, "done": g2["t"] + 0.2 + 2.2,
             "edge-": s2["t1"] - 0.03, "edge+": s3["t0"] + 0.03, "run3": g3["t"] + 0.2 + 0.25, "done3": g3["t"] + 0.2 + 2.4,
             "leaving": s3["t1"] - 0.15, "gone": s3["t1"] + 0.3}

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            await ch.frame(times["done"])
            await asyncio.sleep(0.6)
            got, png = {}, None
            for name, t in times.items():
                shot = await ch.frame(t)
                if name == "done":
                    png = shot
                got[name] = json.loads(await ch.evaluate("JSON.stringify({err: window.__err || '', g: window.__s3dGfx()})"))
            got["sounds"] = json.loads(await ch.evaluate("JSON.stringify({err: '', own: window.__s3dSfx(), all: window.__xvSfx()})"))
            return got, png
    got, png = asyncio.run(go())
    assert not any(v["err"] for v in got.values()), [v["err"] for v in got.values()]
    card = lambda name, scene, key: next(q for q in got[name]["g"] if q["scene"] == scene and q["key"] == key)     # noqa: E731
    # 🔊 Their sounds (user, 2026-12-04: "when using the counters, meters, etc or any of the graphics use the sound effects
    # we were using for counting"): the slides' own soft tick and crisp click. The count from 12 to 40 ticks as it
    # runs (a dozen steps at most) and clicks once, as it shows 40; the same card ticks on from 40 to 90 in the next
    # section; each bar ticks as it starts to grow. The page hands them to the render and the preview with its other sounds.
    own, heard = got.pop("sounds")["own"], None
    run2 = [x for x in own if g2["t"] + 0.15 < x["t"] < g2["t"] + 1.6]
    assert [x["kind"] for x in run2] == ["item"] * 11 + ["check"], [x["kind"] for x in run2]
    assert run2 == sorted(run2, key=lambda x: x["t"]) and g2["t"] + 0.9 < run2[-1]["t"] < g2["t"] + 1.5, run2[-1]
    assert run2[1]["t"] - run2[0]["t"] < run2[-1]["t"] - run2[-2]["t"], "fast at first, slower as it lands"
    run3 = [x for x in own if g3["t"] + 0.15 < x["t"] < g3["t"] + 1.6 and x["kind"] == "check"]
    assert len(run3) == 1, ("the count that goes on clicks as it lands on 90", run3)
    bars_t = s3["overlays"][1]["t"] + 0.2
    ticks = [x for x in own if x["kind"] == "item" and any(abs(x["t"] - (bars_t + 0.16 * i)) < 0.002 for i in range(3))]
    assert len(ticks) >= 3, ("a tick as each of the three bars starts to grow", ticks)
    js = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    assert "(window.__s3dSfx ? window.__s3dSfx() : []).forEach(function (x) { out.push(x); });" in js
    # It comes in on its words, from its side, in a corner nothing covers (the upper right is taken on s02).
    assert card("before", "s02", "share")["a"] == 0 and 0 < card("in", "s02", "share")["a"] < 1
    done = card("done", "s02", "share")
    assert done["corner"] == "top-left" and done["a"] == 1 and done["box"][:2] == [64, 64], done
    x, y, w, h = done["box"]
    assert w == 400 and 150 < h < 260, done["box"]
    # Its count runs up from 12 to 40 and lands on the figure exactly.
    mid = int(card("mid", "s02", "share")["text"])
    assert 12 < mid < 40 and done["text"] == "40", (mid, done["text"])
    # The same card in the next section stays up in its corner and goes on from 40 to 90: no leaving, no coming back.
    a, b = card("edge-", "s02", "share"), card("edge+", "s03", "share")
    assert a["a"] == 1 and a["stays"] and b["a"] == 1 and b["stayed"] and b["corner"] == "top-left" and b["box"][:2] == a["box"][:2], (a, b)
    assert b["text"] == "40" and card("edge+", "s02", "share")["a"] == 0, "one card on screen, showing where the count stood"
    assert 40 < int(card("run3", "s03", "share")["text"]) < 90 and card("done3", "s03", "share")["text"] == "90"
    # The bars: in the corner asked for, grown to their shares (the largest is full width).
    bars = card("done3", "s03", "rank")
    assert bars["corner"] == "bottom-right" and bars["box"][0] == 1920 - 64 - 400 and bars["box"][1] + bars["box"][3] == 1080 - 64, bars
    assert bars["fill"][0] == 388 and abs(bars["fill"][1] - 388 * 61 / 72) < 1 and abs(bars["fill"][2] - 388 * 68 / 72) < 1, bars["fill"]
    grown = card("run3", "s03", "rank")["fill"]
    assert 0 < grown[0] < 388 and grown[2] < grown[0], ("they grow one after another", grown)
    # It leaves as its section ends.
    assert 0 < card("leaving", "s03", "share")["a"] < 1 and all(q["a"] == 0 for q in got["gone"]["g"])
    # A sheet of glass on top of the scene (user, 2026-12-27: "text boxes on 3D scenes should be glassier and
    # semi -transparent"), whatever the slides lie on: this project's slides lie on a board, which has no glass of
    # its own. With 🪟 Glass panels off it is the solid dark plaque, nothing of the scene through it.
    LOOKS = """JSON.stringify((function () { var q = function (s) { var e = document.querySelector(s), c = getComputedStyle(e);
        return { bg: c.backgroundColor, img: c.backgroundImage, blur: c.backdropFilter || c.webkitBackdropFilter || '',
        light: e.classList.contains('on-light') }; };
        var b = document.body.classList;
        return { glass: b.contains('glass'), g3: b.contains('glass3d'), cap: q('#s3d-cap'), gfx: q('#s3d-gfx .gfx') }; })())"""

    async def looks(on, setting="desk"):
        comp2 = dict(comp, glass=on, surface="slate")
        pg = folder / f"glass-{on}-{setting}.html"
        pg.write_text(xv.page_html(comp2, mode="render", film_look="model-world", words=p.words,
                                   scenes3d=[dict(x, setting=setting) for x in sc]), encoding="utf-8")
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(pg, 1.0)
            await ch.frame(times["done"])
            await asyncio.sleep(0.6)
            shot = await ch.frame(times["done"])
            return json.loads(await ch.evaluate(LOOKS)), Image.open(io.BytesIO(shot)).convert("RGB")
    see, clear = asyncio.run(looks(True))
    assert see["g3"] and not see["glass"], ("a slate project: glass over the 3D scene, none on the board", see)
    for part in ("cap", "gfx"):
        q = see[part]
        assert q["bg"] == "rgba(0, 0, 0, 0)" and "blur(9px)" in q["blur"] and "0.36)" in q["img"] and not q["light"], (part, q)
    # On a light place it is clear glass with black words (dark glass over white paper was a grey slab).
    paper, bright = asyncio.run(looks(True, "notebook"))
    for part in ("cap", "gfx"):
        q = paper[part]
        assert q["light"] and "blur(5px)" in q["blur"] and "rgba(255, 255, 255, 0.34)" in q["img"], (part, q)
    ink = bright.crop((x + 16, y + 40, x + w - 16, y + h - 40)).convert("L")
    assert ink.getextrema()[0] < 60 and ImageStat.Stat(ink).mean[0] > 130, ("black figures on clear glass", ink.getextrema(), ImageStat.Stat(ink).mean)
    shut, solid = asyncio.run(looks(False))
    assert not shut["g3"] and shut["gfx"]["bg"] == "rgb(35, 39, 44)" and "blur(" not in shut["gfx"]["blur"] + shut["cap"]["blur"], shut
    face = ImageStat.Stat(solid.crop((x + 30, y + 8, x + w - 30, y + 14)))
    assert max(face.mean) < 60 and max(face.stddev) < 4, ("solid", face.mean, face.stddev)
    face2 = ImageStat.Stat(clear.crop((x + 30, y + 8, x + w - 30, y + 14)))
    assert sum(face2.mean) > sum(face.mean) + 60, ("the scene shows through", face.mean, face2.mean)
    img = Image.open(io.BytesIO(png)).convert("RGB")
    ink = img.crop((x + 16, y + 40, x + w - 16, y + h - 40))
    assert ink.getextrema()[0][1] > 215, "its figure is drawn in white on smoked glass"
    # Nothing on a card is cut off: a long date gets a column as wide as it is, a long figure is set smaller.
    p = tr._project()
    p.data["scenes3d"]["s02"]["spec"] = tr.stored(tr.spec(tr.things()[:2], overlays=[
        ov("dates", "timeline", "Nov 10, 2026: Update published | September 2027: Superhuman AI researcher", "The forecast", "+0.3"),
        ov("big", "counter", "1,234,567,890 tokens", "Tokens a day", "+0.3", "top-left")]))
    comp = p.compile()
    sc = s3d.payload(p, comp)
    page2 = folder / "long.html"
    page2.write_text(xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc), encoding="utf-8")
    t_long = next(x for x in sc if x["id"] == "s02")["overlays"][0]["t"] + 3.0

    async def long():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page2, 1.0)
            await ch.frame(t_long)
            await asyncio.sleep(0.5)
            await ch.frame(t_long)
            return json.loads(await ch.evaluate("JSON.stringify(window.__s3dGfx())"))
    cards = {q["key"]: q for q in asyncio.run(long())}
    assert cards["dates"]["a"] == 1 and cards["dates"]["on"] == 2 and not cards["dates"]["cut"], cards["dates"]
    assert cards["big"]["text"] == "1,234,567,890" and not cards["big"]["cut"], cards["big"]
    # Long enough to read (user, 2026-12-04, of a card in a two-second scene: "this graphic barely is on screen long
    # enough to read it"). A card whose own section ends too soon stays up over the sections that follow, four seconds
    # at least and longer for more words; it goes just before another card comes to its corner.
    stays = {}
    for name, later in (("alone", []), ("crowded", [ov("next", "number", "#1", "Rank", "+1.5")])):
        p = tr._project()
        p.data["scenes3d"]["s01"]["spec"] = tr.stored(tr.spec([tr.o("sign", "sign", 0, 0.5, 1.0, "MARKETS")], "intro", overlays=[
            ov("late", "timeline", "November: Planned start | January: New start", "Pre-training start", "+3.0", note="At least six weeks, can be extended")]))
        p.data["scenes3d"]["s02"]["spec"] = tr.stored(tr.spec(tr.things()[:2], overlays=later))
        comp = p.compile()
        sc = s3d.payload(p, comp)
        pg = folder / f"stay-{name}.html"
        pg.write_text(xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc), encoding="utf-8")
        s1 = next(x for x in sc if x["id"] == "s01")
        g1 = s1["overlays"][0]

        async def read(pg=pg, g1=g1, s1=s1):
            exe, hn = xv.find_chrome()
            async with xv._Chrome(exe, hn) as ch:
                await ch.open(pg, 1.0)
                out = {}
                for key, t in (("own", s1["t1"] - 0.05), ("after", s1["t1"] + 1.0)):
                    await ch.frame(t)
                    out[key] = [q for q in json.loads(await ch.evaluate("JSON.stringify(window.__s3dGfx())")) if q["key"] == "late"][0]
                return out
        stays[name] = (asyncio.run(read()), g1, s1)
    got1, g1, s1 = stays["alone"]
    assert s1["t1"] - g1["t"] < 1.5, "its own section ends a second after it comes"
    assert got1["after"]["a"] == 1 and got1["after"]["own1"] == round(s1["t1"], 3), ("still up a second into the next section", got1["after"])
    assert got1["after"]["t1"] - g1["t"] >= 4.0 and got1["after"]["t1"] - g1["t"] > 5.5, ("a card with many words gets more than the least", got1["after"])
    got2, g1, s1 = stays["crowded"]
    nxt = next(x for x in s3d.payload(tr._project(), tr._project().compile()) if x["id"] == "s02")["t0"] + 1.5
    assert abs(got2["after"]["t1"] - (nxt - 0.25)) < 0.02 and got2["after"]["t1"] > s1["t1"], ("it goes just before the next card comes to its corner", got2["after"], nxt)
    print("ok    a real page: a card comes in on its words in a free corner, its count runs up and lands on the figure, the same "
          "card stays up into the next section and goes on, bars grow to their shares in the corner asked for, cards leave "
          "with their section; each is glass over the scene, and a solid plaque with Glass panels off")


if __name__ == "__main__":
    check_values()
    check_spec_and_prompts()
    check_app()
    check_render()
    print("PASS  corner graphics on 3D scenes")
