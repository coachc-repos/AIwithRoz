"""A script run goes on, and is picked up again, when the browser times out.

User, 2026-12-12: "Make it so the container app can run even if the browser times out as I have
to keep touching the screen so it keeps going during idea generation and script writing".

The run was always on the server; the page was the weak part: its progress connection gave each
update to one reader only (one sent to a dead connection was lost) and the page gave up at the
first connection error.

- The server keeps every update of a run; a reader asks for the ones after the last it got.
- Two readers each get every update (a dead connection cannot eat one).
- The page (in a real headless browser) loses its network in the middle of a run, comes back,
  and gets the missed updates once each: the hook and title pick and the finished script too.
- A run that is not on the server ends with an error instead of waiting for ever.
- The screen is asked to stay on during a run; the idea poll keeps asking while the page is hidden.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_run_survives_browser.py
"""
from __future__ import annotations

import asyncio
import json
import os
import queue
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="awake-settings-")) / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="awake-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402
import web_gui  # noqa: E402

PORT = 8097


def check_streamer() -> None:
    st = web_gui.ProgressStreamer("s")
    st.send_update("one", 10)
    st.queue.put(json.dumps({"message": "pick", "progress": 20, "choose": {"hooks": ["a"]}}))     # (the older caller)
    assert json.loads(st.read(0))["message"] == "one" and json.loads(st.read(1))["choose"] == {"hooks": ["a"]}
    assert json.loads(st.read(0))["message"] == "one"                # read again: still there
    t0 = time.time()
    try:
        st.read(2, timeout=0.2)
        raise AssertionError("an update that has not come was returned")
    except queue.Empty:
        assert time.time() - t0 >= 0.15
    threading.Timer(0.2, lambda: st.send_update("three", 30)).start()
    assert json.loads(st.read(2, timeout=5))["message"] == "three"   # a waiting reader is woken
    print("ok    the server keeps every update of a run; a reader gets them by number")


def events(resp_text: str) -> list:
    out = []
    for block in resp_text.split("\n\n"):
        m = re.search(r"^id: (\d+)\ndata: (.*)$", block.strip(), re.S)
        if m:
            out.append((int(m.group(1)), json.loads(m.group(2))))
    return out


def check_route() -> None:
    st = web_gui.progress_streams["r1"] = web_gui.ProgressStreamer("r1")
    for k in range(3):
        st.send_update(f"step {k}", 10 * (k + 1))
    st.result = {"success": True, "enhanced_script": "THE SCRIPT", "script_title": "T"}
    st.send_update("done", 100)
    c = web_gui.app.test_client()
    full = events(c.get("/progress/r1").get_data(as_text=True))
    assert [i for i, _ in full] == [0, 1, 2, 3] and full[3][1]["status"] == "complete" and full[3][1]["script"] == "THE SCRIPT"
    again = events(c.get("/progress/r1").get_data(as_text=True))                 # a second reader: all of it again
    assert [i for i, _ in again] == [0, 1, 2, 3]
    tail = events(c.get("/progress/r1?from=2").get_data(as_text=True))
    assert [i for i, _ in tail] == [2, 3], tail
    hdr = events(c.get("/progress/r1", headers={"Last-Event-ID": "2"}).get_data(as_text=True))
    assert [i for i, _ in hdr] == [3], hdr
    assert c.get("/api/progress/r1/state").get_json() == {"exists": True, "done": True, "updates": 4}
    assert c.get("/api/progress/nope/state").status_code == 404 and c.get("/progress/nope").status_code == 404
    print("ok    a reader that comes back gets the updates after its last one, the finished script included")


PAGE = """<!doctype html><meta charset="utf-8"><body><script>
%s
window.got = []; window.failed = null;
window.start = function (sid) {
    const es = window.src = window._progressSource(sid);
    es.onmessage = ev => { const m = JSON.parse(ev.data); window.got.push([m.status, m.message || '', (m.script || ''), !!m.choose]); };
    es.onerror = e => { window.failed = String(e && e.message || e); };
};
</script></body>"""


def helper_js() -> str:
    page = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    a = page.index("            const _keepAwake = {")
    b = page.index("            // A batch runs as a job on the server")
    return page[a:b]


