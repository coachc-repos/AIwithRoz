"""🔥 The hook's film (user, 2026-12-27, of a hook with a 3D set for every phrase: "jump all over the place and are very
random -- they are way too colorful way too bright and borderline obnoxious ... more muted color pallete ... simpler but
custom ... make sure you aren't just taking meshy object and animating them"): one shot over all of the hook's slides, in
the graphite look, held to numbers. Offline: Claude is a stand-in."""
import io
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLOUD = ROOT.parent / "scriptcraft-app-v3-container"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("SCRIPTCRAFT_SETTINGS_FILE", str(Path(tempfile.mkdtemp(prefix="film-settings-")) / "settings.json"))
os.environ["SCRIPTCRAFT_FREE_LOOK"] = "0"
import explainer_freescene as fr  # noqa: E402
import explainer_video as xv  # noqa: E402

BOX = ("S.stage('hall');\nvar a = S.box(1, 1, 1, S.mat(S.tone.stone, {kind: 'steel'}), [0, 0, 0]);\nS.box(0.2, 0.2, 0.05, S.mat('accent', {glow: 'accent'}), [0, 0.4, 0.51]);\n"
       "S.rise(S.title('One claim', {small: 'he said', w: 2, at: [2.2, 1.2, 0]}), 0.3, 0.4);\n"
       "S.shot({t: 0, pos: [-1.5, 1.6, 6], look: [0.6, 0.9, 0]}, {t: S.dur, pos: [1.2, 1.6, 5.6], look: [1.4, 0.9, 0]});\nreturn function (t) { a.rotation.y = t * 0.1; };")


def check_hook_slides() -> None:
    comp = {"slides": [{"id": "s01", "kind": "hook-card", "t0": 0.0, "t1": 2.0, "section": "Cold open"},
                       {"id": "s08", "kind": "scene", "t0": 15.8, "t1": 18.3, "section": "Cold open"},
                       {"id": "xv-intro", "kind": "intro", "t0": 18.3, "t1": 22.9, "section": "Intro", "insert": True},
                       {"id": "s09", "kind": "slide", "t0": 22.9, "t1": 29.3, "section": "The ranking"},
                       {"id": "s12", "kind": "scene", "t0": 53.5, "t1": 65.9, "section": "The ranking"}]}
    assert fr.hook_ids(comp) == ["s01", "s08"] and fr.hook_end(comp) == 18.3
    no_intro = {"slides": [m for m in comp["slides"] if m["kind"] != "intro"]}
    assert fr.hook_ids(no_intro) == ["s01", "s08"], "with no intro the hook is the first section"
    one = {"slides": [{"id": "a", "kind": "scene", "t0": 4.0, "t1": 9.0, "section": "x"}, {"id": "b", "kind": "scene", "t0": 40.0, "t1": 50.0, "section": "x"}]}
    assert fr.hook_ids(one) == ["a"], "one section only: the first 30 seconds"


def check_numbers() -> None:
    """What the user refused, as numbers."""
    calm = {"shots": 1, "lens": [18.3], "turn": 8.5, "turnAt": 15.5, "pace": 0.9, "paceAt": 15.5}
    assert fr.camera_fault(calm) == ""
    assert "cuts 7 times" in fr.camera_fault({**calm, "shots": 8, "lens": [2.3] * 8}), "a set for every phrase"
    assert "swings round" in fr.camera_fault({**calm, "turn": 120}) and "rushes" in fr.camera_fault({**calm, "pace": 3.0})
    from PIL import Image

    def flat(rgb):
        b = io.BytesIO()
        Image.new("RGB", (192, 108), rgb).save(b, "PNG")
        return b.getvalue()
    assert fr.look_faults([flat((70, 74, 80))], {}) == []
    assert "too bright" in fr.look_faults([flat((230, 230, 230))], {})[0] and "too much colour" in fr.look_faults([flat((30, 60, 130))], {})[0]
    assert fr.look_faults([], {"signs": [{"text": "Hacked", "why": "is cut by the edge of the picture", "t": 3.1}]}) == [
        'the title "Hacked" is cut by the edge of the picture at 3.1 s']


