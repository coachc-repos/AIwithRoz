"""Free 3D scenes, step 1: the kit and the locked check (user, 2026-12-06, of a video whose every scene is a set
built for its sentence: "How are they producing this videos scenes that so closely resemble the script?").

A free scene is a small program written for one beat (static/explainer/freescene.js is the kit it draws
with). Before a program is ever played, explainer_freescene.check_scene runs it in a headless Chrome with a
throwaway profile and no network:
  - what it may not contain is refused with the reason (lint), and where it does not parse (syntax);
  - a program that throws, never ends, shows nothing or is too heavy is refused, in words a scene writer can
    act on;
  - a program that passes comes back with stills of itself, and draws the same picture every time (its
    Math.random is seeded, it has no clock), so the preview and every render worker agree.

No network and no model. The run checks need Chrome.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_free_scene.py
"""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_freescene as fs   # noqa: E402
import explainer_video as xv       # noqa: E402

# "It is an action with a date and a length. Six weeks alone does not move a forecast by a year."
WORDS = [["It", 0.2], ["is", 0.3], ["an", 0.4], ["action", 0.7], ["with", 1.1], ["a", 1.2], ["date", 1.4], ["and", 1.8],
         ["a", 2.0], ["length.", 2.1], ["Six", 3.0], ["weeks", 3.2], ["alone", 3.5], ["does", 3.9], ["not", 4.2],
         ["move", 4.4], ["a", 4.6], ["forecast", 4.7], ["by", 5.3], ["a", 5.5], ["year,", 5.6]]
DATA = {"t0": 20.0, "t1": 27.5, "words": WORDS, "images": {}}
# A year of weeks as tiles; the six weeks of the delay stand up in amber; then the whole year.
GOOD = """
S.sky('studio');
S.sun({ from: [16, 34, 22], reach: 34 });
S.ground({ color: '#d7dce2', grid: 4 });
var COLS = 13, ROWS = 4, dx = 1.6, dz = 2.6;
function cell(i) { return [((i % COLS) - (COLS - 1) / 2) * dx, 0, (Math.floor(i / COLS) - (ROWS - 1) / 2) * dz]; }
S.rows(S.box(1.3, 0.14, 2.1, '#8f99a8'), { nx: COLS, nz: ROWS, dx: dx, dz: dz });
var tLen = S.at('length');
for (var k = 0; k < 6; k++) { var c = cell(k); S.pop(S.box(1.3, 1.5, 2.1, '#e8962a', [c[0], 0.14, c[2]]), tLen + k * 0.12, 0.5); }
var mid = [(cell(0)[0] + cell(5)[0]) / 2, 0, cell(0)[2]];
S.pop(S.plate({ big: '6 weeks', small: 'November to January', w: 5.4, at: [mid[0], 2.3, mid[2] - 0.2], face: true }), S.at('Six weeks'), 0.6);
S.pop(S.plate({ big: '1 year', small: '52 weeks', w: 6.6, at: [5.4, 0.3, 7.4], face: true }), S.at('a year'), 0.7);
S.show(S.hud({ big: '6 of 52', small: 'weeks', corner: 'tr', size: 0.2 }), S.at('a year') + 0.9);
S.shot({ t: 0, pos: [mid[0] + 4.5, 3.6, mid[2] + 12.5], look: [mid[0], 0.9, mid[2]] },
       { t: S.at('does not move'), pos: [mid[0] + 2.5, 4.4, mid[2] + 13.5], look: [mid[0], 0.9, mid[2]] },
       { t: S.at('a year') + 1.3, pos: [1.5, 21, 25], look: [0.4, 0, 0.6] });
"""


def check_lint() -> None:
    assert fs.lint(GOOD) == [], fs.lint(GOOD)
    assert fs.lint("") == ["the program is empty"]
    bad = {
        "fetch('http://x')": "network",
        "var x = new XMLHttpRequest();": "network",
        "document.body.innerHTML = '';": "the page",
        "window.top.location = 'x';": "the page",
        "setTimeout(function () {}, 10);": "a timer",
        "var t = Date.now();": "the clock",
        "var t = performance.now();": "the clock",
        "eval('1')": "code from text",
        "var f = new Function('return 1');": "code from text",
        "({}).constructor.constructor('return this')();": "constructors",
        "while (true) { }": "no end",
        "for (;;) { }": "no end",
        "import('x')": "other code",
        "var s = 1; </script><script>alert(1)": "closing script tag",
    }
    for code, word in bad.items():
        got = fs.lint("S.sky('day');\n" + code)
        assert got and any(word in g for g in got), (code, got)
    # Words inside a label or a comment are not code.
    ok = "// the window of risk, a date: fetch it from the document\nS.label('The window closes: fetch the date', {at: [0, 2, 0]});\nS.plate({big: `${3 + 3} weeks`});"
    assert fs.lint(ok) == [], fs.lint(ok)
    assert fs.lint("S.label(`${document.title}`)"), "code inside a template string is still code"
    assert any("characters long" in g for g in fs.lint("S.sky('day');\n" + "var a = 1;\n" * 5000))
    # Its own script block: a closing tag in the text cannot end it, and the names it may not use are empty.
    block = fs.register_script("s12", "var a = '</script>'; S.sky('day');")
    assert block.count("</script>") == 1 and "<\\/script>" in block and block.startswith('<script>XVFree.register("s12", function (S, THREE, Math, Date, performance, window, document')
    for name in ("fetch", "XMLHttpRequest", "WebSocket", "setTimeout", "localStorage", "Function", "XVFree"):
        assert name in fs.PARAMS, name
    bad_syntax = fs.syntax_error("S.sky('day');\nvar a = [1, 2;\nS.ground();")
    assert (not bad_syntax) or ("SyntaxError" in bad_syntax and "line 2" in bad_syntax), bad_syntax
    assert fs.syntax_error(GOOD) == ""
    assert fs.scene_words([{"text": "a", "start": 9.9}, {"text": "b", "start": 10.0}, {"text": "c", "start": 12.5}, {"text": "d", "start": 13.0}],
                          10.0, 13.0) == [["b", 0.0], ["c", 2.5]]
    page = fs.check_page({"s1": {"code": "S.sky('day');", "data": DATA}})
    assert "default-src 'none'" in page and "connect-src" not in page and "XVFree.setData(" in page and "window.__seek = function (t)" in page
    print("ok    what a scene's program may not contain is refused with the reason; words in labels and comments are not "
          "code; its own script block cannot be ended from inside")


