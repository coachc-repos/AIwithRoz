"""↶ Undo / ↷ Redo in the Explainer.

User, 2026-12-04: "create an undo feature so I can undo the last few changes".

Every change to a video is a step that can be taken back, the last 20 of them, and done again
until something new is changed. A step is what the project held before the change: the project
keeps it when a save differs, in anything a person edits, from the save before.
- One action is one step: the saves of one running job, or saves a moment apart.
- Money spent, renders, the narration and its timing are not part of a step.
- A file a step removed is kept (undo/trash) so the undo brings it back.
- The steps survive a restart of the app.

No Claude and no network.

    python scriptcraft-app-v3/tests/test_undo.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_spots as tsp  # noqa: E402  (its settings and channel folders, its small project)

xv = tsp.xv


def _project(name: str = "p1"):
    d = Path(tempfile.mkdtemp(prefix="undo-")) / name
    d.mkdir()
    (d / "project.json").write_text(json.dumps({"title": "T", "current": 1, "audio_seconds": 60.0, "usage": {"cost": 1},
                                                "scenes3d": {"s01": {"spec": {"a": 1}}}}), encoding="utf-8")
    return xv.Project(d), d


def check_steps() -> None:
    keep = xv.UNDO_GROUP_S
    xv.UNDO_GROUP_S = 0.0                                   # (every save its own step, unless said)
    try:
        p, d = _project()
        assert p.undo_list() == {"steps": [], "count": 0, "redo": [], "redo_count": 0, "rev": 0}
        # Money spent, the narration, a render: saved, but not a step.
        p.data["usage"] = {"cost": 2}
        p.data["audio_seconds"] = 61.0
        p.data["renders"] = [{"file": "x.mp4"}]
        p.save()
        assert p.undo_list()["count"] == 0, "what was spent and the narration are not steps"
        p.data["scenes3d"]["s01"]["spec"]["a"] = 2
        p.data["usage"] = {"cost": 3}
        p.save()
        p.data["slide_spots"] = {"s02": "left-half"}
        p.save()
        p.data["film_look"] = "tilt"
        p.save()
        assert [q["label"] for q in p.undo_list()["steps"]] == ["look", "arrangement (s02)", "3D scenes (s01)"], p.undo_list()["steps"]
        # Undo takes the newest step back, one at a time; what was spent stays spent.
        assert p.undo()["label"] == "look" and "film_look" not in p.data
        assert p.undo()["label"] == "arrangement (s02)" and "slide_spots" not in p.data and p.data["scenes3d"]["s01"]["spec"]["a"] == 2
        assert p.data["usage"] == {"cost": 3} and p.data["audio_seconds"] == 61.0 and p.data["renders"], "not undone"
        assert (p.undo_list()["count"], p.undo_list()["redo_count"], p.undo_list()["rev"]) == (1, 2, 2)
        assert json.loads((d / "project.json").read_text())["scenes3d"]["s01"]["spec"]["a"] == 2, "an undo is saved"
        # Redo does them again, in the order they were made.
        assert p.undo(redo=True)["label"] == "arrangement (s02)" and p.data["slide_spots"] == {"s02": "left-half"}
        assert p.undo(redo=True)["label"] == "look" and p.data["film_look"] == "tilt" and p.undo_list()["redo_count"] == 0
        try:
            p.undo(redo=True)
            raise AssertionError("nothing to redo")
        except ValueError as e:
            assert "Nothing to redo" in str(e)
        # A new change after an undo: what was undone can no longer be done again.
        p.undo()
        p.data["span"] = [1, 2]
        p.save()
        st = p.undo_list()
        assert st["redo_count"] == 0 and [q["label"] for q in st["steps"]] == ["test span", "arrangement (s02)", "3D scenes (s01)"], st
        # The steps survive a restart: a project opened again has them.
        p2 = xv.Project(d)
        assert p2.undo_list()["count"] == 3 and p2.undo()["label"] == "test span" and "span" not in p2.data
        # The last UNDO_KEEP steps are kept; older ones go, with their kept states.
        for n in range(xv.UNDO_KEEP + 5):
            p2.data["values"] = {"n": n}
            p2.save()
        kept = sorted(f.name for f in (d / "undo").glob("*.json") if f.name != "index.json")
        assert p2.undo_list()["count"] == xv.UNDO_KEEP == 20 and len(kept) == 20, (p2.undo_list()["count"], len(kept))
        for _ in range(20):
            p2.undo()
        assert p2.data["values"] == {"n": 4}, "twenty steps back, no further"
        try:
            p2.undo()
            raise AssertionError("nothing to undo")
        except ValueError as e:
            assert "Nothing to undo" in str(e)
    finally:
        xv.UNDO_GROUP_S = keep
    print("ok    steps: a change a person makes is a step (money spent, the narration and renders are not); undo and redo go "
          "through them in order; a new change ends redo; twenty are kept; they survive a restart")


def check_one_action_one_step() -> None:
    # Saves a moment apart are one action, so one step, named for all of it.
    p, _d = _project("p2")
    p.data["span"] = [1, 2]
    p.save()
    p.data["span"] = [1, 3]
    p.save()
    p.data["values"] = {"a": 1}
    p.save()
    st = p.undo_list()
    assert st["count"] == 1 and st["steps"][0]["label"] == "test span, values (a)", st
    p.undo()
    assert "span" not in p.data and "values" not in p.data, "the whole action is taken back"
    # A change right after an undo is a step of its own (it does not join the step under it).
    keep = xv.UNDO_GROUP_S
    xv.UNDO_GROUP_S = 0.0
    try:
        p.data["film_look"] = "tilt"
        p.save()
    finally:
        xv.UNDO_GROUP_S = keep
    p.undo()
    p.data["brands"] = ["x"]
    p.save()
    assert [q["label"] for q in p.undo_list()["steps"]] == ["brands"], p.undo_list()["steps"]
    # A running job is one step however long it runs and however often it saves, named after the job.
    p, _d = _project("p3")
    xv._JOBS[p.id] = {"status": "running", "kind": "revise", "started": 123.0}
    keep = xv.UNDO_GROUP_S
    xv.UNDO_GROUP_S = 0.0
    try:
        for n, sid in enumerate(("s01", "s02", "s03")):
            p.data["scenes3d"][sid] = {"spec": {"a": 10 + n}}
            p.data["usage"] = {"cost": 5 + n}
            p.save()
        st = p.undo_list()
        assert st["count"] == 1 and st["steps"][0]["label"] == "Revise with Claude: 3D scenes (s01, s02, s03)", st
        xv._JOBS[p.id] = {"status": "done", "kind": "revise", "started": 123.0}
        p.data["scenes3d_pick"] = {"s01": "slide"}
        p.save()
        assert [q["label"] for q in p.undo_list()["steps"]] == ["scene type (s01)", "Revise with Claude: 3D scenes (s01, s02, s03)"]
        p.undo()
        p.undo()
        assert p.data["scenes3d"] == {"s01": {"spec": {"a": 1}}} and p.data["usage"] == {"cost": 7}, "the job's changes go; its cost stays"
    finally:
        xv.UNDO_GROUP_S = keep
        xv._JOBS.pop(p.id, None)
    # A new version of the slides names its step.
    label, keys = xv.undo_label({"current": 9, "versions": [{"n": 9}]},
                                {"current": 10, "approved": None, "versions": [{"n": 9}, {"n": 10, "kind": "layout", "note": "s01 presenter left tall"}]})
    assert label == "version 10: s01 presenter left tall" and "current" in keys, label
    assert xv.undo_label({"current": 10}, {"current": 9})[0] == "version 9 shown"
    print("ok    one action is one step: saves a moment apart, or all the saves of one job (named after it); a change "
          "after an undo is its own step; a new version names its step")


def check_files() -> None:
    """A file a step removed comes back with the undo, goes again with the redo, and is deleted for
    good when its step leaves the list."""
    p, d = _project("p4")
    media = d / "working" / "media"
    media.mkdir(parents=True)
    pic = media / "pic_one.png"
    pic.write_bytes(b"png-bytes")
    keep = xv.UNDO_GROUP_S
    xv.UNDO_GROUP_S = 0.0
    try:
        p.data["pictures"] = {"s02": {"file": "working/media/pic_one.png"}}
        p.save()
        p.data["pictures"] = {}
        p.save()
        xv._discard(p, pic)
        trash = d / "undo" / "trash"
        assert not pic.exists() and len(list(trash.iterdir())) == 1, "moved away, not deleted"
        p.undo()
        assert pic.read_bytes() == b"png-bytes" and p.data["pictures"]["s02"]["file"].endswith("pic_one.png") and not list(trash.iterdir())
        p.undo(redo=True)
        assert not pic.exists() and len(list(trash.iterdir())) == 1 and p.data["pictures"] == {}
        # Its step leaves the list (a new change after an undo; or twenty newer steps): the file goes for good.
        p.undo()
        p.undo()
        p.data["film_look"] = "tilt"
        p.save()
        assert not list(trash.iterdir()) and p.undo_list()["redo_count"] == 0
        # With no step just made, a discard is a plain delete (nothing would bring the file back).
        loose = media / "loose.png"
        loose.write_bytes(b"x")
        p._undo_state()["steps"][-1]["touched"] = 0
        xv._discard(p, loose)
        assert not loose.exists() and not list(trash.iterdir())
    finally:
        xv.UNDO_GROUP_S = keep
    src = (ROOT / APPS[0] / "explainer_video.py").read_text(encoding="utf-8")
    assert src.count("_discard(project, project.dir / old)") == 4 and "_discard(project, path)                      # (kept for the step's undo)" in src
    assert "project.discard(page)                    # (kept for the step's ↶ Undo)" in (ROOT / APPS[0] / "explainer_articles.py").read_text(encoding="utf-8")
    print("ok    files: a clip, a picture, a photo or an article page a step removed is kept; the undo puts it back, the "
          "redo takes it away again; it is deleted when its step leaves the list")


def check_app() -> None:
    import web_gui
    root = Path(tempfile.mkdtemp(prefix="undo-gui-"))
    title = "Undo test"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = tsp.make_project(root / "run" / "explainer" / pid, title)
    with p.lock:
        p.data["host"] = xv.planned_host()
        p.save()
    c = web_gui.app.test_client()

    def post(path, **body):
        r = c.post(f"/api/explainer/{pid}/{path}", json={"title": title, **body})
        return r, r.get_json()
    host_of = lambda d: next(m for m in d["slides"] if m["id"] == "s01").get("host") or ""     # noqa: E731
    keep = xv.UNDO_GROUP_S
    xv.UNDO_GROUP_S = 0.0
    try:
        r, d = post("layout", slide="s01", host="left-tall")
        assert r.status_code == 200 and host_of(d) == "left-tall"
        assert d["undo"]["count"] >= 1 and d["undo"]["steps"][0]["label"].startswith("version 2"), d["undo"]
        n = d["undo"]["count"]
        r, d = post("undo")
        assert r.status_code == 200 and d["success"] and host_of(d) == "" and d["current"] == 1, (d.get("error"), host_of(d))
        assert d["undo"]["count"] == n - 1 and d["undo"]["redo_count"] == 1 and d["note"].startswith("Undone: version 2")
        r, d = post("undo", action="redo")
        assert d["success"] and host_of(d) == "left-tall" and d["current"] == 2 and d["undo"]["redo_count"] == 0 and d["note"].startswith("Done again:")
        r, d = post("undo", action="redo")
        assert r.status_code == 400 and "Nothing to redo" in d["error"]
        # Not while something runs for the video.
        xv._JOBS[pid] = {"status": "running", "kind": "revise", "started": 1.0}
        r, d = post("undo")
        assert r.status_code == 409 and "running" in d["error"]
    finally:
        xv._JOBS.pop(pid, None)
        xv.UNDO_GROUP_S = keep
    gui = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    assert '@app.route("/api/explainer/<pid>/undo", methods=["POST"])' in gui and 'out["undo"] = p.undo_list()' in gui
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ('id="xvUndoBtn"', 'id="xvRedoBtn"', "function _xvUndoRender(s, running) {", "async function xvUndo(redo) {",
                   "_xvApi('/undo'), { title: _xv.title, action: redo ? 'redo' : 'undo' }",
                   "undo.textContent = '↶ Undo' + (u.count > 0 ? ' (' + u.count + ')' : '');",
                   "s.comprehension, s.credibility, (s.undo || {}).rev]);"):
        assert needle in ui, needle
    assert "xvUndo3d" not in ui, "one undo: the 3D edit's own button is gone"
    for name in ("explainer_video.py", "explainer_articles.py", "explainer_scenes3d.py", "web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the app: a change in the dialog is a step; ↶ Undo takes it back and ↷ Redo does it again; refused while "
          "something runs; the page shows both buttons with what is next and loads the preview again; both apps the same")


if __name__ == "__main__":
    check_steps()
    check_one_action_one_step()
    check_files()
    check_app()
    print("PASS  undo and redo")
