"""Process Script works on the script Create just wrote (user, 2026-12-07): "when shortening a
script that was just created in the script processor it is shortening the script prior NOT the
script we just created."

The cause: Process Script runs on the script box (#scriptInput). Create showed its new script
but left the box holding the script that was open before it, and the Script Processor only
filled the box when it was empty. Two more things of the older script stayed with the new one:
its file name (the shortened file is named after it) and its B-roll table (a run reuses it).

In real Chrome, with stand-ins for the writers and for the run (no model is called):
1. An older script is open (loaded from a file, with a B-roll table).
2. Create writes a new script.
3. The Script Processor names the new script, and Shorten sends the new script, with no file
   name and no B-roll table from the older one.
4. A file loaded after that still wins: Shorten sends the loaded file.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_process_new_script.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="process-new-script-"))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
# The page saves a created script's files: with no output folder set the app falls back to
# ~/Dev/Videos/Edited/Final, the user's real folder. Give the test its own.
(_TMP / "out").mkdir()
(_TMP / "settings.json").write_text(json.dumps({"output_dir": str(_TMP / "out")}), encoding="utf-8")
os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"] = str(_TMP / "idea_generator.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import web_gui  # noqa: E402

OLD = ("# The Older Script About Apples\n\n"
       "Host: This is the script that was open before. It talks about apples and orchards.\n")
NEW = ("# The New Script About Bananas\n\n"
       "Host: This is the script Create just wrote. It talks about bananas and boats.\n")
OLD_FILE = "The Older Script About Apples.md"
OLD_BROLL = "| Timecode | Search term |\n|---|---|\n| 0:01 | apple orchard |"
LATER = ("# A Script Loaded Later About Cherries\n\n"
         "Host: This file was loaded after Create. It talks about cherries.\n")
LATER_FILE = "Cherries.md"

# Stand-ins: the writers (/create and its progress stream) and the run (/process-script).
# Every request the page sends to those two is kept in window._sent.
STANDINS = """(() => {
  window._alerts = [];
  window.alert = (m) => { window._alerts.push(String(m)); };
  window.confirm = () => true;
  window.prompt = () => '';
  window.ensureOutputDirSet = async () => true;
  window.remindSetCurrentPath = async () => true;
  window.persistGrokApiKey = async () => {};
  window._sent = [];
  const realFetch = window.fetch.bind(window);
  const reply = (o) => new Response(JSON.stringify(o), {status: 200, headers: {'Content-Type': 'application/json'}});
  window.fetch = async (url, opts) => {
    const u = String(url);
    if (u === '/create' || u === '/process-script') {
      window._sent.push({url: u, body: JSON.parse((opts && opts.body) || '{}')});
      return u === '/create' ? reply({success: true, session_id: 'test-create'})
                             : reply({success: false, error: 'Stopped by the test'});
    }
    return realFetch(url, opts);
  };
  window.EventSource = class {
    constructor(url) {
      this.url = url;
      setTimeout(() => this.onmessage && this.onmessage({data: JSON.stringify(window._complete)}), 30);
    }
    close() {}
  };
  return 1;
})()"""


def load_file_js(text: str, name: str) -> str:
    return ("(() => { window._loaded = false; "
            f"const f = new File([{json.dumps(text)}], {json.dumps(name)}, {{type: 'text/markdown'}}); "
            "loadFile({target: {files: [f], value: ''}}).then(() => { window._loaded = true; }); return 1; })()")


SHORTEN_JS = """(() => {
  openScriptProcessingModal();
  const title = (document.getElementById('spsScriptTitle') || {}).textContent || '';
  window._spsChecked.clear();
  window._spsChecked.add('shorten');
  spsRunSelectedStage();
  return title;
})()"""


async def wait_for(ch, expr: str, what: str, tries: int = 200) -> None:
    for _ in range(tries):
        if await ch.evaluate(expr):
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


async def last_run(ch, n: int) -> dict:
    await wait_for(ch, f"window._sent.filter(s => s.url === '/process-script').length >= {n}", "the Shorten run")
    return await ch.evaluate("window._sent.filter(s => s.url === '/process-script').slice(-1)[0].body")


def check_page() -> None:
    import explainer_video as xv
    if not xv.find_chrome():
        print("skip  page: no Chrome")
        return
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            await wait_for(ch, "document.readyState === 'complete' && typeof createScript === 'function' "
                               "&& typeof openScriptProcessingModal === 'function'", "the page")
            await ch.evaluate(STANDINS)
            # 1. The older script is open: loaded from a file, and it has a B-roll table.
            await ch.evaluate(load_file_js(OLD, OLD_FILE))
            await wait_for(ch, "window._loaded === true", "the older script to load")
            await ch.evaluate(f"window._currentBrollTable = {json.dumps(OLD_BROLL)}; 1")
            # 2. Create writes a new script.
            await ch.evaluate("(() => { document.getElementById('createTopic').value = 'Bananas'; "
                              f"window._complete = {{status: 'complete', message: 'done', script: {json.dumps(NEW)}, "
                              "script_title: 'The New Script About Bananas', script_id: 'new-script-id', "
                              "script_version: 'v1', stages_run: ['script']}; "
                              "window._run = createScript(); return 1; })()")
            await wait_for(ch, "window.currentScriptTitle === 'The New Script About Bananas' "
                               "&& document.getElementById('progress').style.display === 'none'", "Create to finish")
            # 3. Shorten in the Script Processor.
            title = await ch.evaluate(SHORTEN_JS)
            after_create = await last_run(ch, 1)
            # 4. A file loaded after Create wins.
            await ch.evaluate(load_file_js(LATER, LATER_FILE))
            await wait_for(ch, "window._loaded === true", "the later file to load")
            later_title = await ch.evaluate(SHORTEN_JS)
            after_load = await last_run(ch, 2)
            alerts = await ch.evaluate("window._alerts")
            return title, after_create, later_title, after_load, alerts
    try:
        title, after_create, later_title, after_load, alerts = asyncio.run(go())
    finally:
        srv.shutdown()

    sent = after_create
    assert sent["checkboxes"]["shorten_script"] is True, sent["checkboxes"]
    assert "bananas" in sent["script"] and "apples" not in sent["script"], sent["script"][:200]
    print("ok    Shorten right after Create sends the new script, not the one open before it")
    assert "The New Script About Bananas" in title, title
    print("ok    the Script Processor names the new script: " + title.strip())
    assert sent["script_filename"] == "", sent["script_filename"]
    assert sent["known_title"] == "The New Script About Bananas", sent["known_title"]
    print("ok    the shortened file is named after the new title, not the older file")
    assert not sent["broll_table_override"], sent["broll_table_override"]
    print("ok    the older script's B-roll table is not reused for the new one")
    assert "cherries" in after_load["script"] and after_load["script_filename"] == LATER_FILE, after_load
    assert "A Script Loaded Later About Cherries" in later_title, later_title
    print("ok    a file loaded after Create still wins")
    assert not [a for a in alerts if "Please" in a or "Error" in a], alerts
    saved = sorted(p.name for p in (_TMP / "out").rglob("*.md"))
    assert saved, "the created script was not saved in the test's own folder"


def check_sync() -> None:
    for rel in ("web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    print("ok    the container has the same code")


if __name__ == "__main__":
    check_page()
    check_sync()
    print("PASS  Process Script works on the script Create just wrote")