def _small(png: bytes):
    from PIL import Image
    return Image.open(io.BytesIO(png)).convert("RGB").resize((96, 54))


def _diff(a: bytes, b: bytes) -> float:
    from PIL import ImageChops, ImageStat
    return float(sum(ImageStat.Stat(ImageChops.difference(_small(a), _small(b))).mean) / 3)


def check_run() -> None:
    if not xv.find_chrome():
        print("skip  running a scene: no Chrome")
        return
    res = fs.check_scene(GOOD, DATA, sid="s57", at=(0.2, 0.5, 0.97))
    assert res["ok"] and len(res["stills"]) == 3, {k: v for k, v in res.items() if k != "stills"}
    st = res["stats"]
    assert 100 < st["tris"] < 20000 and st["buildMs"] < 2000 and st["misses"] == [] and abs(st["dur"] - 7.5) < 1e-6, st
    # The stills are pictures (not one flat colour) and the scene changes: the blocks come up, the camera pulls back.
    assert all(fs._spread(p) > 8 for p in res["stills"]), [fs._spread(p) for p in res["stills"]]
    assert _diff(res["stills"][0], res["stills"][1]) > 2 and _diff(res["stills"][1], res["stills"][2]) > 4
    # The amber blocks are there at the middle still and not at the first one (they rise on "length").
    def amber(png):
        raw = _small(png).tobytes()
        px = [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, len(raw), 3)]
        return sum(1 for r, g, b in px if r > 190 and 110 < g < 200 and b < 110)
    assert amber(res["stills"][0]) == 0 and amber(res["stills"][1]) > 40, (amber(res["stills"][0]), amber(res["stills"][1]))
    # The same program draws the same picture every time, also with Math.random in it (it is seeded).
    again = fs.check_scene(GOOD, DATA, sid="s57", at=(0.2, 0.5, 0.97))
    assert all(_diff(a, b) < 0.01 for a, b in zip(res["stills"], again["stills"])), [_diff(a, b) for a, b in zip(res["stills"], again["stills"])]
    dice = ("S.sky('day'); S.ground();\nfor (var i = 0; i < 60; i++) S.box(1, 1 + Math.random() * 4, 1, i % 2 ? '#e8962a' : '#3b6fd1', "
            "[S.rand.range(-12, 12), 0, S.rand.range(-8, 8)]);\nS.shot({t: 0, pos: [0, 12, 30], look: [0, 1, 0]});")
    one, two = (fs.check_scene(dice, DATA, sid="s58", at=(0.5,)) for _ in range(2))
    assert one["ok"] and two["ok"] and _diff(one["stills"][0], two["stills"][0]) < 0.01
    other = fs.check_scene(dice, DATA, sid="s59", at=(0.5,))        # another scene, another seed
    assert _diff(one["stills"][0], other["stills"][0]) > 1.0
    # A phrase that is not in the scene's words is listed (the thing still comes in, half way).
    miss = fs.check_scene(GOOD.replace("S.at('Six weeks')", "S.at('seven months')"), DATA, sid="s57", at=(0.5,))
    assert miss["ok"] and miss["stats"]["misses"] == ["seven months"], miss["stats"]
    print(f"ok    a scene's program runs in the locked browser: {st['tris']} triangles, built in {st['buildMs']} ms, three "
          "stills that change as its words are said; the same picture every time (seeded), a missing phrase is listed")


