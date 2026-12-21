"""✏️ Revise with Claude on 3D scenes.

User, 2026-12-04: "I want to also make sure the 'revise with claude' allows me to make adjustments
to 3D scenes without having to recode things."

Notes typed in the Revise box change the 3D scenes themselves:
- In Model world the app lays the things out and moves the camera by its own rules, so the edit is
  told what each field really does there (order by the words, one spot and one life for a thing,
  marks on things, closeup and look_at for the camera), not the plain stage's x, z and camera list.
- Claude sees the rest of each scene's place and may change a shared thing there too.
- closeup and look_at reach the page; the camera goes nearer and onto the thing, slowly.
- One ↺ Undo puts the scenes back; the notes stay with a section and go into a later rebuild.
- "All 3D scenes" changes every 3D scene by the same notes; the script and slides stay.

No Claude and no network (the Claude call is stubbed); Chrome is used when it is installed.

    python scriptcraft-app-v3/tests/test_revise_3d.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = tempfile.mkdtemp(prefix="revise3d-channel-")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_scenes3d as ts  # noqa: E402
import explainer_models3d as m3d  # noqa: E402

m3d.meshy_key = lambda: ""
m3d.xai_key = lambda: ""
xv, s3d = ts.xv, ts.s3d
NOTE = "Make the forecast report larger and go in closer on it"
REST = "THE REST OF THEIR PLACE (the sections that play in the same continuous scene"


def o(key, kind, x, z, size=1.0, text="", at="+0.2", lift=0.0):
    return {"key": key, "kind": kind, "x": x, "z": z, "lift": lift, "size": size, "turn": 0, "color": "", "label": "",
            "text": text, "logo": "", "shape": "", "at": at, "enter": "pop", "loop": "none", "moves": [],
            "leave": "", "leave_how": "shrink"}


def things(rep=1.0):
    return [o("cal", "calendar", -3.0, 0.4, 1.0, "2027", "+0.1"), o("rep", "sheet", -1.0, 0.4, rep, "Forecast | One line", "+0.5"),
            o("chart", "chart", 1.0, 0.4, 1.0, "A 3, B 5", "+0.9"), o("news", "newspaper", 3.0, 0.4, 1.0, "DELAYED", "+1.3")]


def spec(objs, place="desk", **more):
    return {"kicker": "THE DESK", "title": "On the desk", "setting": "desk", "place": place, "objects": objs, "links": [],
            "camera": [{"at": "start", "focus": "all", "zoom": 1, "orbit": 0, "shot": "wide"}], **more}


def stored(sp):
    return s3d.modelize(s3d.clean_spec(sp))


def _project(look="model-world"):
    p = ts.FakeProject(ts.RAW)
    p.data["film_look"] = look
    p.data["scenes3d_pick"] = {"s01": "scene", "s02": "scene", "s03": "scene"}
    srcs = s3d.scene_sources(p)
    p.data["scenes3d"] = {"s01": {"src": srcs["s01"], "spec": stored(spec([o("sign", "sign", 0, 0.5, 1.0, "MARKETS")], "intro")), "made": 100.0},
                          "s02": {"src": srcs["s02"], "spec": stored(spec(things()[:2])), "made": 100.0},
                          "s03": {"src": srcs["s03"], "spec": stored(spec(things())), "made": 100.0}}
    return p


class Claude:
    """The Claude call, stubbed: answers with `reply` and keeps what it was sent."""

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def __enter__(self):
        self.keep = (xv.claude_call, xv._context_blocks)

        def call(client, blocks, *, max_tokens, schema=None, progress=None, cancel=None, on_start=None):
            assert schema in (s3d.SCHEMA, s3d.SCHEMA_WORLD)
            self.calls.append(blocks)
            reply = self.reply(len(self.calls)) if callable(self.reply) else self.reply
            return {"text": json.dumps({"scenes": reply, "props": []}), "usage": {"output_tokens": 3}, "stop_reason": "end_turn"}

        xv.claude_call = call
        xv._context_blocks = lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
        return self

    def __exit__(self, *a):
        xv.claude_call, xv._context_blocks = self.keep

    def task(self, n=0):
        return self.calls[n][-1]["text"]


quiet = (lambda *a, **k: None, lambda m, *a: None)


def check_fields() -> None:
    sp = s3d.clean_spec(spec(things(), closeup=9, look_at="rep"))
    assert sp["closeup"] == s3d.CLOSEUP_MAX == 1.6 and sp["look_at"] == "rep"
    assert s3d.clean_spec(spec(things(), closeup=0.1))["closeup"] == s3d.CLOSEUP_MIN == 0.75
    plain = s3d.clean_spec(spec(things(), look_at="nobody"))
    assert plain["closeup"] == 1 and plain["look_at"] == "", "as the app frames it; an unknown thing is no thing"
    scene = s3d.SCHEMA["properties"]["scenes"]["items"]
    assert {"closeup", "look_at"} <= set(scene["required"]) and scene["properties"]["closeup"] == {"type": "number"}
    # They reach the page: how near, and which object (its index among the scene's objects).
    p = _project()
    p.data["scenes3d"]["s03"]["spec"] = stored(spec(things(), closeup=1.4, look_at="news"))
    sc = {x["id"]: x for x in s3d.payload(p, p.compile())}
    assert sc["s03"]["closeup"] == 1.4 and sc["s03"]["look"] == 3 and sc["s03"]["objects"][3]["key"] == "news"
    assert sc["s02"]["closeup"] == 1 and sc["s02"]["look"] == -1, "a scene from before the fields: as the app frames it"
    ref = s3d._reference(s3d.MODEL_WORLD)
    assert "THE CAMERA IS THE APP'S" in ref and "closeup (1 = as the app frames it" in ref and "look_at (the key of the one object" in ref
    assert "in every other look return closeup 1 and look_at" in s3d._reference("tilt") and "THE CAMERA IS THE APP'S" not in s3d._reference("tilt")
    print("ok    closeup and look_at: clamped, an unknown thing dropped, required of Claude, sent to the page; "
          "the Model world rules say the camera is the app's and these two fields steer it")


def check_edit() -> None:
    p = _project()
    before = json.loads(json.dumps(p.data["scenes3d"]))
    assert s3d.editable(p, ["s01", "s02", "s03"]) == ["s01", "s02", "s03"] and s3d.summary(p)["undo"] is None
    assert s3d._place_mates(p.data["scenes3d"], ["s02"], ["s01", "s02", "s03"]) == ["s03"], "the same unbroken place only"
    reply = [dict(spec(things(1.6)[:2], closeup=1.35, look_at="rep"), id="s02", keep_slide=False),
             dict(spec(things(1.6)), id="s03", keep_slide=False),
             dict(spec([o("sign", "sign", 0, 0.5, 2.0, "OTHER")], "intro"), id="s01", keep_slide=False)]
    with Claude(reply) as c:
        res = s3d.revise_scenes_3d(p, None, None, *quiet, ids=["s02"], feedback=NOTE, stills={"s02": b"png", "s03": b"x"})
    assert res["changed"] == ["s02", "s03"], res
    assert "s03 shares a thing with what you changed" in res["message"] and "↶ Undo puts them back" in res["message"], res["message"]
    store = p.data["scenes3d"]
    a, b = store["s02"], store["s03"]
    assert a["spec"]["closeup"] == 1.35 and a["spec"]["look_at"] == "rep" and a["spec"]["objects"][1]["size"] == 1.6
    assert a["notes"] == [NOTE] and a["edited"] == NOTE and a["made"] > 100.0
    assert b["spec"]["objects"][1]["size"] == 1.6 and "notes" not in b, "a neighbour is changed too; the note is the ticked scene's"
    assert store["s01"] == before["s01"], "a scene that was neither ticked nor in the place is not touched, whatever Claude sends"
    assert a["edit"] == b["edit"] == p.data["scenes3d_undo"]["at"]
    assert s3d.summary(p)["undo"] == {"ids": ["s02", "s03"], "notes": NOTE} and s3d.slide_status(p)["s02"] == "built"
    task = c.task()
    assert "TASK: EDIT 3D SCENES" in task and NOTE in task and "HOW A MODEL WORLD SCENE PLAYS" in task
    for rule in ("x and z do not place a thing", "it pops up on its words and stays", "A mark is ON a thing when its x and z equal",
                 "pops for major emphasis only", "the camera list is not used", "closeup 1.35 and look_at the report's key",
                 "leave it out of every section that has it", "the place's first section decides it"):
        assert rule in task, rule
    assert "HOW TO GET WHAT THE USER ASKS" not in task, "not the plain stage's levers"
    assert task.index('<scene id="s02"') < task.index(REST) < task.index('<scene id="s03"')
    assert '<scene id="s01"' not in task and '"closeup": 1, "look_at": ""' in task and "the research bot gets its own cloud computer" in task.split("NARRATION: ", 1)[1][:80]
    assert sum(1 for blk in c.calls[0] if blk.get("type") == "image") == 1, "only the ticked scene's still"
    # ↺ Undo: both go back to what they were (their notes too); once.
    back = s3d.undo_edit(p)
    assert back["undone"] == ["s02", "s03"] and "back to how they were" in back["message"], back
    for sid in ("s02", "s03"):
        assert store is not p.data["scenes3d"] and p.data["scenes3d"][sid]["spec"] == before[sid]["spec"], sid
        assert p.data["scenes3d"][sid]["made"] > 100.0 and "notes" not in p.data["scenes3d"][sid]
    assert s3d.summary(p)["undo"] is None and s3d.undo_edit(p) == {"undone": [], "message": "Nothing to undo."}
    # Claude sends the scenes back as they are: nothing changed, nothing to undo, no note kept.
    same = [dict(spec(things()[:2]), id="s02", keep_slide=False), dict(spec(things()), id="s03", keep_slide=False)]
    with Claude(same):
        res = s3d.revise_scenes_3d(p, None, None, *quiet, ids=["s02", "s03"], feedback="Looks good")
    assert res["changed"] == [] and "left the 3D scenes as they were" in res["message"] and s3d.summary(p)["undo"] is None
    assert "notes" not in p.data["scenes3d"]["s02"]
    # A scene stored before the app typeset printed things (its report is still a model there) is not "changed"
    # when Claude sends it back as it was: the stored description is read the way a new one is.
    p_old = _project()
    as_model = [dict(o("rep", "model", -1.0, 0.4, 1.0, "a printed forecast report"), label="Forecast"), things()[0]]
    p_old.data["scenes3d"]["s02"]["spec"] = s3d.clean_spec(spec(as_model))
    assert p_old.data["scenes3d"]["s02"]["spec"]["objects"][0]["kind"] == "model"
    with Claude([dict(spec(as_model), id="s02", keep_slide=False)]):
        res = s3d.revise_scenes_3d(p_old, None, None, *quiet, ids=["s02"], feedback="Add cards where a figure is stated")
    assert res["changed"] == [] and s3d.summary(p_old)["undo"] is None, res
    # The user's picture is the point of its slide: an edit that leaves it out does not take it out.
    p.data["pictures"] = {"s03": {"spot": "", "w": 1600, "h": 900, "file": "x.png"}}
    pic = dict(o("userpic", "picture", 0, 0.8, 1.5), enter="rise")
    p.data["scenes3d"]["s03"]["spec"] = stored(spec([pic] + things()))
    with Claude([dict(spec(things(1.3)), id="s03", keep_slide=False)]):
        res = s3d.revise_scenes_3d(p, None, None, *quiet, ids=["s03"], feedback="Bigger report")
    kinds = [x["kind"] for x in p.data["scenes3d"]["s03"]["spec"]["objects"]]
    assert res["changed"] == ["s03"] and kinds[0] == "picture" and kinds.count("picture") == 1, kinds
    # Another 3D look: the plain stage's levers, and no neighbours.
    p2 = _project("tilt")
    with Claude([dict(spec(things(1.2)[:2]), id="s02", keep_slide=False)]) as c2:
        s3d.revise_scenes_3d(p2, None, None, *quiet, ids=["s02"], feedback="Bigger")
    assert "HOW TO GET WHAT THE USER ASKS" in c2.task() and "HOW A MODEL WORLD SCENE PLAYS" not in c2.task()
    assert REST not in c2.task() and "THE REST OF THEIR PLACE" not in c2.task() and '<scene id="s03"' not in c2.task()
    print("ok    an edit in Model world: Claude gets what each field does there and the rest of the place; the ticked scene "
          "and a neighbour that shares the thing change, others do not; one undo puts both back; no change is no undo; "
          "the user's picture stays; another 3D look gets the plain stage's levers")


def check_notes_and_batches() -> None:
    # A section's notes go into a later rebuild of it, and a whole-video note reaches every section built then.
    p = _project()
    with Claude([dict(spec(things(1.6)[:2], closeup=1.35, look_at="rep"), id="s02", keep_slide=False)]):
        s3d.revise_scenes_3d(p, None, None, *quiet, ids=["s02"], feedback=NOTE)
    p.raw = p.raw.replace("FLAT DRAWING", "FLAT DRAWING, REDRAWN")
    assert s3d.slide_status(p)["s02"] == "stale"
    with Claude([dict(spec(things(1.5)[:2]), id="s02", keep_slide=False)]) as c:
        res = s3d.make_scenes_3d(p, None, None, *quiet, notes="Pop-ups only for the big numbers")
    assert res["made"] == ["s02"], res
    task = c.task()
    assert "THE USER'S NOTES" in task and "Pop-ups only for the big numbers" in task and f"USER NOTE: {NOTE}" in task
    assert task.index('<section id="s02"') < task.index(f"USER NOTE: {NOTE}") < task.index("</section>")
    assert "keep honouring each note that still applies" in task
    assert p.data["scenes3d"]["s02"]["notes"] == [NOTE], "the note stays with the section through the rebuild"
    assert s3d.summary(p)["undo"] is None, "a scene built again since the edit is not put back by an undo"
    assert s3d.undo_edit(p)["undone"] == []
    assert "THE USER'S NOTES" not in s3d._task([{"id": "s02", "kind": "scene", "n0": 0, "n1": 3, "spoken": "x", "raw": "y"}])
    # A note is kept MAX_NOTES deep, newest last.
    for n in range(7):
        with Claude([dict(spec(things(1.0 + n / 10)[:2]), id="s02", keep_slide=False)]):
            s3d.revise_scenes_3d(p, None, None, *quiet, ids=["s02"], feedback=f"note {n}")
    assert p.data["scenes3d"]["s02"]["notes"] == [f"note {n}" for n in range(2, 7)] and s3d.MAX_NOTES == 5
    # All 3D scenes: EDIT_BATCH per Claude call; every call's changes are in the one undo.
    keep = s3d.EDIT_BATCH
    s3d.EDIT_BATCH = 2
    try:
        p = _project()
        answers = {1: [dict(spec([o("sign", "sign", 0, 0.5, 1.5, "MARKETS")], "intro"), id="s01", keep_slide=False),
                       dict(spec(things(1.4)[:2]), id="s02", keep_slide=False)],
                   2: [dict(spec(things(1.4)), id="s03", keep_slide=False)]}
        with Claude(lambda n: answers[n]) as c:
            res = s3d.revise_scenes_3d(p, None, None, *quiet, ids=["s01", "s02", "s03"], feedback="Everything a bit larger")
        assert len(c.calls) == 2 and res["changed"] == ["s01", "s02", "s03"], (len(c.calls), res)
        assert '<scene id="s03"' in c.task(0).split(REST)[1], "the first call sees s03 as the rest of the desk"
        assert REST in c.task(1) and '<scene id="s02"' in c.task(1).split(REST)[1]
        assert '"size": 1.4' in c.task(1).split(REST)[1], "the second call sees s02 as the first call left it"
        assert s3d.summary(p)["undo"]["ids"] == ["s01", "s02", "s03"]
        assert s3d.undo_edit(p)["undone"] == ["s01", "s02", "s03"]
    finally:
        s3d.EDIT_BATCH = keep
    print("ok    notes: a section's own notes and a whole-video note go into a later rebuild; five notes are kept; "
          "a rebuilt scene is not undone; all 3D scenes are edited a batch per call with one undo for all")


def check_app() -> None:
    gui = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    for needle in ('scope = data.get("scope") if data.get("scope") in ("slides", "all", "all3d") else "slides"',
                   'ids3d = [k for k, v in (_s3d.summary(p).get("ids") or {}).items() if v == "built"] if in3d else []',
                   "r = _s3d.revise_scenes_3d(proj, client, cancel, status, _xv_log, ids=ids3d, feedback=feedback)",
                   "_xv_3d_after_job(proj, client, status, cancel, notes=feedback)",
                   'def _xv_3d_after_job(proj, client, status=None, cancel=None, notes: str = "") -> None:',
                   "_xv_log, notes=notes)", 'if data.get("action") == "undo":', "res = _s3d.undo_edit(p)"):
        assert needle in gui, needle
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ('<input type="radio" name="xvScope" value="all3d" onchange="xvScopeChanged()">', 'id="xvUndoBtn"',
                   "function _xvRevise3dRender(s, running) {", "async function xvUndo(redo) {",
                   "box.placeholder = n3d ? _XV_NOTES_3D : _XV_NOTES_FLAT;", "“Show the calendar only when I say six months”",
                   "document.getElementById('xvScope3dText').textContent = 'All ' + n3d + ' 3D scenes';",
                   "const all = scope === 'all', all3d = scope === 'all3d';", "{ feedback: feedback, scope: scope, slides: ids,",
                   "The script and the slides stay as they are, and ↶ Undo puts the scenes back."):
        assert needle in ui, needle
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("var ASK_WIN = 3.0;", "function beatAsk(d, t) {", "window.__s3dAsk = function (t) {",
                   "close += w * Math.log(clamp(+x.sc.closeup || 1, 0.75, 1.6));",
                   "var ask = beatAsk(d, t), free = 1 - reading / wsum;", "dist /= Math.pow(ask.close, free);"):
        assert needle in js, needle
    for name in ("explainer_scenes3d.py", "web_gui.py", "templates/index.html", "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the app: the Revise box offers all 3D scenes and one undo and says what to ask for in a 3D look; "
          "the server edits every built 3D scene, carries a whole-video note into the 3D build, undoes; both apps the same")


def check_camera() -> None:
    """A real page: with closeup 1.4 and look_at on the newspaper in the last section, the camera is
    nearer by that much and centred on it there, as the app framed it before, and it gets there slowly."""
    if not xv.find_chrome():
        print("skip  the camera's asks: no Chrome")
        return
    pages = {}
    for name, more in (("plain", {}), ("asked", {"closeup": 1.4, "look_at": "news"})):
        p = _project()
        p.data["scenes3d"]["s03"]["spec"] = stored(spec(things(), **more))
        comp = p.compile()
        sc = s3d.payload(p, comp)
        folder = Path(tempfile.mkdtemp(prefix="revise3d-"))
        (folder / "page.html").write_text(xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc),
                                          encoding="utf-8")
        pages[name] = (folder / "page.html", {x["id"]: x for x in sc})
    s02, s03 = pages["asked"][1]["s02"], pages["asked"][1]["s03"]
    t_in, t_before = s03["t1"] - 0.6, s02["t0"] + 2.0
    a0, n = s03["t0"] - 4.0, int(8.0 * 30)

    async def read(page):
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 0.5)
            await ch.frame(t_in)
            return json.loads(await ch.evaluate(
                "JSON.stringify({err: window.__err || '', late: window.__s3dCamera(%f), early: window.__s3dCamera(%f), ask: window.__s3dAsk(%f),"
                " ask0: window.__s3dAsk(%f), run: Array.from({length: %d}, function (_, i) { return window.__s3dCamera(%f + i / 30); })})"
                % (t_in, t_before, t_in, t_before, n, a0)))
    plain, asked = asyncio.run(read(pages["plain"][0])), asyncio.run(read(pages["asked"][0]))
    assert not plain["err"] and not asked["err"], (plain["err"], asked["err"])
    dist = lambda c: sum((c[i] - c[i + 3]) ** 2 for i in range(3)) ** 0.5          # noqa: E731
    assert plain["ask"] is None and plain["ask0"] is None, "nothing asked: the camera is the app's own"
    ask = asked["ask"]
    assert abs(ask["close"] - 1.4) < 0.02 and ask["look"]["w"] > 0.97, ask
    ratio = dist(asked["late"]) / dist(plain["late"])
    assert abs(ratio - 1 / 1.4) < 0.03, ("nearer by the closeup", round(ratio, 3))
    assert abs(asked["late"][3] - ask["look"]["x"]) < 0.06 and abs(asked["late"][5] - ask["look"]["z"]) < 0.06, ("centred on the thing", asked["late"], ask)
    assert abs(asked["late"][3] - plain["late"][3]) > 0.3, ("the plain camera was not on it already", asked["late"][3], plain["late"][3])
    # Early in the section before, the ask is not in force: the camera is where the app had it.
    assert abs(asked["ask0"]["close"] - 1) < 0.02 and not asked["ask0"]["look"], asked["ask0"]
    assert abs(dist(asked["early"]) - dist(plain["early"])) < 0.02 * dist(plain["early"])
    # It gets there slowly: no jump in distance or in where it looks, frame to frame.
    ds = [dist(c) for c in asked["run"] if c]
    step = max(abs(v - u) / u for u, v in zip(ds, ds[1:]))
    side = max(abs(v[3] - u[3]) * 30 for u, v in zip(asked["run"], asked["run"][1:]))
    assert step < 0.006 and side < 3.0, ("slow: at most 0.6% of its distance a frame, under 3 units a second sideways", round(step, 4), round(side, 2))
    print(f"ok    a real page: closeup 1.4 with look_at brings the camera {round((1 - ratio) * 100)}% nearer and onto the thing in "
          f"its section, not before it, and slowly (at most {step * 100:.2f}% of its distance a frame)")


if __name__ == "__main__":
    check_fields()
    check_edit()
    check_notes_and_batches()
    check_app()
    check_camera()
    print("PASS  revise with Claude on 3D scenes")
