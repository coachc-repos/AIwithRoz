"""🚀 Everything a build needs is made with it, by the server (user, 2026-12-21: "make sure when making the 2min
clip and then eventually the full video that all elements are immediately rendered b-roll, cartoon images, cartoon
animiations, 3D models so I don't need them in a separate step"). Nothing is paid here: the routes are stand-ins."""
import json, os, sys, tempfile, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ.pop("SCRIPTCRAFT_AUTO_MEDIA", None)
import web_gui as g
import explainer_scenes3d as s3d

# the switch: only a build that asks, and never with the kill switch
assert g._xv_auto_wanted({"auto_media": True}) and not g._xv_auto_wanted({}) and not g._xv_auto_wanted({"auto_media": False})
os.environ["SCRIPTCRAFT_AUTO_MEDIA"] = "0"
assert not g._xv_auto_wanted({"auto_media": True})
os.environ.pop("SCRIPTCRAFT_AUTO_MEDIA")


class P:
    id = "p1"
    def __init__(self): self.data = {"current": "v1", "title": "T"}


proj, logs, calls = P(), [], []
g._xv_log = lambda m, *a, **k: logs.append(m)
running = {"": False, "draw": False, "anim": False}
g._xv.job_running = lambda pid, lane="": running[lane]
g._xv_project = lambda title, pid: proj
state = {"toon_draw": {"missing": 6, "pictures": 6, "running": False}, "toon_anim": {"can": 0},
         "broll": {"on": True, "picks": ["s03", "s07"], "running": False}}
g._xv_state = lambda p: json.loads(json.dumps(state))


class Web:
    def post(self, path, json=None, headers=None):
        calls.append((path.rsplit("/", 1)[1], dict(json)))
        kind = calls[-1][0]
        if kind == "toon-draw" and not json.get("animate"):
            running["draw"] = True                         # the drawings run for a moment, then the shots can move
            def done():
                time.sleep(0.3); state["toon_draw"]["missing"] = 0; state["toon_anim"]["can"] = 6; running["draw"] = False
            threading.Thread(target=done, daemon=True).start()
        class R:
            def get_json(self_): return {"success": True}
        return R()


g.app.test_client = lambda: Web()

# 1. not wanted: nothing at all
made = []
s3d.people_missing = lambda p: ["Elon Musk"]
s3d.things_missing = lambda p: ["Cybercab"]
s3d.make_models = lambda p, client, cancel, status, log: made.append(1) or {"message": "2 3D model(s) made."}
g._xv_auto_media_after_job(proj, object(), wanted=False)
assert not made and not calls and "p1" not in g._XV_AUTO

# 2. wanted: the models in the job, then the lanes, then the animation after the drawings
g._xv_auto_media_after_job(proj, object(), wanted=True)
assert made == [1], "the missing 3D figures and models are made inside the build's job"
g._XV_AUTO["p1"].join(timeout=20)
assert not g._XV_AUTO["p1"].is_alive()
kinds = [(k, bool(b.get("animate"))) for k, b in calls]
assert kinds == [("toon-draw", False), ("broll", False), ("post-videos", False), ("toon-draw", True)], kinds
assert calls[1][1] == {"title": "T", "action": "make", "slides": ["s03", "s07"]}, calls[1]
assert any("Started by themselves with the build" in m and "6 cartoon picture(s)" in m and "b-roll for 2 scene(s)" in m for m in logs), logs
assert any("Grok animates 6 shot(s)" in m for m in logs), logs

# 3. nothing missing: nothing is started twice, no model call
calls.clear(); made.clear(); logs.clear()
s3d.people_missing = lambda p: []; s3d.things_missing = lambda p: []
state.update(toon_draw={"missing": 0, "running": False}, toon_anim={"can": 0}, broll={"on": True, "picks": [], "running": False})
out = g._xv_auto_media("p1", "T", wait=1, pause=0.05)
assert not made and [k for k, _ in calls] == ["post-videos"], calls      # (the posts' route itself says when there is nothing)

# 4. a build still running after the wait: nothing is started
calls.clear(); running[""] = True
clock = [0.0]
def tick(): clock[0] += 200.0; return clock[0]
import types
g.time = types.SimpleNamespace(time=tick, sleep=lambda s: None)
try:
    assert g._xv_auto_media("p1", "T", wait=0, pause=0.01) == {"started": []} and not calls
finally:
    g.time = time; running[""] = False

# 5. the three builds send it on; a model failure never fails the build
src = (ROOT / "web_gui.py").read_text(encoding="utf-8")
assert src.count("_xv_auto_media_after_job(") == 4 and src.count("auto_media = _xv_auto_wanted(data)") == 3
def boom(*a, **k): raise RuntimeError("Meshy is down")
s3d.people_missing = lambda p: ["Elon Musk"]; s3d.make_models = boom
g._xv_models_after_job(proj, object())
assert any("3D models not made with the build" in m for m in logs), logs
print("OK auto media")
