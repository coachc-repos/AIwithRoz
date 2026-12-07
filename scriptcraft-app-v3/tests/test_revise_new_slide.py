"""✏️ Revise with Claude on a new slide (user, 2026-12-06: "I'm getting an error when trying to review with
claude on a specific slide"; the slide on screen was vi_401c6d9a, one of their own new slides, and the page
said "Pick at least one slide to revise").

Cause: the revise knew only the slides Claude wrote from the narration. A new slide (📝 New slide: the user's
own words, read by their voice) is kept with the inserts, so the chosen slide matched nothing.

Now: the notes on a new slide go to Claude with that slide's words, its markup and (when asked) a still of it;
Claude returns the slide again and it is saved in place. Its words and its voice do not change, the narration's
slides get no new version, and ↶ Undo puts the old slide back. Ticked with other slides, each kind goes its own
way in one job. A video slide has nothing to rewrite and says so.

No network and no model.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_revise_new_slide.py
"""
from __future__ import annotations

import base64
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="rns-channel-"))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="rns-settings-")) / "settings.json")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv         # noqa: E402
import explainer_scenes3d as s3d     # noqa: E402
import test_video_slides as tv       # noqa: E402

WORDS = "Here is the part nobody shows you. The bot books the meeting for you."
MADE = ('<section id="whatever" data-at="Here is the part nobody" data-kind="slide">'
        '<h1 class="h1">The part nobody shows you, at great length</h1>'
        '<div class="card" data-anim="pop" data-at="books the meeting">Books the meeting</div></section>')
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
QUIET = (lambda *a, **k: None)


def reply(iid: str, headline: str, note: str) -> dict:
    return {"text": f'CHANGES: {note}\n<section id="{iid}" data-at="Here is the part nobody" data-kind="slide">'
                    f'<h1 class="h1">{headline}</h1></section>',
            "usage": {"input_tokens": 5, "output_tokens": 5}, "stop_reason": "end_turn"}


def make(title: str = "Video slide test"):
    root = Path(tempfile.mkdtemp(prefix="rns-"))
    p = tv.make_project(root / "run" / "explainer" / xv.new_project_id(), title)
    rec = xv.insert_add(p, "s01", kind="slide", text=WORDS, known={"s01", "s02"})
    src = tv.tone(Path(tempfile.mkdtemp(prefix="rns-talk-")) / "talk.wav", 660, 3.0)
    xv.insert_set_talk(p, rec["id"], src, WORDS, voice="Roz")
    return p, rec["id"]


def saved_html(p, iid: str) -> str:
    return next(v for v in xv.inserts_of(xv.open_project(p.dir).data) if v["id"] == iid)["html"]