def check_refused() -> None:
    if not xv.find_chrome():
        print("skip  refusing a scene: no Chrome")
        return
    def refused(code, word, **kw):
        res = fs.check_scene(code, DATA, sid="s57", **kw)
        assert not res["ok"] and word in res["error"], (word, {k: v for k, v in res.items() if k != "stills"})
        return res
    refused("S.sky('day');\nfetch('http://127.0.0.1:8082/api/keys');", "network")["stage"] == "lint"
    r = refused("S.sky('day');\nvar a = [1, 2;", "does not parse")
    assert r["stage"] == "syntax"
    r = refused("S.sky('day');\nS.noSuchThing(3);", "The program stopped")
    assert r["stage"] == "run" and "noSuchThing" in r["error"], r
    # It stops half way through the scene: said with the time.
    r = refused("S.sky('day'); S.ground(); var b = S.box(2, 2, 2, '#e8962a');\nS.shot({t: 0, pos: [0, 6, 16], look: [0, 1, 0]});\n"
                "return function (t) { if (t > 3) b.nothing.here = 1; };", "The program stopped at")
    # The names it may not use are empty inside it, whatever the lint missed (the lint is taken away for this one).
    keep = fs.lint
    fs.lint = lambda code, most=0: []
    try:
        r = refused("S.sky('day');\nvar w = [window, document, fetch, setTimeout, Date, performance, localStorage, XVFree].filter(Boolean);\n"
                    "if (w.length) throw new Error('it can reach ' + w.length + ' things'); S.nope();", "The program stopped")
    finally:
        fs.lint = keep
    assert "can reach" not in r["error"] and "nope" in r["error"], r
    refused("S.sky('studio');", "shows nothing")
    keep_max = fs.TRI_MAX                 # (a small budget here, so the test does not draw a heavy scene to prove it)
    fs.TRI_MAX = 500
    try:
        refused(GOOD, "too heavy")
    finally:
        fs.TRI_MAX = keep_max
    assert fs.TRI_MAX == 900_000 and fs.FRAME_S_MAX == 4.0
    # A loop that never ends (written so the lint does not see it) is stopped by the clock.
    r = refused("S.sky('day');\nvar i = 0; while (i < 1) { i = i * 1; }", "did not finish drawing", timeout=12.0)
    assert r["stage"] == "run"
    print("ok    refused with the reason: the network, a text that does not parse, a program that throws (at once or half "
          "way), nothing on screen, too many triangles, a loop that never ends")


SIMPLE = """S.sky('day'); S.ground({ color: '#cfd4da', grid: 4 });
var tower = S.box(3, 9, 3, '#3b6fd1', [0, 0, 0]);
S.pop(S.box(2, 5, 2, '#e8962a', [5, 0, 0]), S.at('one founder'), 0.5);
S.pop(S.plate({ big: 'one founder', w: 5, at: [0, 9.6, 0], face: true }), S.at('one founder') + 0.3, 0.6);
S.shot({ t: 0, pos: [10, 8, 26], look: [1, 4, 0] }, { t: S.dur, pos: [6, 9, 30], look: [1, 4, 0] });"""