def check_guide() -> None:
    text = fr.guide(2, True)
    for want in ("ONE FILM, NOT SEVERAL SCENES", "ONE CAMERA MOVE from the first frame to the last", "CUSTOM, NOT A LIBRARY",
                 "There are no library models, no ready figures", "GREY, WITH ONE ACCENT", "A CALM CAMERA", "S.spot("):
        assert want in text, want
    for gone in ("MODEL LIBRARY", "S.model('", "S.person(", "THE CAMERA NEVER STOPS", "ACTION FROM THE FIRST FRAME"):
        assert gone not in text, gone
    assert "ONE FILM, NOT SEVERAL" not in fr.guide(2) and "REAL MODELS FIRST" in fr.guide(), "a scene made before keeps its rules"
    ex = fr.film_example()
    assert fr.lint(ex, fr.FILM_CODE_MAX) == [] and fr.syntax_error(ex) == ""
    assert not [n for n in ("S.model(", "S.person(", "S.crowd(", "S.tree(", "S.building(", "cut: true") if n in ex], "the worked film is hand-built and one shot"


def check_transitions() -> None:
    """Nothing cuts inside a film, and no automatic effect plays as it comes in."""
    def comp():
        ids = ["v1", "s01", "s02", "s03", "s09"]
        return {"slides": [{"id": k, "kind": "hook-card" if k in ("s01", "s02", "s03") else "slide", "t0": i * 5.0, "t1": i * 5.0 + 5, "section": "A" if i < 4 else "B"}
                           for i, k in enumerate(ids)], "html": "".join(f'<section class="slide" id="{k}"></section>' for k in ids)}
    was = xv.apply_transition_plan(comp(), media_ids={"v1"})
    now = xv.apply_transition_plan(comp(), media_ids={"v1"}, films=[["s01", "s02", "s03"]])
    fx = lambda c: {m["id"]: m["fx"] for m in c["slides"]}  # noqa: E731
    assert fx(was)["s01"] and (fx(was)["s02"] or fx(was)["s03"]), fx(was)
    assert not (fx(now)["s01"] or fx(now)["s02"] or fx(now)["s03"]) and fx(now)["s09"] == fx(was)["s09"]
    assert [m["fx_blocked"] for m in now["slides"]][1] == "film" and not [t for t in now["transitions"] if t["id"] in ("s01", "s02", "s03")]
    assert 'id="s02" data-fx' not in now["html"].replace('data-beat="hook" ', "")
    picked = xv.apply_transition_plan(comp(), media_ids={"v1"}, films=[["s01", "s02", "s03"]], gaps={"v1>s01": {"fx": "zoom", "dur": "normal"}})
    assert fx(picked)["s01"] == "zoom", "one the user picked still brings the film in"


