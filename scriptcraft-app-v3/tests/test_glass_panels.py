"""🪟 Glass panels (user, 2026-12-10: "a more semi transparent (glassy) look to graphics on slides and even
2D scenes especially over broll videos"). Cards, chips, labels and a slide's own boxes that use the panel
colour are see-through and frosted, in the preview and the render; on unless the project turns it off.

    python scriptcraft-app-v3/tests/test_glass_panels.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

RAW = ('<section id="s01" data-at="Elon Musk said one" data-kind="slide">'
       '<style>.rb{background:var(--panel); width:600px; height:100px}</style>'
       '<h1 class="h1" id="bare">The claim</h1>'
       '<div class="card" id="c1" data-anim="left"><span class="chip" id="in">Inside</span><div class="body">Words</div></div>'
       '<span class="chip" id="c2" data-anim="pop">Alone</span>'
       '<div class="rb" id="c3">Own box</div>'
       '<div class="card gold-edge" id="c4">Gold</div>'
       '</section>\n'
       '<section id="s02" data-at="founder could run a company" data-kind="scene">'
       '<div class="scene"><svg class="fill" viewBox="0 0 1920 1080"><rect width="1920" height="1080" fill="#0c1526"/></svg></div>'
       '<div class="lower-third" id="c5">On a 2D scene</div></section>\n')
JS = """JSON.stringify((function () {
    window.__seek && window.__seek(0.5);
    var q = function (id) { var e = document.getElementById(id), cs = getComputedStyle(e);
        return { glass: e.classList.contains('xv-glass'), bg: cs.backgroundColor,
                 blur: (cs.backdropFilter || cs.webkitBackdropFilter || ''), top: cs.borderTopColor }; };
    try { window.__xvBackdropFor && window.__xvBackdropFor(0.5); } catch (e) {}
    try { window.__xvSfx && window.__xvSfx(); } catch (e) {}
    return { body: document.body.classList.contains('glass'), on: window.__xvGlass(),
             c1: q('c1'), inn: q('in'), c2: q('c2'), c3: q('c3'), c4: q('c4'), c5: q('c5'), bare: q('bare') };
})())"""


async def look(page: Path) -> dict:
    async with xv._Chrome(*xv.find_chrome()) as ch:
        await ch.open(page, 0.25)
        return json.loads(await ch.evaluate(JS))


def alpha(rgba: str) -> float:
    parts = rgba[rgba.index("(") + 1:rgba.index(")")].split(",")
    return float(parts[3]) if len(parts) > 3 else 1.0


def main() -> None:
    assert xv.glass_on({}) and xv.glass_on(None) and xv.glass_on({"glass": True}) and not xv.glass_on({"glass": False})
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="xv-glass-")))
    p.add_version(xv.split_sections(RAW), "build", "checks")
    comp = p.compile()
    assert comp["glass"] is True
    got = asyncio.run(look(xv.write_page(p, comp, "render", "render.html")))
    assert got["body"] and got["on"], got
    # Every outermost panel is see-through and frosts what is behind it: the app's card and chip, the slide's
    # own box, a coloured card, a caption band on a 2D scene. A chip inside a card is see-through with no blur
    # of its own. A headline is not a panel.
    for k in ("c1", "c2", "c3", "c4", "c5"):
        assert got[k]["glass"] and 0.05 < alpha(got[k]["bg"]) < 0.7 and "blur(" in got[k]["blur"], (k, got[k])
    assert not got["inn"]["glass"] and alpha(got["inn"]["bg"]) < 0.7 and "blur(" not in got["inn"]["blur"], got["inn"]
    assert not got["bare"]["glass"] and alpha(got["bare"]["bg"]) == 0, got["bare"]
    assert got["c4"]["top"] != got["c1"]["top"], got["c4"]             # a coloured edge keeps its colour
    # Turned off: solid panels, as before.
    with p.lock:
        p.data["glass"] = False
    comp = p.compile()
    assert comp["glass"] is False
    off = asyncio.run(look(xv.write_page(p, comp, "render", "render.html")))
    assert not off["body"] and not off["on"] and not off["c1"]["glass"] and alpha(off["c1"]["bg"]) == 1.0, off
    assert "blur(" not in off["c1"]["blur"], off["c1"]
    for app in APPS:
        css = (ROOT / app / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
        assert "body.glass { --panel: rgba(" in css and "body.glass .xv-glass { -webkit-backdrop-filter: blur(18px)" in css, app
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        for needle in ("function glassMark(s) {", "if (a.classList.contains('xv-glass')) { backed = true; break; }",
                       "GLASS = CFG.glass !== false && lum < 0.4"):
            assert needle in js, (app, needle)
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert '"glass": _xv.glass_on(d),' in gui and 'if "glass" in data:' in gui, app
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ('id="xvGlass" checked onchange="xvGlassToggle(this.checked)"', "async function xvGlassToggle(on)",
                       "glassBox.checked = s.glass !== false;", "s.hidden, s.free_scenes, s.glass,"):
            assert needle in html, (app, needle)
    print("ok    glass panels: cards, chips, a slide's own boxes and a 2D scene's caption band are see-through and frosted; off = solid")


def test_3d_overlays_are_glass():
    """The caption plaque and the corner graphics over a 3D scene (user, 2026-12-11: "I want these
    overlay graphics glassy (semi - transparent)")."""
    from pathlib import Path as _P
    css = (_P(__file__).resolve().parents[1] / "explainer_styles.py").read_text(encoding="utf-8")
    rule = css[css.index("body.glass #s3d-cap, body.glass.look-model-world #s3d-cap, body.glass #s3d-gfx .gfx {"):]
    rule = rule[:rule.index("}")]
    assert "backdrop-filter: blur(" in rule
    # (2026-12-11: "looks washed out -- make this pop more but still semi-translucent": the scene behind is
    # darkened and kept in colour, the tint is deep but never solid)
    assert "brightness(0.62)" in rule and "saturate(1.9)" in rule and "rgba(6, 10, 22, 0.74)" in rule
    assert "rgba(17, 22, 32, 0.46)" not in rule


if __name__ == "__main__":
    main()
    test_3d_overlays_are_glass()
    print("PASS  the 3D caption and corner graphics are glass")