async def browser() -> None:
    chrome = xv.find_chrome()
    assert chrome, "no headless Chrome for the page test"
    st = web_gui.progress_streams["b1"] = web_gui.ProgressStreamer("b1")
    st.send_update("step 0", 10)
    url = f"http://127.0.0.1:{PORT}"

    async def wait(ch, expr: str, secs: float = 20.0):
        t0 = time.time()
        while time.time() - t0 < secs:
            if await ch.evaluate(expr):
                return
            await asyncio.sleep(0.25)
        raise AssertionError(f"never true: {expr}; got {await ch.evaluate('JSON.stringify(window.got)')}, "
                             f"failed {await ch.evaluate('window.failed')}")

    async with xv._Chrome(*chrome) as ch:
        await ch.call("Page.enable", {}, page=True)
        await ch.call("Network.enable", {}, page=True)
        await ch.call("Page.navigate", {"url": url + "/_awake_test"}, page=True)
        await wait(ch, "typeof window.start === 'function'")
        await ch.evaluate("window.start('b1')")
        await wait(ch, "window.got.length === 1")
        st.send_update("step 1", 20)
        await wait(ch, "window.got.length === 2")
        # The browser times out: no network. The run goes on at the server.
        off = {"offline": True, "latency": 0, "downloadThroughput": 0, "uploadThroughput": 0}
        await ch.call("Network.emulateNetworkConditions", off, page=True)
        await ch.evaluate("window.src.es.close(); window.src.es.onerror && 0")       # (its connection is dead)
        await ch.evaluate("(function(){ const es = window.src.es; window.src.es = es; })()")
        st.send_update("step 2 (missed)", 30)
        st.queue.put(json.dumps({"message": "Pick the hook", "progress": 40, "choose": {"hooks": ["a", "b"]}}))
        await asyncio.sleep(1.5)
        assert await ch.evaluate("window.got.length") == 2 and await ch.evaluate("window.failed") is None
        await ch.call("Network.emulateNetworkConditions", {**off, "offline": False, "downloadThroughput": -1,
                                                           "uploadThroughput": -1}, page=True)
        await ch.evaluate("window.dispatchEvent(new Event('online'))")
        await wait(ch, "window.got.length === 4")
        got = json.loads(await ch.evaluate("JSON.stringify(window.got)"))
        assert [g[1] for g in got] == ["step 0", "step 1", "step 2 (missed)", "Pick the hook"], got
        assert got[3][0] == "choose" and got[3][3] is True, got
        st.result = {"success": True, "enhanced_script": "THE SCRIPT", "script_title": "T"}
        st.send_update("done", 100)
        await wait(ch, "window.got.length === 5")
        got = json.loads(await ch.evaluate("JSON.stringify(window.got)"))
        assert got[4][0] == "complete" and got[4][2] == "THE SCRIPT", got
        await asyncio.sleep(3.0)                                         # closed after the last word: nothing twice
        assert await ch.evaluate("window.got.length") == 5 and await ch.evaluate("window.src.closed") is True
        assert await ch.evaluate("window.failed") is None
        print("ok    a page that lost its network mid-run comes back and gets the missed updates once each")

        # The connection dies with the network still there (the cloud closed it): it connects again alone.
        st2 = web_gui.progress_streams["b2"] = web_gui.ProgressStreamer("b2")
        st2.send_update("a", 10)
        await ch.evaluate("window.got = []; window.start('b2')")
        await wait(ch, "window.got.length === 1")
        await ch.evaluate("(function(){ const es = window.src.es; es.close(); es.onerror(); })()")
        st2.send_update("b", 20)
        await wait(ch, "window.got.length === 2")
        assert json.loads(await ch.evaluate("JSON.stringify(window.got.map(g => g[1]))")) == ["a", "b"]
        await ch.evaluate("window.src.close()")
        print("ok    a connection the server side closed is opened again by itself")

        # A run the server does not have: an error, not a wait for ever.
        await ch.evaluate("window.got = []; window.failed = null; window.start('gone')")
        await wait(ch, "window.failed !== null")
        assert "not on the server" in await ch.evaluate("window.failed")
        print("ok    a run that is not on the server ends with an error")


def check_browser() -> None:
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", PORT, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        asyncio.run(browser())
    finally:
        srv.shutdown()


def check_wiring() -> None:
    for app in APPS:
        page = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert "new EventSource(`/progress/" not in page, app                 # every script run uses the new source
        assert page.count("const eventSource = window._progressSource(sessionId);") == 2, app
        for want in ("navigator.wakeLock.request('screen')", "window._awakeOn();", "finally { window._awakeOff(); }",
                     "if (document.hidden) { missSince = 0; continue; }", "'/state'"):
            assert want in page, (app, want)
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert "streamer.read(cursor[0], timeout=20)" in gui and "streamer.queue.get(" not in gui, app
        assert '"/api/progress/<session_id>/state"' in gui, app
    print("ok    both apps: script runs use the reconnecting source, the screen stays on, the idea poll waits")


if __name__ == "__main__":
    web_gui.app.add_url_rule("/_awake_test", "awake_test", lambda: PAGE % helper_js())     # (before the first request)
    check_streamer()
    check_route()
    check_browser()
    check_wiring()
    print("\nAll run-survives-the-browser checks passed.")
