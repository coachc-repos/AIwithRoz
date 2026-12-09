"""A video slide plays between sentences, never inside one (user, 2026-12-08, of a clip added after s01: "The
video clip as a scene inserted right after scene 1 seemed to cut short the scene or scene 1 end abruptly").
The hook's quick cards split one sentence: s01 "In November, Microsoft three sixty five" | s02 "failed in
several countries.", so the narration stopped mid-sentence for the 28 s clip. Now a video slide put after a
slide that stops mid-sentence waits for the slide where the sentence ends (at most 4 slides on), the card
says so, and ▲ / ▼ step between sentence ends.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_video_slide_sentence.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

SAID = ("In November, Microsoft three sixty five failed in several countries. No AI was involved. Forrester "
        "predicts a global outage from a bug written by AI. Testing cannot keep pace with that code.")
RAW = ('<section id="s01" data-at="In November, Microsoft" data-kind="slide"><h1 class="h1">November</h1></section>\n'
       '<section id="s02" data-at="failed in several" data-kind="slide"><h1 class="h1">Failed</h1></section>\n'
       '<section id="s03" data-at="No AI was" data-kind="slide"><h1 class="h1">No AI</h1></section>\n'
       '<section id="s04" data-at="Forrester predicts a" data-kind="slide"><h1 class="h1">Prediction</h1></section>\n'
       '<section id="s05" data-at="from a bug" data-kind="slide"><h1 class="h1">A bug</h1></section>\n'
       '<section id="s06" data-at="Testing cannot keep" data-kind="slide"><h1 class="h1">Testing</h1></section>')


def make(words_text: str = SAID):
    folder = Path(tempfile.mkdtemp(prefix="sentence-")) / "p"
    words, t = [], 0.0
    for w in words_text.split():
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3 + (0.25 if w.endswith(".") else 0)
    folder.mkdir(parents=True)
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.data.update(title="Sentence test", audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(RAW), "build", "first")
    return xv.open_project(folder), words


def check_ends() -> None:
    p, words = make()
    slides = [m for m in p.compile()["slides"] if not m.get("insert")]
    assert [m["id"] for m in slides] == ["s01", "s02", "s03", "s04", "s05", "s06"]
    ends = xv.sentence_ends(slides, words)
    assert ends == [False, True, True, False, True, True], ends
    assert [xv.sentence_end_index(slides, k, words) for k in range(6)] == [1, 1, 2, 4, 4, 5]
    assert xv.sentence_end_index(slides, -1, words) == -1
    # No punctuation at all in the words (a transcript without it): nothing moves.
    bare = [dict(w, text=w["text"].strip(".,")) for w in words]
    assert xv.sentence_ends(slides, bare) == [None] * 6 and xv.sentence_end_index(slides, 0, bare) == 0
    # A sentence that runs on past INSERT_SENTENCE_REACH slides: it stays where it was put.
    long = [False] * 6 + [True]
    assert xv.sentence_end_index([{}] * 7, 0, None, long) == 0
    assert xv.sentence_end_index([{}] * 7, 2, None, long) == 6
    print("ok    each slide knows whether its last word ends a sentence; mid-sentence slides point to where it ends")


def check_video_waits() -> None:
    p, words = make()
    clip = tv.add_clip(p, seconds=3.0, cid="yc_dario1")
    known = {m["id"] for m in xv.open_project(p.dir).compile()["slides"]}
    vid = xv.insert_add(xv.open_project(p.dir), "s01", clip["id"], known=known)["id"]
    c = xv.open_project(p.dir).compile()
    order = [m["id"] for m in c["slides"]]
    assert order.index(vid) == order.index("s02") + 1 and order.index("s02") == order.index("s01") + 1, order
    meta = {m["id"]: m for m in c["slides"]}
    assert meta[vid]["waits"] == {"picked": "s01", "after": "s02", "words": "failed in several countries."}, meta[vid].get("waits")
    # The sentence is said whole: s01 runs into s02 with no pause, and the video comes after "countries."
    assert abs(meta["s01"]["t1"] - meta["s02"]["t0"]) < 0.01, (meta["s01"]["t1"], meta["s02"]["t0"])
    said_end = next(w["end"] for w in words if w["text"] == "countries.")
    assert meta[vid]["t0"] >= said_end - 0.01, (meta[vid]["t0"], said_end)
    # Put after a slide that ends a sentence, it stays there and says nothing.
    vid2 = xv.insert_add(xv.open_project(p.dir), "s03", clip["id"], known=known)["id"]
    c = xv.open_project(p.dir).compile()
    order = [m["id"] for m in c["slides"]]
    assert order.index(vid2) == order.index("s03") + 1 and not {m["id"]: m for m in c["slides"]}[vid2].get("waits"), order
    print(f"ok    a video put after s01 (mid-sentence) plays after s02 \"...failed in several countries.\" "
          f"({meta[vid]['t0']:.2f} s); one put after s03 stays")
    return p, vid, vid2


def check_moves(p, vid: str, vid2: str) -> None:
    # ▼ Later from where it plays (after s02) goes to the next sentence end: after s03, behind the one there.
    xv.insert_move(xv.open_project(p.dir), vid2, 1)            # the other one out of the way: after s05
    order = [m["id"] for m in xv.open_project(p.dir).compile()["slides"]]
    assert order.index(vid2) == order.index("s05") + 1, order   # s04 stops mid-sentence: skipped
    xv.insert_move(xv.open_project(p.dir), vid, 1)
    order = [m["id"] for m in xv.open_project(p.dir).compile()["slides"]]
    assert order.index(vid) == order.index("s03") + 1, order
    # ▲ Earlier: back after s02 (not s01, which stops mid-sentence), then to the very beginning.
    xv.insert_move(xv.open_project(p.dir), vid, -1)
    order = [m["id"] for m in xv.open_project(p.dir).compile()["slides"]]
    assert order.index(vid) == order.index("s02") + 1, order
    xv.insert_move(xv.open_project(p.dir), vid, -1)
    order = [m["id"] for m in xv.open_project(p.dir).compile()["slides"]]
    assert order[0] == vid, order
    moves = xv.insert_moves(xv.open_project(p.dir))
    assert moves[vid] == {"up": False, "down": True}, moves
    print("ok    ▲ / ▼ step between sentence ends: every press moves the video (s01 and s04 are skipped)")


def check_move_to(p, vid: str, vid2: str) -> None:
    """↪ Move to (user, 2026-12-08: "I need to be able to change the order of a video clip scene (aka Video
    Slide) e.g. I want to move it earlier or later in the explainer"): straight to any sentence end."""
    targets = xv.insert_targets(xv.open_project(p.dir))
    assert [t["after"] for t in targets] == [xv.INSERT_START, "s02", "s03", "s05", "s06"], targets
    s02 = next(t for t in targets if t["after"] == "s02")
    assert s02["words"] == "failed in several countries." and s02["t"] > 0, s02
    order = lambda: [m["id"] for m in xv.open_project(p.dir).compile()["slides"]]   # noqa: E731
    got = xv.insert_move_to(xv.open_project(p.dir), vid, "s05")          # from the very beginning to after s05
    o = order()
    assert got["after"] == "s05" and o.index(vid) == o.index("s05") + 2 and o.index(vid2) == o.index("s05") + 1, o
    # A slide that stops mid-sentence means where that sentence ends: s04 → after s05, where it already is.
    assert xv.insert_move_to(xv.open_project(p.dir), vid, "s04")["how"] == "same"
    xv.insert_move_to(xv.open_project(p.dir), vid, "s02")
    o = order()
    assert o.index(vid) == o.index("s02") + 1, o
    xv.insert_move_to(xv.open_project(p.dir), vid, xv.INSERT_START)
    assert order()[0] == vid
    try:
        xv.insert_move_to(xv.open_project(p.dir), vid, "s99")
        raise AssertionError("an unknown slide was taken")
    except xv.InsertError as e:
        assert "not in this version" in str(e)
    print("ok    ↪ Move to: the very beginning or after any sentence end, straight there (a mid-sentence slide "
          "means where its sentence ends)")


