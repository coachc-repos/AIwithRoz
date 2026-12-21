"""🖥️ Simulated demos (user, 2026-12-15, after Grok refused every sign-in in the demo Chrome: "instead of
having to record an actual demo, can we simulate and show graphical windows ... I don't want to have to
create actual web site app demos but simulate them in graphics that are of a similar experience of the real
thing. I want that as a feature").

A slide's simulated demo is a spec (the app and its timed steps) that the page's player draws as an app
window: a pure function of the video time.
  - the spec is checked and every step gets its clock (a wrong one is refused with a reason to act on);
  - in the page: the window shows the screen, the letters typed so far, the sent message, the streamed
    reply; the cursor is on the button when the click lands; the same time gives the same frame;
  - a click and typed letters are in the page's sound list; the hidden slide's own things are not;
  - the route makes one with Claude (a stand-in here), turns it on and off, removes it; Revise by notes
    changes it; the Scene type menu and the Demo tab have it.

No network and no model. The page checks need Chrome.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_app_demo.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_appdemo as ad     # noqa: E402
import explainer_video as xv       # noqa: E402

CHAT = {"kind": "chat", "title": "Homeschool",
        "sidebar": {"heading": "Bots", "items": [{"id": "research", "label": "Research bot", "active": True}],
                    "button": {"id": "new", "label": "New bot"}},
        "messages": [], "placeholder": "Ask anything"}
SPEC = {"app": {"name": "Grok", "brand": "", "url": "grok.com", "theme": "dark", "accent": "#f5b83d"},
        "steps": [
            {"t": 0, "do": "screen", "screen": CHAT, "caption": "Open the bot"},
            {"t": 0.5, "do": "click", "target": "input"},
            {"t": 1.2, "do": "type", "target": "input", "text": "Status of the kids?"},
            {"t": 2.4, "do": "send", "caption": "Ask for the status"},
            {"t": 3.1, "do": "reply", "text": "Both finished today's lessons.", "steps": ["Reading the reports"]}]}


def check_spec() -> None:
    spec = ad.clean_spec(json.dumps(SPEC), 4.8)
    steps = spec["steps"]
    assert [s["do"] for s in steps] == ["screen", "click", "type", "send", "reply"]
    assert steps[0]["t"] == 0 and steps[0]["dur"] == ad.FADE and steps[1]["dur"] == ad.GLIDE
    typed = steps[2]
    assert abs(typed["dur"] - len(typed["text"]) / ad.TYPE_CPS) < 0.01, typed       # 19 letters at 20 a second fit
    assert typed["t"] + typed["dur"] <= steps[3]["t"] - ad.GAP + 1e-6
    reply = steps[4]
    assert reply["t"] + reply["dur"] <= 4.8 and reply["wait"] > 0 and reply["ticks"] > 0, reply
    # Long text in little room is typed faster, and still ends before the next step.
    fast = ad.clean_spec({**SPEC, "steps": SPEC["steps"][:2] + [{"t": 1.2, "do": "type", "target": "input", "text": "x" * 60},
                                                                 {"t": 2.4, "do": "send"}]}, 4.8)["steps"][2]
    assert fast["dur"] <= 1.2 - ad.GAP + 1e-6 and fast["dur"] >= 60 / ad.TYPE_CPS_MAX - 1e-6, fast
    # Steps come out in order and none starts past the slide's end.
    late = ad.clean_spec({**SPEC, "steps": [SPEC["steps"][0], {"t": 99, "do": "toast", "text": "Done"}]}, 4.8)["steps"]
    assert late[-1]["t"] <= 4.8 - ad.MIN_STEP + 1e-6
    refused = {
        "nothing with the id 'nope'": [SPEC["steps"][0], {"t": 1, "do": "click", "target": "nope"}],
        "first step must be a screen": [{"t": 0, "do": "click", "target": "input"}],
        "is not one of": [SPEC["steps"][0], {"t": 1, "do": "dance"}],
        "screen kind 'video'": [{"t": 0, "do": "screen", "screen": {"kind": "video"}}],
        "send works on a chat": [{"t": 0, "do": "screen", "screen": {"kind": "signin", "fields": [{"id": "e", "label": "Email"}]}},
                                 {"t": 1, "do": "send"}],
    }
    for why, steps in refused.items():
        try:
            ad.clean_spec({"app": SPEC["app"], "steps": steps}, 5)
        except ValueError as e:
            assert why in str(e), (why, str(e))
        else:
            raise AssertionError(f"not refused: {why}")
    for bad in ("{not json", [], {"app": {}, "steps": []}):
        try:
            ad.clean_spec(bad, 5)
        except ValueError:
            pass
        else:
            raise AssertionError(f"not refused: {bad!r}")
    # A dialog over a screen: its fields can be typed in; after close they are gone. A new side item can be clicked.
    flow = [SPEC["steps"][0], {"t": 1, "do": "click", "target": "new"},
            {"t": 2, "do": "screen", "screen": {"kind": "form", "over": True, "heading": "Create a bot",
                                                "fields": [{"id": "name", "label": "Name"}],
                                                "buttons": [{"id": "create", "label": "Create", "primary": True}]}},
            {"t": 3, "do": "type", "target": "name", "text": "Homeschool"}, {"t": 4, "do": "click", "target": "create"},
            {"t": 5, "do": "close"}, {"t": 5.5, "do": "add", "item": {"id": "hs", "label": "Homeschool", "active": True}},
            {"t": 6.5, "do": "click", "target": "hs"}]
    made = ad.clean_spec({"app": SPEC["app"], "steps": flow}, 9)
    end = ad.last_screen(made)
    assert [i["label"] for i in end["sidebar"]["items"]] == ["Research bot", "Homeschool"] and end["sidebar"]["items"][1]["active"]
    try:
        ad.clean_spec({"app": SPEC["app"], "steps": flow[:6] + [{"t": 6, "do": "type", "target": "name", "text": "x"}]}, 9)
    except ValueError as e:
        assert "nothing with the id 'name'" in str(e)
    else:
        raise AssertionError("a closed dialog's field was accepted")
    assert ad.last_screen(spec)["messages"] == [{"from": "user", "text": "Status of the kids?"},
                                                {"from": "bot", "text": "Both finished today's lessons."}]
    # No secret reaches the page as typed: a password is drawn as dots by the player (appdemo.js).
    js = (ROOT / APPS[0] / "static" / "explainer" / "appdemo.js").read_text(encoding="utf-8")
    assert "f.secret ? v.replace(/./g, '•')" in js
    for banned in ("setTimeout", "setInterval", "requestAnimationFrame", "Date.now", "new Date", "Math.random", "performance.now"):
        assert banned not in js, f"the player must be a pure function of the time: {banned}"
    print("ok    the spec: steps in order with their clocks, long text typed faster, wrong targets and screens refused with the reason")


def _project(prefix: str, title: str):
    import test_video_slides as tv
    return tv.make_project(Path(tempfile.mkdtemp(prefix=prefix)) / "run" / "explainer" / xv.new_project_id(), title)


async def _probe(page: Path, script: list) -> list:
    """Seek the page to each time and evaluate an expression there: [(t, expr)] -> [value]."""
    async with xv._Chrome(*xv.find_chrome()) as ch:
        await ch.open(page, 0.5)
        out = []
        for t, expr in script:
            await ch.evaluate(f"window.__seek({t:.4f})")
            try:
                out.append(await ch.evaluate(expr))
            except RuntimeError as e:
                why = await ch.evaluate("(function(){try{return String(eval(" + json.dumps(expr) + "))}catch(e){return String(e)}})()")
                raise AssertionError(f"at {t:.2f}: {expr[:90]} -> {why} ({e})")
        return out


def check_in_the_page() -> None:
    if not xv.find_chrome():
        print("skip  a simulated demo in the page: no Chrome")
        return
    p = _project("sim-page-", "Simulated demo page")
    comp = p.compile()
    s01, s02 = (next(m for m in comp["slides"] if m["id"] == i) for i in ("s01", "s02"))
    assert ad.playing(p, comp) == {} and ad.page_parts(p, comp) == {} and xv.sim_parts(p, comp) == {}
    plain = xv.page_html(comp, mode="render", words=xv.load_words(p))
    assert "__APPDEMOS" not in plain and ".sc-appdemo" not in plain and '"sims": []' in plain, "no demo: the page carries none of it"
    rec = ad.set_spec(p, "s01", SPEC, idea="Ask the bot for the status.")
    dur = s01["t1"] - s01["t0"]
    assert rec["on"] and rec["spec"]["steps"][-1]["t"] + rec["spec"]["steps"][-1]["dur"] <= dur + 1e-6
    comp = p.compile()
    parts = xv.sim_parts(p, comp)
    assert parts["sims"] == [{"id": "s01", "t0": s01["t0"], "t1": s01["t1"]}], parts["sims"]
    html = xv.page_html(comp, mode="render", words=xv.load_words(p), sims=parts)
    assert "#slides section#s01 { opacity: 0 !important; }" in html and '"sims": [{"id": "s01"' in html
    assert html.index("window.__APPDEMOS = ") < html.index("window.XVApp = {") < html.rindex("window.__seek"), "the demo's script, then the page's own"
    page = xv.write_page(p, comp, "render", "sim.html")
    t0 = s01["t0"]
    steps = rec["spec"]["steps"]
    click, typed, send, reply = steps[1], steps[2], steps[3], steps[4]
    q = "document.querySelector('.sc-appdemo')"
    val = q + ".querySelector('[data-k=input] .ad-val') ? " + q + ".querySelector('[data-k=input] .ad-val').textContent : ''"
    cur = ("(function(){var r=" + q + ".getBoundingClientRect(),k=r.width/1920,c=" + q + ".querySelector('.ad-cur'),"
           "e=" + q + ".querySelector('[data-k=%s]').getBoundingClientRect();"
           "var x=r.left+parseFloat(c.style.left)*k,y=r.top+parseFloat(c.style.top)*k;"
           "return x>=e.left&&x<=e.right&&y>=e.top&&y<=e.bottom;})()")
    got = asyncio.run(_probe(page, [
        (t0 + 0.45, q + ".style.display"),
        (t0 + 0.45, q + ".querySelector('.ad-tab > span:last-child').textContent + '|' + " + q + ".querySelector('.ad-url').textContent"),
        (t0 + 0.45, q + ".querySelector('.ad-item.ad-active').textContent"),
        (t0 + click["t"] + click["dur"] + 0.02, cur % "input"),
        (t0 + typed["t"] + typed["dur"] * 0.5, val),
        (t0 + typed["t"] + typed["dur"] + 0.02, val),
        (t0 + send["t"] + send["dur"] + 0.02, cur % "send"),
        (t0 + send["t"] + send["dur"] + 0.05, q + ".querySelector('.ad-user .ad-bubble').textContent + '|' + (" + val + ")"),
        (t0 + reply["t"] + 0.1, "!!" + q + ".querySelector('.ad-bot .ad-dots')"),
        (t0 + reply["t"] + reply["dur"] + 0.05, q + ".querySelector('.ad-bot .ad-text').textContent"),
        (t0 + reply["t"] + reply["dur"] + 0.05, q + ".querySelector('.ad-bot .ad-work.ad-done').textContent"),
        (s02["t0"] + 0.3, q + ".style.display"),
        # back to the middle of the typing, after the end: the same letters as the first time
        (t0 + typed["t"] + typed["dur"] * 0.5, val),
        (t0 + 0.45, "getComputedStyle(document.querySelector('#slides section#s01')).opacity"),
        (0, "JSON.stringify(window.__xvSfx())"),
    ]))
    assert got[0] == "block" and got[1] == "Grok|grok.com" and got[2] == "Research bot", got[:3]
    assert got[3] is True, "the cursor is on the message box when the click lands"
    half = got[4]
    assert 0 < len(half) < len(typed["text"]) and typed["text"].startswith(half), half
    assert got[5] == typed["text"]
    assert got[6] is True, "the cursor is on the send button when it is pressed"
    assert got[7] == typed["text"] + "|", "the typed message is the user's bubble and the box is empty"
    assert got[8] is True and got[9] == "Both finished today's lessons." and got[10] == "Reading the reports", got[8:11]
    assert got[11] == "none", "the window is gone on the next slide"
    assert got[12] == half, "the same time gives the same frame"
    assert got[13] == "0", "the slide's flat drawing is hidden under the demo"
    sfx = json.loads(got[14])
    clicks = [x for x in sfx if x["kind"] == "click"]
    assert [round(x["t"] - t0, 2) for x in clicks] == [round(click["t"] + click["dur"], 2), round(send["t"] + send["dur"], 2)], clicks
    keys = [x for x in sfx if x["kind"].startswith("key") or x["kind"] == "space"]
    assert len(keys) == len(typed["text"]) and sum(1 for x in keys if x["kind"] == "space") == typed["text"].count(" ")
    assert [x for x in sfx if x["kind"] == "typing"] == [{"t": round(t0 + typed["t"], 3), "kind": "typing", "dur": typed["dur"]}]
    # Turned off: the slide plays again. A slide too short for one, or a video slide, has none.
    ad.set_on(p, "s01", False)
    assert xv.sim_parts(p, p.compile()) == {}
    ad.set_on(p, "s01", True)
    # The small "Simulated" tag is a switch for the whole video, off unless asked.
    assert '"tag": false' in xv.sim_parts(p, p.compile())["scripts"]
    ad.set_tag(p, True)
    assert '"tag": true' in xv.sim_parts(p, p.compile())["scripts"]
    stills = xv.render_stills(xv.write_page(p, p.compile(), "render", "sim.html"), [t0 + reply["t"] + reply["dur"] + 0.05], 0.5)
    out = Path(tempfile.gettempdir()) / "sim_demo_still.png"
    out.write_bytes(stills[0])
    for name in ("explainer_appdemo.py", "static/explainer/appdemo.js", "static/explainer/appdemo.css",
                 "static/explainer/runtime.js", "explainer_video.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    in the page: the window, the typed letters, the sent message, the streamed reply; the cursor is on each "
          f"button as it is clicked; 2 clicks and {len(keys)} keys in the sound list; the same time gives the same frame ({out})")


def check_controls() -> None:
    """The route, Revise by notes, undo, and the page's menu (Claude is a stand-in)."""
    os.environ.setdefault("SCRIPTCRAFT_SETTINGS_FILE", str(Path(tempfile.mkdtemp(prefix="sim-settings-")) / "settings.json"))
    import web_gui
    title = "Simulated demo route"
    p = _project("sim-route-", title)
    run = p.dir.parent.parent
    c = web_gui.app.test_client()
    calls = []
    keep = (web_gui._get_run_output_dir, web_gui._get_anthropic_client, xv.claude_call, xv._context_blocks)

    def fake(client, blocks, **k):
        calls.append(blocks[-1]["text"])
        n = len(calls)
        if n == 2:        # the first answer for s02 points at a button that is not there: refused, sent back once
            bad = {"app": SPEC["app"], "steps": [SPEC["steps"][0], {"t": 1, "do": "click", "target": "ghost"}]}
            return {"text": json.dumps({"idea": "Broken.", "spec": json.dumps(bad)}), "usage": {"input_tokens": 500, "output_tokens": 300}, "stop_reason": "end_turn"}
        spec = {"app": SPEC["app"], "steps": SPEC["steps"][:3] if n < 4 else SPEC["steps"][:2]}
        return {"text": json.dumps({"idea": f"The bot is asked, take {n}.", "spec": json.dumps(spec)}),
                "usage": {"input_tokens": 1000, "output_tokens": 600}, "stop_reason": "end_turn"}

    def post(path="app-demo", **body):
        r = c.post(f"/api/explainer/{p.id}/{path}", json={"title": title, **body})
        return r.status_code, r.get_json()

    def wait() -> dict:
        for _ in range(1200):
            if not xv.job_running(p.id):
                return xv.job_status(p.id)
            time.sleep(0.05)
        raise AssertionError("job did not finish")
    try:
        web_gui._get_run_output_dir = lambda script_title, create=True: run
        web_gui._get_anthropic_client = lambda timeout=None: object()
        xv.claude_call = fake
        xv._context_blocks = lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
        code, d = post(slides=["s02", "s01"], action="make", notes="Open the Homeschool bot and ask for the kids' status.")
        assert code == 200 and d["success"], d
        j = wait()
        assert j["status"] == "done" and j["result"]["changed"] == ["s01", "s02"], j
        assert len(calls) == 3, "s01, then s02 twice (its first spec was refused)"
        assert "TASK: WRITE ONE SIMULATED APP DEMO" in calls[0] and "THE USER'S NOTES" in calls[0] and "kids' status" in calls[0]
        assert "THE DEMO ON THE SLIDE BEFORE ENDED LIKE THIS" not in calls[0] and "THE DEMO ON THE SLIDE BEFORE ENDED LIKE THIS" in calls[1], "s02 carries on from s01"
        assert "REFUSED BY THE CHECK: step 2: nothing with the id 'ghost'" in calls[2]
        p = xv.open_project(p.dir)
        store = ad.demos_of(p.data)
        assert set(store) == {"s01", "s02"} and store["s01"]["notes"] == ["Open the Homeschool bot and ask for the kids' status."]
        st = c.get(f"/api/explainer/{p.id}", query_string={"title": title}).get_json()
        assert st["app_demos"]["s01"] == {"idea": "The bot is asked, take 1.", "on": True, "made": st["app_demos"]["s01"]["made"],
                                          "cost": st["app_demos"]["s01"]["cost"], "notes": store["s01"]["notes"], "app": "Grok", "steps": 3,
                                          "place": "", "window": st["app_demos"]["s01"]["window"]}, st["app_demos"]["s01"]
        assert "spec" not in json.dumps(st["app_demos"]) and st["app_demo_tag"] is False
        preview = c.get(f"/api/explainer/{p.id}/preview", query_string={"title": title}).get_data(as_text=True)
        assert "window.__APPDEMOS = " in preview and '"sims": [{"id": "s01"' in preview
        # Revise by notes changes the demo (not the slide under it): one call, the old steps and the note sent.
        versions = len(p.data.get("versions") or [])
        code, d = post("revise", feedback="Stop after the click.", scope="slides", slides=["s01"], warnings={})
        assert code == 200 and d["success"], d
        j = wait()
        assert j["status"] == "done" and len(calls) == 4, j
        assert "THE DEMO AS IT IS NOW" in calls[3] and "Stop after the click." in calls[3]
        p = xv.open_project(p.dir)
        assert len(ad.demos_of(p.data)["s01"]["spec"]["steps"]) == 2 and len(p.data.get("versions") or []) == versions
        assert ad.demos_of(p.data)["s01"]["notes"][-1] == "Stop after the click."
        # off, on, remove; the tag; undo puts a removed demo back.
        code, d = post(slide="s01", action="off")
        assert code == 200 and d["app_demos"]["s01"]["on"] is False and "s01" not in ad.playing(xv.open_project(p.dir), xv.open_project(p.dir).compile())
        code, d = post(slide="s01", action="on")
        assert code == 200 and d["app_demos"]["s01"]["on"] is True
        code, d = post(action="tag", on=True)
        assert code == 200 and d["app_demo_tag"] is True
        time.sleep(xv.UNDO_GROUP_S + 0.2)
        code, d = post(slide="s02", action="remove")
        assert code == 200 and "s02" not in d["app_demos"]
        code, d = post(slide="s02", action="on")
        assert code == 400 and "no simulated demo" in d["error"]
        code, d = post("undo")
        assert code == 200 and "s02" in d["app_demos"], "undo puts the removed demo back"
        code, d = post(slides=["nope"], action="make")
        assert code == 400 and "Pick the slide" in d["error"]
        assert len(calls) == 4, "only make and revise call Claude"
    finally:
        web_gui._get_run_output_dir, web_gui._get_anthropic_client, xv.claude_call, xv._context_blocks = keep
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        # (2026-12-21: a simulated demo is picked in the scene's Demo menu, not in Scene type)
        assert "['sim', 'Simulated demo'" not in html, app
        for needle in ("['sim', 'Simulated' + (sm ? '' : ' (Claude writes it)')]", "function _xvDemoCell(m, running)", "xvSimMake([id], '', false)", "function _xvSimLine(m, running)",
                       "🖥️ Simulate it (no recording)", "function xvDemoSimulate()", "s.app_demos, s.app_demo_tag,",
                       "Show a small “Simulated” tag on simulated demos", "Nothing is opened, signed in to or recorded."):
            assert needle in html, (app, needle)
    for name in ("web_gui.py", "templates/index.html", "explainer_appdemo.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the route: slides made in the video's order (the second carries on from the first), a refused spec sent back "
          "once, Revise by notes changes the demo and not the slide, off / on / remove / tag, undo; the menu and the Demo tab have it")


def main() -> None:
    check_spec()
    check_in_the_page()
    check_controls()
    print("PASS  simulated demos")


if __name__ == "__main__":
    main()
