"""A quote is shown whole (user, 2026-12-05, of a quote slide that stopped at "... model weights and the qu":
"the quotes are cutting off").

Two causes:
1. A value the user confirms in "Needs you" was saved cut to 200 characters. A quote read word for word is a
   value too, and a 40-word quote is longer than that. Values keep 1000 characters now, and a value the old
   limit cut is the slide's own words again when the video is compiled (nothing has to be confirmed again).
2. The quote card has one size. A long quote with a two-line source was taller than the card, so its ends were
   cut off at the card's edges. The words get a little smaller until everything fits.

No network and no model. Chrome lays out one page when it is installed.

    python3 scriptcraft-app-v3/tests/test_quote_whole.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
sys.path.insert(0, str(ROOT / APPS[0]))

import explainer_video as xv     # noqa: E402

QUOTE = ("We therefore delayed the pretraining of our next model by at least six weeks, from November to January, primarily in "
         "order to give us time to improve the security guarding its model weights and the quality of its alignment.")
SOURCE = "— Dario Amodei, We Must Pace the Frontier, Part 2, November 2026"


def quote_section(sid: str, quote: str, cls: str = "long", ph: str = "delay_quote") -> str:
    return (f'<section id="{sid}" data-at="He wrote this about Anthropic" data-kind="slide">\n  <div class="quote-split">'
            f'<div class="qs-media"><div class="photo-spot"></div></div><figure class="qs-quote">'
            f'<blockquote class="{cls}" data-at="We therefore delayed"><span data-ph="{ph}">{quote}</span></blockquote>'
            f"<figcaption>{SOURCE}</figcaption></figure></div>\n</section>")


def check_values() -> None:
    assert xv.VALUE_MAX == 1000 and xv.VALUE_OLD_MAX == 200 and len(QUOTE) > 200
    raw = quote_section("s51", QUOTE)
    cut = QUOTE[:200]
    assert cut.endswith("and the qu"), cut[-12:]
    healed = xv.uncut_values(raw, {"delay_quote": {"status": "confirmed", "value": cut}})
    assert healed["delay_quote"] == {"status": "confirmed", "value": QUOTE}, healed
    # Only what the old limit cut: a value the user typed, a value that is not the slide's own start, a short one
    # and a slide whose own words are no longer are left as they are.
    for vals in ({"delay_quote": {"status": "edited", "value": cut}},
                 {"delay_quote": {"status": "confirmed", "value": ("x" * 190 + cut)[:200]}},
                 {"delay_quote": {"status": "confirmed", "value": "At least six weeks"}},
                 {"other_key": {"status": "confirmed", "value": cut}}):
        assert xv.uncut_values(raw, vals) == vals, vals
    assert xv.uncut_values(quote_section("s51", cut), {"delay_quote": {"status": "confirmed", "value": cut}})["delay_quote"]["value"] == cut
    assert xv.uncut_values(raw, None) == {} and xv.uncut_values("", {"a": {"status": "confirmed", "value": "1"}}) == {"a": {"status": "confirmed", "value": "1"}}
    # The compiled slide reads the whole quote, with the saved value still the cut one.
    words, t = [], 0.0
    for w in ("He wrote this about Anthropic . " + QUOTE).split():
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.3, 3)})
        t += 0.36
    comp = xv.compile_composition(raw, xv.Timeline(words, t + 1.0), duration=t + 1.0, plan={"slides": [], "sections": []},
                                  logos={}, values={"delay_quote": {"status": "confirmed", "value": cut}}, logo_choices={})
    assert "the quality of its alignment.</span>" in comp["html"] and "and the qu</span>" not in comp["html"], comp["html"][-600:]
    for app in APPS:
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert 'str(v.get("value") or "").strip()[:_xv.VALUE_MAX]' in gui, app
        assert '"value": str(v.get("value") or "").strip()[:200]}' not in gui, app
    print(f"ok    a confirmed quote of {len(QUOTE)} characters is saved whole; one the old 200-character limit cut is whole again when the video is compiled")


def check_fit() -> None:
    chrome = xv.find_chrome()
    if not chrome:
        print("skip  the long quote on a real page: no Chrome")
        return
    long45 = " ".join((QUOTE + " This sentence makes it longer than the first one was.").split()[:45])

    def sec(sid, t0, t1, quote, cls):
        inner = quote_section(sid, quote, cls)
        inner = inner[inner.index(">") + 1:inner.rindex("</section>")]
        return (f'<section class="slide kind-slide" id="{sid}" data-kind="slide" data-t0="{t0}" data-t1="{t1}" data-sidx="0" '
                f'data-slabel="" data-hud="off" data-transition="cut" data-tracker="">{inner}</section>')
    slides = [{"id": "s1", "t0": 0, "t1": 4, "kind": "slide"}, {"id": "s2", "t0": 4, "t1": 8, "kind": "slide"},
              {"id": "s3", "t0": 8, "t1": 12, "kind": "slide"}]
    comp = {"html": sec("s1", 0, 4, QUOTE, "long") + sec("s2", 4, 8, long45, "long") + sec("s3", 8, 12, "Slow down. Then go on.", ""),
            "slides": slides, "duration": 12, "start": 0, "end": 12, "sections": [], "host_windows": [], "host_sections": []}
    page = Path(tempfile.mkdtemp(prefix="quote-fit-")) / "page.html"
    page.write_text(xv.page_html(comp, mode="render", visual={"style": "classic"}), encoding="utf-8")
    measure = """(function (id) {
        var f = document.querySelector('#' + id + ' .qs-quote'), q = f.querySelector('blockquote'), cs = getComputedStyle(f);
        var room = f.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom), need = 0;
        for (var i = 0; i < f.children.length; i++) { var m = getComputedStyle(f.children[i]); need += f.children[i].offsetHeight + parseFloat(m.marginTop) + parseFloat(m.marginBottom); }
        var card = f.getBoundingClientRect(), cap = f.querySelector('figcaption').getBoundingClientRect(), top = q.getBoundingClientRect();
        return JSON.stringify({ size: parseFloat(getComputedStyle(q).fontSize), room: room, need: need, text: q.textContent,
                                inside: top.top >= card.top - 1 && cap.bottom <= card.bottom + 1 });
    })"""

    async def go():
        async with xv._Chrome(*chrome) as ch:
            await ch.open(page, 1.0, transparent=False)
            out = []
            for sid, t in (("s1", 2.0), ("s2", 6.0), ("s3", 10.0)):
                await ch.frame(t)
                out.append(json.loads(await ch.evaluate(f"{measure}('{sid}')")))
            return out
    a, b, c = asyncio.run(go())
    for got, quote in ((a, QUOTE), (b, long45)):
        assert got["text"] == quote, "every word of the quote is on the slide"
        assert got["need"] <= got["room"] + 1.5 and got["inside"], ("the quote, its mark and its source fit the card", got)
        assert 30 <= got["size"] < 48, ("the words are a little smaller, never under 30 px", got["size"])
    assert b["size"] <= a["size"], "a longer quote is smaller"
    assert abs(c["size"] - 62) < 0.5 and c["need"] <= c["room"], ("a short quote keeps its size", c)
    for app in APPS:
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "function fitQuotes(s)" in js and "if (!s.quoteDone) fitQuotes(s);" in js, app
    print(f"ok    on the page a {len(QUOTE.split())}-word quote fits its card at {a['size']:.0f} px and a 45-word one at {b['size']:.0f} px, whole; a short quote keeps 62 px")


def main() -> None:
    check_values()
    check_fit()
    for name in ("explainer_video.py", "web_gui.py", "static/explainer/runtime.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("PASS  a quote is shown whole")


if __name__ == "__main__":
    main()
