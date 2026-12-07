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
    assert any("characters long" in g for g in fs.lint("S.sky('day');\n" + "var a = 1;\n" * 3000))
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
    fs.lint = lambda code: []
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
    assert fs.TRI_MAX == 400_000 and fs.FRAME_S_MAX == 4.0
    # A loop that never ends (written so the lint does not see it) is stopped by the clock.
    r = refused("S.sky('day');\nvar i = 0; while (i < 1) { i = i * 1; }", "did not finish drawing", timeout=12.0)
    assert r["stage"] == "run"
    print("ok    refused with the reason: the network, a text that does not parse, a program that throws (at once or half "
          "way), nothing on screen, too many triangles, a loop that never ends")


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
    check_files()
    print("PASS  free 3D scenes: the kit and the locked check")


if __name__ == "__main__":
    main()