def check_move_route() -> None:
    import web_gui
    root = Path(tempfile.mkdtemp(prefix="moveto-gui-"))
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    folder = root / "run" / "explainer" / pid
    folder.parent.mkdir(parents=True)
    words, t = [], 0.0
    for w in SAID.split():
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3 + (0.25 if w.endswith(".") else 0)
    folder.mkdir()
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.data.update(title="Sentence test", audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(RAW), "build", "first")
    clip = tv.add_clip(xv.open_project(folder), seconds=2.0, cid="yc_route1")
    vid = xv.insert_add(xv.open_project(folder), "s03", clip["id"], known={"s01", "s02", "s03", "s04", "s05", "s06"})["id"]
    c = web_gui.app.test_client()
    st = c.get(f"/api/explainer/{pid}?title=Sentence%20test").get_json()
    assert [x["after"] for x in st["insert_targets"]] == [xv.INSERT_START, "s02", "s03", "s05", "s06"], st.get("insert_targets")
    r = c.post(f"/api/explainer/{pid}/insert", json={"title": "Sentence test", "action": "move_to", "id": vid, "after": "s05"})
    d = r.get_json()
    assert r.status_code == 200 and d["success"] and d["moved"] == f"{vid} now plays after s05.", d
    o = [m["id"] for m in d["slides"]]
    assert o.index(vid) == o.index("s05") + 1, o
    r = c.post(f"/api/explainer/{pid}/insert", json={"title": "Sentence test", "action": "move_to", "id": vid, "after": "nope"})
    assert r.status_code == 400 and not r.get_json()["success"], r.get_json()
    print("ok    the page gets the places a video slide can go, and ↪ Move to moves it there")