def check_function() -> None:
    p, iid = make()
    calls = []
    keep = (xv.claude_call, xv._context_blocks)
    xv._context_blocks = lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
    try:
        # Not made yet: notes or not, it is the first make (the notes ride along).
        xv.claude_call = lambda client, blocks, **k: calls.append(blocks) or reply(iid, "First", "made.")
        r = xv.write_insert_slide(p, None, threading.Event(), QUIET, QUIET, iid=iid)
        text = calls[-1][-1]["text"]
        assert "TASK: WRITE ONE NEW SLIDE" in text and "THE USER'S NOTES" not in text and "changed" not in r, r
        assert "The slide before it (s01)" in text and "The slide after it (s02)" in text and WORDS in text
        xv.insert_set_html(p, iid, "")
        r = xv.write_insert_slide(p, None, threading.Event(), QUIET, QUIET, iid=iid, feedback="Use a big number.")
        text = calls[-1][-1]["text"]
        assert "TASK: WRITE ONE NEW SLIDE" in text and "THE USER'S NOTES FOR THIS SLIDE\nUse a big number." in text
        assert "is ready" in r["message"] and "The slide as it is now" not in text

        # Made: the notes revise it. Claude gets its words, its markup, the problems found and the still.
        xv.insert_set_html(p, iid, MADE)
        version = xv.open_project(p.dir).data["current"]
        xv.claude_call = lambda client, blocks, **k: calls.append(blocks) or reply("x", "Shorter", "the headline is shorter.")
        r = xv.write_insert_slide(p, None, threading.Event(), QUIET, QUIET, iid=iid, feedback="Make the headline shorter.",
                                  still=PNG, problems=["the card runs off the slide"])
        text = calls[-1][-1]["text"]
        assert "TASK: REVISE ONE NEW SLIDE" in text and "TASK: WRITE ONE NEW SLIDE" not in text, text[:200]
        assert "THE USER'S NOTES\nMake the headline shorter." in text and "Problems found: the card runs off the slide" in text
        assert f"=== The slide as it is now ({iid}):\n{MADE}" in text
        assert WORDS in text and "Its words stay as they are" in text and "NOT in the narration" in text
        assert "The slide before it (s01)" in text and "The slide after it (s02)" in text
        assert text.index("ITS WORDS") < text.index("THE USER'S NOTES") < text.index("RULES") < text.index("The slide as it is now")
        img, cap = calls[-1][-2], calls[-1][-3]
        assert img["type"] == "image" and base64.b64decode(img["source"]["data"]) == PNG and cap["text"] == f"Still of {iid} near its end:"
        assert r["changed"] == [iid] and r["message"] == f"The new slide after s01 ({iid}) is changed. the headline is shorter.", r
        # Saved in place, on its own id whatever Claude called it; the narration's slides get no new version.
        assert "Shorter" in saved_html(p, iid)
        q = xv.open_project(p.dir)
        comp = q.compile()
        sec = re.search(r'<section\b[^>]*id="' + iid + r'"[^>]*>[\s\S]*?</section>', comp["html"]).group(0)
        assert "Shorter" in sec and "at great length" not in sec and 'id="x"' not in comp["html"]
        assert q.data["current"] == version and [s["id"] for s in comp["slides"]] == ["s01", iid, "s02"]
        # Only layout problems (🛠 Fix flagged slides): said so; no still, no picture.
        xv.claude_call = lambda client, blocks, **k: calls.append(blocks) or reply(iid, "Fits", "the card fits.")
        xv.write_insert_slide(p, None, threading.Event(), QUIET, QUIET, iid=iid, problems=["text is cut off"])
        text = calls[-1][-1]["text"]
        assert "THE USER'S NOTES\n(none: fix the layout problems below)" in text and "Problems found: text is cut off" in text
        assert [b["type"] for b in calls[-1]] == ["text", "text", "text"], [b["type"] for b in calls[-1]]
        # No notes and no problems: the first-make task, as before.
        xv.write_insert_slide(p, None, threading.Event(), QUIET, QUIET, iid=iid)
        assert "TASK: WRITE ONE NEW SLIDE" in calls[-1][-1]["text"]
    finally:
        xv.claude_call, xv._context_blocks = keep
    # The subscribe ask and the credibility line have the app's own slide until Claude changes them: that is the
    # markup Claude gets. A plain new slide that is not made has none.
    sub = xv.insert_markup(p, {"id": "vi_sub", "kind": "slide", "role": xv.SUBSCRIBE_ROLE, "html": "",
                               "talk": {"text": "Please subscribe.", "seconds": 6.0}})
    assert sub.startswith("<section") and 'id="vi_sub"' in sub and 'data-sfx="click"' in sub
    assert xv.insert_markup(p, {"id": "vi_a", "kind": "slide", "html": "", "talk": {"text": "Hi."}}) == ""
    assert xv.insert_markup(p, {"id": "vi_a", "kind": "slide", "html": MADE, "talk": {"text": "Hi."}}) == MADE
    print("ok    notes on a new slide: Claude gets its words, its markup, the problems and the still, and the slide is "
          "saved in place (no new version); not made yet = the first make")


