"""Thumbnails from the open script's title (user, 2026-12-02): "For thumbnail generation
I want to be able to generate thumbnails based on the title of the open script based on
styles I already have uploaded. I want 8 options to select from."

The styles are the channel's reference thumbnails (tools/media/thumbnail_refs). Each of
the 8 thumbnails is based on one chosen style (it leads the references; the host's
photos follow for her likeness), and the set covers the chosen styles before repeating.
No network, no model: Claude, Grok and the renders are stand-ins. The dialog runs in Chrome.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_thumbnails_from_title.py
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="thumbs-settings-")) / "settings.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(ROOT))
from tools.media import grok_thumbnail_generator as gtg  # noqa: E402

TITLE = "Which AI Benchmarks Matter for You? Explained in 5 Minutes"


def refs_dir() -> Path:
    from PIL import Image
    d = Path(tempfile.mkdtemp(prefix="thumb-refs-"))
    refs = [{"file": "big_gold.jpg", "layouts": ["big_number"], "host": True, "expression": "shocked", "description": "Giant gold number"},
            {"file": "headline.jpg", "layouts": ["headline_text"], "host": True, "expression": "worried", "description": "Huge white words"},
            {"file": "figure.jpg", "layouts": ["public_figure"], "host": False, "expression": "", "description": "A public figure lit blue"},
            {"file": "host_smile.jpg", "layouts": ["comparison"], "host": True, "expression": "smile", "description": "Host smiling"}]
    for r in refs:
        Image.new("RGB", (64, 36), (120, 30, 30)).save(d / r["file"])
    (d / "refs.json").write_text(json.dumps({"refs": refs}), encoding="utf-8")
    return d


def check_plan_and_refs() -> None:
    assert gtg._counts([None], 2, 8) == [8] and gtg._counts(["a", "b", "c"], 2, 8) == [3, 3, 2]
    assert gtg._counts(["a"], 2, 0) == [2]
    d = refs_dir()
    refs = gtg.load_references(d)
    chosen = [r for r in refs if r["file"] in ("big_gold.jpg", "headline.jpg", "figure.jpg")]
    # Claude gets the chosen styles and names one per concept.
    seen = {}

    class FakeAnthropic:
        def __init__(self, **kw):
            self.messages = SimpleNamespace(create=self.create)

        def create(self, **kw):
            seen["user"] = kw["messages"][0]["content"]
            concepts = [{"option_index": 1, "layout": "big_number", "text": "3", "style": "big_gold.jpg"},
                        {"option_index": 1, "layout": "headline_text", "text": "WHICH ONE?", "style": "nope.jpg"}]
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"concepts": concepts}))])
    import anthropic
    keep, key = anthropic.Anthropic, os.environ.get("ANTHROPIC_API_KEY")
    anthropic.Anthropic = FakeAnthropic
    os.environ["ANTHROPIC_API_KEY"] = "test"
    try:
        concepts = gtg.plan_concepts(TITLE, [None], 2, "script words", counts=[8], styles=chosen)
    finally:
        anthropic.Anthropic = keep
        if key is None:
            os.environ.pop("ANTHROPIC_API_KEY", None)
        else:
            os.environ["ANTHROPIC_API_KEY"] = key
    assert "Plan 8 thumbnail concepts in all (8 for hook 1)" in seen["user"] and "STYLES TO USE" in seen["user"]
    assert "- big_gold.jpg: Giant gold number (layouts: big_number)" in seen["user"] and "host_smile.jpg" not in seen["user"]
    styles = [c["style"] for c in concepts]
    assert len(concepts) == 8 and styles[0] == "big_gold.jpg", styles
    assert set(styles[:3]) == {"big_gold.jpg", "headline.jpg", "figure.jpg"}, ("every chosen style before a repeat", styles)
    assert set(styles) <= {"big_gold.jpg", "headline.jpg", "figure.jpg"}
    # The style leads the references; the host's photos follow (her likeness).
    picks = gtg.pick_references({"style": "figure.jpg", "expression": "smile", "layout": "public_figure"}, refs)
    assert picks[0]["file"] == "figure.jpg" and any(r["host"] for r in picks[1:]) and len(picks) <= gtg.MAX_REFERENCES
    prompt = gtg.build_render_prompt(gtg._clean_concept({"style": "figure.jpg", "layout": "public_figure"}, 1, ""))
    assert "exactly the look of the FIRST reference thumbnail" in prompt and "do not copy their objects" in prompt
    plain = gtg.build_render_prompt(gtg._clean_concept({"layout": "big_number"}, 1, "3"))
    assert "in exactly the visual style of the reference thumbnails" in plain, "no style picked: as before"
    # Without Claude: the built-in layouts, still spread across the styles.
    fb = gtg.assign_styles(gtg.fallback_concepts([None], 2, [8]), chosen)
    assert len(fb) == 8 and [c["style"] for c in fb[:3]] == ["big_gold.jpg", "headline.jpg", "figure.jpg"]
    print("ok    8 concepts from the title, each on one chosen style (every style before a repeat); the style leads "
          "the references and the host's photos follow; without Claude the built-in layouts spread the same way")


def check_run_and_route() -> None:
    d = refs_dir()
    out = Path(tempfile.mkdtemp(prefix="thumbs-out-"))
    gen = gtg.GrokThumbnailGenerator.__new__(gtg.GrokThumbnailGenerator)
    gen.model, gen.refs_dir, gen.refs, gen.output_dir = "fake", d, gtg.load_references(d), out
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (1280, 720), (10, 10, 10)).save(buf, "PNG")
    rendered = []
    gen.render = lambda prompt, refs: (rendered.append([r["file"] for r in refs]) or (buf.getvalue(), "fake"))
    keep = gtg.plan_concepts
    gtg.plan_concepts = lambda title, options, per_option, excerpt="", log=print, counts=None, styles=None: \
        gtg.assign_styles(gtg.fallback_concepts(options, per_option, counts), styles)
    try:
        res = gen.generate_all_thumbnails(TITLE, script_content="words", count=8,
                                          style_files=["big_gold.jpg", "headline.jpg"], progress_callback=lambda m: None)
    finally:
        gtg.plan_concepts = keep
    v = res["variations"]
    assert len(v) == 8 and {x["style"] for x in v} == {"big_gold.jpg", "headline.jpg"}, [x["style"] for x in v]
    assert all(r[0] == x["style"] for r, x in zip(sorted(rendered, key=lambda r: 0), v)) or all(r[0] in ("big_gold.jpg", "headline.jpg") for r in rendered)
    # The route: the open script's title and text, the count, the styles.
    import web_gui
    got = {}
    keep_w = web_gui._thumbnail_test_worker
    web_gui._thumbnail_test_worker = lambda *a: got.setdefault("args", a)
    try:
        r = web_gui.app.test_client().post("/generate-test-thumbnails", json={
            "topic": TITLE, "headlines": [], "engine": "grok", "count": 8,
            "styles": ["big_gold.jpg", "headline.jpg"], "script": "FINAL HOOK: words"})
        import time
        for _ in range(50):
            if "args" in got:
                break
            time.sleep(0.02)
    finally:
        web_gui._thumbnail_test_worker = keep_w
    assert r.get_json()["success"]
    sid, topic, heads, per, engine, count, styles, script = got["args"]
    assert topic == TITLE and heads == [] and count == 8 and styles == ["big_gold.jpg", "headline.jpg"] and script.startswith("FINAL HOOK")
    print("ok    a run makes 8 thumbnails across the chosen styles; the route takes the title, the script, 8 and the styles")


def check_dialog() -> None:
    import web_gui
    import explainer_video as xv
    if not xv.find_chrome():
        print("skip  dialog: no Chrome")
        return
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            for _ in range(200):
                if await ch.evaluate("document.readyState === 'complete' && typeof _promptThumbnailHooks === 'function'"):
                    break
                await asyncio.sleep(0.1)
            await ch.evaluate(f"window.__p = _promptThumbnailHooks({json.dumps(TITLE)}); true")
            for _ in range(60):
                if await ch.evaluate("document.querySelectorAll('.thumb-style').length > 0 || /No styles found/.test(document.getElementById('thumbStyleGrid').textContent)"):
                    break
                await asyncio.sleep(0.1)
            info = json.loads(await ch.evaluate("""JSON.stringify({title: document.getElementById('thumbHookTopic').value,
                n: document.querySelectorAll('.thumb-style').length, on: document.querySelectorAll('.thumb-style:checked').length,
                count: document.getElementById('thumbCount').value})"""))
            await ch.evaluate("""(() => { const boxes = document.querySelectorAll('.thumb-style');
                if (boxes.length > 1) { boxes[0].checked = false; }
                document.getElementById('thumbEngine').value = 'grok';
                document.getElementById('thumbHookGo').click(); return true; })()""")
            choice = json.loads(await ch.evaluate("window.__p.then(c => JSON.stringify(c))", await_promise=True))
            return info, choice
    try:
        info, choice = asyncio.run(go())
    finally:
        srv.shutdown()
    local = len(gtg.load_references(gtg.REFS_DIR))
    assert info["title"] == TITLE and info["count"] == "8" and info["n"] == local and info["on"] == local, info
    assert choice["count"] == 8 and choice["hooks"] == [] and choice["engine"] == "grok", choice
    assert len(choice["styles"]) == max(0, local - 1) if local > 1 else True, choice
    page = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert "const defaultTopic = (window.currentScriptTitle || '').trim()" in page and "script: (window.currentScript || '').slice(0, 12000)" in page
    print(f"ok    the dialog: the open script's title, your {local} styles (all picked), 8 by default; the pick goes out")


def check_sources() -> None:
    for rel in ("tools/media/grok_thumbnail_generator.py",):
        assert (ROOT / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    for rel in ("web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    print("ok    the container copies match")


if __name__ == "__main__":
    check_plan_and_refs()
    check_run_and_route()
    check_dialog()
    check_sources()
    print("PASS  thumbnails from the open script's title, on your styles, 8 to pick from")
