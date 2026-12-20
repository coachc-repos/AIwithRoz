"""Credibility bumper: a short Roz line immediately before the music intro.

Offline. HeyGen and ElevenLabs are stand-ins. No keys are read or printed.

    python scriptcraft-app-v3/tests/test_credibility_slide.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="cred-channel-"))
os.environ.setdefault("SCRIPTCRAFT_AGENT_BACKEND", "maf")
sys.path.insert(0, str(ROOT / APPS[0]))

if "azure.identity" not in sys.modules:
    def _pkg(name: str):
        mod = types.ModuleType(name)
        mod.__path__ = []
        sys.modules[name] = mod
        return mod

    class _Cred:
        def __init__(self, *args, **kwargs):
            pass

    _pkg("azure")
    identity = _pkg("azure.identity")
    _pkg("azure.ai")
    projects = _pkg("azure.ai.projects")
    agents = _pkg("azure.ai.agents")
    models = _pkg("azure.ai.agents.models")
    identity.DefaultAzureCredential = _Cred
    projects.AIProjectClient = object
    agents.AgentsClient = object
    models.ListSortOrder = object

import explainer_credibility as cred  # noqa: E402
import explainer_video as xv  # noqa: E402
from linedrive_azure.agents.hook_and_summary_agent_client import enforce_hook  # noqa: E402

SPOKEN = (
    "Nvidia added two hundred billion this week. "
    "OpenAI lost three leads on Monday. "
    "That is why this race turned. "
    "Chapter one starts here. "
    "The story continues after that point today."
)
CUSTOM = "We spent decades building software. The useful part starts now."
AGENT_HOOK = (
    "Nvidia added two hundred billion in one week. "
    "OpenAI lost three safety leads on Monday. "
    "That is why this race just turned on them now."
)


def ffmpeg(*args) -> None:
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-400:])


def have_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def make_project(folder: Path):
    words, t = [], 0.0
    for w in SPOKEN.split():
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.28, 3)})
        t += 0.36
    folder.mkdir(parents=True, exist_ok=True)
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.write("plan.json", json.dumps({
        "slides": [
            {"id": "s01", "kind": "hook-card", "section": "hook", "idea": "Nvidia added two hundred billion"},
            {"id": "s02", "kind": "hook-card", "section": "hook", "idea": "OpenAI lost three safety leads"},
            {"id": "s03", "kind": "slide", "section": "hook", "idea": "PAYOFF: that is why the race turned"},
            {"id": "s04", "kind": "chapter", "section": "c1", "idea": "Chapter one"},
            {"id": "s05", "kind": "slide", "section": "c1", "idea": "The story"},
        ],
        "sections": [{"key": "hook", "label": "Hook"}, {"key": "c1", "label": "The drop"}],
        "logos": [], "inserts": [],
    }))
    raw = "\n".join([
        '<section id="s01" data-at="Nvidia added two" data-kind="hook-card" data-section="hook"><div class="huge">200</div></section>',
        '<section id="s02" data-at="OpenAI lost three" data-kind="hook-card" data-section="hook"><h1 class="h1">Three leads</h1></section>',
        '<section id="s03" data-at="That is why" data-kind="slide" data-section="hook"><h1 class="h1">The payoff</h1></section>',
        '<section id="s04" data-at="Chapter one starts" data-kind="chapter" data-section="c1"><h1 class="h1">Chapter</h1></section>',
        '<section id="s05" data-at="The story continues" data-kind="slide" data-section="c1"><h1 class="h1">Story</h1></section>',
    ])
    p.add_version(xv.split_sections(raw), "build", "first")
    p.data["audio_seconds"] = round(t, 3)
    p.data["title"] = "Credibility test"
    p.save()
    return p


def with_intro(p, seconds: float = 3.0):
    intro = p.dir / "working" / "intro-marker.mp4"
    intro.parent.mkdir(parents=True, exist_ok=True)
    intro.write_bytes(b"")
    p.data["include_intro"] = True
    p.data["bookends"] = {"intro": {"source": "custom", "file": str(intro), "seconds": seconds,
                                    "start": 0, "end": seconds, "audio": "mute", "label": "Intro"}}
    p.save()


def ids_of(p):
    return [m["id"] for m in p.compile()["slides"]]


def test_constants() -> None:
    assert cred.CREDIBILITY_KIND == "credibility"
    assert cred.CREDIBILITY_DEFAULT_TEXT.startswith("I'm Roz.")
    assert "Christian" not in cred.CREDIBILITY_DEFAULT_TEXT
    assert "my husband" in cred.CREDIBILITY_DEFAULT_TEXT
    assert cred.CREDIBILITY_LOWER_THIRD == "40+ years"
    assert cred.CREDIBILITY_ALT_SECONDS == (3.0, 6.0)
    seconds = cred.spoken_seconds(cred.CREDIBILITY_DEFAULT_TEXT)
    assert 8.0 <= seconds <= 11.0, seconds
    assert cred.choose_mode(file_ready=True, presenter_ready=True) == "file"
    assert cred.choose_mode(file_ready=False, presenter_ready=True) == "presenter"
    assert cred.choose_mode(file_ready=False, presenter_ready=False) == "fallback"
    page = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert cred.CREDIBILITY_DEFAULT_TEXT in page
    assert "xvCredibilitySet" in page and "Make presenter clip" in page
    assert "Christian" not in page[page.find("Credibility bumper"):page.find("Credibility bumper") + 800]
    html = cred.section_html(cred.CREDIBILITY_ID, cred.CREDIBILITY_DEFAULT_TEXT)
    assert "40+ years" in html and "lower-third" in html and "my husband" in html
    hosted = cred.section_html(cred.CREDIBILITY_ID, cred.CREDIBILITY_DEFAULT_TEXT, host="full")
    assert "40+ years" in hosted and "my husband" not in hosted and 'data-host="full"' in hosted
    print("ok    default line, kind, lower third, and playback choice")


def test_absent_is_unchanged() -> None:
    root = Path(tempfile.mkdtemp(prefix="cred-absent-"))
    p = make_project(root / "run" / "explainer" / xv.new_project_id())
    assert ids_of(p) == ["s01", "s02", "s03", "s04", "s05"]
    print("ok    a project with no bumper record is unchanged")


def test_default_off() -> None:
    """User, 2026-12-03: "take out the scene xv-credibility moving forward as I've updated the intro
    clip". New videos and the dialog's first look leave it off; a video can still turn it on."""
    assert cred.CREDIBILITY_DEFAULT_ON is False
    root = Path(tempfile.mkdtemp(prefix="cred-off-"))
    p = make_project(root / "run" / "explainer" / xv.new_project_id())
    rec = xv.credibility_ensure(p)
    assert rec["on"] is False and not cred.is_on(rec)
    assert cred.CREDIBILITY_ID not in ids_of(p), ids_of(p)
    xv.credibility_set(p, on=True)
    assert cred.CREDIBILITY_ID in ids_of(p)
    ROOTS = [Path(__file__).resolve().parents[2] / a for a in ("scriptcraft-app-v3", "scriptcraft-app-v3-container")]
    gui = (ROOTS[0] / "web_gui.py").read_text(encoding="utf-8")
    assert "cred_on = _xv._cred.CREDIBILITY_DEFAULT_ON if cred_on is None else bool(cred_on)" in gui
    ui = (ROOTS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert '<option value="off" selected>Off</option>' in ui
    assert "Off by default. The script weaves one short line into the story." in ui
    assert "active = _xv._cred.CREDIBILITY_DEFAULT_ON if not rec else _xv._cred.is_on(rec)" in gui
    print("ok    the bumper is off for new videos (the script carries the line); a video can turn it on")


def test_before_intro() -> None:
    root = Path(tempfile.mkdtemp(prefix="cred-order-"))
    p = make_project(root / "run" / "explainer" / xv.new_project_id())
    with_intro(p)
    xv.credibility_ensure(p)
    xv.credibility_set(p, on=True)       # off by default since 2026-12-03: these check it on
    comp = p.compile()
    ids = [m["id"] for m in comp["slides"]]
    assert ids == ["s01", "s02", "s03", cred.CREDIBILITY_ID, xv.INTRO_ID, "s04", "s05"], ids
    bumper = comp["slides"][3]
    assert bumper["kind"] == cred.CREDIBILITY_KIND
    assert bumper["spoken"] == cred.CREDIBILITY_DEFAULT_TEXT
    assert "Christian" not in (bumper.get("idea") or "")
    intro = comp["slides"][4]
    assert abs(intro["t0"] - bumper["t1"]) < 0.05, (bumper, intro)
    assert cred.CREDIBILITY_ID not in xv.hook_slide_ids(comp["slides"])
    anchor = xv.intro_anchor_index(comp["slides"])
    assert comp["slides"][anchor]["id"] == "s03", comp["slides"][anchor]
    report = xv.check_hook_opening(comp["slides"])
    assert report["ok"] and report["logo_after_payoff"], report
    assert not [w for w in (bumper.get("warnings") or []) if w.get("pacing")], bumper.get("warnings")
    # No intro file: the bumper still follows the payoff.
    p.data["bookends"] = {"intro": {"source": "off"}}
    p.save()
    ids = ids_of(p)
    assert ids == ["s01", "s02", "s03", cred.CREDIBILITY_ID, "s04", "s05"], ids
    print("ok    bumper sits between the payoff and the intro; hook anchor stays on the payoff")


def test_off_and_custom() -> None:
    root = Path(tempfile.mkdtemp(prefix="cred-off-"))
    p = make_project(root / "run" / "explainer" / xv.new_project_id())
    with_intro(p)
    xv.credibility_ensure(p)
    xv.credibility_set(p, on=True)       # off by default since 2026-12-03: these check it on
    xv.credibility_set(p, text=CUSTOM)
    comp = p.compile()
    bumper = next(m for m in comp["slides"] if m["id"] == cred.CREDIBILITY_ID)
    assert bumper["spoken"] == CUSTOM
    assert CUSTOM.split(".")[0] in comp["html"]
    assert "my husband" not in (bumper.get("spoken") or "")
    xv.credibility_set(p, on=False)
    ids = ids_of(p)
    assert cred.CREDIBILITY_ID not in ids
    assert ids[ids.index("s03") + 1] == xv.INTRO_ID
    xv.credibility_set(p, on=True)
    assert cred.CREDIBILITY_ID in ids_of(p)
    print("ok    off switch removes it; a custom line replaces the default")


def test_fallback_and_pacing() -> None:
    root = Path(tempfile.mkdtemp(prefix="cred-fall-"))
    p = make_project(root / "run" / "explainer" / xv.new_project_id())
    xv.credibility_ensure(p)
    xv.credibility_set(p, on=True)       # off by default since 2026-12-03: these check it on
    assert xv.credibility_mode(p) == "fallback"
    comp = p.compile()
    html = comp["html"]
    assert "40+ years" in html and "lower-third" in html
    assert 'id="xv-credibility"' in html
    made = xv.credibility_make(p, voice_cfg=None, heygen=None, speak=None, render=None)
    assert made["mode"] == "fallback"
    # The pacing rule still flags a normal slide. This kind is not flagged.
    crowded = " ".join(["word"] * 40)
    flagged = xv.compile_composition(
        f'<section id="s01" data-at="Hello" data-kind="slide"><p>{crowded}</p></section>',
        xv.talk_timeline("Hello there friend.", 4), duration=4, plan={"slides": [], "sections": []},
        logos={}, values={}, logo_choices={})
    assert any(w.get("pacing") == "words" for w in flagged["warnings"]), flagged["warnings"]
    quiet = xv.compile_composition(
        f'<section id="{cred.CREDIBILITY_ID}" data-kind="credibility" data-at="I am Roz"><p>{crowded}</p></section>',
        xv.talk_timeline(cred.CREDIBILITY_DEFAULT_TEXT, 2), duration=2,
        plan={"slides": [], "sections": []}, logos={}, values={}, logo_choices={})
    assert quiet["slides"][0]["kind"] == "credibility"
    assert not any(w.get("pacing") for w in quiet["warnings"]), quiet["warnings"]
    print("ok    no presenter falls back to the narrated slide; pacing still flags other slides")


def test_hook_enforcer_unchanged() -> None:
    report = enforce_hook(AGENT_HOOK, hook_words="agent")
    assert report["ok"] and report["logo_before_payoff"] == [], report
    early = enforce_hook("Welcome to AI with Roz. " + AGENT_HOOK, hook_words="agent")
    assert not early["ok"] and early["logo_before_payoff"]
    # The bumper would trip that check if it were prepended to the hook. It is not.
    stuffed = enforce_hook(cred.CREDIBILITY_DEFAULT_TEXT + " " + AGENT_HOOK, hook_words="agent")
    assert stuffed["logo_before_payoff"], stuffed
    assert cred.CREDIBILITY_DEFAULT_TEXT not in xv.SYSTEM_PROMPT
    assert cred.CREDIBILITY_DEFAULT_TEXT not in xv._plan_task(600.0, {})
    # A bumper sitting in the opening does not move the anchor off the payoff.
    slides = [
        {"id": "h1", "kind": "hook-card", "section": "Hook", "section_key": "hook", "t0": 0, "t1": 4,
         "idea": "Nvidia added two hundred billion"},
        {"id": "pay", "kind": "slide", "section": "Hook", "section_key": "hook", "t0": 4, "t1": 8,
         "idea": "PAYOFF: that is why the race turned"},
        {"id": cred.CREDIBILITY_ID, "kind": "credibility", "role": "credibility", "section": "Credibility",
         "t0": 8, "t1": 18, "idea": cred.CREDIBILITY_DEFAULT_TEXT},
        {"id": "ch", "kind": "chapter", "section": "Drop", "t0": 18, "t1": 19, "idea": "Chapter"},
    ]
    assert xv.intro_anchor_index(slides) == 1
    assert xv.check_hook_opening(slides)["logo_after_payoff"]
    print("ok    hook enforcer still rejects a channel name before the payoff; the bumper is not in the hook")


def test_file_and_presenter() -> None:
    if not have_ffmpeg():
        print("skip  file and presenter clip (ffmpeg not available)")
        return
    root = Path(tempfile.mkdtemp(prefix="cred-media-"))
    p = make_project(root / "run" / "explainer" / xv.new_project_id())
    with_intro(p, 2.0)
    xv.credibility_ensure(p)
    xv.credibility_set(p, on=True)       # off by default since 2026-12-03: these check it on
    clip = root / "local.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=c=0x224466:size=320x180:rate=30:duration=2",
           "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(clip))
    xv.credibility_set_file(p, clip)
    assert xv.credibility_mode(p) == "file"
    comp = p.compile()
    ids = [m["id"] for m in comp["slides"]]
    assert ids[ids.index(cred.CREDIBILITY_ID) + 1] == xv.INTRO_ID
    window = comp["clock"]["credibility"]
    assert abs(window["dur"] - 2.0) < 0.15, window
    item = xv.credibility_overlay_item(comp, p)
    assert item and item["show"] > 1.0
    xv.credibility_clear_file(p)
    assert xv.credibility_mode(p) == "fallback"

    calls = {}

    def speak(text: str) -> Path:
        calls["text"] = text
        dest = root / "voice.wav"
        ffmpeg("-f", "lavfi", "-i", "sine=frequency=523:duration=2", "-c:a", "pcm_s16le", str(dest))
        return dest

    def render(audio: Path) -> Path:
        calls["audio"] = str(audio)
        calls["template"] = "tpl_saved_in_settings"
        out = root / "avatar.mp4"
        ffmpeg("-f", "lavfi", "-i", "color=c=red:size=320x180:rate=30:duration=3",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(out))
        return out

    made = xv.credibility_make(
        p, voice_cfg={"voice_name": "Roz"},
        heygen={"template_id": "tpl_saved_in_settings", "resolution": "1080p"},
        speak=speak, render=render)
    assert made["mode"] == "presenter", made
    assert calls["text"] == cred.CREDIBILITY_DEFAULT_TEXT
    assert calls["template"] == "tpl_saved_in_settings"
    assert "heygen_api" not in json.dumps(calls)
    comp = p.compile()
    assert xv.credibility_mode(p) == "presenter"
    assert any(h.get("id") == cred.CREDIBILITY_ID for h in comp.get("insert_hosts") or [])
    assert 'data-host="full"' in comp["html"]
    print("ok    uploaded clip plays before the intro; presenter clip uses the saved template id")


def test_trees() -> None:
    for rel in ("explainer_credibility.py", "explainer_video.py", "web_gui.py",
                "templates/index.html", "static/explainer/runtime.js"):
        a = (ROOT / APPS[0] / rel).read_bytes()
        b = (ROOT / APPS[1] / rel).read_bytes()
        assert a == b, rel
    print("ok    both app trees carry the bumper")


def main() -> None:
    test_constants()
    test_absent_is_unchanged()
    test_default_off()
    test_before_intro()
    test_off_and_custom()
    test_fallback_and_pacing()
    test_hook_enforcer_unchanged()
    test_file_and_presenter()
    test_trees()
    print("PASS  credibility bumper")


if __name__ == "__main__":
    main()
