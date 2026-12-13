"""🎯 New hooks in Process Script (user, 2026-12-12): "go back into any script and
regenerate 6 hooks". The step replaces the old Hook & Summary step and uses the
six-hook pick of Create Script: the run waits, the picked hook becomes the FINAL
HOOK, the hook it replaces and every hook written stay saved with the script.

No network, no model: Claude is a stand-in. The dialog runs in Chrome.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_process_new_hooks.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

SCRATCH = Path(tempfile.mkdtemp(prefix="newhooks-"))
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(SCRATCH / "settings.json")
(SCRATCH / "out").mkdir()
(SCRATCH / "settings.json").write_text(json.dumps({"output_dir": str(SCRATCH / "out")}), encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
from linedrive_azure.agents import hook_title_options as hto  # noqa: E402
import web_gui  # noqa: E402

OLD = "Benchmarks are a scoreboard. But who is keeping score? Let us look at the numbers."
SCRIPT = f"""# Can AI Benchmarks Predict Your Real Life

FINAL HOOK:
Host:
{OLD}
[PRODUCTION BEGIN]
[GROK IMAGINE / RESOLVE] A scoreboard in a dark room.
[PRODUCTION END]

Heading: Chapter 1 - The Scoreboard Lies
Host:
Sixty five is the top score on the Artificial Analysis Index. Google says Gemini tied it at sixty two.
"""
ANGLES = ("The stakes", "The surprise", "The verdict", "The number", "The question", "The claim")
HOOKS = [{"angle": a, "text": f"Hook number {i + 1} says the top score is sixty five, and Google says it tied at sixty two.",
          "payoff": f"Chapter {i + 1}", "image": f"Picture {i + 1}", "verify": [f"Confirm fact {i + 1}."]}
         for i, a in enumerate(ANGLES)]
TITLES = [{"title": "AI Benchmarks Are Lying to You", "why": "verdict"}]


class FakeClaude:
    def __init__(self):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.calls.append(kw)
        n = len(self.calls)
        hooks = [{**h, "text": h["text"].replace("Hook number", f"Round {n} hook")} for h in HOOKS]
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"hooks": hooks, "titles": TITLES}))],
                               stop_reason="end_turn", usage=SimpleNamespace(input_tokens=9000, output_tokens=900))


def _wait_pick(sid: str) -> None:
    for _ in range(200):
        if sid in web_gui._CREATE_PICKS:
            return
        time.sleep(0.05)
    raise AssertionError("the run never asked for the pick")


def _choose(streamer) -> dict:
    return next(m["choose"] for m in (json.loads(e) for e in streamer.events) if m.get("choose"))


def check_step() -> None:
    fake = FakeClaude()
    web_gui._get_anthropic_client = lambda timeout=None: fake
    c = web_gui.app.test_client()
    out = {}
    sid = "nh-1"
    st = web_gui.ProgressStreamer(sid)
    t = threading.Thread(target=lambda: out.__setitem__("a", web_gui._process_pick_hook(sid, st, SCRIPT, "Can AI", None)),
                         daemon=True)
    t.start()
    _wait_pick(sid)
    ch = _choose(st)
    assert ch["hooks_only"] and ch["titles"] == [] and len(ch["hooks"]) == 6, ch
    assert ch["current_hook"] == OLD and not ch["before"]
    sent = fake.calls[0]["messages"][0]["content"]
    assert "SCRIPT:" in sent and "Sixty five is the top score" in sent and "CURRENT HOOK:\n" + OLD in sent, \
        "Claude reads the finished script and the hook it has"
    assert "Write SIX different hooks" in fake.calls[0]["system"], "the Create Script hook prompt"
    r = c.post(f"/api/create/{sid}/pick", json={"action": "more"}).get_json()
    assert r["success"] and r["choose"]["hooks_only"] and r["choose"]["titles"] == [] and len(r["choose"]["hooks"]) == 6
    assert r["choose"]["hooks"][0]["text"].startswith("Round 2 hook 1"), "six new ones"
    mine = "Round 2 hook 2 says the top score is sixty five. Watch what happens next."
    r = c.post(f"/api/create/{sid}/pick", json={"action": "pick", "hook_index": 1, "hook": mine, "title": "Ignored"})
    assert r.status_code == 200
    t.join(5)
    script, made = out["a"]
    assert made and hto.current_hook(script) == mine, "the picked hook, with your edit, is the FINAL HOOK"
    assert "[GROK IMAGINE / RESOLVE] Picture 2" in script and "A scoreboard in a dark room" not in script.split("=== ALTERNATE")[0]
    saved = hto.saved_hooks(script)["hooks"]
    texts = [h["text"] for h in saved]
    assert OLD in texts, "the hook it replaces is saved"
    assert sum(t.startswith("Round 1 hook") for t in texts) == 6 and sum(t.startswith("Round 2 hook") for t in texts) == 6, \
        "every hook written, both rounds, is saved"
    assert "Can AI Benchmarks Predict Your Real Life" in script and "Ignored" not in script, "the title is not touched"
    assert "Sixty five is the top score on the Artificial Analysis Index." in script, "the chapters are not touched"

    # Skip: the script keeps its hook; the six hooks are saved with it.
    sid = "nh-2"
    st = web_gui.ProgressStreamer(sid)
    t = threading.Thread(target=lambda: out.__setitem__("b", web_gui._process_pick_hook(sid, st, SCRIPT, "Can AI", None)),
                         daemon=True)
    t.start()
    _wait_pick(sid)
    c.post(f"/api/create/{sid}/pick", json={"action": "pick", "hook_index": -1, "hook": "", "title": ""})
    t.join(5)
    script, made = out["b"]
    assert made and hto.current_hook(script) == OLD and len(hto.saved_hooks(script)["hooks"]) == 6

    # No pick in time: the same.
    keep = web_gui.PICK_WAIT_SECONDS
    web_gui.PICK_WAIT_SECONDS = 0.2
    try:
        st = web_gui.ProgressStreamer("nh-3")
        script, made = web_gui._process_pick_hook("nh-3", st, SCRIPT, "Can AI", None)
    finally:
        web_gui.PICK_WAIT_SECONDS = keep
    assert made and hto.current_hook(script) == OLD and len(hto.saved_hooks(script)["hooks"]) == 6, "saved on a timeout"

    # No Anthropic key: nothing changes, and the run says why.
    web_gui._get_anthropic_client = lambda timeout=None: None
    st = web_gui.ProgressStreamer("nh-4")
    script, made = web_gui._process_pick_hook("nh-4", st, SCRIPT, "Can AI", None)
    assert script == SCRIPT and not made and any("No Anthropic key" in e for e in st.events)
    print("ok    the step: six hooks from the finished script (the Create Script prompt), hooks only; ↻ six more; the "
          "pick (edited) is the FINAL HOOK with its image; the old hook and all twelve are saved; Skip and a timeout "
          "keep the hook and save the six; no key changes nothing")


def check_run() -> None:
    """A whole Process Script run with only 🎯 New hooks ticked."""
    fake = FakeClaude()
    web_gui._get_anthropic_client = lambda timeout=None: fake
    c = web_gui.app.test_client()
    r = c.post("/process-script", json={"script": SCRIPT, "checkboxes": {"hook_summary": True}}).get_json()
    assert r.get("success") and r.get("session_id"), r
    sid = r["session_id"]
    _wait_pick(sid)
    st = web_gui.progress_streams[sid]
    assert _choose(st)["hooks_only"]
    pick = _choose(st)["hooks"][3]["text"]
    c.post(f"/api/create/{sid}/pick", json={"action": "pick", "hook_index": 3, "hook": pick, "title": ""})
    for _ in range(400):
        if st.done:
            break
        time.sleep(0.05)
    res = st.result or {}
    assert st.done and res.get("success"), res
    script = res["script"]
    assert hto.current_hook(script) == pick, script[:400]
    assert "Picture 4" in script and OLD in [h["text"] for h in hto.saved_hooks(script)["hooks"]]
    assert "hook" in res["stages_run"] and "awaiting_hook_selection" not in res
    assert "OPENING HOOK OPTIONS" not in script and "CONCLUSION/SUMMARY" not in script and "OPENING STATEMENT" not in script
    assert hto.current_hook(res["shortened_script"]) == pick, "the script box gets the script with its new hook"
    assert script.count("Heading: Chapter 1 - The Scoreboard Lies") == 1
    assert len(fake.calls) == 1, "one Claude call"
    # A second run on the result: six new hooks again, the saved ones stay.
    r = c.post("/process-script", json={"script": script, "checkboxes": {"hook_summary": True}}).get_json()
    sid = r["session_id"]
    _wait_pick(sid)
    st = web_gui.progress_streams[sid]
    c.post(f"/api/create/{sid}/pick", json={"action": "pick", "hook_index": 0, "hook": _choose(st)["hooks"][0]["text"], "title": ""})
    for _ in range(400):
        if st.done:
            break
        time.sleep(0.05)
    again = (st.result or {}).get("script") or ""
    texts = [h["text"] for h in hto.saved_hooks(again)["hooks"]]
    assert hto.current_hook(again).startswith("Round 2 hook 1") and pick in texts and OLD in texts, texts
    assert not list((ROOT / APPS[0]).glob("**/newhooks-*")), "nothing written into the repo"
    print("ok    a whole run: the pick is asked, the result carries the new FINAL HOOK and the saved hooks, no old "
          "hook options / summary sections; a second run on the result adds six more and keeps the earlier ones")


def check_dialog() -> None:
    import explainer_video as xv
    if not xv.find_chrome():
        print("skip  dialog: no Chrome")
        return
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    choose = {"hooks": HOOKS, "titles": [], "current_hook": OLD, "current_title": "Can AI", "before": False,
              "hooks_only": True, "wait_seconds": 3600}

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            for _ in range(200):
                if await ch.evaluate("document.readyState === 'complete' && typeof openCreatePicker === 'function'"):
                    break
                await asyncio.sleep(0.1)
            await ch.evaluate("""(() => { window.__sent = []; const real = window.fetch;
                window.fetch = async (url, o) => { if (String(url).includes('/api/create/')) { window.__sent.push([url, JSON.parse(o.body)]);
                    return new Response(JSON.stringify({success: true}), {status: 200, headers: {'Content-Type': 'application/json'}}); }
                    return real(url, o); }; return true; })()""")
            await ch.evaluate(f"openCreatePicker('sid-p', {json.dumps(choose)})")
            seen = json.loads(await ch.evaluate("""(() => { const m = document.getElementById('createPickModal');
                const vis = (e) => !!e && e.offsetParent !== null;
                return JSON.stringify({head: m.querySelector('.cp-head').textContent, hooks: m.querySelectorAll('input[name="cpHook"]').length,
                    titleShown: vis(m.querySelector('.cp-title-part')), apply: m.querySelector('.cp-apply').textContent,
                    more: m.querySelector('.cp-more').textContent, intro: m.querySelector('.cp-intro').textContent,
                    keep: m.querySelector('.cp-hooks').textContent.includes('KEEP THE HOOK THE SCRIPT HAS'),
                    text: m.querySelector('.cp-hook-text').value}); })()"""))
            await ch.evaluate("""(() => { const m = document.getElementById('createPickModal');
                const r = m.querySelector('input[name="cpHook"][value="4"]'); r.checked = true; r.dispatchEvent(new Event('change'));
                m.querySelector('.cp-apply').click(); return true; })()""")
            for _ in range(50):
                if await ch.evaluate("window.__sent.length > 0"):
                    break
                await asyncio.sleep(0.1)
            sent = json.loads(await ch.evaluate("JSON.stringify(window.__sent)"))
            gone = await ch.evaluate("!document.getElementById('createPickModal')")
            old = await ch.evaluate("typeof openHookPickerModal")
            return seen, sent, gone, old
    try:
        seen, sent, gone, old = asyncio.run(go())
    finally:
        srv.shutdown()
    assert seen["head"] == "🎯 Pick your hook" and seen["hooks"] == 7 and not seen["titleShown"], seen     # six + keep
    assert seen["apply"] == "✅ Use this hook" and seen["more"] == "↻ Six new hooks" and seen["keep"], seen
    assert "six new hooks" in seen["intro"] and "FINAL HOOK" in seen["intro"] and seen["text"] == HOOKS[0]["text"], seen
    assert sent[0][0].endswith("/api/create/sid-p/pick"), sent
    assert sent[0][1] == {"action": "pick", "hook_index": 4, "hook": HOOKS[4]["text"], "title": ""}, sent
    assert gone and old == "undefined", "the old three-hook modal is gone"
    print("ok    the dialog: six hooks + keep the script's hook, no title part; ✅ Use this hook sends the pick with no title")


def check_sources() -> None:
    for app in APPS:
        for rel in ("web_gui.py", "templates/index.html"):
            assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / app / rel).read_bytes(), (app, rel)
    s = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    a, b = s.index("async def process_existing_script("), s.index("async def", s.index("async def process_existing_script(") + 10)
    worker = s[a:b]
    for gone in ("HookAndSummaryAgentClient", "generate_hook_and_summary", '+= "**🎬 OPENING HOOK OPTIONS', "awaiting_hook_selection",
                 "CONCLUSION/SUMMARY", "_hook_only_mode"):
        assert gone not in worker, gone
    assert "/api/finalize-hook" not in s and "HookAndSummaryAgentClient" not in s
    assert "hook_summary=False," in s, "Create Script does not run the old hook agent either"
    assert worker.index("_process_pick_hook(") < worker.index("# Generate YouTube Upload Details if requested"), \
        "the hook is picked before the YouTube details, B-roll and HeyGen text are made"
    h = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert "openHookPickerModal" not in h and "finalize-hook" not in h and "Hook &amp; Summary" not in h
    assert "New hooks (pick 1 of 6)" in h
    i = h.index("window._progressSource(sessionId, 'Process a script')")
    assert "message.status === 'choose'" in h[i:i + 6000], "the Process Script stream opens the pick"
    print("ok    the old Hook & Summary step, its route and its modal are gone; the container copy matches")


if __name__ == "__main__":
    check_step()
    check_run()
    check_dialog()
    check_sources()
    print("PASS  🎯 New hooks: six hooks to pick from for a script that exists, as a Process Script step")
