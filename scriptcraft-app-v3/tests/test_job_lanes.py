"""🧵 Explainer jobs in lanes (user, 2026-12-17: "file long running tasks of the explainer into agent so I can work on
multiple things as once e.g. render 4K, broll, style changes"): a render reads a frozen copy in its own lane, b-roll has
its own lane, a task whose lane is busy waits its turn, and the page lists them all."""
import os, sys, tempfile, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
import explainer_video as xv

p = xv.ensure_sample_project(tmp, "Lanes test")
log = lambda *a, **k: None
gate = {k: threading.Event() for k in ("edit", "render", "render2", "broll")}
order = []


def task(name):
    def fn(proj, cancel, status):
        order.append("start " + name)
        status("go", name + " going", 0.5)
        while not gate[name].wait(0.02):
            if cancel.is_set():
                raise xv.Cancelled()
        order.append("end " + name)
        return {"message": name + " done"}
    return fn


def wait(test, secs=5.0):
    end = time.time() + secs
    while time.time() < end:
        if test():
            return True
        time.sleep(0.02)
    return False

# ---- three lanes go at once; the video is "busy" for hand edits only while the edit lane runs
assert xv.start_job(p, "revise", task("edit"), log) is True
assert xv.start_job(p, "render-final", task("render"), log, lane="render", queue=True, label="4K render of v1") is True
assert xv.start_job(p, "broll", task("broll"), log, lane="broll", label="B-roll for 2 scene(s)") is True
assert wait(lambda: len(order) == 3), order
assert xv.job_running(p.id) and xv.job_running(p.id, "render") and xv.job_running(p.id, "broll")
assert xv.start_job(p, "revise", task("edit"), log) is False, "a second edit is refused unless it may wait"
assert xv.start_job(p, "broll", task("broll"), log, lane="broll") is False
# ---- a second render waits its turn, is listed, and starts by itself
assert xv.start_job(p, "render-sample", task("render2"), log, lane="render", queue=True, label="Sample clip of v1") == "queued"
rows = {j["label"]: j for j in xv.jobs_of(p.id)}
assert rows["4K render of v1"]["status"] == "running" and rows["4K render of v1"]["progress"] == 0.5
assert rows["Sample clip of v1"]["status"] == "queued" and rows["B-roll for 2 scene(s)"]["lane"] == "broll"
assert all(j["title"] == "Lanes test" and j["pid"] == p.id for j in rows.values())
assert not any(j["lane"] == "" for j in rows.values()), "the edit lane is the page's own job"
assert any(j["lane"] == "" and j["kind"] == "revise" for j in xv.all_jobs()), "the Runs list has the edit lane too"
gate["edit"].set()
assert wait(lambda: not xv.job_running(p.id)) and xv.job_running(p.id, "render"), "the edit ended; the render goes on"
assert p.data.get("status") == "done"
gate["render"].set()
assert wait(lambda: "start render2" in order), order
assert xv.job_status(p.id, "render")["kind"] == "render-sample" and xv.job_running(p.id, "render")
# ---- stop: a lane's job, and a task that is still waiting
assert xv.start_job(p, "render-review", task("render"), log, lane="render", queue=True, label="1080p review of v1") == "queued"
qid = next(j["id"] for j in xv.jobs_of(p.id) if j["status"] == "queued")
assert xv.drop_queued(p.id, qid) and not any(j["status"] == "queued" for j in xv.jobs_of(p.id))
assert xv.cancel_job(p.id, "render") and wait(lambda: xv.job_status(p.id, "render").get("status") == "cancelled")
assert xv.cancel_job(p.id, "broll") and wait(lambda: not xv.job_running(p.id, "broll"))
done = [j for j in xv.jobs_of(p.id) if j["lane"] == "render"]
assert len(done) == 1 and done[0]["status"] == "cancelled", "a finished lane job stays in the list for a while"