def check_run() -> None:
    if not xv.find_chrome():
        print("skip  the film in Chrome: no Chrome")
        return
    # An empty place is not a scene; a ready figure or a library model is refused; two colours of the kit are muted.
    base = {"t0": 0, "t1": 4, "words": [], "look": 2, "accent": "#2de2e6"}
    empty = fr.check_scene("S.stage('hall');", base, at=(0.5,), timeout=150)
    assert not empty["ok"] and "shows nothing" in empty["error"], empty
    loud = fr.check_scene(BOX.replace("S.tone.stone, {kind: 'steel'}", "'#ff0000'"), base, at=(0.6,), timeout=150)
    assert loud["ok"] and loud["faults"] == [], (loud.get("error"), loud.get("faults"))
    lib = fr.check_scene(BOX + "\n", base, at=(0.6,), timeout=150)
    assert lib["ok"] and lib["stats"]["things"] >= 3 and lib["stats"]["moves"]["shots"] == 1, lib.get("stats")
    figure = fr.check_scene("S.person({at: [2, 0, 0]});\n" + BOX, base, at=(0.6,), timeout=150)
    assert not figure["ok"] and "none in this look" in figure["error"], figure.get("error")
    cut = fr.check_scene(BOX.replace("at: [2.2, 1.2, 0]", "at: [2.2, 3.4, 0]"), base, at=(0.6,), timeout=150)
    assert cut["ok"] and any("One claim" in f for f in cut["faults"]), cut.get("faults")
    behind = fr.check_scene(BOX.replace("at: [2.2, 1.2, 0]", "at: [0.2, 0.05, -1.2]"), base, at=(0.6,), timeout=150)
    assert behind["ok"] and any("hidden behind" in f for f in behind["faults"]), behind.get("faults")

    # In the app: 🔥 writes one film over the hook's slides, with Opus 5.6; on, off and Revise act on the film.
    import test_video_slides as tv
    import web_gui
    title = "Hook film"
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="hook-film-")) / "run" / "explainer" / xv.new_project_id(), title)
    ids = fr.film_ids(p, p.compile())
    assert len(ids) >= 2, ids
    run, c, calls = p.dir.parent.parent, web_gui.app.test_client(), []
    keep = (web_gui._get_run_output_dir, web_gui._get_anthropic_client, xv.claude_call, xv._context_blocks)

    def fake(client, blocks, **k):
        calls.append((blocks[-1]["text"], k))
        return {"text": json.dumps({"idea": f"A block turns, take {len(calls)}.", "code": BOX.replace("t * 0.1", f"t * 0.{len(calls)}")}),
                "usage": {"input_tokens": 1000, "output_tokens": 2000}, "stop_reason": "end_turn"}

    def post(path="free-scene", **body):
        r = c.post(f"/api/explainer/{p.id}/{path}", json={"title": title, **body})
        assert r.status_code == 200, r.get_json()
        return r.get_json()

    def wait(n):
        """The job that made the n-th call, in whichever lane it ran."""
        for _ in range(4000):
            jobs = [dict(j) for k, j in list(xv._JOBS.items()) if k == p.id or k.startswith(p.id + "#")]
            if len(calls) >= n and jobs and not any(j["status"] in ("running", "queued") for j in jobs):
                j = max(jobs, key=lambda x: float(x.get("started") or x.get("started_at") or 0))
                assert all(x["status"] == "done" for x in jobs), jobs
                return j
            time.sleep(0.05)
        raise AssertionError(f"job did not finish: {len(calls)} calls, {jobs}")
    try:
        web_gui._get_run_output_dir = lambda script_title, create=True: run
        web_gui._get_anthropic_client = lambda timeout=None: object()
        xv.claude_call, xv._context_blocks = fake, lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
        post(action="hook")
        j = wait(1)
        assert len(calls) == 1 and j["result"]["changed"] == ids, (len(calls), j["result"])
        text, k = calls[0]
        assert k["model"] == "claude-opus-5-6" and "TASK: WRITE THE HOOK'S FILM" in text and "THE FILM: the whole hook" in text
        q = xv.open_project(p.dir)
        rec = fr.scenes_of(q.data)["film-hook"]
        assert rec["span"] == ids and rec["look"] == 2 and list(fr.scenes_of(q.data)) == ["film-hook"]
        comp = q.compile()
        parts = fr.page_parts(q, comp)
        assert len(parts["free"]) == 1 and parts["free"][0]["slides"] == ids and parts["scripts"].count("XVFree.register(") == 1 + fr.kit_js().count("XVFree.register(")
        assert not [m for m in comp["slides"] if m["id"] in ids and m.get("fx")], "nothing cuts inside it"
        # In the page: the film's own picture on its first and its last slide, one camera; the slides' drawings are hidden and silent.
        page = xv.write_page(q, comp, "render", "film.html")
        html = page.read_text(encoding="utf-8")
        assert all(f"#slides section#{i}" in html for i in ids)
        by = {m["id"]: m for m in comp["slides"]}
        a, b = xv.render_stills(page, [by[ids[0]]["t0"] + 0.5, by[ids[-1]]["t1"] - 0.5], 0.25)
        assert fr._spread(a) > 4 and fr._spread(b) > 4 and a != b
        t0, t1 = by[ids[0]]["t0"], by[ids[-1]]["t1"]
        assert not [e for e in xv.sfx_events(page) if t0 <= e["t"] < t1 and not str(e["kind"]).startswith("fx-")]
        # One card's switch is the film's.
        d = post(slide=ids[1], action="off")
        assert all(d["free_scenes"][i]["on"] is False for i in ids) and fr.playing(xv.open_project(p.dir), comp) == {}
        d = post(slide=ids[0], action="on")
        assert all(d["free_scenes"][i]["on"] is True for i in ids) and len(calls) == 1
        # ✏️ Revise with Claude on two of its scenes: the film is changed once, by Opus 5.6.
        post("revise", scope="slides", slides=ids[:2], feedback="Turn it slower.")
        wait(2)
        assert len(calls) == 2 and "THE USER'S NOTES: Turn it slower." in calls[1][0] and calls[1][1]["model"] == "claude-opus-5-6", len(calls)
        assert xv.model_now() == xv.MODEL, "only Revise and the 3D scenes write with it"
    finally:
        (web_gui._get_run_output_dir, web_gui._get_anthropic_client, xv.claude_call, xv._context_blocks) = keep


