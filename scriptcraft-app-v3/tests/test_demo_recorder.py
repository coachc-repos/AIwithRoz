"""Demo recorder: Claude drives Chrome through a plan while the page is
recorded, and each slide gets a clip timed to its narration (user,
2026-11-29: "a how to video of how to create a grok bot account and create
each grok bot").

No model is called: a scripted stand-in for Claude reads the same page
snapshots and picks the same tools. Chrome runs headless against a small local
site (sign up -> dashboard -> create a bot -> publish).

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_demo_recorder.py
"""
from __future__ import annotations

import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_demo as xd  # noqa: E402

SITE = {
    "/": """<!doctype html><title>BotHub</title><body style="font:20px sans-serif;margin:60px">
<h1>BotHub</h1><p>Build helpers that run your week.</p>
<a href="/signup" style="display:inline-block;padding:14px 24px;background:#111;color:#fff">Sign up</a>
<a href="/login" style="margin-left:20px">Log in</a></body>""",
    "/signup": """<!doctype html><title>Sign up - BotHub</title><body style="font:20px sans-serif;margin:60px">
<h1>Create your account</h1>
<label>Email <input id=em type=email name=email autocomplete=email></label><br><br>
<label>Password <input id=pw type=password name=password></label><br><br>
<button onclick="location.href='/dashboard'" style="padding:12px 20px">Create account</button></body>""",
    "/dashboard": """<!doctype html><title>Dashboard - BotHub</title><body style="font:20px sans-serif;margin:60px">
<h1>Your bots</h1><ul id=list></ul>
<button id=nb onclick="document.getElementById('f').style.display='block'" style="padding:12px 20px">Create bot</button>
<div id=f style="display:none;margin-top:30px">
<label>Bot name <input id=bn placeholder="Bot name"></label><br><br>
<button onclick="const li=document.createElement('li');li.textContent=document.getElementById('bn').value;document.getElementById('list').appendChild(li);document.getElementById('f').style.display='none';document.getElementById('pub').style.display='inline-block'" style="padding:12px 20px">Save bot</button></div>
<button id=pub style="display:none;margin-left:20px;padding:12px 20px" onclick="document.body.insertAdjacentHTML('beforeend','<p id=done>Published!</p>')">Publish</button>
</body>""",
    "/profile": """<!doctype html><title>Profile</title><body style="font:20px sans-serif;margin:60px">
<p id=e>Signed in as <b>roz@example.com</b></p><p id=n>Roz Account settings</p><p id=ph>Call +1 (425) 555-0142</p>
<p id=o>Nothing private here</p><input id=i value="x@y.co"></body>""",
}


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = SITE.get(self.path.split("?")[0])
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write((body or "not found").encode())

    def log_message(self, *a):
        pass


def serve() -> str:
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}"