# ---- a render reads a frozen copy: edits after it was asked for do not reach it; its record reaches the video
compiled = p.compile()
frozen = xv.FrozenProject(p)
title0, n_renders = frozen.data.get("title"), len(p.data.get("renders") or [])
p.data["title"] = "Changed while rendering"
p.data["current_note"] = "edit"
p.save()
p._compiled = None
assert frozen.data.get("title") == title0 and frozen.compile() is compiled, "the copy is as the video was"
assert frozen.dir == p.dir and frozen.page_tag and frozen.job_key == p.id + "#render"
page = xv.write_page(frozen, compiled, "render", f"render_v001{frozen.page_tag}.html")
assert page.is_file() and page.name != "render_v001.html", "its own page file: another job cannot rewrite it"
frozen.data.setdefault("renders", []).append({"kind": "final", "created": 123.5, "files": []})
frozen.save()
assert len(p.data["renders"]) == n_renders + 1 and p.data["title"] == "Changed while rendering", "only the render's record is added"
frozen.save()
assert len(p.data["renders"]) == n_renders + 1, "once"
frozen.close()
assert not page.exists()

# ---- one render at a time on the computer; a waiting one can be stopped
held = xv.render_turn(threading.Event(), lambda *a, **k: None).__enter__()
said, stop = [], threading.Event()
def second():
    try:
        with xv.render_turn(stop, lambda stage, msg, pr: said.append(msg)):
            said.append("in")
    except xv.Cancelled:
        said.append("stopped")
t = threading.Thread(target=second); t.start()
assert wait(lambda: any("Waiting for another render" in s for s in said), 4.0), said
stop.set(); t.join(4.0)
assert said[-1] == "stopped"
held.__exit__(None, None, None)
with xv.render_turn(threading.Event(), lambda *a, **k: None):
    pass

# ---- the routes and the page
gui = (ROOT / "web_gui.py").read_text()
assert 'lane="render", queue=True' in gui and "_xv.FrozenProject(p)" in gui and "_xv.render_turn(cancel, status)" in gui
assert 'lane="broll"' in gui and '"jobs": jobs_now' in gui and '"explainer": videos' in gui
assert '_xv.job_running(p.id, "render")' in gui, "the narration is not read again under a render"
tpl = (ROOT / "templates/index.html").read_text()
assert 'id="xvJobs"' in tpl and "function _xvRenderJobs(prev)" in tpl and "function xvJobStop(btn)" in tpl and "window._runsVideos" in tpl
for f in ("explainer_video.py", "web_gui.py", "templates/index.html"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  explainer jobs in lanes: render from a frozen copy, b-roll beside an edit, a queue, one list")

# ---- Runs list (the user, 2026-12-18: "it covers up the x to close this dialog -- also the show button doesn't seem
# to do anything"): a going video job has its ✕, and Show brings the job's line into view and marks it
_tpl = (Path(__file__).resolve().parents[1] / "templates" / "index.html").read_text(encoding="utf-8")
assert "row.x.style.display = live && run.kind !== 'video' ? 'none' : '';" in _tpl
assert "seen('xvJobs') || seen('xvStatus') || seen('xvProgress')" in _tpl and "el.scrollIntoView({ block: 'center'" in _tpl
print("PASS Runs list: ✕ on a going video job, Show marks the job's line")

# ---- A job that ends while the page's answer is put together (found 2026-12-27: the answer said "done" beside a
# list without the finished file, because the results were read first and the job last).
import web_gui  # noqa: E402
import test_video_slides as tv  # noqa: E402
q = tv.make_project(tmp / "race" / "explainer" / xv.new_project_id(), "Race")
go = threading.Event()


def short(proj, cancel, status):
    go.wait(5)
    with proj.lock:
        proj.data["renders"] = [*(proj.data.get("renders") or []), {"kind": "sample", "files": [{"path": "x.mp4"}]}]
    return {"message": "done"}


assert xv.start_job(q, "render-sample", short, log, lane="render") is True
_settle = web_gui._xv_demo_settle


def ends_now(proj):          # (the first thing the answer does: the job ends right there)
    go.set()
    assert wait(lambda: not xv.job_running(q.id, "render"))
    return _settle(proj)


web_gui._xv_demo_settle = ends_now
try:
    first = web_gui._xv_state(q)
finally:
    web_gui._xv_demo_settle = _settle
assert first["jobs"][0]["status"] == "running" or first["renders"], "never done without its file"
assert first["jobs"][0]["status"] == "running", "the job is read before what it makes, so the page looks again"
again = web_gui._xv_state(q)
assert again["jobs"][0]["status"] == "done" and again["renders"][-1]["files"], again["jobs"]
print("PASS  a job that ends while the page's answer is made is not called done before its file is listed")