def check_writer() -> None:
    """Claude (a stand-in here) writes the program; the check runs it; a refused one goes back once with the
    reason; only a program that plays is saved."""
    import json
    import tempfile
    import threading
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_video_slides as tv
    # The guide Claude gets names only things the kit has, and its worked scene is a program that passes.
    js = (ROOT / APPS[0] / "static" / "explainer" / "freescene.js").read_text(encoding="utf-8")
    import re
    guide = fs.guide()
    names = sorted(set(re.findall(r"\bS\.([a-zA-Z]+)", guide)))
    assert len(names) > 25 and not [n for n in names if not re.search(r"S\." + n + r"\s*=", js)], names
    assert fs.lint(fs.EXAMPLE_CODE) == [] and fs.syntax_error(fs.EXAMPLE_CODE) == ""
    for rule in ("Show the thing the words are about, as itself", "Never make one up", "No import, no document or window", "S.rows"):
        assert rule in guide, rule
    if not xv.find_chrome():
        print("skip  the scene writer: no Chrome (free scenes are not made without it)")
        return
    ex = fs.check_scene(fs.EXAMPLE_CODE, DATA, sid="s57", at=(0.5, 0.97))
    assert ex["ok"] and ex["stats"]["misses"] == [], {k: v for k, v in ex.items() if k != "stills"}

    p = tv.make_project(Path(tempfile.mkdtemp(prefix="free-writer-")) / "run" / "explainer" / xv.new_project_id())
    req = fs.scene_request(p, p.compile(), "s01")
    s01 = next(m for m in p.compile()["slides"] if m["id"] == "s01")
    assert req["dur"] == round(s01["t1"] - s01["t0"], 3) and req["words"][0] == ["Elon", 0.0] and req["words"][3][0] == "one"
    assert req["data"]["t0"] == s01["t0"] and req["data"]["words"] == req["words"] and req["data"]["images"] == {}
    assert req["before"] == "" and "then we test it" in req["after"] and "The claim" in req["markup"]
    for bad in ("s77",):
        try:
            fs.scene_request(p, p.compile(), bad)
            raise AssertionError("made a request for a slide that is not there")
        except ValueError:
            pass

    # The worked scene at the bar: a place with depth, surfaces, light, people and motion; it plays.
    for want in ("THE BAR: A SET A FILM CREW BUILT", "IDEA FIRST", "BUILD THE HERO FROM PARTS", "THREE DEPTHS", "IT LIVES",
                 "A WORKED SCENE AT THE BAR", "S.person(", "S.building(", "S.texture(", "S.light(", "S.rbox("):
        assert want in guide, want
    assert fs.lint(fs.RICH_CODE) == [] and fs.syntax_error(fs.RICH_CODE) == "" and fs.CODE_MAX >= 40000
    rich_words = fs.RICH_WORDS.split()
    rich = fs.check_scene(fs.RICH_CODE, {"t0": 10.0, "t1": 18.0, "words": [[w, round(0.3 + i * 0.5, 2)] for i, w in enumerate(rich_words)]},
                          sid="s77", at=(0.55,))
    assert rich["ok"] and rich["stats"]["misses"] == [] and 20_000 < rich["stats"]["tris"] < fs.TRI_MAX, {k: v for k, v in rich.items() if k != "stills"}
    assert fs._spread(rich["stills"][0]) > 20

    # Real models (user, 2026-12-11: "basic models of people (which makes no sense since we already had meshy
    # models for people), the sizes are not right, the colors are washed out"): the library is offered by key,
    # a program that names a key gets that mesh, an unknown key is refused, and the picture is graded.
    for want in ("REAL MODELS FIRST", "TRUE SIZES, IN METRES", "COLOUR WITH DEPTH", "S.model('key'", "S.crowd('key'", "S.hasModel('key')"):
        assert want in guide, want
    cat = [{"key": "a-lab-leader-in-a-dark-suit", "name": "a lab leader in a dark suit", "person": True, "meters": 1.76},
           {"key": "a-glass-office-tower", "name": "a glass office tower", "person": False, "meters": 150.0}]
    text = fs.catalog_text(cat)
    assert "- 'a-lab-leader-in-a-dark-suit': a lab leader in a dark suit [PERSON] (1.76 m tall)" in text and "(150 m)" in text
    assert fs.used_models("S.model('a-glass-office-tower', {at: [0, 0, 0]}); S.model('not-in-it');", cat) == ["a-glass-office-tower"]
    assert fs.with_models({"t0": 0}, "S.box(1, 1, 1);", cat) == {"t0": 0}
    assert "The MODEL LIBRARY" not in fs.catalog_text([]) and "empty" in fs.catalog_text([])
    # A larger library never takes a model away from a scene that was made before (the user, 2026-12-27: "what happened
    # to the house in this scene": three new models pushed it past the 140 names that were loaded).
    import explainer_models3d as m3
    keep = (m3.library, m3.load)
    try:
        names = [f"a big widget {k:03d}" for k in range(400)] + ["a small suburban house with a grey roof"]
        m3.library = lambda *x, **k: [{"key": n.replace(" ", "-"), "name": n, "mesh": True} for n in names]
        m3.load = lambda name: {"mesh": name.replace(" ", "-"), "meters": 8}
        big = fs.model_catalog()
        assert len(big) == 401
        house = "a-small-suburban-house-with-a-grey-roof"
        assert fs.used_models(f"if (S.hasModel('{house}')) S.model('{house}');") == [house], "it plays its model"
        assert len(fs.listed_models(big)) == fs.MODELS_LISTED and house not in fs.catalog_text(big)
        assert house in fs.catalog_text(big, "Number three is on your electric bill, in every house on the street.")
        assert house in fs.catalog_text(big, f"var HOUSES = ['{house}'];"), "a rewrite is told the models its program has"
    finally:
        m3.library, m3.load = keep
    bad = fs.check_scene("S.sky('day'); S.ground(); S.model('a-thing-that-is-not-there', {at: [0, 0, 0]}); S.box(2, 2, 2, '#3b6fd1', [3, 0, 0]);"
                         "S.shot({t: 0, pos: [0, 5, 16], look: [0, 1, 0]});", DATA, sid="s57", at=(0.5,))
    assert not bad["ok"] and "not in the library: a-thing-that-is-not-there" in bad["error"], bad
    assert "var GRADE = 'saturate(" in js and "ctx.filter = GRADE;" in js

    calls, replies = [], []
    keep = (xv.claude_call, xv._context_blocks)
    os.environ["SCRIPTCRAFT_FREE_LOOK"] = "0"            # (the look pass has its own part below)

    def fake(client, blocks, **k):
        calls.append(blocks)
        assert k.get("model") == "claude-opus-5-6", k.get("model")          # (a new scene is written by Opus 5.6)
        code = replies.pop(0)
        return {"text": json.dumps({"idea": "A blue tower; an amber one comes up for the founder.", "code": code}),
                "usage": {"input_tokens": 1000, "output_tokens": 2000}, "stop_reason": "end_turn"}
    xv.claude_call = fake
    xv._context_blocks = lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
    logs = []
    go = lambda **kw: fs.make_scene(p, object(), threading.Event(), lambda *a, **k: None, lambda m, *a, **k: logs.append(m), **kw)  # noqa: E731
    try:
        # First try plays: one call, saved with its stills and its cost.
        replies[:] = [SIMPLE]
        r = go(sid="s01")
        rec = fs.scenes_of(xv.open_project(p.dir).data)["s01"]
        assert len(calls) == 1 and r["changed"] == ["s01"] and rec["code"] == SIMPLE and rec["idea"].startswith("A blue tower")
        assert abs(r["cost"] - xv.usage_cost({"input_tokens": 1000, "output_tokens": 2000})) < 1e-6 and rec["stats"]["tris"] > 20
        assert len(rec["stills"]) == 3 and all((p.dir / x).is_file() for x in rec["stills"]) and rec["notes"] == []
        text = calls[0][-1]["text"]
        assert calls[0][0]["text"] == "CONTEXT" and "TASK: WRITE ONE FREE 3D SCENE" in text and "THE KIT (S)" in text
        assert "THE SCENE: s01" in text and "Elon[0.0] Musk[0.3] said[0.6] one[0.9]" in text and "Said just after it" in text
        assert "none: do not use S.screen with a key." in text and "Write the program for this scene." in text
        # (user, 2026-12-27: "make sure you aren't just taking meshy object and animating them": no library is offered)
        assert rec["look"] == 2 and "MODEL LIBRARY" not in text and "CUSTOM, NOT A LIBRARY" in text and "GREY, WITH ONE ACCENT" in text
        # Refused once (it throws): it goes back with the reason and the program, and the fixed one is saved.
        calls.clear()
        replies[:] = ["S.sky('day');\nS.nope(1);", SIMPLE.replace("#3b6fd1", "#2f9e6b")]
        r = go(sid="s02")
        assert len(calls) == 2 and "(fixed once after the check)" in r["message"], r["message"]
        second = calls[1][-1]["text"]
        assert "IT WAS REFUSED BY THE CHECK: The program stopped" in second and "S.nope(1);" in second and "return the whole program" in second
        assert "#2f9e6b" in fs.scenes_of(xv.open_project(p.dir).data)["s02"]["code"]
        # Refused twice: said plainly, with what was spent, and what was there stays.
        calls.clear()
        replies[:] = ["S.sky('studio');", "fetch('http://x');"]
        try:
            go(sid="s02")
            raise AssertionError("saved a program that does not play")
        except RuntimeError as e:
            assert "could not be played, twice" in str(e) and "Nothing was changed" in str(e) and "network" in str(e), str(e)
        assert "#2f9e6b" in fs.scenes_of(xv.open_project(p.dir).data)["s02"]["code"] and len(calls) == 2
        # Notes on a scene that is there: Claude gets the program and the notes; the notes and the cost are kept.
        calls.clear()
        replies[:] = [SIMPLE.replace("'one founder', w: 5", "'one founder', w: 7")]
        go(sid="s01", notes="Make the plate larger.")
        third = calls[0][-1]["text"]
        assert "THE PROGRAM AS IT IS NOW (A blue tower" in third and "THE USER'S NOTES: Make the plate larger." in third and "Write the program for this scene." not in third
        rec2 = fs.scenes_of(xv.open_project(p.dir).data)["s01"]
        assert "w: 7" in rec2["code"] and rec2["notes"] == ["Make the plate larger."] and abs(rec2["cost"] - 2 * r["cost"] / 1) < 0.2
        assert rec2["cost"] > rec["cost"]
        assert fs.remove_scene(p, "s01") and "s01" not in fs.scenes_of(xv.open_project(p.dir).data) and not fs.remove_scene(p, "s01")
        # 👀 The look pass (user, 2026-12-11: free scenes "MUCH more detailed with high fidelity and creativity"):
        # a new scene is shown to Claude as three stills and comes back richer; that one is saved.
        os.environ["SCRIPTCRAFT_FREE_LOOK"] = "1"
        calls.clear()
        richer = SIMPLE.replace("#3b6fd1", "#7a3bd1")
        replies[:] = [SIMPLE, richer]
        r = go(sid="s01")
        assert len(calls) == 2 and fs.scenes_of(xv.open_project(p.dir).data)["s01"]["code"] == richer
        look = calls[1]
        assert sum(1 for b in look if b.get("type") == "image") == 3 and "LOOK AT YOUR FILM" in look[-1]["text"]
        assert "THE PROGRAM AS IT IS NOW" in look[-1]["text"] and "Do not add colour, speed or more things" in look[-1]["text"]
        assert any("made richer after a look at its stills" in m for m in logs)
        # A richer program that does not play: the first one is kept, and nothing fails.
        calls.clear()
        replies[:] = [SIMPLE, "S.sky('day');\nS.nope(1);"]
        go(sid="s01")
        assert len(calls) == 2 and fs.scenes_of(xv.open_project(p.dir).data)["s01"]["code"] == SIMPLE
        assert any("the first one is kept" in m for m in logs)
        # A note on a scene that is there changes only what it asks: no look pass.
        calls.clear()
        replies[:] = [SIMPLE.replace("'one founder', w: 5", "'one founder', w: 6")]
        go(sid="s01", notes="A little larger.")
        assert len(calls) == 1
    finally:
        xv.claude_call, xv._context_blocks = keep
        os.environ["SCRIPTCRAFT_FREE_LOOK"] = "0"
    print("ok    the scene writer: one call when the program plays; a refused program goes back once with the reason; "
          "refused twice, nothing is saved; notes change a scene that is there")


