"""🙈 Hide a scene (user, 2026-12-06: "I need to be able to hide a scene completely so it just skips ahead and
if I do the final render 4K it won't render hidden slides").

A hidden scene stays in the project with everything on it (one click shows it again). The video's own clock
is not changed: the stretch a hidden scene takes is never played and never rendered, and its part of the
narration goes with it.
  - The preview page and the render page are made without the hidden scenes' sections, so a scene comes in
    from the visible scene before it.
  - The preview's player jumps over the hidden stretches (the state lists them).
  - A sample clip and the review cut (and the 4K final, by the same path) are rendered as the visible
    stretches and joined: no frame and no word of a hidden scene is in the file.
The intro, the end clip and the subscribe ask have their own switches and cannot be hidden here.

No network and no model. Chrome and ffmpeg render a small video when they are installed.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_hide_scenes.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="hide-channel-"))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="hide-settings-")) / "settings.json")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv     # noqa: E402
import test_video_slides as tv   # noqa: E402

# Three slides, each a full frame of one colour: red, green, blue.
FILL = '<div style="position:absolute; left:0; top:0; width:1920px; height:1080px; background:{c};"></div>'
RAW3 = ('<section id="s01" data-at="Elon Musk said one" data-kind="slide">' + FILL.format(c="#d00000") + '<h1 class="h1">The claim</h1></section>\n'
        '<section id="s02" data-at="so let me show" data-kind="slide">' + FILL.format(c="#00c000") + '<h1 class="h1">The demo</h1></section>\n'
        '<section id="s03" data-at="then we test it" data-kind="slide">' + FILL.format(c="#0000d0") + '<h1 class="h1">The test</h1></section>')
NARR = {"s01", "s02", "s03"}
TALK = "Here is the part nobody shows you. The bot books the meeting for you."
QUIET = (lambda *a, **k: None)


def make(title: str = "Hide test", step: float = 0.5):
    folder = Path(tempfile.mkdtemp(prefix="hide-")) / "run" / "explainer" / xv.new_project_id()
    words, t = [], 0.0
    for w in tv.WORDS:
        words.append({"text": w, "start": round(t, 3), "end": round(t + step * 0.8, 3)})
        t += step
    folder.mkdir(parents=True, exist_ok=True)
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.data.update(title=title, audio_seconds=round(t + 0.6, 3), transition_mode="off")
    p.add_version(xv.split_sections(RAW3), "build", "first")
    return p


def has_section(html: str, sid: str) -> bool:
    """The page has this slide's own section (its words alone are not a sign: the page's styles have comments)."""
    import re
    return bool(re.search(r'<section\b[^>]*\bid="' + re.escape(sid) + '"', html))


def meta(p, sid: str) -> dict:
    return next(m for m in p.compile()["slides"] if m["id"] == sid)


def check_helpers() -> None:
    p = make()
    clip = tv.add_clip(p, seconds=2.0, cid="yc_v")
    vid = xv.insert_add(p, "s02", clip["id"], known=NARR)["id"]          # a video slide after s02
    comp = p.compile()
    ids = [m["id"] for m in comp["slides"]]
    assert ids == ["s01", "s02", vid, "s03"], ids
    s02, v, s03 = meta(p, "s02"), meta(p, vid), meta(p, "s03")
    assert xv.hidden_slides_of(p.data) == [] and xv.visible_compiled(comp, []) is comp
    assert xv.visible_spans(comp, []) == [(comp["start"], comp["end"])]

    assert xv.set_slides_hidden(p, ["s02"]) == ["s02"] and xv.hidden_slides_of(xv.open_project(p.dir).data) == ["s02"]
    hid = xv.hidden_slides_of(p.data)
    assert xv.hidden_ranges(comp, hid) == [(s02["t0"], s02["t1"])]
    assert xv.visible_spans(comp, hid) == [(comp["start"], s02["t0"]), (s02["t1"], comp["end"])]
    assert abs(xv.visible_seconds(comp, hid) - (comp["end"] - comp["start"] - (s02["t1"] - s02["t0"]))) < 0.002
    # The page's copy: the section and the list entry are gone, nothing else moves, the cache is untouched.
    seen = xv.visible_compiled(comp, hid)
    assert [m["id"] for m in seen["slides"]] == ["s01", vid, "s03"] and not has_section(seen["html"], "s02") and "The demo" not in seen["html"]
    assert 'id="s01"' in seen["html"] and 'id="s03"' in seen["html"] and f'id="{vid}"' in seen["html"]
    assert [(m["t0"], m["t1"]) for m in seen["slides"]] == [(m["t0"], m["t1"]) for m in comp["slides"] if m["id"] != "s02"]
    assert 'id="s02"' in p.compile()["html"] and len(p.compile()["slides"]) == 4
    page = xv.write_page(p, seen, "render", "hide_render.html").read_text(encoding="utf-8")
    assert not has_section(page, "s02") and ">The demo<" not in page and has_section(page, "s01") and has_section(page, "s03")
    # Hidden scenes that touch are one stretch (s02 and the video slide after it).
    assert xv.set_slides_hidden(p, [vid]) == ["s02", vid]
    assert xv.hidden_ranges(comp, ["s02", vid]) == [(s02["t0"], v["t1"])], xv.hidden_ranges(comp, ["s02", vid])
    assert xv.visible_spans(comp, ["s02", vid]) == [(comp["start"], s02["t0"]), (s03["t0"], comp["end"])]
    assert xv.visible_spans(comp, ["s02", vid], s02["t0"] + 0.5, s03["t0"] + 2.0) == [(s03["t0"], round(s03["t0"] + 2.0, 3))]
    assert xv.visible_spans(comp, ["s02", vid], s02["t0"] + 0.5, v["t1"] - 0.5) == [], "a stretch that is all hidden"
    # A time on the video's clock as a time in the finished file.
    r = xv.hidden_ranges(comp, ["s02", vid])
    cut = v["t1"] - s02["t0"]
    assert xv.out_time(r, s02["t0"] - 1.0) == round(s02["t0"] - 1.0, 3) and xv.out_time(r, s03["t0"] + 1.0) == round(s03["t0"] + 1.0 - cut, 3)
    assert xv.out_time(r, s02["t0"] + 0.7) == s02["t0"], "inside a hidden stretch: the cut itself"
    # Shown again; what cannot be hidden here; a slide that is not there.
    assert xv.set_slides_hidden(p, ["s02"], False) == [vid] and xv.set_slides_hidden(p, [vid], False) == []
    for m in ({"id": "__intro__", "insert": True, "kind": "intro"}, {"id": "__end__", "insert": True, "kind": "end"},
              {"id": "vi_sub12345", "insert": True, "new_slide": True, "kind": "slide", "role": "subscribe"}, None):
        assert not xv.can_hide(m), m
    for m in ({"id": "s09", "kind": "scene"}, {"id": "vi_aaaaaaaa", "insert": True, "kind": "video"},
              {"id": "vi_bbbbbbbb", "insert": True, "new_slide": True, "kind": "slide"}):
        assert xv.can_hide(m), m
    try:
        xv.set_slides_hidden(p, ["s77"])
        raise AssertionError("hid a slide that is not there")
    except ValueError as e:
        assert "not in this version" in str(e)
    # A whole new build numbers its slides again: the narration's hidden ids are dropped, a video slide's stays.
    xv.set_slides_hidden(p, ["s03", vid])
    p.add_version(xv.split_sections(RAW3), "rebuild", "again")
    assert xv.hidden_slides_of(p.data) == [vid], xv.hidden_slides_of(p.data)
    p.add_version(xv.split_sections(RAW3), "revise", "small")
    assert xv.hidden_slides_of(p.data) == [vid]
    print("ok    a hidden scene: its stretch of the video's clock, the visible stretches around it, the page without its "
          "section (nothing else moves); scenes that touch join; shown again in one step")


def check_route() -> None:
    import web_gui
    title = "Hide route"
    p = make(title)
    run = p.dir.parent.parent
    keep = web_gui._get_run_output_dir
    web_gui._get_run_output_dir = lambda script_title, create=True: run
    c = web_gui.app.test_client()

    def post(**body):
        r = c.post(f"/api/explainer/{p.id}/hide", json={"title": title, **body})
        return r.status_code, r.get_json()
    try:
        st = c.get(f"/api/explainer/{p.id}", query_string={"title": title}).get_json()
        assert st["hidden"] == [] and st["hidden_ranges"] == [] and st["visible_seconds"] is None
        code, d = post(slides=["s02"])
        s02 = next(m for m in d["slides"] if m["id"] == "s02")
        assert code == 200 and d["hidden"] == ["s02"] and s02["hidden"] is True and d["changed"] == ["s02"], (code, d.get("hidden"))
        assert d["hidden_ranges"] == [[s02["t0"], s02["t1"]]] and abs(d["visible_seconds"] - (d["end"] - d["start"] - (s02["t1"] - s02["t0"]))) < 0.002
        assert not any(m.get("hidden") for m in d["slides"] if m["id"] != "s02") and len(d["slides"]) == 3, "still in the list"
        assert "hidden" not in next(m for m in p.compile()["slides"] if m["id"] == "s02"), "the cached compile is not marked"
        # The preview page is made without it.
        html = c.get(f"/api/explainer/{p.id}/preview", query_string={"title": title}).get_data(as_text=True)
        assert not has_section(html, "s02") and ">The demo<" not in html and has_section(html, "s01") and has_section(html, "s03")
        code, d = post(slides=["s02"], hidden=False)
        assert code == 200 and d["hidden"] == [] and d["visible_seconds"] is None
        html = c.get(f"/api/explainer/{p.id}/preview", query_string={"title": title}).get_data(as_text=True)
        assert has_section(html, "s02") and ">The demo<" in html
        code, d = post(slides=["s77"])
        assert code == 400 and "not in this version" in d["error"]
        code, d = post(slides=[])
        assert code == 400 and "Pick a scene" in d["error"]
    finally:
        web_gui._get_run_output_dir = keep
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("function _xvHideBtn(m, running)", "async function xvHideSlide(id, hide)", "function _xvHiddenEnd(t)",
                       "function _xvSeekHidden()", "(m.hidden ? '👁 Show' : '🙈 Hide')", "_xvPost(_xvApi('/hide'), { slides: [id], hidden: !!hide })",
                       "const move = _xvHideBtn(m, running) + (m.kind === 'intro'", "+ (m.hidden ? ' hid' : '') + '\" data-id=\"'",
                       "<span class=\"xv-hidtag\">🙈 hidden: not in the video</span>",
                       # the player jumps over a hidden stretch, in both of its loops
                       "if (skipTo != null) { _xv.t = Math.min(_xvWallEnd(), skipTo + 0.001); _xv.sfxAt = null; }",
                       "const skipTo = _xvHiddenEnd(a.currentTime);", "a.currentTime = skipTo + 0.001;",
                       # the preview loads again when the hidden scenes change
                       "(s.subscribe || {}).photo, s.slide_grain, s.hidden, s.free_scenes]);",
                       "' hidden: the sample clip, the review cut and the 4K final leave '"):
            assert needle in html, (app, needle)
    print("ok    route and page: 🙈 Hide / 👁 Show on a scene's row; the state marks it and lists the stretch to jump; "
          "the preview page is made without it")


def _rgb(path: Path, t: float) -> tuple:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1", "-vf",
                          "crop=iw/2:ih/4:iw/4:ih*5/8,scale=1:1:flags=area,format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    return tuple(raw[:3])


def _colour(rgb: tuple) -> str:
    """Which slide's colour leads (the page lays its own shade over a slide, so the colours are not pure)."""
    r, g, b = rgb
    return "red" if r > g + 30 and r > b + 30 else "green" if g > r + 30 and g > b + 30 \
        else "blue" if b > r + 30 and b > g + 30 else f"other{rgb}"


