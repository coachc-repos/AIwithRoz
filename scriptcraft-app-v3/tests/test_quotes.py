"""Quotes (user, 2026-11-29): scripts carry real quotes (Elon Musk and others),
and the explainer gives each a slide of its own: the speaker's clip, article or
photo in the left pane, the words large between big white quotation marks on
the right.

No network: Grok is a stand-in module; Chrome renders a quote slide.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_quotes.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402
import explainer_scenes3d as s3d  # noqa: E402
import explainer_styles as xs  # noqa: E402

QUOTE_RAW = ('<section id="s01" data-at="Here is what Elon" data-kind="slide"><div class="quote-split"><div class="qs-media">'
             '<div class="photo-spot"></div></div><figure class="qs-quote"><blockquote data-at="I think AI will">I think AI '
             'will be able to do any job a human can do within five years.</blockquote><figcaption>— Elon Musk, on the '
             'All-In podcast, November 2026</figcaption></figure></div></section>'
             '<section id="s02" data-at="and that is the" data-kind="slide"><h1 class="h1">The bet</h1></section>')
WORDS = ("Here is what Elon Musk said about jobs I think AI will be able to do any job a human can do within five "
         "years and that is the bet").split()


def check_rules() -> None:
    assert "- Quote slide: when the narration quotes a named person word for word" in xv.SYSTEM_PROMPT
    assert '<div class="quote-split"><div class="qs-media"><div class="photo-spot"></div></div>' in xv.SYSTEM_PROMPT
    assert "[QUOTE / RESOLVE]" in xv.SYSTEM_PROMPT and "never reword" in xv.SYSTEM_PROMPT
    css = (ROOT / APPS[0] / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
    for needle in (".quote-split .qs-media { position: absolute; left: 56px; top: 292px; width: 884px; height: 496px; }",
                   'content: "\\201C"', 'content: "\\201D"', "background: #000000 linear-gradient"):
        assert needle in css, needle
    assert xv.clip_panes()["left"] == [56, 292, 884, 496], "the photo spot matches the left clip pane"
    # Board looks keep the card black and the words white.
    for look in ("whiteboard", "chalkboard", "sketchnote", "marker"):
        skinned = xs.skin_markup(css, look)
        assert "background: #000000 linear-gradient(160deg, rgba(255, 255, 255, 0.08)" in skinned, look
        assert "color: #ffffff; }" in skinned or "color: #ffffff;" in skinned
    print("ok    the slide rule, the planner's QUOTE slides, and a black card with white marks in every look")


def check_page_and_3d() -> None:
    work = Path(tempfile.mkdtemp(prefix="xv-quote-"))
    words, t = [], 0.0
    for w in WORDS:
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3
    p = xv.open_project(work / "proj")
    p.write("words.json", json.dumps(words))
    p.data.update(title="Quote test", audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(QUOTE_RAW), "build", "first")
    # In a 3D look a quote slide stays a slide on Auto; the user can still pick 3D scene.
    assert "s01" in s3d.choosable(p) and "s01" not in s3d.scene_kinds(p) and "s02" in s3d.scene_kinds(p)
    comp = p.compile()
    html = xv.page_html(comp, mode="render", film_look="waves", words=xv.load_words(p))
    page = work / "q.html"
    page.write_text(html, encoding="utf-8")
    if not xv.find_chrome():
        print("skip  quote slide render: no Chrome")
        return

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 0.5)
            await ch.frame(5.5)
            return json.loads(await ch.evaluate("""JSON.stringify((() => {
                const box = s => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; };
                const st = document.querySelector('#stage').getBoundingClientRect();
                const bq = getComputedStyle(document.querySelector('.quote-split blockquote'), '::before');
                return {stage: [st.width, st.height], media: box('.qs-media'), quote: box('.qs-quote'),
                        mark: bq.content, markColor: bq.color, text: getComputedStyle(document.querySelector('.quote-split blockquote')).color};
            })())"""))
    r = asyncio.run(go())
    k = r["stage"][0] / 1920
    media = [round(v / k) for v in r["media"]]
    quote = [round(v / k) for v in r["quote"]]
    assert all(abs(a - b) <= 2 for a, b in zip(media, [56, 292, 884, 496])), media
    assert quote[0] >= 975 and quote[0] + quote[2] <= 1870, quote
    assert r["mark"] == '"“"' and r["markColor"] == "rgb(255, 255, 255)" and r["text"] == "rgb(255, 255, 255)", r
    print("ok    a quote slide renders the left pane where a left clip goes and the words on a card on the right")


def check_script_quotes() -> None:
    import linedrive_azure.agents.pro_script_writer as pw
    reply = json.dumps([
        {"speaker": "Elon Musk", "quote": "AI will be smarter than any single human by next year.",
         "where": "post on X", "date": "2026-11-20", "url": "https://x.com/elonmusk/status/1"},
        {"speaker": "Sam Altman", "quote": "“We are past the event horizon.”", "where": "blog",
         "date": "2026-10-01", "url": "https://blog.samaltman.com/x"},
        {"speaker": "", "quote": "no speaker, dropped", "url": "https://x.com/a"},
        {"speaker": "Someone", "quote": "No link here so it is dropped", "url": ""},
        {"speaker": "Dario Amodei", "quote": "short", "url": "https://x.com/b"},
    ])
    seen = {}

    class Chat:
        def __init__(self, **kw):
            seen.update(kw)
            self.msgs = []

        def append(self, m):
            self.msgs.append(m)

        def sample(self):
            seen["ask"] = self.msgs[-1]
            return types.SimpleNamespace(content="Here you go:\n" + reply)

    fake = types.ModuleType("xai_sdk")
    fake.Client = lambda api_key: types.SimpleNamespace(chat=types.SimpleNamespace(create=lambda **kw: Chat(**kw)))
    chat_mod = types.ModuleType("xai_sdk.chat")
    chat_mod.system = lambda t: ("system", t)
    chat_mod.user = lambda t: ("user", t)
    tools_mod = types.ModuleType("xai_sdk.tools")
    tools_mod.web_search = lambda: "web"
    tools_mod.x_search = lambda from_date=None: ("x", from_date)
    saved = {k: sys.modules.get(k) for k in ("xai_sdk", "xai_sdk.chat", "xai_sdk.tools")}
    env = {k: os.environ.get(k) for k in ("XAI_API_KEY", "GROK_API_KEY", "SCRIPTCRAFT_PRO_QUOTES")}
    sys.modules.update({"xai_sdk": fake, "xai_sdk.chat": chat_mod, "xai_sdk.tools": tools_mod})
    try:
        os.environ["XAI_API_KEY"] = "xai-test-key-0000"
        os.environ.pop("SCRIPTCRAFT_PRO_QUOTES", None)
        got = pw.find_real_quotes("Can AI Benchmarks Predict Your Real Life?", "Scores vs real use.")
        assert [q["speaker"] for q in got] == ["Elon Musk", "Sam Altman"], got
        assert got[1]["quote"] == "We are past the event horizon." and got[0]["url"].startswith("https://x.com/")
        assert seen["tools"][0] == "web" and seen["tools"][1][0] == "x" and seen["max_turns"] == 5
        assert "Elon Musk" in seen["ask"][1] and "word for word" in seen["ask"][1]
        os.environ["SCRIPTCRAFT_PRO_QUOTES"] = "0"
        assert pw.find_real_quotes("t") == []
        os.environ.pop("SCRIPTCRAFT_PRO_QUOTES")
        os.environ.pop("XAI_API_KEY")
        os.environ.pop("GROK_API_KEY", None)
        assert pw.find_real_quotes("t") == [], "no key: no search"
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        for k, v in env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    msg = pw.build_pro_user_message("T", "B", got)
    assert "REAL QUOTES" in msg and "[QUOTE / RESOLVE]" in msg and '1. Elon Musk — "AI will be smarter' in msg
    assert msg.index("REAL QUOTES") < msg.index("GOLDEN REFERENCE") if "GOLDEN REFERENCE" in msg else True
    assert "REAL QUOTES" not in pw.build_pro_user_message("T", "B")
    import inspect
    import linedrive_azure.agents.enhanced_autogen_system as eas
    src = inspect.getsource(eas)
    assert "_quotes = find_real_quotes(script_topic, topic_description)" in src
    assert src.count("title=script_topic, brief=topic_description, quotes=_quotes,") == 2, "both Pro writers get the quotes"
    for app in APPS:
        for rel in ("linedrive_azure/agents/pro_script_writer.py", "static/explainer/design.css", "explainer_video.py"):
            assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / app / rel).read_bytes(), (app, rel)
    print("ok    Grok finds sourced quotes (unsourced ones dropped); the writer gets them with [QUOTE / RESOLVE] notes")


if __name__ == "__main__":
    check_rules()
    check_page_and_3d()
    check_script_quotes()
    print("PASS  quotes: in the script, and a slide of their own in the explainer")