def check_route() -> None:
    import web_gui
    title = "Revise new slide"
    p, iid = make(title)
    xv.insert_set_html(p, iid, MADE)
    run = p.dir.parent.parent
    pid = p.id
    c = web_gui.app.test_client()
    calls, after3d = [], []
    keep = (web_gui._get_run_output_dir, web_gui._get_anthropic_client, web_gui._xv_3d_after_job, xv.claude_call,
            xv.slide_stills, xv._context_blocks)
    cur = {s["id"]: s["raw"] for s in xv.split_sections(p.composition())}

    def fake_claude(client, blocks, **k):
        text = blocks[-1]["text"]
        calls.append(blocks)
        if "TASK: REVISE ONE NEW SLIDE" in text:
            return reply(iid, f"Take {len(calls)}", "a new headline.")
        assert "TASK: REVISE SLIDES" in text and "=== s02 " in text and f"=== {iid} " not in text, text[:300]
        return {"text": "CHANGES: s02 has a line more.\n" + cur["s02"].replace("</section>", '<p class="sub">More</p></section>'),
                "usage": {"input_tokens": 5, "output_tokens": 5}, "stop_reason": "end_turn"}

    def wait() -> dict:
        for _ in range(400):
            if not xv.job_running(pid):
                return xv.job_status(pid)
            time.sleep(0.05)
        raise AssertionError("job did not finish")

    def post(**body):
        return c.post(f"/api/explainer/{pid}/revise", json={"title": title, "scope": "slides", "see": False, **body})

    try:
        web_gui._get_run_output_dir = lambda script_title, create=True: run
        web_gui._get_anthropic_client = lambda timeout=None: object()
        web_gui._xv_3d_after_job = lambda proj, client, status, cancel, **k: after3d.append(1)
        xv.claude_call = fake_claude
        xv._context_blocks = lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
        xv.slide_stills = lambda proj, ids: {i: PNG for i in ids}
        version = xv.open_project(p.dir).data["current"]

        # The slide on screen is the new slide: this is what failed.
        r = post(slides=[iid], feedback="A shorter headline.", see=True)
        assert r.status_code == 200 and r.get_json()["success"], r.get_json()
        j = wait()
        assert j["status"] == "done" and j["result"]["changed"] == [iid], j
        assert f"The new slide after s01 ({iid}) is changed. a new headline." in j["message"], j["message"]
        assert len(calls) == 1 and "Take 1" in saved_html(p, iid) and xv.open_project(p.dir).data["current"] == version
        assert [b["type"] for b in calls[0][-3:]] == ["text", "image", "text"], "its still is shown to Claude"
        assert "A shorter headline." in calls[0][-1]["text"]
        # The layout check's findings for it go along.
        r = post(slides=[iid], feedback="", warnings={iid: ["the card overlaps the headline"]})
        assert r.status_code == 200, r.get_json()
        assert wait()["status"] == "done" and "Problems found: the card overlaps the headline" in calls[-1][-1]["text"]

        # Ticked with one of the narration's slides: each goes its own way, in one job.
        n = len(calls)
        r = post(slides=["s02", iid], feedback="Tighter.")
        assert r.status_code == 200, r.get_json()
        j = wait()
        assert j["status"] == "done" and j["result"]["changed"] == ["s02", iid] and j["result"]["version"] == version + 1, j
        assert len(calls) == n + 2 and f"Version {version + 1}: s02 changed" in j["message"] and "is changed" in j["message"]
        assert "More" in xv.open_project(p.dir).composition() and f"Take {n + 2}" in saved_html(p, iid)

        # A video slide plays a clip: nothing to rewrite. Alone it says so at once; with others it is left out.
        clip = tv.add_clip(p, seconds=2.0)
        vid = xv.insert_add(p, "s02", clip["id"], known={"s01", "s02"})["id"]
        n = len(calls)
        r = post(slides=[vid], feedback="Bigger.")
        assert r.status_code == 400 and "is a video slide" in r.get_json()["error"] and len(calls) == n, r.get_json()
        r = post(slides=[vid, iid], feedback="Bigger.")
        assert r.status_code == 200, r.get_json()
        j = wait()
        assert j["status"] == "done" and j["result"]["changed"] == [iid] and len(calls) == n + 1, j
        assert f"{vid} is a video slide: nothing for Claude to change there." in j["message"], j["message"]
        # A new slide with no words yet.
        empty = c.post(f"/api/explainer/{pid}/insert", json={"title": title, "action": "add", "kind": "slide", "after": "s02"}).get_json()["insert_id"]
        r = post(slides=[empty], feedback="Anything.")
        assert r.status_code == 400 and "Write the words of the new slide" in r.get_json()["error"], r.get_json()
        # A slide that is in neither place: the reason, not "Pick at least one slide".
        r = post(slides=["s77"], feedback="Anything.")
        assert r.status_code == 200
        j = wait()
        assert j["status"] == "error" and "s77 is not a slide Claude wrote for this version" in j["error"], j

        # In a 3D look: a revised new slide stays 2D like any revised slide, unless "Always build revised slides
        # in 3D" is ticked.
        q = xv.open_project(p.dir)
        q.data["film_look"] = "model-world"
        q.save()
        assert iid in s3d.scene_sources(xv.open_project(p.dir)) and iid not in s3d.picks_of(xv.open_project(p.dir))
        r = post(slides=[iid], feedback="A chart instead.")
        assert r.status_code == 200, r.get_json()
        j = wait()
        assert j["status"] == "done" and not after3d and f"{iid} stays 2D" in j["message"], (j, after3d)
        assert s3d.picks_of(xv.open_project(p.dir)).get(iid) == "slide"
        r = post(slides=[iid], feedback="And a title.", build3d=True)
        assert r.status_code == 200, r.get_json()
        assert wait()["status"] == "done" and after3d == [1], after3d
    finally:
        (web_gui._get_run_output_dir, web_gui._get_anthropic_client, web_gui._xv_3d_after_job, xv.claude_call,
         xv.slide_stills, xv._context_blocks) = keep
    print("ok    route: notes on the new slide on screen change it (its still shown, problems passed); with other slides "
          "each kind goes its own way; a video slide and a slide with no words say why; it stays 2D unless 3D is asked")


def check_files() -> None:
    for name in ("explainer_video.py", "web_gui.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    for app in APPS:
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        body = gui[gui.index("def explainer_revise(pid):"):gui.index("def _explainer_look_test(pid):")]
        for needle in ("new_ids = [i for i in flat_ids if i in added and i not in video_ids]",
                       "flat_ids = [i for i in flat_ids if i not in added]",
                       "r = _xv.write_insert_slide(proj, client, cancel, status, _xv_log, iid=iid, feedback=feedback,",
                       "still=stills.get(iid), problems=warnings.get(iid))"):
            assert needle in body, (app, needle)
        src = (ROOT / app / "explainer_video.py").read_text(encoding="utf-8")
        assert 'raise RuntimeError("Pick at least one slide to revise")' not in src, app
    print("ok    both app folders carry the change")


def main() -> None:
    check_function()
    check_route()
    check_files()
    print("PASS  Revise with Claude works on a new slide")


if __name__ == "__main__":
    main()