class FakeClaude:
    """Reads the ELEMENTS list in the latest page block and answers with tools."""

    def __init__(self):
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))
        self.n = 0
        self.errors: list = []
        self.calls = 0

    def _block(self, name, inp):
        self.n += 1
        return SimpleNamespace(type="tool_use", id=f"tu_{self.n}", name=name, input=inp)

    def _msg(self, *blocks):
        return SimpleNamespace(content=list(blocks), stop_reason="tool_use", stop_details=None,
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=100,
                                                     cache_creation_input_tokens=0, cache_read_input_tokens=0))

    def create(self, **kw):
        self.calls += 1
        assert kw["model"] == "claude-opus-5-5" and kw["thinking"] == {"type": "adaptive"}
        assert all(t.get("strict") for t in kw["tools"]), "strict tools"
        msgs = kw["messages"]
        first = msgs[0]["content"][0]["text"]
        step = int(re.search(r"CURRENT STEP (\d+):", first).group(1))
        turn = sum(1 for m in msgs if m["role"] == "assistant")
        texts, imgs = [], 0
        for m in msgs:
            if m["role"] != "user" or isinstance(m["content"], str):
                continue
            for b in m["content"]:
                if b.get("type") == "text":
                    texts.append(b["text"])
                elif b.get("type") == "image":
                    imgs += 1
                elif b.get("type") == "tool_result":
                    c = b["content"]
                    if b.get("is_error"):
                        self.errors.append(c if isinstance(c, str) else c[0]["text"])
                    if isinstance(c, list):
                        texts += [x["text"] for x in c if x.get("type") == "text"]
                        imgs += sum(1 for x in c if x.get("type") == "image")
        assert imgs >= 1, "every page comes with a screenshot"
        page = [t for t in texts if t.startswith("PAGE") or "\nELEMENTS\n" in t][-1]

        def find(name):
            m = re.search(r"\[(\d+)\] [^\n]*\"" + re.escape(name) + r"\"", page)
            assert m, f"{name!r} not in\n{page[:1500]}"
            return int(m.group(1))

        script = {
            1: [("click", lambda: {"element": find("Sign up"), "note": "Sign up button"}),
                ("step_done", lambda: {"summary": "On the sign-up page."})],
            2: [("type_text", lambda: {"element": find("Email"), "text": "someone@example.com", "press_enter": False}),
                ("hand_over", lambda: {"instruction": "Fill in your email and password"}),
                ("click", lambda: {"element": find("Create account"), "note": "Create account"}),
                ("step_done", lambda: {"summary": "Account made."})],
            3: [("click", lambda: {"element": find("Create bot"), "note": "Create bot"}),
                ("type_text", lambda: {"element": find("Bot name"), "text": "Chief of Staff", "press_enter": False}),
                ("click", lambda: {"element": find("Save bot"), "note": "Save bot"}),
                ("step_done", lambda: {"summary": "Bot saved."})],
            4: [("click", lambda: {"element": find("Publish"), "note": "Publish"}),
                ("step_done", lambda: {"summary": "Published."})],
        }[step]
        name, args = script[turn]
        return self._msg(self._block(name, args()))


