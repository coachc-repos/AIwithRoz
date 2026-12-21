"""The credibility line lives in the script body. The music intro and the bumper default off.

The short digital-twin disclosure stays on, and it can play without the music sting.
No model call and no network.

    python3 scriptcraft-app-v3/tests/test_credibility_in_body.py
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
_CH = tempfile.mkdtemp(prefix="cred-body-channel-")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = _CH
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
sys.path.insert(0, str(ROOT / APPS[0]))

SAME = (
    "linedrive_azure/agents/channel_performance.py",
    "linedrive_azure/agents/pro_script_writer.py",
    "agent_instructions/channel_playbook.md",
    "explainer_video.py",
    "explainer_credibility.py",
    "web_gui.py",
    "templates/index.html",
)


def _load(app: str, rel: str, name: str):
    path = ROOT / app / rel
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _clip(path: Path, seconds: float) -> Path:
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         f"testsrc2=size=320x180:rate=30:duration={seconds}",
         "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        check=True)
    return path


def check_prompts() -> None:
    for app in APPS:
        cp = _load(app, "linedrive_azure/agents/channel_performance.py", "cp_" + app.replace("-", "_"))
        writer = _load(app, "linedrive_azure/agents/pro_script_writer.py", "writer_" + app.replace("-", "_"))
        rule = cp.CREDIBILITY_IN_BODY_RULE
        # 2026-12-21, the creator: "the inclusion in the script of 'christian and me' having 40+ year is misplaced
        # on a scene that is completely unrelated ... take that out for now on script generation". The rule every
        # writer carries now forbids the sentence.
        assert rule.startswith("NO CREDENTIALS SENTENCE") and "Do not write any sentence about the hosts' years of experience" in rule
        assert "40 plus years" not in rule and "Exactly once" not in rule
        assert "not in the FINAL HOOK, not in the story body, not in the close" in rule
        assert "by the end" not in rule and "you will learn" not in rule
        for body in (cp.retention_rules_body(False), cp.retention_rules_body(True),
                     cp.script_rules(), cp.script_rules(teaching=True), cp.script_rules(primer=True)):
            assert rule in body, app
            assert cp.PAYOFF_PROMISE_RULE in body or body.startswith("CHANNEL SCRIPT RULES for this primer"), app
        assert "no credentials" in cp.retention_rules_body(False)
        assert "FINAL HOOK is all that plays before the channel intro" in cp.retention_rules_body(False)
        assert rule in writer.SCRIPT_WRITER_PRO_SYSTEM
        assert rule in writer.SCRIPT_WRITER_PRO_SYSTEM_DIRECT
        playbook = writer.load_channel_playbook()
        assert "40 plus years combined" not in playbook and "## No credentials sentence" in playbook
        msg = writer.build_pro_user_message("A title", "A brief")
        assert "40 plus years combined" not in msg and "No credentials sentence" in msg
        assert "The credibility sentence is the one required" not in cp.retention_rules_body(False)
        print(f"ok    {app}: no writer adds a sentence about the hosts' experience")


def check_defaults() -> None:
    import explainer_credibility as cred
    import explainer_video as xv

    assert cred.CREDIBILITY_DEFAULT_ON is False
    assert xv.include_intro_on(None) is False
    assert xv.include_intro_on(True) is True
    assert xv.include_disclosure_on(None) is True
    assert xv.include_disclosure_on(False) is False
    bare = xv.resolve_bookend({}, "intro")
    assert bare["source"] == "off" and not bare["file"], bare
    for app in APPS:
        ui = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert '<option value="off" selected>intro: off</option>' in ui
        assert '<option value="on" selected>disclosure: on</option>' in ui
        assert "Off by default. The script weaves one short line into the story." in ui
        assert 'include_intro=_xv.include_intro_on(data.get("include_intro"))' in gui
        assert 'include_disclosure=_xv.include_disclosure_on(data.get("include_disclosure"))' in gui
        assert 'include_intro_on(d.get("include_intro", True))' not in gui
        assert "active = _xv._cred.CREDIBILITY_DEFAULT_ON if not rec else _xv._cred.is_on(rec)" in gui
    print("ok    music intro and credibility bumper default off; disclosure defaults on")


def check_disclosure_without_music() -> None:
    if not shutil.which("ffmpeg"):
        print("skip  disclosure clip (ffmpeg not available)")
        return
    import explainer_video as xv

    work = Path(tempfile.mkdtemp(prefix="cred-body-"))
    base = _clip(work / "intro.mp4", 4.0)
    disc = _clip(work / "disc.mp4", 1.5)
    xv.save_channel_bookend("intro", base)
    # A music intro on disk is not enough. The new default leaves it out.
    music_off = xv.resolve_bookend({}, "intro")
    assert music_off["source"] == "off", music_off

    def speak(text):
        path = work / "line.mp3"
        path.write_bytes(b"audio")
        return path

    made = xv.make_disclosure_intro(speak=speak, render=lambda audio: disc, template_id="tpl")
    assert made["ready"], made
    short = xv.resolve_bookend({}, "intro")
    assert short.get("disclosure_only"), short
    assert xv.INTRO_DISCLOSURE_CLIP in short["file"]
    assert "intro_with_disclosure" not in short["file"]
    assert xv.bookend_duration(short) > 0.5
    both = xv.resolve_bookend({"include_intro": True}, "intro")
    assert "intro_with_disclosure" in both["file"] and not both.get("disclosure_only")
    music = xv.resolve_bookend({"include_intro": True, "include_disclosure": False}, "intro")
    assert music.get("file") and "intro_with_disclosure" not in music["file"]
    quiet = xv.resolve_bookend({"include_intro": False, "include_disclosure": False}, "intro")
    assert quiet["source"] == "off" and not quiet["file"]
    print("ok    disclosure plays as a short clip when the music intro is off")


def check_trees() -> None:
    for rel in SAME:
        a = (ROOT / APPS[0] / rel).read_bytes()
        b = (ROOT / APPS[1] / rel).read_bytes()
        assert a == b, rel
    print("ok    both app trees match")


def main() -> None:
    check_trees()
    check_prompts()
    check_defaults()
    check_disclosure_without_music()
    print("PASS  credibility is in the script; intro bumper defaults off; disclosure stays separate")


if __name__ == "__main__":
    main()


def check_hosts_line() -> None:
    """The creator, 2026-12-21: "going with this one ... make sure the new scripts generated have this somewhere
    moving forward". The app adds the chosen passage itself, after the hook; the guard that cuts a writer's own
    experience sentence leaves it alone."""
    for app in APPS:
        cp = _load(app, "linedrive_azure/agents/channel_performance.py", "cph_" + app.replace("-", "_"))
        assert cp.HOSTS_LINE.startswith("Christian and I have spent more than forty years, between us,")
        assert cp.HOSTS_LINE.endswith("to help you see what is coming next.") and "We don't have all the answers." in cp.HOSTS_LINE
        rule = "_" * 60
        script = ("# A title\n\nFINAL HOOK:\nHost:\nA hook with a number, 43.\n\n" + rule + "\nTitle: A title\n" + rule + "\n"
                  "Heading: Chapter 1 - The first\nHost:\nThe first chapter.\n" + rule + "\nHeading: Chapter 2 - The second\nHost:\nThe second.\n")
        out, added = cp.add_hosts_line(script)
        assert added and out.count(cp.HOSTS_LINE) == 1
        assert out.index("A hook with a number") < out.index("Heading: Who We Are") < out.index(cp.HOSTS_LINE) < out.index("Heading: Chapter 1 - The first")
        assert "Host:\n" + cp.HOSTS_LINE + "\n" + rule + "\nHeading: Chapter 1" in out
        assert cp.add_hosts_line(out) == (out, False), "added once"
        assert cp.add_hosts_line("no headings here") == ("no headings here", False)
        src = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert src.index("leak_guard(raw_script_content)") < src.index("add_hosts_line(raw_script_content)")
    sys.path.insert(0, str(ROOT / APPS[0]))
    from linedrive_azure.agents import pro_script_writer as w, channel_performance as cp0
    clean, cut = w.leak_guard(out + "\nHost:\nChristian and I have more than forty years combined at top software companies, and a claim is not a price.\n")
    assert cp0.HOSTS_LINE in clean and len(cut) == 1 and "forty years combined" not in clean, cut
    print("ok    every new script gets the hosts' chosen passage after the hook, once; a writer's own is still cut")


check_hosts_line()