def _blue(png: bytes, box=None) -> int:
    """How many of a still's (small) pixels are the tower's blue, in a part of the picture (0-1 fractions)."""
    im = _small(png)
    w, h = im.size
    x0, y0, x1, y1 = box or (0, 0, 1, 1)
    raw = im.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h))).tobytes()
    return sum(1 for i in range(0, len(raw), 3) if raw[i + 2] > 120 and raw[i + 2] > raw[i] + 50 and raw[i + 2] > raw[i + 1] + 30)


def check_in_the_video() -> None:
    """A free scene plays inside the video's own page: drawn into the page's picture in its slide's box, its
    slide's flat drawing hidden; in the stills, in a real render and in the preview page."""
    import subprocess
    import tempfile
    import threading
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_video_slides as tv
    if not xv.find_chrome():
        print("skip  a free scene in the video: no Chrome")
        return
    title = "Free scene page"
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="free-page-")) / "run" / "explainer" / xv.new_project_id(), title)
    comp = p.compile()
    s01, s02 = (next(m for m in comp["slides"] if m["id"] == i) for i in ("s01", "s02"))
    assert fs.playing(p, comp) == {} and fs.page_parts(p, comp) == {} and xv.free_parts(p, comp) == {}
    plain = xv.page_html(comp, mode="render", words=xv.load_words(p))
    assert "XVFree" not in plain.split("<script>window.__EXPLAINER")[0] and '"free": []' in plain, "no free scene: the page carries none of it"
    fs.save_scene(p, "s01", {"code": SIMPLE, "idea": "A blue tower.", "on": True, "made": 1.0})
    parts = fs.page_parts(p, comp)
    assert parts["free"] == [{"id": "s01", "t0": s01["t0"], "t1": s01["t1"]}], parts["free"]
    assert parts["scripts"].count('XVFree.register("s01"') == 1 and "XVFree.setData({" in parts["scripts"] and "window.XVFree = {" in parts["scripts"]
    html = xv.page_html(comp, mode="render", words=xv.load_words(p), free=parts)
    assert '"free": [{"id": "s01"' in html and "#slides section#s01 { opacity: 0 !important; }" in html
    assert html.index("window.XVFree = {") < html.index("XVFree.register(\"s01\"") < html.rindex("window.__seek"), "the kit, the program, then the page's own script"
    assert "THREE={}" in html or "THREE = {}" in html or ".THREE={})" in html, "a look without a 3D world gets three.js from the free scenes"
    # In the page: the tower on s01, the plain slide on s02.
    page = xv.write_page(p, comp, "render", "free.html")
    assert "XVFree.register(\"s01\"" in page.read_text(encoding="utf-8")
    t_free, t_flat = s01["t0"] + 2.5, s02["t0"] + 2.0
    a, b = xv.render_stills(page, [t_free, t_flat], 0.25)
    assert _blue(a) > 60 and _blue(b) == 0, (_blue(a), _blue(b))
    # Beside a presenter (the arrangement gives the scene the other half): only that half is the scene.
    half = {**comp, "spots": {**(comp.get("spots") or {}), "boxes3d": {"s01": [960, 0, 960, 1080]}}}
    hp = fs.page_parts(p, half)
    assert hp["free"][0]["box"] == [960, 0, 960, 1080]
    hpage = p.dir / "pages" / "free_half.html"
    hpage.write_text(xv.page_html(half, mode="render", words=xv.load_words(p), free=hp), encoding="utf-8")
    c = xv.render_stills(hpage, [t_free], 0.25)[0]
    assert _blue(c, (0.5, 0, 1, 1)) > 20 and _blue(c, (0, 0, 0.48, 1)) == 0, (_blue(c, (0.5, 0, 1, 1)), _blue(c, (0, 0, 0.48, 1)))
    # A real render (the chunk workers draw it too).
    tv.tone(p.dir / "narration.wav", 440, float(p.data["audio_seconds"]))
    rec = xv.render(p, "sample", threading.Event(), lambda *a, **k: None, lambda *a, **k: None, start=0.0, seconds=6.0)["render"]["files"][0]
    frame = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t_free:.2f}", "-i", str(p.dir / rec["path"]), "-frames:v", "1",
                            "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True, check=True).stdout
    assert _blue(frame) > 60, _blue(frame)
    # The preview page carries it; turned off (another scene type picked) it plays no more, its program kept.
    import web_gui
    run = p.dir.parent.parent
    keep = web_gui._get_run_output_dir
    web_gui._get_run_output_dir = lambda script_title, create=True: run
    try:
        client = web_gui.app.test_client()
        live = client.get(f"/api/explainer/{p.id}/preview", query_string={"title": title}).get_data(as_text=True)
        assert "XVFree.register(\"s01\"" in live and '"free": [{"id": "s01"' in live
        assert fs.set_on(p, "s01", False) and fs.playing(p, p.compile()) == {} and "s01" in fs.scenes_of(p.data)
        off = client.get(f"/api/explainer/{p.id}/preview", query_string={"title": title}).get_data(as_text=True)
        assert "XVFree.register(" not in off and '"free": []' in off
        assert fs.set_on(p, "s01", True) and "s01" in fs.playing(p, p.compile()) and not fs.set_on(p, "s99", True)
    finally:
        web_gui._get_run_output_dir = keep
    # A hidden slide's free scene is not in the page either.
    xv.set_slides_hidden(p, ["s01"])
    assert fs.page_parts(p, xv.visible_compiled(p.compile(), xv.hidden_slides_of(p.data))) == {}
    xv.set_slides_hidden(p, ["s01"], False)
    for app in APPS:
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        for needle in ("(CFG.free || []).forEach(function (f) { if (f && f.id) (f.slides || [f.id]).forEach(function (id) { SCENE3D[id] = 1; }); });", "function drawFree(t, k) {",
                       "XVBoard.paint(ctx, canvas, t);\n            drawFree(t, k);\n            punchUnder(underNow);\n            punchHoles(holes, frame);",
                       "drawFree(t, k);\n        punchUnder(underNow);\n        punchHoles(holes, frame);\n    }"):
            assert needle in js, (app, needle)
    for name in ("explainer_video.py", "web_gui.py", "static/explainer/runtime.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    a free scene plays in the video: in the page's own picture (its slide's flat drawing hidden), in its box "
          "beside a presenter, in a real render and in the preview page; turned off or hidden it is left out")