def probe_seconds(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def check_replay(run, work: Path, fake) -> None:
    """A retake plays the saved clicks without Claude, including the owner's turn and the OK."""
    calls = fake.calls
    done = threading.Event()
    rerun = xd.start_replay(run.project_dir, run.dir, client=None, title="retake", headless=True,
                            profile=work / "profile", user_wait=0.6)
    rerun.on_done = lambda r: done.set()
    if rerun.state in ("done", "error", "stopped"):
        done.set()
    assert done.wait(120), rerun.status()
    assert rerun.state == "done" and [s["status"] for s in rerun.steps] == ["done"] * 4, rerun.status()
    assert fake.calls == calls, "no Claude calls in a retake"
    info = json.loads((rerun.dir / "run.json").read_text())
    assert info["replay"] and info["cost"] == 0 and rerun.handovers, info
    assert any("Claude wants to click “Publish”" in x["text"] for x in rerun.log), "a retake still asks before Publish"
    kinds = [e["kind"] for e in json.loads((rerun.dir / "events.json").read_text())]
    assert kinds.count("click") == 5 and kinds.count("type") == 1, kinds
    assert xd.last_runs(run.project_dir)[0]["replay"] is True
    try:
        xd.start_replay(run.project_dir, run.dir, client=None, headless=True, profile=work / "profile")
        xd.current_run(run.project_dir).stop()
    except xd.DemoError:
        pass
    print(f"ok    retake: {len(kinds)} actions replayed, 0 Claude calls, still asked before Publish")


def check_blur(base: str, work: Path) -> None:
    """Emails, phone numbers and the producer's words are blurred in the page
    before the recorder sees them, also on a page that opens next."""
    async def go():
        br = xd.ENGINE.get_browser(headless=True, profile=work / "profile")
        page = await br.new_page()
        await page.set_blur(True, ["Roz Account"])
        await page.call("Page.navigate", {"url": base + "/profile"})
        for _ in range(50):
            if await page.evaluate("document.readyState") == "complete":
                break
            await xd.asyncio.sleep(0.05)
        first = await page.evaluate("[...document.querySelectorAll('.__sc_blur')].map(e => e.id || e.tagName)")
        await page.evaluate("document.getElementById('o').textContent = 'now mail me at hi@roz.ai'")
        await xd.asyncio.sleep(0.05)
        later = await page.evaluate("document.getElementById('o').classList.contains('__sc_blur')")
        await page.set_blur(False)
        off = await page.evaluate("document.documentElement.classList.contains('__sc_noblur')")
        await page.set_blur(True)
        on = await page.evaluate("!document.documentElement.classList.contains('__sc_noblur')")
        await page.call("Target.closeTarget", {"targetId": page.target}) if False else None
        return first, later, off, on
    first, later, off, on = xd.ENGINE.submit(go()).result(timeout=60)
    assert set(first) >= {"B", "n", "ph", "i"} and "o" not in first, first
    assert later and off and on, (later, off, on)
    print(f"ok    blur: {sorted(first)} blurred on a fresh page; new text blurred before the next paint; off for your turn")


def check_cursor(base: str, work: Path) -> None:
    """The drawn cursor is on camera only for a click or for something worth pointing at (user, 2026-12-04: "can
    we get rid of the cursors on these demos unless there is a click of a button or something worth pointing to and
    then the click should have a small special effect to show it clicked")."""
    shown = "getComputedStyle(document.getElementById('__sc_cursor')).opacity"

    async def go():
        br = xd.ENGINE.get_browser(headless=True, profile=work / "profile")
        page = await br.new_page()
        await page.call("Page.navigate", {"url": base + "/profile"})
        for _ in range(50):
            if await page.evaluate("document.readyState") == "complete":
                break
            await xd.asyncio.sleep(0.05)
        await page.overlay()
        out = {"start": await page.evaluate(shown), "on0": page.cursor_on}
        # A click: it comes in beside the target (not from wherever it last was), glides onto it, clicks.
        page.cursor = (1500.0, 900.0)
        asked = []
        real = page.evaluate

        async def spy(js, *a, **k):
            asked.append(js)
            return await real(js, *a, **k)
        page.evaluate = spy
        await page.click_at(400.0, 300.0, [360.0, 280.0, 80.0, 40.0])
        page.evaluate = real
        out["lead"] = next(js for js in asked if "show(true)" in js)
        out["at"], out["on1"] = page.cursor, page.cursor_on
        out["during"] = await page.evaluate(shown)
        out["effect"] = await page.evaluate("[document.querySelectorAll('.__sc_ripple').length, document.querySelectorAll('.__sc_flash').length,"
                                            " document.getElementById('__sc_cursor').classList.contains('press')]")
        await page.ring_off()
        await page.hide_cursor(xd.CURSOR_STAY)
        await xd.asyncio.sleep(0.35)
        out["after"], out["on2"] = await page.evaluate(shown), page.cursor_on
        # Pointing: the cursor and a ring for a moment, no click, then both go.
        task = xd.asyncio.ensure_future(page.point_at(900.0, 500.0, [860.0, 480.0, 80.0, 40.0]))
        await xd.asyncio.sleep(0.25 + xd.POINT_HOLD / 2)
        out["pointing"] = await page.evaluate("[" + shown + ", getComputedStyle(document.getElementById('__sc_ring')).opacity]")
        await task
        await xd.asyncio.sleep(0.35)
        out["pointed"] = await page.evaluate("[" + shown + ", getComputedStyle(document.getElementById('__sc_ring')).opacity]")
        # A click on something that is not a control: no cursor, no ring, no effect.
        await xd.asyncio.sleep(0.9)
        await page.click_plain(700.0, 420.0)
        await xd.asyncio.sleep(0.1)
        out["plain"] = await page.evaluate("[" + shown + ", getComputedStyle(document.getElementById('__sc_ring')).opacity,"
                                           " document.querySelectorAll('.__sc_ripple, .__sc_flash').length]")
        out["plain_on"] = page.cursor_on
        return out
    out = xd.ENGINE.submit(go()).result(timeout=90)
    assert out["start"] == "0" and out["on0"] is False, ("hidden until something is clicked or pointed at", out)
    # It came in CURSOR_LEAD from the target, on the side it last was, not from across the page.
    import re as _re
    sx, sy = map(float, _re.search(r"move\(([\d.]+),([\d.]+),0\)", out["lead"]).groups())
    assert abs(((sx - 400) ** 2 + (sy - 300) ** 2) ** 0.5 - xd.CURSOR_LEAD) < 1.0 and sx > 400 and sy > 300, (sx, sy)
    assert out["at"] == (400.0, 300.0) and out["on1"] is True and float(out["during"]) > 0.9, out
    assert out["effect"][0] == 2 and out["effect"][1] == 1, ("the click's effect: a flash and two rings from the tip", out["effect"])
    assert out["after"] == "0" and out["on2"] is False, ("it fades after the click", out)
    assert float(out["pointing"][0]) > 0.9 and float(out["pointing"][1]) > 0.9 and out["pointed"] == ["0", "0"], out
    # The effect is for controls only (user, 2026-12-04: "there should not be a special effect if one of the cursors
    # is not clicking an object like a button").
    assert out["plain"] == ["0", "0", 0] and out["plain_on"] is False, ("a click on plain page: no cursor, no effect", out["plain"])
    for e, want in (({"tag": "button"}, True), ({"tag": "A"}, True), ({"tag": "div", "role": "button"}, True), ({"tag": "input", "edit": True}, True),
                    ({"tag": "div", "role": ""}, False), ({"tag": "p"}, False), ({"tag": "img"}, False), ({"tag": "span", "role": "tab"}, True)):
        assert xd.is_control(e) is want, e
    names = [t["name"] for t in xd.TOOLS]
    assert "point" in names and names.index("point") == names.index("type_text") + 1
    assert "No cursor is on camera unless you click or point" in xd.AGENT_PROMPT
    src = (ROOT / APPS[0] / "explainer_demo.py").read_text(encoding="utf-8")
    for needle in ("#__sc_cursor.on{opacity:1}", "#__sc_cursor.press svg{transform:scale(.78)}", ".__sc_flash{",
                   "await page.hide_cursor(0.25)            # (no cursor over the words while they are typed)",
                   'if a.get("tool") in ("click", "type_text", "point"):', 'self._event("focus", i, box, label)',
                   "if is_control(e):\n                    await page.click_at(x, y, box)", "await page.click_plain(x, y)"):
        assert needle in src, needle
    print("ok    cursor: hidden until a click or a point; it comes in beside its target, the click presses, flashes and "
          "ripples, then it fades; pointing shows it with a ring for a moment and takes both away")


def check_route(base: str, work: Path) -> None:
    """The Demo tab's route: plan, edit, record with the controls, and the clips land on the slides."""
    os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
    os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(work / "settings.json")
    os.environ["SCRIPTCRAFT_DEMO_HEADLESS"] = "1"
    os.environ["SCRIPTCRAFT_DEMO_PROFILE"] = str(work / "profile-route")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import explainer_video as xv
    import test_video_slides as tv
    import web_gui
    title = "Demo route"
    web_gui._get_run_output_dir = lambda script_title, create=True: work / "run"
    pid = xv.new_project_id()
    p = tv.make_project(work / "run" / "explainer" / pid, title)
    fake = FakeClaude()
    plan_json = {"start_url": base + "/", "allowed_sites": ["127.0.0.1"], "steps": [
        {"slide": "s01", "say": "one founder can run", "do": "Click Sign up", "user": False},
        {"slide": "s01", "say": "a company with bots", "do": "Fill the sign-up form and create the account", "user": False},
        {"slide": "s02", "say": "then we test it", "do": "Create a bot named Chief of Staff", "user": False},
        {"slide": "s02", "say": "made up words", "do": "Publish the bot", "user": False}]}
    seen = {}

    def create(**kw):
        fmt = (kw.get("output_config") or {}).get("format")
        if fmt:
            seen["plan_prompt"] = kw["messages"][0]["content"]
            seen["effort"] = kw["output_config"]["effort"]
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(plan_json))],
                                   stop_reason="end_turn", stop_details=None,
                                   usage=SimpleNamespace(input_tokens=2000, output_tokens=500,
                                                         cache_creation_input_tokens=0, cache_read_input_tokens=0))
        return fake.create(**kw)
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    web_gui._get_anthropic_client = lambda timeout=None: client
    c = web_gui.app.test_client()

    def post(**body):
        r = c.post(f"/api/explainer/{pid}/demo", json={"title": title, **body})
        d = r.get_json()
        assert r.status_code == 200 and d["success"], d
        return d["demo"]
    d = post(action="state")
    assert d["chrome"] and d["plan"] == {} and d["run"] is None
    r = c.post(f"/api/explainer/{pid}/demo", json={"title": title, "action": "plan", "slides": []})
    assert r.status_code == 400 and "Pick the slides" in r.get_json()["error"]
    d = post(action="plan", slides=["s01", "s02"], notes="Make a bot called Chief of Staff.", start_url=base + "/")
    plan = d["plan"]
    assert [s["say"] for s in plan["steps"]] == ["one founder can run", "a company with bots", "then we test it", ""], plan
    assert "Elon Musk said one founder" in seen["plan_prompt"] and "Chief of Staff" in seen["plan_prompt"]
    assert seen["effort"] == "high" and plan["notes"] == "Make a bot called Chief of Staff."
    steps = plan["steps"]
    steps[3]["say"] = "step by step"
    d = post(action="save", steps=steps + [{"slide": "nope", "say": "", "do": "x", "user": False}],
             sites=["127.0.0.1", "https://www.example.com/x"], blur=["Roz Account", " ", "@rozbot"])
    assert d["plan"]["blur"] == ["Roz Account", "@rozbot"], d["plan"].get("blur")
    assert len(d["plan"]["steps"]) == 4 and d["plan"]["steps"][3]["say"] == "step by step"
    assert d["plan"]["allowed_sites"] == ["127.0.0.1", "example.com"], d["plan"]["allowed_sites"]
    d = post(action="record", place="center-large")
    seen_states, frame_ok = set(), False
    for _ in range(900):
        d = post(action="state")
        run = d["run"]
        seen_states.add(run["state"])
        if run["state"] == "handover":
            assert "email and password" in run["handover"]
            post(action="continue")
        elif run["state"] == "approval":
            assert run["approval"]["label"] == "Publish"
            post(action="decide", choice="approve")
        if not frame_ok and run["frame"]:
            fr = c.get(f"/api/explainer/{pid}/demo-frame?title={title.replace(' ', '%20')}")
            frame_ok = fr.status_code == 200 and fr.data[:2] == b"\xff\xd8"
        if run["state"] in ("done", "error", "stopped") and (d["build"] or {}).get("state") in ("done", "error"):
            break
        time.sleep(0.2)
    assert run["state"] == "done" and d["build"]["state"] == "done", (run, d["build"])
    assert {"handover", "approval"} <= seen_states and frame_ok, (seen_states, frame_ok)
    p2 = xv.open_project(p.dir)
    clips = [c2 for c2 in xv.load_youtube(p2.data)["clips"] if str(c2.get("label")).startswith("🤖 Demo")]
    assert sorted(c2["slide"] for c2 in clips) == ["s01", "s02"], clips
    comp = p2.compile()
    for c2 in clips:
        meta = next(m for m in comp["slides"] if m["id"] == c2["slide"])
        assert c2["status"] == "ready" and c2["place"] == "center-large" and (p2.dir / c2["file"]).is_file()
        assert abs(probe_seconds(p2.dir / c2["file"]) - (meta["t1"] - meta["t0"])) < 0.12, (c2, meta)
    assert d["runs"] and d["runs"][0]["built"] == ["s01", "s02"], d["runs"]
    # Making the clips again replaces the demo clip on each slide instead of adding more.
    post(action="build", run=d["runs"][0]["id"], place="right")
    for _ in range(300):
        d = post(action="state")
        if (d["build"] or {}).get("state") != "building":
            break
        time.sleep(0.2)
    p3 = xv.open_project(p.dir)
    clips = [c2 for c2 in xv.load_youtube(p3.data)["clips"] if str(c2.get("label")).startswith("🤖 Demo")]
    assert len(clips) == 2 and all(c2["place"] == "right" for c2 in clips), clips
    # A retake from the tab: no Claude calls, clips made again.
    calls = fake.calls
    first_id = d["runs"][0]["id"]
    post(action="replay", run=first_id, place="right")
    for _ in range(900):
        d = post(action="state")
        if d["run"]["state"] == "handover":
            post(action="continue")
        elif d["run"]["state"] == "approval":
            post(action="decide", choice="approve")
        if d["run"]["state"] in ("done", "error", "stopped") and (d["build"] or {}).get("state") in ("done", "error"):
            break
        time.sleep(0.2)
    assert d["run"]["state"] == "done" and d["build"]["state"] == "done" and fake.calls == calls, (d["run"], d["build"])
    assert d["runs"][0]["replay"] and d["runs"][0]["id"] != first_id, (first_id, d["runs"])
    r = c.post(f"/api/explainer/{pid}/demo", json={"title": title, "action": "build", "run": "../../etc"})
    assert r.status_code == 400
    xd.ENGINE.submit(xd.ENGINE.browser.close()).result(timeout=30)
    gui = (ROOT / APPS[1] / "container_app.py").read_text()
    assert '"explainer_demo",' in gui and '"explainer_demo_frame",' in gui, "the cloud has no Chrome"
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("data-pane=\"demo\"", "function xvDemoRecord()", r"xvDemoCtl(\'continue\')", "I’ll do it"):
            assert needle in html, needle
    print(f"ok    route: plan → edit → record (your turn + approval from the tab) → clips on s01, s02, "
          f"made again in place; states {sorted(seen_states)}")


