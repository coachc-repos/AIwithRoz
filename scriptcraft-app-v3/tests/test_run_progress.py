"""📊 Accurate progress bars (user, 2026-12-15: "I want an accurate progress bar on idea generation,
briefing creation, and script creation").

The bar's percent comes from what past runs took after each thing a run reaches (run_progress.py), not
from a fixed number per step. No model call here: made runs and the times in run_timings_seed.json.

    python scriptcraft-app-v3/tests/test_run_progress.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = tempfile.mkdtemp(prefix="xv-channel-")
TMP = Path(tempfile.mkdtemp(prefix="run-timings-"))
os.environ["SCRIPTCRAFT_RUN_TIMINGS_FILE"] = str(TMP / "run_timings.json")
os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"] = str(TMP / "ideas.json")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import run_progress as rp  # noqa: E402


class Time:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def fresh(seed: dict | None = None) -> None:
    """An empty history for this test, and the seed given (none: no seed)."""
    rp.PATH.unlink(missing_ok=True)
    rp.SEED = TMP / "seed.json"
    rp.SEED.write_text(json.dumps(seed or {}))
    rp.RECORD = True


def check_clock() -> None:
    fresh()
    now = Time()
    # No run was ever timed: no percent of its own; the caller's fixed number is used, never 100.
    c = rp.RunClock("script", "a", now)
    assert c.snapshot()["pct"] is None and c.snapshot(fallback=18)["pct"] == 18 and not c.snapshot()["timed"]
    assert c.snapshot(fallback=100)["pct"] == rp.TOP
    # A run of 100 s: start, "think" at 10 s, "write" at 60 s.
    c = rp.RunClock("script", "a", now)
    now.t += 10; c.mark("think")
    now.t += 50; c.mark("write"); c.mark("write")
    now.t += 40; c.finish(True)
    assert c.snapshot()["pct"] == 100.0
    saved = json.loads(rp.PATH.read_text())["runs"]["script"][0]
    assert saved["total"] == 100.0 and saved["marks"] == {"main|start": 0.0, "main|think": 10.0, "main|write": 60.0}, saved

    # The next run: the bar is the time gone over the time gone plus the time left.
    c = rp.RunClock("script", "a", now)
    s = c.snapshot()
    assert s["pct"] == 0.0 and s["eta"] == 100 and s["timed"], s
    now.t += 5
    s = c.snapshot()
    assert s["pct"] == 5.0 and s["eta"] == 95, s
    # This run reaches "think" late (20 s, not 10): 90 s are still left, so 20 of 110.
    now.t += 15; c.mark("think")
    s = c.snapshot()
    assert s["eta"] == 90 and abs(s["pct"] - 100 * 20 / 110) < 0.1, s
    # It reaches "write" early: 40 s left of 30 + 40.
    now.t += 10; c.mark("write")
    s = c.snapshot()
    assert s["eta"] == 40 and abs(s["pct"] - 100 * 30 / 70) < 0.1, s
    # A mark no run before had: the estimate goes on from the last one.
    now.t += 10; c.mark("new thing")
    assert c.snapshot()["eta"] == 30
    # Later than the runs before: the percent holds (it never goes back, never reaches 100), and says so.
    now.t += 25
    before = c.snapshot()["pct"]
    now.t += 60
    s = c.snapshot()
    assert s["late"] and before <= s["pct"] < 100 and s["pct"] <= rp.TOP, (before, s)
    held = s["pct"]
    now.t += 200
    assert c.snapshot()["pct"] >= held and c.snapshot()["pct"] <= rp.TOP
    c.finish(False)                                   # a run that failed adds no times
    assert len(json.loads(rp.PATH.read_text())["runs"]["script"]) == 1

    # The wait for the user does not count.
    c = rp.RunClock("script", "a", now)
    now.t += 10; c.mark("think"); c.pause()
    now.t += 500
    s = c.snapshot()
    assert s["paused"] and s["elapsed"] == 10 and s["eta"] == 90, s
    c.resume(); now.t += 1
    assert c.snapshot()["elapsed"] == 11 and not c.snapshot()["paused"]

    # Other settings: this machine's runs of the kind are used when none has the same settings.
    assert rp.RunClock("script", "other", now).snapshot()["eta"] == 100
    # Runs with the same settings decide alone: a mark none of them reached is not taken from other runs.
    hist = ([{"sig": "a", "total": 100.0, "marks": {"main|start": 0.0}},
             {"sig": "b", "total": 900.0, "marks": {"main|start": 0.0, "main|x": 100.0}}], [])
    assert rp.learned(hist, "a", "main|start") == 100.0 and rp.learned(hist, "a", "main|x") is None
    assert rp.learned(hist, "c", "main|x") == 800.0 and rp.learned(([], hist[0]), "b", "main|x") == 800.0
    assert rp.RunClock("brief", "", now).snapshot()["pct"] is None            # another kind: nothing known

    # Not the real app (a test that loads it): nothing is kept.
    rp.RECORD = False
    c = rp.RunClock("script", "a", now); now.t += 30; c.finish(True)
    assert len(json.loads(rp.PATH.read_text())["runs"]["script"]) == 1
    rp.RECORD = True
    print("ok   the clock: time gone over time gone plus time left; a late run holds; a wait does not count")


def check_tracks() -> None:
    # Two models write side by side (ideas): the one that has more left decides.
    fresh()
    now = Time()
    c = rp.RunClock("ideas", "", now)
    now.t += 5; c.mark("write"); c.mark("start", "claude"); c.mark("start", "grok")
    now.t += 40; c.mark("written", "grok")
    now.t += 30; c.mark("scored", "grok", end=True)
    now.t += 45; c.mark("idea5", "claude")
    now.t += 40; c.mark("written", "claude")
    now.t += 60; c.mark("scored", "claude", end=True); c.mark("save")
    now.t += 2; c.finish(True)                        # 222 s
    c = rp.RunClock("ideas", "", now)
    now.t += 5; c.mark("write"); c.mark("start", "claude"); c.mark("start", "grok")
    assert c.snapshot()["eta"] == 217
    now.t += 20; c.mark("written", "grok")            # Grok is early; Claude's part decides
    assert c.snapshot()["eta"] == 197, c.snapshot()
    now.t += 20; c.mark("scored", "grok", end=True)
    assert c.snapshot()["eta"] == 177
    now.t += 30; c.mark("idea5", "claude")            # Claude is early (75 s, not 120): 102 s left after idea 5
    assert c.snapshot()["eta"] == 102, c.snapshot()
    print("ok   two models side by side: the one with more left decides the bar")


def check_seed_accuracy() -> None:
    """How right the bar is on the real runs in the seed: each run is played again against the
    others, and the bar is read every 5 seconds. The old fixed numbers are measured the same way."""
    seed = json.loads((ROOT / APPS[0] / "run_timings_seed.json").read_text())
    for kind in ("script", "brief", "ideas"):
        assert len(seed["runs"][kind]) >= 3, kind
        for r in seed["runs"][kind]:
            assert r["total"] >= 30 and r["marks"].get("main|start") == 0.0
            assert all(isinstance(v, (int, float)) and 0 <= v <= r["total"] for v in r["marks"].values())
    runs = seed["runs"]["script"]
    err_new, err_old, n = 0.0, 0.0, 0
    for i, run in enumerate(runs):
        fresh({"runs": {"script": runs[:i] + runs[i + 1:]}})
        rp.RECORD = False
        now = Time()
        c = rp.RunClock("script", run["sig"], now)
        todo = sorted((t, k.split("|", 1)[1]) for k, t in run["marks"].items() if k != "main|start")
        fixed, t = 0.0, 0.0
        while t < run["total"]:
            while todo and todo[0][0] <= t:
                _, key = todo.pop(0)
                c.mark(key)
                if key.startswith("p") and key[1:].isdigit():
                    fixed = float(key[1:])               # what the bar showed before: the step's fixed number
            true = 100.0 * t / run["total"]
            err_new += abs(c.snapshot()["pct"] - true)
            err_old += abs(fixed - true)
            n += 1
            t += 5.0
            now.t = 1000.0 + t
    err_new, err_old = err_new / n, err_old / n
    assert err_new < 12.0, err_new
    assert err_new < err_old / 2, (err_new, err_old)
    print(f"ok   on the {len(runs)} real script runs in the seed the bar is {err_new:.1f} points from the truth "
          f"on average (the fixed numbers were {err_old:.1f} points off)")


def check_server() -> None:
    fresh({"runs": {"script": [{"sig": "s", "total": 100.0, "marks": {"main|start": 0, "main|p18": 10, "main|w200": 60,
                                                                       "main|w400": 80, "main|p90": 98}}],
                    "brief": [{"sig": "", "total": 50.0, "marks": {"main|start": 0, "main|search1": 5, "main|c500": 30}}]}})
    import web_gui  # noqa: PLC0415
    assert web_gui._run_progress is rp
    # A script run: every update carries the timed percent, the seconds left and the step's own number.
    st = web_gui.ProgressStreamer("t1")
    st.send_update("no clock yet", 5)
    assert json.loads(st.events[-1])["progress"] == 5 and "eta" not in json.loads(st.events[-1])
    st.start_clock("script", "s")
    st.send_update("🅿️ Pro writer: streaming…", 18)
    u = json.loads(st.events[-1])
    assert u["fixed"] == 18 and u["eta"] == 90 and u["progress"] < 5 and u["timed"], u
    st.send_update("📝 writing… ~415 spoken words", 55)          # 400 words: 20 s left in the run before
    u = json.loads(st.events[-1])
    assert u["eta"] == 20 and {"main|w200", "main|w400", "main|p55"} <= set(st.clock.marks), (u, st.clock.marks)
    assert "main|m:pro writer" in st.clock.marks and "main|m:writing spoken" in st.clock.marks, st.clock.marks
    st.send_update("⚠️ Something odd happened", 55)                # a warning is no mark
    assert not any("something" in k for k in st.clock.marks)
    f = st.clock_fields()
    assert f["eta"] == 20 and "progress" in f and f["paused"] is False
    st.clock.pause()
    assert st.clock_fields()["paused"] is True
    st.clock.resume()
    st.result = {"success": True}
    st.send_update("✅ Script creation complete!", 100)
    u = json.loads(st.events[-1])
    assert u["progress"] == 100 and u["done"] and st.clock.done
    # The stream and the state answer carry the bar; the hook pick stops the clock.
    gui = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    for needle in ("progress_msg.update(streamer.clock_fields(", "'status': 'keepalive', **streamer.clock_fields()",
                   '_clock.pause()', '_clock.resume()', '_clock.mark("picked" if before else "picked_after")',
                   '"script-test" if test_mode else "script-quick" if quick_test else "script",', 'start_clock("process", ',
                   '_run_progress.RECORD = os.environ.get("SCRIPTCRAFT_RUN_TIMINGS", "1") != "0"'):
        assert needle in gui, needle

    # Claude's reply as it comes in: each web search and each piece of text.
    class Ev:
        def __init__(self, type, text="", block=None):
            self.type, self.text, self.content_block = type, text, block

    class Block:
        def __init__(self, type, text=""):
            self.type, self.text = type, text

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def __iter__(self):
            return iter([Ev("content_block_start", block=Block("server_tool_use")), Ev("text", "abc"),
                         Ev("content_block_start", block=Block("server_tool_use")), Ev("text", "def")])

        def get_final_message(self):
            m = type("M", (), {})()
            m.content, m.stop_reason, m.usage = [Block("text", "abcdef")], "end_turn", None
            return m

    class Client:
        class messages:  # noqa: N801
            @staticmethod
            def stream(**kw):
                return Stream()

    got = []
    old = web_gui._get_anthropic_client
    web_gui._get_anthropic_client = lambda timeout=60.0: Client()
    try:
        out = web_gui._anthropic_complete("s", "u", stream=True, on_progress=lambda k, v: got.append((k, v)))
    finally:
        web_gui._get_anthropic_client = old
    assert out == "abcdef" and got == [("search", 1), ("text", "abc"), ("search", 2), ("text", "def")], (out, got)

    # The brief: the page gives an id and asks for the bar while the request is open.
    c = web_gui.app.test_client()
    assert c.get("/api/run-clock/none").status_code == 404
    clock = rp.open_clock("b1", "brief", "")
    clock.mark("search1")
    d = c.get("/api/run-clock/b1").get_json()
    assert d["success"] and d["eta"] == 45 and d["progress"] is not None and d["done"] is False, d
    clock.finish(True)
    assert c.get("/api/run-clock/b1").get_json()["progress"] == 100.0

    # An idea run: the job has a clock, the status answer carries the bar, the run's marks are kept.
    seen = {}

    def work(progress, clock=None):
        seen["clock"] = clock
        clock.mark("write"); clock.mark("start", "claude"); clock.mark("idea1", "claude")
        seen["status"] = c.get("/api/ideas/generate/" + seen["id"]()).get_json()
        time.sleep(2.1)
        return {"success": True, "ideas": [{}]}, 200

    ids = []
    seen["id"] = lambda: ids[0]
    import threading  # noqa: PLC0415
    gate = threading.Event()
    real = work

    def gated(progress, clock=None):
        gate.wait(5)
        return real(progress, clock)

    ids.append(web_gui._idea_job_start(gated, "label", "request||auto"))
    gate.set()
    for _ in range(80):
        d = c.get("/api/ideas/generate/" + ids[0]).get_json()
        if not d.get("running"):
            break
        time.sleep(0.1)
    assert d.get("success") and not d.get("running"), d
    assert seen["clock"] is not None and "progress" in seen["status"] and "eta" in seen["status"], seen["status"]
    kept = json.loads(rp.PATH.read_text())["runs"]["ideas"][-1]
    assert kept["sig"] == "request||auto" and "claude|idea1" in kept["marks"] and kept["total"] >= 2.0, kept
    for needle in ('mark(f"idea{k}", "claude")', 'mark("written", who, end=not got[who])', 'mark("scored", who, end=True)',
                   'clock.mark(f"c{k * 500}")', 'on_progress=on_progress'):
        assert needle in gui, needle
    print("ok   the server: script updates, the keepalive, the brief and the idea job carry the timed bar")


def check_page_and_copies() -> None:
    html = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ("window._clockSet = function", "window._clockNow = function", "window._barPaint = function",
                   "window._requestBar = function", 'id="runBar"', 'id="ideaGenBar"', "progress_id: barId",
                   "if (status === 'keepalive') { window._clockSet(run, got); return; }", "'taking longer than usual'",
                   "if (run) window._clockSet(run, d);"):
        assert needle in html, needle
    assert html.count("progress_id: barId") == 2 and html.count("barOff();") == 2       # both brief buttons
    assert "(about 3 to 4 minutes)" not in html and "~15-30s" not in html, "the bar says how long, not a fixed guess"
    for rel in ("run_progress.py", "run_timings_seed.json", "web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    docker = (ROOT / APPS[1] / "Dockerfile").read_text()
    assert "run_progress.py run_timings_seed.json" in docker
    cloud = (ROOT / APPS[1] / "container_app.py").read_text()
    assert "web_gui._run_progress.on_saved = _upload_timings_to_blob" in cloud and "_restore_timings_from_blob()" in cloud
    print("ok   the page draws the bars; the cloud app has the same files and keeps the times in storage")


if __name__ == "__main__":
    check_clock()
    check_tracks()
    check_seed_accuracy()
    check_server()
    check_page_and_copies()
    print("\nall run progress checks passed")
