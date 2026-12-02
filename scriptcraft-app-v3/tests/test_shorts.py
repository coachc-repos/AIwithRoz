"""Shorts cutter: choose two or three 9:16 cuts, burn captions, refuse upload
until it is confirmed.

No network and no YouTube account. ffmpeg runs once, on a generated clip,
when it is installed.

    python3 scriptcraft-app-v3/tests/test_shorts.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")

REGIONS = [
    (0.2, 16.0, "The model failed the test today. It missed the number everyone quoted."),
    (20.0, 36.0, "Welcome back this video covers the basics of prompting slowly and carefully."),
    (42.0, 58.0, "Only 4 percent survived and the rest failed."),
    (64.0, 80.0, "Why did the score drop by 40 percent?"),
]


def speak(text: str, t0: float, t1: float) -> list:
    parts = text.split()
    step = (t1 - t0) / len(parts)
    out = []
    for i, word in enumerate(parts):
        a = t0 + i * step
        out.append({"text": word, "start": round(a, 3), "end": round(a + step * 0.9, 3)})
    return out


def episode_words():
    words = []
    for a, b, text in REGIONS:
        words.extend(speak(text, a, b))
    return words


def slides():
    return [
        {"id": "s01", "t0": 0.0, "t1": 18.0},
        {"id": "s02", "t0": 20.0, "t1": 38.0},
        {"id": "s03", "t0": 42.0, "t1": 60.0},
        {"id": "s04", "t0": 64.0, "t1": 82.0},
    ]


def load(app: str):
    for name in list(sys.modules):
        if name == "explainer_shorts" or name == "explainer_video" or name == "explainer_interviews" or name.startswith("explainer_"):
            del sys.modules[name]
    path = str(ROOT / app)
    sys.path.insert(0, path)
    import explainer_shorts as xs
    import explainer_video as xv
    import explainer_interviews as xi
    # Importing a second tree must not keep the first tree's modules.
    assert Path(xs.__file__).resolve().parent == (ROOT / app).resolve(), xs.__file__
    return xs, xv, xi


def timeline(xv, words=None, duration=90.0):
    return xv.Timeline(episode_words() if words is None else words, duration)


def check_layout(xv) -> None:
    box = xv.clip_panes()["vertical"]
    assert box == xv.vertical_layout()
    assert box["canvas"] == [1080, 1920] and box["aspect"] == "9:16"
    assert box["max_seconds"] < 180
    x, y, w, h = box["source"]
    assert [x, y, w, h] == [0, 240, 1080, 608]
    assert abs(w / h - 16 / 9) < 0.01
    assert all(v % 2 == 0 for v in box["source"] + box["caption"] + box["end_line"] + box["canvas"])
    cap, end = box["caption"], box["end_line"]
    assert cap[1] >= y + h
    assert end[1] >= cap[1] + cap[3]
    assert "vertical" not in xv.YT_PLACES
    # The preview only treats array panes as places, so this dict is ignored.
    assert not isinstance(box, list)


def check_choice(xs, xv, xi) -> None:
    tl = timeline(xv)
    hook = {"hook": "The model failed the test today.", "hook2": "A different opening nobody said."}
    assert xs.hook_text_of(hook).startswith("The model failed the test today")
    script = ("HOOK OPTION 1 (8-10 SECONDS)\nThe model failed the test today.\n\n"
              "ANALYSIS:\n- 0-3 sec pattern used: shock\nHOOK OPTION 2\nNope.\n")
    assert xs.hook_text_of(script).startswith("The model failed the test today")
    assert "Nope" not in xs.hook_text_of(script)
    assert xs.hook_text_of("Title\n\n" + ("word " * 500)) == ""

    chosen = xs.choose_cuts(tl, slides(), hook=hook, full_url="https://www.youtube.com/watch?v=abcdefghijk")
    cuts = chosen["cuts"]
    assert 2 <= len(cuts) <= 3, [c["title"] for c in cuts]
    assert [c["id"] for c in cuts] == [f"s{i}" for i in range(1, len(cuts) + 1)]
    assert cuts[0]["role"] == "hook" and cuts[0]["start"] < 2
    assert all(c["seconds"] < 180 for c in cuts)
    assert all(c["end"] - c["start"] >= 8 for c in cuts)
    for a, b in zip(cuts, cuts[1:]):
        assert a["end"] <= b["start"] + 0.05, (a, b)
    blob = " ".join(c["text"] for c in cuts)
    assert "Only 4 percent" in blob and "40 percent" in blob, blob
    assert "Welcome back" not in blob
    assert cuts[0]["burn"].startswith("Watch the full video")
    assert "youtu.be/abcdefghijk" in cuts[0]["burn"]
    assert cuts[0]["cues"] and cuts[0]["cues"][0]["start"] >= -0.01
    assert cuts[0]["cues"][-1]["end"] <= cuts[0]["seconds"] - cuts[0]["hold"] + 0.05

    # No strong third moment: the weak stretch is kept so there are still two Shorts.
    weak_words = speak(REGIONS[0][2], 0.2, 16.0) + speak(REGIONS[1][2], 20.0, 36.0)
    weak = xs.choose_cuts(timeline(xv, weak_words, 40), [], hook=hook)
    assert len(weak["cuts"]) == 2
    assert "Welcome back" in weak["cuts"][1]["text"]

    # A moment pick_moments already chose outranks a locally stronger line.
    boosted = xs.choose_cuts(tl, slides(), hook=hook, moments=[{
        "slide": "s02", "why": "The source said it.", "video": "abc", "quote": "welcome"}])
    assert any(c["slide"] == "s02" for c in boosted["cuts"]), [c["slide"] for c in boosted["cuts"]]
    assert any("source said it" in c["why"] for c in boosted["cuts"])

    # The interview checker drops a quote that was not spoken. A real line stays.
    videos, transcripts = xs.narration_as_interview(tl, "Episode")
    assert videos[0]["id"] == "episode" and transcripts["episode"]
    real = {"video": "episode", "start": 42.0, "end": 58.0, "slide": "s03",
            "speaker": "", "quote": "Only 4 percent survived and the rest failed", "why": "the number"}
    fake = dict(real, quote="this sentence was never spoken in the episode at all")
    kept = xi.clean_moments([real, fake], slides(), videos, transcripts)
    assert [m["slide"] for m in kept] == ["s03"], kept

    seen = {}

    def fake_pick(client, **kwargs):
        seen["client"] = client
        seen["videos"] = kwargs["videos"]
        seen["slides"] = kwargs["slides"]
        seen["transcript"] = kwargs["transcripts"]["episode"]
        return {"moments": [real], "usage": {"input_tokens": 1, "output_tokens": 1}}

    ranked = xs.rank_with_picker("not-a-network-client", title="Episode", slides=slides(), timeline=tl, pick=fake_pick)
    assert seen["client"] == "not-a-network-client"
    assert seen["videos"][0]["id"] == "episode"
    assert any("Only 4 percent" in s["spoken"] for s in seen["slides"])
    assert ranked["moments"][0]["slide"] == "s03"
    assert any(t == "failed." or t.startswith("failed") for _a, _d, t in seen["transcript"])

    # compile_composition's slide times are what the cutter reads. One slide
    # still leaves the hook at the opening words.
    raw = '<section id="s01" data-at="The model failed" data-kind="slide"><h1 class="h1">Failed</h1></section>'
    comp = xv.compile_composition(raw, tl, duration=tl.duration, plan={}, logos={}, values={}, logo_choices={})
    from_comp = xs.choose_cuts(tl, comp["slides"], hook="The model failed the test today")
    assert from_comp["cuts"][0]["role"] == "hook" and from_comp["cuts"][0]["slide"] == "s01"
    assert from_comp["cuts"][0]["start"] < 2

    missed = xs.choose_cuts(tl, slides(), hook="Purple elephants invented Tuesday")
    assert "not in the narration" in missed["note"]
    assert missed["cuts"][0]["start"] < 2


def check_captions_and_command(xs, xv) -> None:
    tl = timeline(xv)
    cut = xs.choose_cuts(tl, slides(), hook="The model failed the test today")["cuts"][0]
    box = xs.layout()
    doc = xs.ass_document(cut, box)
    assert "PlayResX: 1080" in doc and "PlayResY: 1920" in doc
    assert "Watch the full video" in doc
    assert "failed" in doc.lower()
    with tempfile.TemporaryDirectory() as d:
        ass = Path(d) / "s1.ass"
        cmd = xs.build_cut_cmd(Path(d) / "ep.mp4", Path(d) / "s1.mp4", cut, ass, box, has_audio=True)
    text = " ".join(cmd)
    assert "1080:608" in text and "pad=1080:1920" in text and "tpad=stop_mode=clone" in text
    assert "ass=filename=" in text and "-c:v" in cmd and "libx264" in cmd
    assert "yuv420p" in cmd
    assert cmd[cmd.index("-ss") + 1] == f"{cut['start']:.3f}"
    # The read is the narration only. The end line is the cloned tail, still under 3 minutes.
    assert float(cmd[cmd.index("-t") + 1]) < 180
    assert "upload" not in text.lower()


def check_project_and_upload_gate(xs, xv) -> None:
    words = episode_words()
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d) / "p1"
        folder.mkdir()
        (folder / "project.json").write_text(json.dumps({
            "title": "The model failed", "audio_seconds": 90, "youtube_url": ""}), encoding="utf-8")
        (folder / "words.json").write_text(json.dumps(words), encoding="utf-8")
        (folder / "hook.txt").write_text("The model failed the test today.\n", encoding="utf-8")
        project = xv.Project(folder)
        calls = []

        def upload(payload):
            calls.append(payload)
            return {"video_id": "abcdefghijk", "video_url": "https://youtu.be/abcdefghijk"}

        plan = xs.plan_project(project, full_url="https://youtu.be/abcdefghijk")
        assert calls == []
        assert 2 <= len(plan["cuts"]) <= 3
        assert "not cut" in project.data["shorts"]["note"]
        assert project.data["shorts"]["full_url"].endswith("abcdefghijk")
        try:
            xs.cut_project(project, run=lambda cmd: None)
        except xs.ShortsError as e:
            assert "review cut" in str(e) or "final" in str(e)
        else:
            raise AssertionError("cut without a render should fail")
        assert calls == []

        src = folder / "renders" / "episode.mp4"
        src.parent.mkdir()
        src.write_bytes(b"not a real video")
        project.data["renders"] = [{"kind": "review", "created": 5, "files": [
            {"kind": "review", "path": "renders/episode.mp4"}]}]
        project.save()
        ran = []
        out = xs.cut_project(project, run=lambda cmd: ran.append(cmd))
        assert calls == []
        assert ran and "upload" not in " ".join(ran[0]).lower()
        assert "Nothing was uploaded" in out["message"]
        assert (folder / "shorts" / "s1.ass").is_file()
        assert "Watch the full video" in (folder / "shorts" / "s1.ass").read_text(encoding="utf-8")
        (folder / "shorts" / "s1.mp4").write_bytes(b"mp4")

        try:
            xs.upload_project(project, "s1", confirm=False, upload=upload)
        except xs.ShortsError as e:
            assert "confirm" in str(e).lower()
        else:
            raise AssertionError("upload without confirm")
        try:
            xs.upload_project(project, "s1", confirm="true", upload=upload)
        except xs.ShortsError as e:
            assert "confirm" in str(e).lower()
        else:
            raise AssertionError("a string confirm must not upload")
        assert calls == []

        probe = lambda _p: {"w": 1920, "h": 1080, "seconds": 20, "audio": True}
        try:
            xs.upload_project(project, "s1", confirm=True, upload=upload, probe=probe)
        except xs.ShortsError as e:
            assert "vertical" in str(e).lower()
        else:
            raise AssertionError("landscape must not upload")
        assert calls == []

        probe = lambda _p: {"w": 1080, "h": 1920, "seconds": 200, "audio": True}
        try:
            xs.upload_project(project, "s1", confirm=True, upload=upload, probe=probe)
        except xs.ShortsError as e:
            assert "3 minutes" in str(e)
        else:
            raise AssertionError("a 200s file must not upload")
        assert calls == []

        probe = lambda _p: {"w": 1080, "h": 1920, "seconds": 24.5, "audio": True}
        result = xs.upload_project(project, "s1", confirm=True, upload=upload, probe=probe)
        assert result["video_id"] == "abcdefghijk" and result["privacy"] == "private"
        meta = calls[0]["metadata"]
        assert meta["privacy_status"] == "private"
        assert "#Shorts" in meta["description"]
        assert "https://youtu.be/abcdefghijk" in meta["description"]
        assert calls[0]["notify_subscribers"] is False
        saved = xv.Project(folder).data["shorts"]["files"]
        assert saved[0]["upload"]["video_id"] == "abcdefghijk"

        # Newer full renders win over an older review cut. A sample does not.
        final = folder / "final" / "episode_4k.mp4"
        final.parent.mkdir()
        final.write_bytes(b"x")
        project.data["renders"].append({"kind": "sample", "created": 50, "files": [
            {"kind": "sample", "path": "renders/episode.mp4"}]})
        project.data["renders"].append({"kind": "final", "created": 9, "files": [
            {"kind": "final", "path": "final/episode_4k.mp4"}]})
        assert xs.episode_source(project) == "final/episode_4k.mp4"


def check_ui(app: str) -> None:
    html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
    gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
    assert 'id="xvShortsBox"' in html
    assert "function xvShortsPlan(" in html and "function xvShortsUpload(" in html
    assert "action: 'plan'" in html and "action: 'cut'" in html and "action: 'upload'" in html
    assert "confirm: true" in html and "privacy: 'private'" in html
    assert "Nothing is uploaded." in html
    assert "This is the only upload step." in html
    assert "_xvRenderShorts();" in html
    assert '"/api/explainer/<pid>/shorts"' in gui
    assert 'data.get("confirm") is not True' in gui
    assert '"shorts"' in gui and "articles\", \"shorts\"" in gui
    # Plan and cut return before any upload call. The upload branch is the only caller.
    body = gui[gui.index("def explainer_shorts("):gui.index("@app.route(\"/api/explainer/<pid>/stills\"")]
    assert body.count("_xs.upload_project(") == 1
    assert "action == \"upload\"" in body and "action == \"plan\"" in body and "action == \"cut\"" in body


def check_ffmpeg(xs) -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print("skip  ffmpeg smoke (ffmpeg not installed)")
        return
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "ep.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x112233:s=1920x1080:d=4",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
            "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src),
        ], check=True, capture_output=True)
        words = speak("The model failed the test today and the rest failed.", 0.0, 3.2)
        import explainer_video as xv
        cut = {
            "id": "s1", "role": "hook", "start": 0.2, "end": 2.2, "seconds": 4.7, "hold": 2.5,
            "title": "The model failed", "text": "The model failed the test",
            "end_line": "Watch the full video", "burn": "Watch the full video\nhttps://youtu.be/abcdefghijk",
            "cues": xs.caption_cues(words, 0.2, 2.2),
        }
        dst = Path(d) / "s1.mp4"
        xs.render_cut(src, dst, cut)
        info = xv.probe_video(dst)
        assert info["w"] == 1080 and info["h"] == 1920, info
        assert 4.0 < info["seconds"] < 6.0, info
        assert info["audio"] is True
        doc = dst.with_suffix(".ass").read_text(encoding="utf-8")
        assert "Watch the full video" in doc and "failed" in doc.lower()


def main() -> None:
    mods = [load(app) for app in APPS]
    for app, (xs, xv, xi) in zip(APPS, mods):
        check_layout(xv)
        check_choice(xs, xv, xi)
        check_captions_and_command(xs, xv)
        check_project_and_upload_gate(xs, xv)
        check_ui(app)
        print(f"ok    {app}")
    # Same decisions from both trees.
    a = mods[0][0].choose_cuts(timeline(mods[0][1]), slides(), hook="The model failed the test today")
    b = mods[1][0].choose_cuts(timeline(mods[1][1]), slides(), hook="The model failed the test today")
    assert [(c["id"], c["start"], c["end"], c["title"]) for c in a["cuts"]] == [
        (c["id"], c["start"], c["end"], c["title"]) for c in b["cuts"]]
    check_ffmpeg(mods[0][0])
    print("PASS  shorts cutter: plan, captions, vertical layout, upload stays behind confirm")


if __name__ == "__main__":
    main()
