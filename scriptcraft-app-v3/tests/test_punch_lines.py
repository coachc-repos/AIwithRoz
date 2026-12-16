"""⚡ Punch lines (user, 2026-12-15: "if there is not a visual being animated or drawn you can just have the
caption of the scripts being read in stylized words on the screen from time to time (at random). Not very often
but when there is a punchy dialog to read").

  - the app offers the narration's short punchy sentences (a question, an exclamation, a number, a flat strong
    word), whole and unchanged, each with its words' times; long, plain or cut-off sentences are not offered;
  - the page plays a line only where nothing on its slide comes in while it is spoken, never on a slide with a
    quote or a clip, and keeps the punchiest, far apart, a few in all;
  - in the page: the frame dims, the sentence stands in big capitals, each word comes on as it is said, a key
    word is marked; it is gone when the sentence is over;
  - the video's switch turns them off; the state and the toolbar carry it.

No network and no model. The page check needs Chrome.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_punch_lines.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))      # (no intro or end clip of the real channel)
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_punchline as pl   # noqa: E402
import explainer_video as xv       # noqa: E402

TEXT = ("Nobody in our family writes code. The site still works every single day. "                       # s01
        "So we asked the agent to build the whole thing from a plain description of our two kids, "      # s02 (long)
        "and it did. It never ships a broken page. "                                                   # s02: busy when said
        "Here is the plan for the rest of this year and the tools. Why does that matter?")              # s03
RAW = ('<section id="s01" data-at="Nobody in our family" data-kind="slide"><h1 class="h1">No coders</h1></section>\n'
       '<section id="s02" data-at="So we asked the" data-kind="slide"><h1 class="h1">The agent</h1>'
       '<div class="card" data-anim="rise" data-at="It never ships a">Tested</div></section>\n'
       '<section id="s03" data-at="Here is the plan" data-kind="slide"><h1 class="h1">The plan</h1></section>')


def make_project(prefix: str, title: str, raw: str = ""):
    words, t = [], 0.0
    for w in TEXT.split():
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.26, 3)})
        t += 0.34
    p = xv.open_project(Path(tempfile.mkdtemp(prefix=prefix)) / "run" / "explainer" / xv.new_project_id())
    p.write("words.json", json.dumps(words))
    p.data.update(title=title, audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(raw or RAW), "build", "first")
    return p


def check_scoring() -> None:
    def sent(text):
        return [[w, i * 0.3] for i, w in enumerate(text.split())]
    assert pl.score(sent("Why does that matter?")) >= pl.MIN_SCORE
    assert pl.score(sent("It never ships a broken page.")) >= pl.MIN_SCORE
    assert pl.score(sent("We saved forty dollars a month.")) >= pl.MIN_SCORE
    assert pl.score(sent("Here is the plan for the rest of this year and the tools.")) == 0, "too long to read at a glance"
    assert pl.score(sent("Then we moved on.")) < pl.MIN_SCORE, "plain"
    assert pl.score(sent("It never ships a broken page,")) == 0 and pl.score(sent("never ever")) == 0, "not a whole sentence, or too short"
    parts = pl.sentences([["One.", 0], ["Two", 1], ["three!", 2], ["Four", 3]])
    assert [[w for w, _ in s] for s in parts] == [["One."], ["Two", "three!"], ["Four"]]
    lines = [{"t0": 10, "score": 3}, {"t0": 20, "score": 5}, {"t0": 70, "score": 4}, {"t0": 75, "score": 3}, {"t0": 130, "score": 3}]
    assert [c["t0"] for c in pl.pick(lines, 2, 38)] == [20, 70], "the punchiest, far apart, few"
    assert [c["t0"] for c in pl.pick(lines, 8, 38)] == [20, 70, 130]
    assert pl.limits({"duration": 30}) == {"most": 1, "gap": pl.MIN_GAP} and pl.limits({"duration": 6000})["most"] == pl.MOST
    print("ok    punchy: a question, a number, a flat strong word, short and whole; long, plain and cut-off sentences are not; few and far apart")


def check_video_and_page() -> None:
    p = make_project("punch-", "Punch lines")
    comp = p.compile()
    lines = xv.punch_lines(p, comp)
    texts = [" ".join(w for w, _ in ln["words"]) for ln in lines]
    assert "Why does that matter?" in texts, texts
    assert not any("plan for the rest" in x or "asked the agent" in x for x in texts), "a long sentence is not offered"
    assert set(texts) <= {"Nobody in our family writes code.", "The site still works every single day.",
                          "It never ships a broken page.", "Why does that matter?"}, texts
    for ln in lines:
        slide = next(m for m in comp["slides"] if m["id"] == ln["slide"])
        assert slide["t0"] <= ln["t0"] < ln["t1"] <= slide["t1"] and ln["words"][0][1] == ln["t0"], "whole on its own slide, on the video's clock"
    html = xv.page_html(comp, mode="render", words=xv.load_words(p), punch=lines)
    assert '"punch_lines": [{"slide": "' in html and '"punch_limits": {"most": 1, "gap": 38.0}' in html
    assert '"punch_lines": []' in xv.page_html(comp, mode="render", words=xv.load_words(p))
    # A slide that plays a quote with its speaker, or a simulated demo, shows none of its own lines.
    cut = xv.page_html(comp, mode="render", words=xv.load_words(p), punch=lines,
                       cutouts={ln["slide"]: {"src": "data:,", "w": 1, "h": 1, "words": []} for ln in lines})
    assert '"punch_lines": []' in cut
    if xv.find_chrome():
        page = xv.write_page(p, comp, "render", "punch.html")

        async def go():
            async with xv._Chrome(*xv.find_chrome()) as ch:
                await ch.open(page, 0.5)
                await ch.evaluate("window.__CFG_LIMITS = 1")
                plays = json.loads(await ch.evaluate("JSON.stringify(window.__xvPunch())"))
                one = plays[0]
                probe = ("(function(){var e=document.getElementById('xv-punch');return JSON.stringify({show:getComputedStyle(e).display,o:+e.style.opacity,"
                         "words:Array.from(e.querySelectorAll('.pw')).map(function(w){return [w.textContent,+w.style.opacity,w.classList.contains('key')];}),"
                         "upper:getComputedStyle(e.querySelector('.pl-line')).textTransform})})()")
                out = []
                for t in (one["t0"] - 1.0, one["t0"] + 0.5, one["t1"] - 0.4, one["t1"] + 0.6):
                    await ch.evaluate(f"window.__seek({t:.3f})")
                    out.append(json.loads(await ch.evaluate(probe)))
                return plays, out
        plays, (before, early, late, after) = asyncio.run(go())
        assert len(plays) == 1, "a 30 second video shows one line"
        assert plays[0]["text"] == "Why does that matter?", plays
        # The same sentence on a slide where a card comes in while it is said: it does not play.
        busy = make_project("punch-busy-", "Punch lines busy", RAW.replace('<h1 class="h1">The plan</h1>',
                            '<h1 class="h1">The plan</h1><div class="card" data-anim="rise" data-at="Why does that matter">Why</div>'))
        bcomp = busy.compile()
        assert any(" ".join(w for w, _ in ln["words"]) == "Why does that matter?" for ln in xv.punch_lines(busy, bcomp))
        bpage = xv.write_page(busy, bcomp, "render", "punch.html")

        async def none():
            async with xv._Chrome(*xv.find_chrome()) as ch:
                await ch.open(bpage, 0.5)
                return json.loads(await ch.evaluate("JSON.stringify(window.__xvPunch())"))
        assert all(x["text"] != "Why does that matter?" for x in asyncio.run(none())), "not while a card comes in on that sentence"
        assert before["show"] == "none" and after["show"] == "none", "there only while its sentence is spoken"
        assert early["show"] == "block" and early["upper"] == "uppercase" and late["o"] == 1
        said = [w[0] for w in late["words"]]
        assert " ".join(said) == plays[0]["text"], "the narration's own words, whole"
        assert early["words"][0][1] == 1 and early["words"][-1][1] < 0.3 and all(w[1] == 1 for w in late["words"]), "each word on as it is said"
        assert any(w[2] for w in late["words"]), "a key word is marked"
        note = f"in the page: “{plays[0]['text']}” dims the frame, word by word, then leaves"
    else:
        note = "no Chrome: the page was not played"
    pl.set_on(p, False)
    assert xv.punch_lines(p, p.compile()) == [] and not pl.on(p.data)
    pl.set_on(p, True)
    assert len(xv.punch_lines(p, p.compile())) == len(lines)
    print(f"ok    the video offers its punchy sentences whole, on their own slides; {note}; the video's switch turns them off")


def check_switch_and_files() -> None:
    os.environ.setdefault("SCRIPTCRAFT_SETTINGS_FILE", str(Path(tempfile.mkdtemp(prefix="punch-settings-")) / "settings.json"))
    import web_gui
    title = "Punch lines route"
    p = make_project("punch-route-", title)
    run = p.dir.parent.parent
    c = web_gui.app.test_client()
    keep = web_gui._get_run_output_dir
    try:
        web_gui._get_run_output_dir = lambda script_title, create=True: run
        st = c.get(f"/api/explainer/{p.id}", query_string={"title": title}).get_json()
        assert st["punch_lines"] is True
        d = c.post(f"/api/explainer/{p.id}/transitions", json={"title": title, "punch_lines": False}).get_json()
        assert d["success"] and d["punch_lines"] is False
        assert '"punch_lines": []' in c.get(f"/api/explainer/{p.id}/preview", query_string={"title": title}).get_data(as_text=True)
        d = c.post(f"/api/explainer/{p.id}/transitions", json={"title": title, "punch_lines": True}).get_json()
        assert d["punch_lines"] is True
        assert '"punch_lines": [{"slide": "' in c.get(f"/api/explainer/{p.id}/preview", query_string={"title": title}).get_data(as_text=True)
    finally:
        web_gui._get_run_output_dir = keep
    import explainer_punch                                   # the 🔎 zoom punch keeps its own module
    assert hasattr(explainer_punch, "ZOOM") and hasattr(explainer_punch, "punches")
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ('id="xvPunchLines" checked onchange="xvPunchLinesToggle(this.checked)"> ⚡ Punch lines</label>',
                       "async function xvPunchLinesToggle(on)", "s.quote_cuts, s.punch_lines,"):
            assert needle in html, (app, needle)
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        a, b = js.index("    var PUNCH = [], punchEl = null"), js.index("    var PHOTO_FOCUS = 1.1")
        for banned in ("Math.random", "Date.now", "new Date", "setTimeout", "requestAnimationFrame"):
            assert banned not in js[a:b], banned
        assert "placePunch(t);" in js
    for name in ("explainer_punchline.py", "explainer_punch.py", "explainer_video.py", "web_gui.py", "templates/index.html",
                 "static/explainer/runtime.js", "static/explainer/design.css"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the ⚡ Punch lines switch is in the toolbar and the state; the zoom punch keeps its own module")


def main() -> None:
    check_scoring()
    check_video_and_page()
    check_switch_and_files()
    print("PASS  punch lines")


if __name__ == "__main__":
    main()