def _probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration,nb_frames", "-of", "json",
                          str(path)], capture_output=True, text=True, check=True).stdout
    return {s["codec_type"]: s for s in json.loads(out)["streams"]}


def check_render() -> None:
    if not shutil.which("ffmpeg") or not xv.find_chrome():
        print("skip  the render without a hidden scene: no Chrome or no ffmpeg")
        return
    p = make("Hide render")
    comp = p.compile()
    s01, s02, s03 = (meta(p, i) for i in ("s01", "s02", "s03"))
    end = float(comp["end"])
    # The narration: a tone of its own under each slide (440 / 880 / 660 Hz), so the sound says which slide it is.
    tones = [(s01, 440), (s02, 880), (s03, 660)]
    args, lab = [], ""
    for k, (m, hz) in enumerate(tones):
        secs = (float(p.data["audio_seconds"]) if k == 2 else m["t1"]) - m["t0"]
        args += ["-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate=48000:duration={secs:.3f}"]
        lab += f"[{k}:a]"
    tv.ffmpeg(*args, "-filter_complex", lab + "concat=n=3:v=0:a=1[a]", "-map", "[a]", "-ac", "1", "-c:a", "pcm_s16le",
              str(p.dir / "narration.wav"))
    # A clip on s01: that part of the render goes through the clip pass and the part after the cut does not,
    # so the join has to make the two the same before it can put them end to end.
    clip = tv.add_clip(p, seconds=1.5, cid="yc_c1")
    xv.yt_assign(p, clip["id"], "s01", known=NARR)
    xv.yt_set_place(p, clip["id"], "upper-left") if "upper-left" in xv.YT_PLACES else xv.yt_set_place(p, clip["id"], "left")

    xv.set_slides_hidden(p, ["s02"])
    cut = s02["t1"] - s02["t0"]
    got = xv.render(p, "review", threading.Event(), QUIET, QUIET)
    rec = got["render"]["files"][0]
    out = p.dir / rec["path"]
    st = _probe(out)
    want = end - comp["start"] - cut
    assert abs(rec["seconds"] - want) < 0.01 and abs(float(st["video"]["duration"]) - want) < 0.08, (rec["seconds"], st["video"], want)
    assert abs(float(st["audio"]["duration"]) - float(st["video"]["duration"])) < 0.06, (st["audio"], st["video"])
    assert abs(int(st["video"]["nb_frames"]) - round(want * xv.FPS)) <= 2, (st["video"]["nb_frames"], want * xv.FPS)
    bad = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-f", "null", "-"], capture_output=True, text=True).stderr.strip()
    assert not bad, bad[:300]
    # The picture: red to the cut, blue from it on, never the hidden green.
    join = s02["t0"] - comp["start"]
    seen = [_colour(_rgb(out, t / 4)) for t in range(1, int(want * 4) - 1)]
    assert "green" not in seen and not [c for c in seen if c.startswith("other")], seen
    assert _colour(_rgb(out, join - 0.4)) == "red" and _colour(_rgb(out, join + 0.5)) == "blue", (join, seen)
    # The sound: s01's tone to the cut, s03's from it on, none of s02's.
    assert abs(tv.freq(out, join - 1.5, join - 0.2) - 440) < 25 and abs(tv.freq(out, join + 0.2, join + 1.5) - 660) < 25
    assert not [t for t in range(0, int(want) - 1) if abs(tv.freq(out, t + 0.1, t + 0.9) - 880) < 60], "the hidden slide's words are not in the file"
    assert tv.level(out, join - 0.2, join + 0.2) > 100, "no hole in the sound at the join"
    # A sample clip that runs across the hidden scene: the two stretches around it.
    a = s02["t0"] - 1.0
    got = xv.render(p, "sample", threading.Event(), QUIET, QUIET, start=a, seconds=cut + 2.5)
    srec = got["render"]["files"][0]
    assert abs(srec["seconds"] - 2.5) < 0.01, srec
    sample = p.dir / srec["path"]
    assert _colour(_rgb(sample, 0.5)) == "red" and _colour(_rgb(sample, 1.6)) == "blue", (_rgb(sample, 0.5), _rgb(sample, 1.6))
    # Shown again: the whole video, as before.
    xv.set_slides_hidden(p, ["s02"], False)
    full = p.dir / xv.render(p, "review", threading.Event(), QUIET, QUIET)["render"]["files"][0]["path"]
    assert abs(float(_probe(full)["video"]["duration"]) - (end - comp["start"])) < 0.08
    assert _colour(_rgb(full, (s02["t0"] + s02["t1"]) / 2 - comp["start"])) == "green"
    # Every scene hidden: said plainly, nothing rendered.
    xv.set_slides_hidden(p, ["s01", "s02", "s03"])
    try:
        xv.render(p, "review", threading.Event(), QUIET, QUIET)
        raise AssertionError("rendered a video with no scene")
    except RuntimeError as e:
        assert "Every scene is hidden" in str(e), str(e)
    print(f"ok    review cut with s02 hidden: {want:.1f} s of {end - comp['start']:.1f} s, red then blue and never green, "
          f"440 Hz then 660 Hz and never 880 Hz; a sample across the cut; shown again it is whole ({out})")