def check_revise_model() -> None:
    """✏️ Revise with Claude (user, 2026-12-27: "for "revise with claude" I want to use 5.6 not 5.5")."""
    assert xv.REVISE_MODEL == "claude-opus-5-6" and xv.model_now() == xv.MODEL
    seen = []
    assert xv.with_writer(xv.REVISE_MODEL, lambda: (seen.append((xv.model_now(), xv.model_label())), 7)[1])() == 7
    assert seen == [("claude-opus-5-6", "Claude Opus 5.6 (high effort)")] and xv.model_now() == xv.MODEL
    try:
        xv.with_writer(xv.REVISE_MODEL, lambda: 1 / 0)()
    except ZeroDivisionError:
        pass
    assert xv.model_now() == xv.MODEL, "after an error too"
    # what is sent: the model of the call is the writer's
    sent = {}

    class Stream:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self): return iter(())
        text_stream = ()
        def get_final_message(self):
            u = type("U", (), {"input_tokens": 1, "output_tokens": 1, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0})()
            return type("M", (), {"content": [type("B", (), {"type": "text", "text": "{}"})()], "stop_reason": "end_turn", "usage": u, "stop_details": None})()

    class Client:
        class messages:
            @staticmethod
            def stream(**k):
                sent.update(k)
                return Stream()
        beta = type("Beta", (), {"messages": messages})
    xv.with_writer(xv.REVISE_MODEL, lambda: xv.claude_call(Client(), [{"type": "text", "text": "x"}], max_tokens=100))()
    assert sent["model"] == "claude-opus-5-6", sent.get("model")
    xv.claude_call(Client(), [{"type": "text", "text": "x"}], max_tokens=100)
    assert sent["model"] == xv.MODEL, sent.get("model")
    gui = (ROOT / "web_gui.py").read_text(encoding="utf-8")
    assert gui.count("_xv.with_writer(_xv.REVISE_MODEL") >= 2
    assert "Claude Opus 5.6 changes the ticked scenes by your notes" in (ROOT / "templates" / "index.html").read_text(encoding="utf-8")