def check_controls() -> None:
    """The route, the Scene type menu's choice and Revise by notes (Claude is a stand-in)."""
    import json
    import tempfile
    import time
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_video_slides as tv
    if not xv.find_chrome():
        print("skip  the free scene's controls: no Chrome")
        return
    os.environ.setdefault("SCRIPTCRAFT_SETTINGS_FILE", str(Path(tempfile.mkdtemp(prefix="free-settings-")) / "settings.json"))
    import web_gui
    import explainer_scenes3d as s3d
    title = "Free scene route"
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="free-route-")) / "run" / "explainer" / xv.new_project_id(), title)
    clip = tv.add_clip(p, seconds=2.0, cid="yc_fr")
    vid = xv.insert_add(p, "s01", clip["id"], known={"s01", "s02"})["id"]
    run = p.dir.parent.parent
    c = web_gui.app.test_client()
    calls = []
    keep = (web_gui._get_run_output_dir, web_gui._get_anthropic_client, xv.claude_call, xv._context_blocks)

    def fake(client, blocks, **k):
        calls.append(blocks)
        code = SIMPLE if len(calls) == 1 else SIMPLE.replace("'one founder', w: 5", "'one founder', w: 7")
        return {"text": json.dumps({"idea": f"A blue tower, take {len(calls)}.", "code": code}),
                "usage": {"input_tokens": 1000, "output_tokens": 2000}, "stop_reason": "end_turn"}

    def post(path="free-scene", **body):
        r = c.post(f"/api/explainer/{p.id}/{path}", json={"title": title, **body})
        return r.status_code, r.get_json()

    def wait() -> dict:
        for _ in range(1200):
            if not xv.job_running(p.id):
                return xv.job_status(p.id)
            time.sleep(0.05)
        raise AssertionError("job did not finish")

    def preview() -> str:
        return c.get(f"/api/explainer/{p.id}/preview", query_string={"title": title}).get_data(as_text=True)
    try:
        web_gui._get_run_output_dir = lambda script_title, create=True: run
        web_gui._get_anthropic_client = lambda timeout=None: object()
        xv.claude_call = fake
        xv._context_blocks = lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
        code, d = post(slide="s01", action="make")
        assert code == 200 and d["success"], d
        j = wait()
        assert j["status"] == "done" and j["result"]["changed"] == ["s01"] and "Free scene on s01: A blue tower, take 1." in j["message"], j
        st = c.get(f"/api/explainer/{p.id}", query_string={"title": title}).get_json()
        fr = st["free_scenes"]["s01"]
        assert fr["idea"] == "A blue tower, take 1." and fr["on"] is True and fr["cost"] > 0 and "code" not in fr, fr
        assert 'XVFree.register("s01"' in preview()
        # Off and on again: no Claude call, the program is kept.
        code, d = post(slide="s01", action="off")
        assert code == 200 and d["free_scenes"]["s01"]["on"] is False and 'XVFree.register("s01"' not in preview()
        code, d = post(slide="s01", action="on")
        assert code == 200 and d["free_scenes"]["s01"]["on"] is True and len(calls) == 1 and 'XVFree.register("s01"' in preview()
        # ✏️ Revise with Claude on it: the notes change its program (Claude sees its stills), no new version of the slides.
        version = xv.open_project(p.dir).data["current"]
        code, d = post("revise", scope="slides", slides=["s01"], feedback="Make the plate larger.", see=True)
        assert code == 200 and d["success"], d
        j = wait()
        assert j["status"] == "done" and j["result"]["changed"] == ["s01"] and "take 2" in j["message"], j
        text = calls[1][-1]["text"]
        assert "THE USER'S NOTES: Make the plate larger." in text and "THE PROGRAM AS IT IS NOW (A blue tower, take 1.)" in text
        assert [b["type"] for b in calls[1]].count("image") == 3, [b["type"] for b in calls[1]]
        assert xv.open_project(p.dir).data["current"] == version and "w: 7" in fs.scenes_of(xv.open_project(p.dir).data)["s01"]["code"]
        # What cannot have one, said at once (no Claude call).
        n = len(calls)
        code, d = post(slide=vid, action="make")
        assert code == 400 and "plays a video of its own" in d["error"], d
        code, d = post(slide="s77", action="make")
        assert code == 400 and "not in this version" in d["error"], d
        code, d = post(slide="s02", action="on")
        assert code == 400 and "no free scene yet" in d["error"] and len(calls) == n, d
        # In a 3D look the slide leaves the 3D world when its free scene plays.
        q = xv.open_project(p.dir)
        q.data["film_look"] = "model-world"
        q.save()
        code, d = post(slide="s02", action="make")
        assert code == 200, d
        assert wait()["status"] == "done" and s3d.picks_of(xv.open_project(p.dir)).get("s02") == "slide"
        code, d = post(slide="s02", action="remove")
        assert code == 200 and "s02" not in d["free_scenes"]
    finally:
        (web_gui._get_run_output_dir, web_gui._get_anthropic_client, xv.claude_call, xv._context_blocks) = keep
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("cur = fr && fr.on ? 'free' : pick === 'scene' ? 'scene' : pick === 'slide' ? flat : 'auto';",
                       ".concat([['free', 'Free 3D scene' + (fr ? (fr.on ? '' : ' (made, off)') : ' (Claude writes it)')]]);",
                       "if (fr) return _xvFreePost({ slide: id, action: 'on' }", "if (was === 'free' && fr) await _xvFreePost({ slide: id, action: 'off' });",
                       "async function xvFreeMake(id, again)", "function _xvFreeLine(m, running)", "+ ctlRow(m) + cueLine(m) + _xvFreeLine(m, running)",
                       "s.free_scenes,", "_xvPost(_xvApi('/free-scene'), Object.assign({ title: _xv.title }, body))"):
            assert needle in html, (app, needle)
    for name in ("web_gui.py", "templates/index.html", "explainer_freescene.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the controls: Scene type → Free 3D scene writes it as a job; off and on cost nothing; Revise changes it by "
          "notes with its stills; a video slide and a slide that is not there say why; in a 3D look it leaves the 3D world")