def check_3d_unbroken() -> None:
    """A video slide between two 3D scenes changes nothing in them (user, 2026-12-08: "after I added a video
    after scene ... it changed the rendered 3D scene and now it does not look good"): on the narration's clock
    they are still back to back, so they stay one place, one run of the camera, with the same things."""
    import explainer_scenes3d as s3d
    a = {"t0": 15.15, "t1": 17.02, "n0": 4.15, "n1": 6.02}
    b = {"t0": 42.42, "t1": 45.33, "n0": 6.02, "n1": 8.93}           # after a 25.4 s video slide
    assert s3d._back_to_back(a, b) and s3d._back_to_back({"t0": 0, "t1": 5}, {"t0": 5.1, "t1": 9})
    assert not s3d._back_to_back(a, {**b, "n0": 9.0}) and not s3d._back_to_back(a, {**b, "n0": None})
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("function storyT(t)", "var HOLDS = (CFG.gaps || [])",
                   "Math.abs(sc.t0 - lastT1) >= 0.25 && Math.abs(storyT(sc.t0) - storyT(lastT1)) >= 0.25",
                   "var held = Math.abs(B.sc.t0 - A.sc.t1) >= 0.25 && Math.abs(storyT(B.sc.t0) - storyT(A.sc.t1)) < 0.25;",
                   "t: storyT(way[i].t)", "if (!d.joinOut || d.joinOut.heldIn) return;", "var BACK_DIM = 0.42,"):
        assert needle in js, needle
    for rel in ("static/explainer/scene3d.js", "explainer_scenes3d.py"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    print("ok    two 3D scenes with only a video slide between them are still back to back (server and page)")


def check_page_and_sync() -> None:
    html = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ("const waitLine = m => !m.waits ? '' :", "where the sentence ends (“",
                   "a video slide never cuts a sentence in two.", "+ waitLine(m) + ctlRow(m) + cueLine(m)",
                   "#explainerModal .xv-swait {", "function _xvInsertMoveTo(v, running)",
                   "onchange=\"xvInsertMoveTo(this.dataset.id, this.value)\"", "action: 'move_to'", "'⏮ The very beginning'",
                   "+ _xvInsertMoveTo(v, running);"):
        assert needle in html, needle
    for rel in ("explainer_video.py", "templates/index.html", "web_gui.py"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    print("ok    the video slide's card says where it waits and why; the container has the same code")


if __name__ == "__main__":
    check_ends()
    p, vid, vid2 = check_video_waits()
    check_moves(p, vid, vid2)
    check_move_to(p, vid, vid2)
    check_move_route()
    check_3d_unbroken()
    check_page_and_sync()
    print("PASS  a video slide plays between sentences, never inside one")