def check_world() -> None:
    """The 3D scenes built for the hook's slides before stand down while the film plays: their captions and labels were
    drawn over it (user's video, 2026-12-27: "RULES THAT HURT STARTUPS?" over the film)."""
    import explainer_scenes3d as s3
    import test_video_slides as tv
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="hook-world-")) / "run" / "explainer" / xv.new_project_id(), "Hook world")
    p.data["film_look"] = s3.MODEL_WORLD
    ids = list(s3.scene_sources(p))[:2]
    assert len(ids) == 2 and xv.project_look(p) == s3.MODEL_WORLD, (ids, xv.project_look(p))
    a, b = ids
    p.data["scenes3d_pick"] = {a: "scene", b: "scene"}
    srcs = s3.scene_sources(p)
    p.data["scenes3d"] = {i: {"src": srcs[i], "spec": {"objects": []}, "made": 1} for i in ids}
    assert s3.shown_scenes(p) == {a, b}
    fr.save_scene(p, fr.FILM, {"code": BOX, "idea": "x", "on": True, "look": 2, "span": [a]})
    assert s3.shown_scenes(p) == {b} and p.data["scenes3d_pick"] == {a: "slide", b: "scene"}, "the film's slides are the film's"
    p.data["scenes3d_pick"][a] = "scene"                    # (a pick made by another route)
    assert s3.shown_scenes(p) == {b}
    fr.set_on(p, a, False)
    assert s3.shown_scenes(p) == {a, b}, "turned off: the 3D world may show there again"
    fr.save_scene(p, b, {"code": BOX, "idea": "y", "on": True, "look": 2})
    assert s3.shown_scenes(p) == {a}, "one slide's free scene too"


def check_files() -> None:
    gui, tpl = (ROOT / "web_gui.py").read_text(encoding="utf-8"), (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    assert "async function xvHook3d()" in tpl and 'onclick="xvHook3d()"' in tpl and "action: 'hook'" in tpl and "m.fx_blocked === 'film'" in tpl
    # a click on a scene: while playing to the scene's first frame; paused, Play then starts the scene from its first frame
    assert "function _xvGoTo(m, shown)" in tpl and "_xv.goFrom = { t: _xv.t, t0: first };" in tpl
    assert "if (_xv.goFrom && Math.abs(_xv.t - _xv.goFrom.t) < 0.02) xvScrubTo(_xv.goFrom.t0);" in tpl
    assert "_xv.heldNarr = true; a.pause();" in tpl, "the narration clock waits for a clip too"
    assert 'request.args.get("v") == str(int(path.stat().st_mtime))' in gui and '"private, max-age=604800, immutable"' in gui, "kept only under the file's own time"
    # a replayed cartoon clip: the clock waits while it goes to its place, and it is sent there once
    run = (ROOT / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    for want in ("var busy = !!V.seeking;", "(V.readyState < 2 || (V.seeking && V.paused) || (S.went && performance.now() - S.went > 160))", "function toonWake(S, start, t)", "TOON_DRIFT = 1.5", "Math.abs(off) > TOON_DRIFT", "function toonRewind(v)", "toonRewind(S.vid); continue;",
                 # on the first frame of a play, a jump or a shot the clip is put in step once; a clip at its end is not sent back
                 "toonJump = !!d.playing !== toonPlay || nt < lastT - 0.05 || nt > lastT + 0.5;", "fresh = toonJump || !S.live || V.loop || S.idle != null",
                 "if (V.currentTime >= len - 0.05 && off >= -0.12) { /* at its end */ }",
                 "XVFree.warm(lastT, window.devicePixelRatio || 1)"):          # the preview gets the film ready while it is paused
        assert want in run, want
    for f in ("explainer_freescene.py", "explainer_video.py", "web_gui.py", "templates/index.html", "static/explainer/runtime.js", "static/explainer/freescene.js",
              "static/explainer/freelook.js", "static/explainer/film_example.js"):
        assert (ROOT / f).read_bytes() == (CLOUD / f).read_bytes(), f + ": the cloud copy differs"


if __name__ == "__main__":
    check_hook_slides()
    check_numbers()
    check_guide()
    check_transitions()
    check_revise_model()
    check_world()
    check_files()
    check_run()
    print("PASS  the hook is one muted, hand-built 3D shot over its slides, held to numbers; no effect cuts into it; Revise with Claude uses Opus 5.6")