def check_pictures() -> None:
    """A capture the user put on the slide (🗞️ Articles) shows on a screen inside the scene, from the first frame."""
    import base64
    import tempfile
    from PIL import Image
    if not xv.find_chrome():
        print("skip  a picture on a screen in a scene: no Chrome")
        return
    buf = io.BytesIO()
    Image.new("RGB", (800, 450), (20, 200, 60)).save(buf, "PNG")         # a plain green "capture"
    data = {**DATA, "images": {"a1": {"src": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), "w": 800, "h": 450}}}
    code = ("S.sky('day'); S.ground();\nS.screen('a1', { w: 12, at: [0, 1, 0] });\nS.screen('nope', { w: 3, at: [10, 1, 0] });\n"
            "S.shot({ t: 0, pos: [0, 5, 20], look: [0, 4, 0] });")
    res = fs.check_scene(code, data, sid="s57", at=(0.02, 0.9))
    assert res["ok"], {k: v for k, v in res.items() if k != "stills"}
    def green(png):
        raw = _small(png).tobytes()
        return sum(1 for i in range(0, len(raw), 3) if raw[i + 1] > 150 and raw[i] < 90 and raw[i + 2] < 120)
    assert green(res["stills"][0]) > 400 and green(res["stills"][1]) > 400, (green(res["stills"][0]), green(res["stills"][1]))
    # From a project: the article on the slide is offered to the scene, no wider than the page needs.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_video_slides as tv
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="free-pic-")) / "run" / "explainer" / xv.new_project_id())
    (p.dir / "articles").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (2400, 1200), (20, 200, 60)).save(p.dir / "articles" / "post.png")
    import explainer_articles as xa
    keep = xa._items
    xa._items = lambda project: [{"id": "a7", "file": "post.png", "name": "The post", "slide": "s01"},
                                 {"id": "a8", "file": "post.png", "name": "Elsewhere", "slide": "s02"}]
    try:
        pics = fs.scene_pictures(p, "s01")
        assert [(x["key"], x["name"], x["w"], x["h"]) for x in pics] == [("a7", "The post", 1600, 800)] and pics[0]["src"].startswith("data:image/jpeg;base64,")
        req = fs.scene_request(p, p.compile(), "s01")
        assert list(req["data"]["images"]) == ["a7"] and "'a7': The post (1600x800)" in fs.task_text(req)
    finally:
        xa._items = keep
    print("ok    a capture on the slide shows on a screen inside its scene from the first frame; a key it does not have is a plain panel")


def check_files() -> None:
    for name in ("explainer_freescene.py", "static/explainer/freescene.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    js = (ROOT / APPS[0] / "static" / "explainer" / "freescene.js").read_text(encoding="utf-8")
    for needle in ("window.XVFree = {", "M.random = rand;", "REG[id].call(null, kit.S, T, safeMath(kit.S.rand))",
                   "convertSRGBToLinear", "S.rows = function (mesh, opts)", "S.plate = function (opts)", "S.screen = function (key, opts)",
                   "S.shot = function ()", "S.at = function (phrase, fallback)"):
        assert needle in js, needle
    print("ok    both app folders carry the kit and the check")


def main() -> None:
    check_lint()
    check_run()
    check_refused()
    check_writer()
    check_in_the_video()
    check_controls()
    check_pictures()
    check_files()
    print("PASS  free 3D scenes: the kit and the locked check")


if __name__ == "__main__":
    main()