def main() -> None:
    assert xd.find_browser(), "needs Chrome"
    base = serve()
    work = Path(tempfile.mkdtemp(prefix="xv-demo-"))
    project = work / "proj"
    plan = xd.edit_plan({}, start_url=base + "/", sites=["127.0.0.1"], steps=[
        {"slide": "s01", "say": "click sign up", "do": "Click Sign up", "user": False},
        {"slide": "s01", "say": "make your account", "do": "Fill the sign-up form and create the account", "user": False},
        {"slide": "s02", "say": "create a bot", "do": "Create a bot named Chief of Staff", "user": False},
        {"slide": "s02", "say": "publish it", "do": "Publish the bot", "user": False},
    ])
    assert plan["allowed_sites"] == ["127.0.0.1"], plan
    fake = FakeClaude()
    done = threading.Event()
    run = xd.DemoRun(project, plan, client=fake, title="BotHub demo", headless=True,
                     profile=work / "profile", user_wait=1.0)
    run.on_done = lambda r: done.set()
    run.start()
    assert done.wait(180), run.status()
    st = run.status()
    assert st["state"] == "done", st
    assert [s["status"] for s in st["steps"]] == ["done"] * 4, st["steps"]
    # The guards: the owner's email was refused, and Publish waited for an OK.
    assert any("personal details" in e for e in fake.errors), fake.errors
    assert any("Claude wants to click “Publish”" in x["text"] for x in run.log), run.log
    assert run.handovers and run.handovers[0]["instruction"] == "Fill in your email and password"
    events = json.loads((run.dir / "events.json").read_text())
    kinds = [e["kind"] for e in events]
    assert kinds.count("click") == 5 and kinds.count("type") == 1, kinds
    typed = next(e for e in events if e["kind"] == "type")
    assert typed["label"] == "Chief of Staff" and typed["t1"] > typed["t"] + 0.3, typed
    frames = json.loads((run.dir / "frames.json").read_text())
    assert len(frames) >= 10 and all(frames[k][0] <= frames[k + 1][0] for k in range(len(frames) - 1))
    rec = json.loads((run.dir / "run.json").read_text())
    # Claude's thinking is not on the clock: 4 steps of real actions take seconds, not minutes.
    assert rec["duration"] < 40, rec["duration"]
    assert rec["cost"] > 0 and fake.calls == 12, (rec["cost"], fake.calls)

    # Clips: s01 is 8 s, s02 is 12 s; each step lands on its words.
    words = {"click sign up": 2.0, "make your account": 5.0, "create a bot": 9.5, "publish it": 16.0}

    def find(phrase, floor=0.0, limit=None):
        t = words.get(phrase)
        return (t, t + 0.5, "exact") if t is not None and t >= floor - 0.01 else None
    slides = [{"id": "s01", "t0": 0.0, "t1": 8.0}, {"id": "s02", "t0": 8.0, "t1": 20.0}]
    made = xd.build_clips(run.dir, slides, work / "media", find=find)
    assert [m["slide"] for m in made] == ["s01", "s02"], made
    for m, want in zip(made, (8.0, 12.0)):
        got = probe_seconds(Path(m["path"]))
        assert abs(got - want) < 0.1, (m, got)
    # The first action of each step plays at its words (+ LAND).
    st1 = json.loads((run.dir / "steps.json").read_text())
    tgt = xd.slide_targets(st1[2:], slides[1], find)
    assert abs(tgt[0] - (9.5 - 8.0 + xd.LAND)) < 1e-6 and abs(tgt[1] - (16.0 - 8.0 + xd.LAND)) < 1e-6, tgt
    anchors = [xd.step_anchor(s, events) for s in st1[2:]]
    rt = xd.time_map(anchors, tgt, 0.0, 999.0, 12.0)
    for a, o in zip(anchors, tgt):
        assert abs(rt[int(round(o * xd.FPS))] - a) < 0.05, (a, o, rt[int(round(o * xd.FPS))])
    assert all(rt[k] <= rt[k + 1] + 1e-9 for k in range(len(rt) - 1)), "never plays backwards"
    # The time map: a hold when there is room, a speed-up then a cut when there is not.
    hold = xd.time_map([1.0, 3.0], [1.0, 9.0], 0.0, 10.0, 10.0)
    assert abs(hold[int(5 * xd.FPS)] - 2.0) < 1e-6, "holds the frame before the next cursor move"
    fast = xd.time_map([1.0, 31.0], [1.0, 5.0], 0.0, 40.0, 6.0)
    assert abs(fast[int(5 * xd.FPS)] - 31.0) < 1e-6 and fast[int(2 * xd.FPS)] < 31.0
    # Zoom eases in toward a click and back out.
    z = xd.zoom_track([k / 30 for k in range(300)], [{"kind": "click", "t": 5.0, "box": [100, 100, 50, 20]}])
    assert z[0][0] < 1.01 and z[int(5.5 * 30)][0] > 1.35 and z[-1][0] < 1.05, (z[0], z[165], z[-1])
    # Plans: words not in the narration are dropped, steps follow slide order, sites come from URLs.
    clean = xd.clean_plan({"start_url": "https://grok.com", "allowed_sites": ["https://x.ai/", "accounts.x.ai"],
                           "steps": [{"slide": "s02", "say": "then name it", "do": "Name the bot", "user": False},
                                     {"slide": "s01", "say": "not spoken here", "do": "Open Grok", "user": False},
                                     {"slide": "zz", "say": "", "do": "x", "user": False}]},
                          [{"id": "s01", "spoken": "First open Grok."}, {"id": "s02", "spoken": "And then name it."}])
    assert [s["slide"] for s in clean["steps"]] == ["s01", "s02"] and clean["steps"][0]["say"] == ""
    assert clean["allowed_sites"] == ["accounts.x.ai", "grok.com", "x.ai"], clean["allowed_sites"]
    assert xd.site_allowed("https://accounts.x.ai/sign-in", ["x.ai"]) and not xd.site_allowed("https://evil.com", ["x.ai"])
    assert xd._risky({"tag": "button", "name": "Publish"}) and not xd._risky({"tag": "a", "name": "Posts"})
    for app in APPS:
        assert (ROOT / APPS[0] / "explainer_demo.py").read_bytes() == (ROOT / app / "explainer_demo.py").read_bytes()
    # Every step kept the clicks it made, so a retake can play them again.
    saved = [[a["tool"] for a in st["actions"]] for st in st1]
    assert saved == [["click"], ["hand_over", "click"], ["click", "type_text", "click"], ["click"]], saved
    assert st1[2]["actions"][1]["loc"]["name"] == "Bot name" and st1[2]["actions"][1]["args"]["text"] == "Chief of Staff"
    # "Create bot" opened a form on the same page: the camera frames the form.
    focus = [e for e in events if e["kind"] == "focus"]
    assert focus and focus[0]["step"] == 2 and focus[0]["box"][3] > 40, focus
    ztrack = xd.zoom_track([focus[0]["t"] + 0.8 + k / 30 for k in range(30)], events)
    fx, fy = focus[0]["box"][0] + focus[0]["box"][2] / 2, focus[0]["box"][1] + focus[0]["box"][3] / 2
    assert abs(ztrack[-1][2] - fy) < abs(ztrack[0][2] - fy) + 1, "pans toward what appeared"
    check_replay(run, work, fake)
    check_blur(base, work)
    check_cursor(base, work)
    xd.ENGINE.submit(xd.ENGINE.browser.close()).result(timeout=30)
    check_route(base, work)
    print(f"ok    {len(frames)} frames, {len(events)} actions, run {rec['duration']:.1f} s on the clock; "
          f"clips {[round(probe_seconds(Path(m['path'])), 2) for m in made]} s; guards held")
    print("PASS  demo recorder")


if __name__ == "__main__":
    main()
