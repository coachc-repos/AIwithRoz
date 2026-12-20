"""Avatar cap, repeated title endings, money advice, and thumbnail layouts.

No network. The checks live in channel_performance so the explainer, the idea
scorer, and thumbnail generation share one copy.

    python -m pytest scriptcraft-app-v3/tests/test_avatar_promise_guardrails.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scriptcraft-app-v3"))

from linedrive_azure.agents import channel_performance as cp  # noqa: E402


def test_avatar_share_defaults_to_five_percent_and_an_override_wins():
    assert cp.avatar_share_pct(None) == 5
    assert cp.avatar_share_pct("") == 5
    assert cp.avatar_share_pct("default") == 5
    assert cp.avatar_share_pct("nope") == 5
    assert cp.avatar_share_key(None, None) == "default"
    # A number the user set on the episode. Older saved keys still resolve.
    assert cp.avatar_share_pct("20") == 20
    assert cp.avatar_share_pct("20%") == 20
    assert cp.avatar_share_pct("15", "default") == 15
    assert cp.avatar_share_pct(None, "lots") == 50
    assert cp.avatar_share_pct("brief") == 10
    assert cp.avatar_share_pct("mine") == 0
    # An explicit default beats a saved override.
    assert cp.avatar_share_pct("default", "50") == 5


def test_avatar_cap_keeps_the_first_20_seconds_clear_unless_the_share_is_raised():
    duration = 600.0  # 5% is 30 seconds; 20% is 120 seconds
    windows = [
        {"t0": 0.0, "t1": 25.0, "layout": "full"},
        {"t0": 8.0, "t1": 18.0, "layout": "pip"},
        {"t0": 200.0, "t1": 230.0, "layout": "right"},
        {"t0": 400.0, "t1": 420.0, "layout": "full"},
    ]
    capped = cp.cap_avatar_windows(windows, duration, cp.avatar_share_pct("default"))
    assert capped, capped
    assert all(w["t0"] >= 20.0 for w in capped)
    assert not any(w["t0"] < 20 for w in capped)
    # The window that lived entirely inside the first 20 seconds is gone.
    assert all(w["t1"] > 20 for w in capped)
    total = sum(w["t1"] - w["t0"] for w in capped)
    assert total <= duration * 0.05 + 0.2
    # The early stub (20-25s) is dropped before the later moments.
    assert min(w["t0"] for w in capped) >= 200.0

    # Her short verdict is allowed and counts inside the 5 percent, not on top of it.
    verdict = [
        {"t0": 40.0, "t1": 80.0, "layout": "full", "role": "aside"},
        {"t0": 300.0, "t1": 312.0, "layout": "full", "role": "verdict"},
    ]
    kept = cp.cap_avatar_windows(verdict, duration, cp.avatar_share_pct("default"))
    assert any(cp.window_is_verdict(w) for w in kept), kept
    assert sum(w["t1"] - w["t0"] for w in kept) <= duration * 0.05 + 0.2
    rule = cp.avatar_placement_rule()
    assert "verdict" in rule and "optional" in rule
    assert "when that footage is supplied" not in rule
    assert "required" not in rule.lower()
    assert "warn when" in rule

    raised = cp.cap_avatar_windows(windows, duration, cp.avatar_share_pct("20"))
    assert all(w["t0"] >= 20.0 for w in raised)
    raised_total = sum(w["t1"] - w["t0"] for w in raised)
    assert raised_total > total
    assert raised_total <= duration * 0.20 + 0.2
    # 20% has room for the later windows and the trimmed opening.
    assert any(w["t0"] == 20.0 for w in raised)

    # A missing runtime still clears the opening and keeps the later windows.
    unknown = cp.cap_avatar_windows(windows, 0, 5)
    assert unknown and all(w["t0"] >= 20 for w in unknown)
    assert any(w["t0"] >= 200 for w in unknown)
    # "Only where I put it" still clears the first 20 seconds and does not apply the 5% cap.
    placed = cp.cap_avatar_windows(windows, duration, 0)
    assert all(w["t0"] >= 20.0 for w in placed)
    assert sum(w["t1"] - w["t0"] for w in placed) > duration * 0.05


def test_repeated_title_ending_is_advisory_and_does_not_reject_the_title():
    recent = [
        "Musk Will Win the AI Race - Here is Why",
        "The People Getting Rich Off AI Doom",
    ]
    notes = cp.title_ending_notes("Google Will Win the Chip Race - Here is Why", recent)
    assert notes and "here is why" in notes[0]
    assert "does not replace the title" in notes[0]
    # The same ending with no recent titles is not a flag. The user picks the title.
    assert cp.title_ending_notes("Google Will Win the Chip Race - Here is Why", []) == []
    assert cp.title_ending_notes("Musk Will Win the AI Race - Here is Why", recent) == []
    assert cp.title_problems("Musk Will Win the AI Race - Here is Why") == []
    assert cp.title_problems("Google Will Win the Chip Race - Here is Why") == []
    fresh = cp.title_ending_notes("Five Labs Now See What the Others Cannot", recent)
    assert fresh == []


def test_money_advice_lines_are_flagged():
    script = (
        "Host:\nThe fund bought the lab in March.\n"
        "Check your fund before the close.\n"
        "I would invest in the chip makers.\n"
        "Look at your portfolio and sell the rest.\n"
        "You should buy the shares.\n"
        "The report counted five labs.\n"
    )
    flags = cp.money_advice_flags(script)
    phrases = {p for item in flags for p in item["phrases"]}
    assert "check your fund" in phrases
    assert "invest in" in phrases
    assert "your portfolio" in phrases
    assert "buy" in phrases
    assert "sell" in phrases
    assert all("five labs" not in item["line"].lower() for item in flags)
    rules = cp.script_rules()
    assert "NO MONEY ADVICE" in rules
    assert "check your fund" in rules
    assert "CHANNEL PROMISE: AI news for people outside tech, from two software insiders." in rules
    assert "ONE STORY, NOT A LIST" in rules
    assert "returns to the hook" in rules
    assert "13. [ ] The script is one story, not a list of topics." in cp.DRAFT_SCORE_CHECKLIST
    ideas = cp.ideas_block("auto")
    assert "CHANNEL PROMISE" in ideas and "Grok Bot" in ideas
    assert "lifestyle how-tos" in ideas
    promo = {"title": "How Grok Bot Changes Your Morning Routine", "claim": "A product promo for Grok Bot."}
    assert "Grok Bot" in cp.idea_depriority_reason(promo)
    life = {"title": "My Morning Routine with AI", "claim": "A lifestyle how-to."}
    assert "lifestyle" in cp.idea_depriority_reason(life)
    assert cp.idea_depriority_reason({"title": "Five Labs Lost the Briefing"}) == ""


def test_thumbnail_layouts_and_colors_do_not_repeat_the_last_one():
    first = cp.vary_thumbnail_plans(4, last_layout="big_number", last_scheme="navy_gold")
    assert len(first) == 4
    assert first[0]["layout"] != "big_number"
    assert first[0]["scheme"] != "navy_gold"
    assert all("crimson" not in item["background"].lower() or "not a crimson" in item["background"].lower()
               for item in first)
    for prev, nxt in zip(first, first[1:]):
        assert nxt["layout"] != prev["layout"]
        assert nxt["scheme"] != prev["scheme"]
    again = cp.vary_thumbnail_plans(1, last_layout=first[-1]["layout"], last_scheme=first[-1]["scheme"])
    assert again[0]["layout"] != first[-1]["layout"]
    assert again[0]["scheme"] != first[-1]["scheme"]
    # A realistic AI face of a real person is flagged. Roz is not.
    assert cp.thumbnail_real_person_flags("a photorealistic portrait of Elon Musk")
    assert cp.thumbnail_real_person_flags("use Elon instead of Roz")
    assert cp.thumbnail_real_person_flags("Roz pointing at a gold number") == []
    assert cp.thumbnail_real_person_flags("place the approved photo of Roz", supplied_roz_photo=True) == []
    assert cp.thumbnail_real_person_flags(
        "photorealistic portrait of Elon Musk beside Roz", supplied_roz_photo=True)
    assert cp.thumbnail_needs_disclosure("an AI-generated Elon") is True
    state = Path(__file__).resolve().parent / "_thumb_state_tmp.json"
    try:
        cp.write_thumbnail_layout_state(str(state), first[-1]["layout"], first[-1]["scheme"])
        saved = cp.read_thumbnail_layout_state(str(state))
        assert saved["layout"] == first[-1]["layout"]
        assert saved["scheme"] == first[-1]["scheme"]
    finally:
        if state.exists():
            state.unlink()


def test_roz_photo_library_rotates_and_an_empty_folder_is_only_a_note(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert cp.list_roz_photos(str(empty)) == []
    note = cp.roz_photo_library_note([])
    assert note == cp.ROZ_PHOTO_NOTE
    assert "\n" not in note
    lowered = note.lower()
    for banned in ("warning", "missing", "required", "error", "must film", "upload"):
        assert banned not in lowered
    assert cp.assign_roz_photos(3, []) == ["", "", ""]

    library = tmp_path / "photos"
    library.mkdir()
    for name in ("a.jpg", "b.png", "notes.txt", "c.webp"):
        (library / name).write_bytes(b"x")
    photos = cp.list_roz_photos(str(library))
    assert [Path(p).name for p in photos] == ["a.jpg", "b.png", "c.webp"]
    first = cp.assign_roz_photos(3, photos, last_used="a.jpg")
    assert [Path(p).name for p in first] == ["b.png", "c.webp", "a.jpg"]
    again = cp.assign_roz_photos(2, photos, last_used=Path(first[-1]).name)
    assert Path(again[0]).name != "a.jpg"
    assert Path(again[0]).name != Path(again[1]).name
    assert cp.roz_photo_library_note(photos) == ""
    only = cp.assign_roz_photos(2, [photos[0]], last_used="a.jpg")
    assert [Path(p).name for p in only] == ["a.jpg", "a.jpg"]


def test_intro_is_on_after_the_hook_and_outside_the_avatar_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIPTCRAFT_CHANNEL_DIR", str(tmp_path / "channel"))
    monkeypatch.delenv("HEYGEN_API_KEY", raising=False)
    monkeypatch.delenv("HEYGEN_TEMPLATE_ID", raising=False)
    sys.path.insert(0, str(ROOT / "scriptcraft-app-v3"))
    import explainer_video as xv

    assert xv.include_intro_on(None) is False
    assert xv.include_intro_on("on") is True
    assert xv.include_intro_on("off") is False
    assert xv.include_disclosure_on(None) is True
    assert xv.include_disclosure_on("off") is False
    assert xv.intro_disclosure_line(None) == "I'm Roz's digital twin."
    assert xv._cli(["make-intro-disclosure"]) == 2
    assert not (tmp_path / "channel" / xv.INTRO_WITH_DISCLOSURE).exists()
    try:
        xv.make_disclosure_intro(speak=None, render=None)
        raise AssertionError("a missing HeyGen call should not write an intro")
    except RuntimeError as exc:
        assert "not configured" in str(exc).lower()

    work = tmp_path / "work"
    work.mkdir()

    def clip(path: Path, seconds: float) -> Path:
        import subprocess
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             f"testsrc2=size=320x180:rate=30:duration={seconds}",
             "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
            check=True)
        return path

    base = clip(work / "intro.mp4", 3)
    disc = clip(work / "disc.mp4", 2)
    xv.save_channel_bookend("intro", base)
    calls = {"n": 0}

    def speak(text):
        calls["n"] += 1
        path = work / "line.mp3"
        path.write_bytes(b"audio")
        return path

    def render(audio):
        calls["n"] += 1
        return disc

    made = xv.make_disclosure_intro(speak=speak, render=render, template_id="tpl")
    assert made["ready"] and not made["cached"]
    assert Path(made["file"]).is_file() and Path(made["file"]).stat().st_size > 1000
    again = xv.make_disclosure_intro(speak=speak, render=render, template_id="tpl")
    assert again["cached"] and calls["n"] == 2

    on = xv.resolve_bookend({"include_intro": True}, "intro")
    assert on["source"] == "channel" and "intro_with_disclosure" in on["file"]
    assert not on.get("disclosure_only")
    short = xv.resolve_bookend({"include_intro": False}, "intro")
    assert short.get("disclosure_only") and xv.INTRO_DISCLOSURE_CLIP in short["file"]
    assert "intro_with_disclosure" not in short["file"]
    music = xv.resolve_bookend({"include_intro": True, "include_disclosure": False}, "intro")
    assert music["source"] == "channel" and music.get("file")
    assert "intro_with_disclosure" not in music["file"] and not music.get("disclosure_only")
    off = xv.resolve_bookend({"include_intro": False, "include_disclosure": False}, "intro")
    assert off["source"] == "off" and not off["file"]

    compiled = {
        "slides": [
            {"id": "s01", "kind": "slide", "role": "hook", "section": "Hook", "t0": 0.0, "t1": 12.0, "w0": 0.0},
            {"id": "s02", "kind": "slide", "t0": 12.0, "t1": 40.0, "w0": 12.0},
        ],
        "end": 40.0, "html": "",
        "host_windows": [
            {"t0": 0.0, "t1": 10.0, "layout": "full"},
            {"t0": 25.0, "t1": 35.0, "layout": "full", "role": "verdict"},
        ],
    }
    xv.apply_bookends(compiled, intro=on)
    intro = next(s for s in compiled["slides"] if s.get("kind") == "intro")
    hook = next(s for s in compiled["slides"] if s["id"] == "s01")
    assert intro["t0"] + 0.05 >= 12.0
    assert intro.get("host") in ("", None)
    assert hook["t0"] < 20

    windows = [
        {"t0": 0.0, "t1": 10.0, "layout": "full"},
        {"t0": 30.0, "t1": 48.0, "layout": "full", "role": "verdict"},
        {"t0": 5.0, "t1": 13.0, "layout": "full", "role": "disclosure", "bookend": "intro"},
    ]
    plain = cp.cap_avatar_windows(windows, 600, 5)
    with_intro = cp.cap_avatar_windows(windows, 600, 5, intro_disclosure_seconds=8)

    def used(rows):
        return round(sum(w["t1"] - w["t0"] for w in rows), 3)

    assert used(plain) == used(with_intro)
    assert used(plain) <= 30
    assert all(w["t0"] >= 20 for w in with_intro)
    assert all(w.get("role") != "disclosure" for w in with_intro)