def check_join_cmd() -> None:
    cmd = xv.build_join_cmd([Path("/w/part_00.mp4"), Path("/w/part_01.mp4"), Path("/w/part_02.mp4")], [5.5, 3.0, 2.0],
                            Path("/w/out.mp4"), Path(tempfile.mkdtemp(prefix="hide-join-")) / "parts.txt")
    text = " ".join(cmd)
    # The pictures are copied; each part's sound is its picture's length, eased at the joins only, encoded once.
    assert "-c:v copy" in text and "-c:a aac -b:a 192k -ar 48000 -ac 2" in text and "concat=n=3:v=0:a=1[aout]" in text
    assert "[1:a]aresample=48000,apad,atrim=duration=5.5000,afade=t=out:st=5.488:d=0.012,asetpts=PTS-STARTPTS[a0]" in text
    assert "[2:a]aresample=48000,apad,atrim=duration=3.0000,afade=t=in:st=0:d=0.012,afade=t=out:st=2.988:d=0.012,asetpts=PTS-STARTPTS[a1]" in text
    assert "[3:a]aresample=48000,apad,atrim=duration=2.0000,afade=t=in:st=0:d=0.012,asetpts=PTS-STARTPTS[a2]" in text
    for name in ("explainer_video.py", "web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the join copies the pictures, cuts each part's sound to its picture and eases it at the joins")


def main() -> None:
    check_helpers()
    check_route()
    check_join_cmd()
    check_render()
    print("PASS  hidden scenes are skipped in the preview and left out of the renders")


if __name__ == "__main__":
    main()
