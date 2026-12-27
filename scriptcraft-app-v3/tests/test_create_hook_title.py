"""Hooks and titles to pick from during Create Script (user, 2026-12-01):
"every script it generates need to give me three hooks to choose from, I choose
which hook, and it ends up being the FINAL HOOK in the returned script" and "I
also need to choose from three titles during script creation as well".

No network, no model: Claude is a stand-in. The dialog runs in Chrome.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_create_hook_title.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="cht-settings-")) / "settings.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
from linedrive_azure.agents import hook_title_options as hto  # noqa: E402
from linedrive_azure.agents.pro_script_writer import GROK_IMAGINE_STYLE_TAG  # noqa: E402

RAW = """FINAL HOOK:
Host:
Benchmarks are a scoreboard. But who is keeping score? Let us look at the numbers.
[PRODUCTION BEGIN]
[VERIFY BEFORE RENDER] Confirm the old hook's number.
[GROK IMAGINE / RESOLVE] A scoreboard in a dark room. """ + GROK_IMAGINE_STYLE_TAG + """
[COLD OPEN / RESOLVE] 0:00 to 0:15 over the image.
[PRODUCTION END]
________________________________________
Title: Can AI Benchmarks Predict Your Real Life
Script Type: Video
________________________________________
Heading: Chapter 1 - The Scoreboard Lies
Host:
Sixty five is the top score on the Artificial Analysis Index.
"""

PROCESSED = """Script-ID: ld-1
## FINAL HOOK
**Host:**


Old hook words here.
[PRODUCTION BEGIN]
[GROK IMAGINE / RESOLVE] old picture
[PRODUCTION END]
Heading: Chapter 1 - x
Host:
Chapter words.
"""

HOOKS = [
    {"angle": "The stakes", "text": "Sixty five. That is the top score — and it tells you almost nothing about your week.",
     "payoff": "Chapter 6", "image": "A glowing leaderboard panel in a dark room", "verify": ["Confirm 65 on the Index."]},
    {"angle": "The surprise", "text": "Turn the effort down and the winner drops, from first to fourth.",
     "payoff": "Chapter 2", "image": "A price chart", "verify": []},
    {"angle": "The verdict", "text": "Turn the effort down and the winner drops, from first to fourth.",       # a duplicate
     "payoff": "", "image": "", "verify": []},
    {"angle": "The verdict", "text": "Google says it won. Artificial Analysis says it tied. Who do you trust?",
     "payoff": "Chapter 7", "image": "The Google logo", "verify": []},
]
SWITCH_SCRIPT = RAW + """
=== ALTERNATE HOOKS ===
Not spoken.
1. [The claim] Every new AI launch comes with a chart of scores. OpenAI, Google and Anthropic all publish these charts. By the end, you will know your three scores.
   Image: A launch chart on a stage.
2. [The stakes] You pay twenty dollars a month for an AI plan. By the end, you will know the scores to check.
"""
TITLES = [{"title": "AI Benchmarks Are Lying to You - Here is Why", "why": "verdict"},
          {"title": "The Scoreboard That Ranks Every AI Is Broken", "why": "conflict"},
          {"title": "Sixty Five Points: What the Top AI Score Means", "why": "number"}]


class FakeClaude:
    def __init__(self):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.calls.append(kw)
        assert kw["model"] == "claude-opus-5-6" and kw["output_config"]["format"]["type"] == "json_schema"
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"hooks": HOOKS, "titles": TITLES}))],
                               stop_reason="end_turn", usage=SimpleNamespace(input_tokens=9000, output_tokens=900))


def check_hook_block() -> None:
    assert hto.current_hook(RAW) == "Benchmarks are a scoreboard. But who is keeping score? Let us look at the numbers."
    out = hto.apply_hook(RAW, "New hook words.", image="A leaderboard. " + GROK_IMAGINE_STYLE_TAG,
                         verify=["Confirm 65."])
    assert hto.current_hook(out) == "New hook words."
    assert out.startswith("FINAL HOOK:\nHost:\nNew hook words.\n[PRODUCTION BEGIN]\n[VERIFY BEFORE RENDER] Confirm 65.\n"
                          "[GROK IMAGINE / RESOLVE] A leaderboard."), out[:300]
    assert "old hook's number" not in out and "A scoreboard in a dark room" not in out
    assert "[COLD OPEN / RESOLVE] 0:00 to 0:15" in out, "the hook's other production lines stay"
    assert out.count("[PRODUCTION BEGIN]") == 1 and "Sixty five is the top score" in out
    # Without an image or VERIFY lines (your own words, or the writer's hook edited): only the words change.
    out = hto.apply_hook(RAW, "Edited words.")
    assert "[VERIFY BEFORE RENDER] Confirm the old hook's number." in out and "A scoreboard in a dark room" in out
    # A processed script ("## FINAL HOOK", "**Host:**", blank lines).
    out = hto.apply_hook(PROCESSED, "Fresh words — sharp.", image="pic", verify=[])
    assert "**Host:**\n\n\nFresh words, sharp.\n[PRODUCTION BEGIN]\n[GROK IMAGINE / RESOLVE] pic\n[PRODUCTION END]" in out, out
    assert hto.current_hook(out) == "Fresh words, sharp." and "Chapter words." in out
    # "Host: words" on one line.
    out = hto.apply_hook("FINAL HOOK:\nHost: one line hook.\n______\nTitle: t\n", "Two.")
    assert out.startswith("FINAL HOOK:\nHost: Two.\n______"), out
    # A script with no FINAL HOOK gets one at the top (under its # title).
    out = hto.apply_hook("# My Title\n\nHeading: Chapter 1 - x\nHost:\nWords.\n", "Hook here.", image="pic")
    assert out.startswith("# My Title\n\nFINAL HOOK:\nHost:\nHook here.\n[PRODUCTION BEGIN]\n[GROK IMAGINE / RESOLVE] pic\n"
                          "[PRODUCTION END]\n\n____"), out
    assert hto.current_hook(out) == "Hook here."
    print("ok    the FINAL HOOK block: the picked words go in (raw and processed scripts, one-line Host), its image and "
          "VERIFY lines are swapped for the pick's, other production lines stay; a script with no hook gets one at the top")


def check_options() -> None:
    fake = FakeClaude()
    got = hto.make_options(fake, RAW, "Can AI Benchmarks Predict Your Real Life", brief="Artificial Analysis index")
    hooks = got["hooks"]
    assert len(hooks) == 3 and [h["angle"] for h in hooks] == ["The stakes", "The surprise", "The verdict"], hooks
    assert "—" not in hooks[0]["text"] and "top score, and it tells" in hooks[0]["text"], "voice-safe: no dashes"
    assert hooks[0]["image"].endswith(GROK_IMAGINE_STYLE_TAG.strip()), "the style tag is added"
    assert hooks[2]["text"].startswith("Google says it won"), "a duplicate hook is dropped"
    assert [t["title"] for t in got["titles"]] == [t["title"] for t in TITLES]
    user = fake.calls[0]["messages"][0]["content"]
    assert "CURRENT HOOK:\nBenchmarks are a scoreboard." in user and "BRIEF:\nArtificial Analysis index" in user
    assert "SIX different hooks" in fake.calls[0]["system"] and "NO contractions" in fake.calls[0]["system"]
    # User 2026-12-01: hooks that opened on "S W E bench Verified" and "GDPval" for a video that explains
    # benchmarks to people who have never heard of them. The hook speaks from the viewer's world and sets
    # up the whole video; six angles to pick from.
    system = fake.calls[0]["system"]
    assert "WHO IS LISTENING: a general viewer" in system and "NO test names, acronyms" in system
    assert "sets up the WHOLE video" in system and '"SWE-bench", "GDPval"' in system
    for angle in ("The claim", "The stakes", "The fit", "The take", "The question", "The promise"):
        assert f'"{angle}"' in system, angle
    assert hto.HOOK_COUNT == 6 and hto.TITLE_COUNT == 3
    six = [{"angle": f"A{i}", "text": f"Hook number {i} is here.", "payoff": "", "image": "", "verify": []} for i in range(8)]
    many = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: SimpleNamespace(
        content=[SimpleNamespace(type="text", text=json.dumps({"hooks": six, "titles": TITLES * 2}))],
        stop_reason="end_turn", usage=SimpleNamespace(input_tokens=1, output_tokens=1)))))
    got6 = hto.make_options(many, "", "T", "B", before=True)
    assert len(got6["hooks"]) == 6 and len(got6["titles"]) == 3
    # The hook enforcer (PR #32) and the episode's hook length (PR #28) are in the same prompt, and
    # every option comes back with the enforcer's verdict.
    sp = hto.system_prompt(True)
    assert "THE HOOK ENFORCER" in sp and "Proof-point stack" in sp and sp.index("THE HOOK ENFORCER") < sp.index("PLAIN SPEECH RULES")
    assert "never as \"I think\"" in sp, "the take is a plain statement, not a hedge in the first 15 seconds"
    assert "For this episode, write 40-55 spoken words." in sp
    assert "For this episode, write 25-35 spoken words." in hto.system_prompt(True, "agent")
    assert all(isinstance(h["check"], dict) and "ok" in h["check"] for h in hooks), hooks
    clean = ("Sixty five is the top score on the Artificial Analysis Index. Google says Gemini four Neon "
             "tied it at sixty two. That ranking is misleading.")
    promised = clean + " By the end, you will know which test you can trust."
    good = hto.check_hook(clean)
    flagged = hto.check_hook(promised)
    allowed = hto.check_hook(promised, is_tutorial=True)
    bad = hto.check_hook("I think benchmarks might be broken. This video covers why. Welcome to AI with Roz.")
    assert good["ok"] and allowed["ok"] and not flagged["ok"], (good, flagged, allowed)
    assert "by the end" in flagged["payoff_promises"] and "you will know" in flagged["payoff_promises"]
    assert not bad["ok"] and "might" in bad["hedges"] and bad["proof_points"] == 0
    import web_gui
    assert web_gui._hook_check_note("Sixty five is the top score on the Artificial Analysis Index. Google says Gemini "
                                    "four Neon tied it at sixty two. That ranking is misleading.") == ""
    note = web_gui._hook_check_note("I think benchmarks might be broken. This video covers why.")
    assert "hook enforcer flags" in note and "0 of 2 proof points" in note and "might" in note, note
    print("ok    options: three hooks (three angles, no dashes, an image prompt with the style tag, duplicates dropped) "
          "and three titles; Claude sees the writer's hook as the one to beat; the hook enforcer's rules and the "
          "episode's hook length are in the prompt, and each option carries the enforcer's verdict")


def check_pick_flow() -> None:
    import web_gui
    fake = FakeClaude()
    web_gui._get_anthropic_client = lambda timeout=None: fake
    sid = "test-session-1"
    streamer = web_gui.ProgressStreamer(sid)
    web_gui.progress_streams[sid] = streamer
    out = {}

    def run():
        out["got"] = web_gui._create_pick_hook_and_title(sid, streamer, RAW, "Can AI Benchmarks Predict Your Real Life",
                                                         "the brief")
    t = threading.Thread(target=run, daemon=True)
    t.start()
    for _ in range(100):
        if sid in web_gui._CREATE_PICKS:
            break
        time.sleep(0.05)
    msgs = [json.loads(e) for e in streamer.events]      # every update of the run is kept (2026-12-12)
    choose = next(m["choose"] for m in msgs if m.get("choose"))
    assert len(choose["hooks"]) == 3 and len(choose["titles"]) == 3 and choose["current_title"].startswith("Can AI")
    assert choose["current_hook"].startswith("Benchmarks are a scoreboard")
    c = web_gui.app.test_client()
    r = c.post(f"/api/create/{sid}/pick", json={"action": "more"})
    assert r.status_code == 200 and len(r.get_json()["choose"]["hooks"]) == 3 and len(fake.calls) == 2
    r = c.post(f"/api/create/{sid}/pick", json={"action": "pick", "hook_index": 1,
                                               "hook": "Turn the effort down and the winner drops, from first to fourth. Watch.",
                                               "title": TITLES[0]["title"]})
    assert r.status_code == 200 and r.get_json()["success"], r.get_json()
    t.join(5)
    script, title = out["got"]
    assert title == TITLES[0]["title"]
    assert hto.current_hook(script) == "Turn the effort down and the winner drops, from first to fourth. Watch.", "your edit"
    assert "[GROK IMAGINE / RESOLVE] A price chart." in script and "old hook's number" not in script, "the pick's image"
    assert f"Title: {TITLES[0]['title']}" in script and "Title: Can AI Benchmarks" not in script
    assert c.post(f"/api/create/{sid}/pick", json={"action": "pick"}).status_code == 404, "not waiting any more"
    # Skip keeps both.
    sid2 = "test-session-2"
    streamer2 = web_gui.ProgressStreamer(sid2)
    t = threading.Thread(target=lambda: out.__setitem__("skip", web_gui._create_pick_hook_and_title(
        sid2, streamer2, RAW, "Working Title", "")), daemon=True)
    t.start()
    for _ in range(100):
        if sid2 in web_gui._CREATE_PICKS:
            break
        time.sleep(0.05)
    c.post(f"/api/create/{sid2}/pick", json={"action": "pick", "hook_index": -1, "hook": "", "title": ""})
    t.join(5)
    assert out["skip"] == (RAW, "Working Title")
    # The SSE stream passes the pick on as status "choose".
    sid3 = "test-session-3"
    s3 = web_gui.ProgressStreamer(sid3)
    web_gui.progress_streams[sid3] = s3
    s3.queue.put(json.dumps({"message": "🎯 Pick", "progress": 98, "done": False, "error": False, "choose": choose}))
    s3.result = {"success": False, "error": "stop here"}
    s3.send_update("❌ stop", -1)
    body = c.get(f"/progress/{sid3}").get_data(as_text=True)
    first = json.loads(next(ln for ln in body.split("\n\n")[0].split("\n") if ln.startswith("data: "))[len("data: "):])
    assert first["status"] == "choose" and len(first["choose"]["hooks"]) == 3, first
    print("ok    the create run waits for the pick: the hook (edited) goes in as the FINAL HOOK with its image, the title "
          "replaces the working title; ↻ more writes three new; Skip keeps both; the progress stream carries the pick")


def check_direct_voice() -> None:
    """User 2026-12-01: "The scripts are coming out too corny ... to the point and teach something ... opinion
    ... sprinkled throughout ... not wait for my final verdict at the end ... STOP being 'cute' --- stop with the
    stupid metaphors ... Put this in the first whole script pass first and we can do the agents on the backend later"."""
    from linedrive_azure.agents import pro_script_writer as pw
    d, base = pw.SCRIPT_WRITER_PRO_SYSTEM_DIRECT, pw.SCRIPT_WRITER_PRO_SYSTEM
    assert "VOICE: MATTER OF FACT. TEACH. GIVE THE TAKE ALL THE WAY THROUGH." in d
    assert d.index("VOICE: MATTER OF FACT") < d.index("PLAIN SPEECH RULES (ASD-STE100")
    for gone in ("Rhetorical questions are good", "Confident, practical, warm", "Cinematic, not a how-to",
                 "a title that states a claim and names the specific product, event, person, or genre, not a category"):
        assert gone in base and gone not in d, gone                         # the direct voice rewrites this line
    for want in ("Direct and factual", "Never say \"my verdict comes last\"", "NO metaphors, analogies, similes",
                 "Say the position on the whole question", "do not save a new verdict for here", "State the prediction plainly"):
        assert want in d, want
    assert "CHAPTER COUNT (REQUIRED)" in d and pw.PLAIN_SPEECH_RULES in d
    msg = pw.build_pro_user_message("T", "B", None, hook={"text": "Sixty five is the top score.", "payoff": "Chapter 6"},
                                    direct=True)
    # The classic writer's reference is the script the creator called great (2026-12-27), for format,
    # coverage, order, flow and honesty; the older tutorial reference is not sent with it.
    assert "<reference_script>" in msg and "<golden_reference>" not in msg and "<format_reference>" not in msg
    great = pw.load_great_reference()
    assert great.startswith("FINAL HOOK:") and "Number one is Nvidia" in great and great in msg
    assert "Heading: Who We Are" not in great and "WHAT CHANGED FROM THE FIRST DRAFT" not in great and "<!--" not in great
    for want in ("COVERAGE:", "Leave out none of the biggest", "ORDER:", "The biggest story is number one",
                 "Do NOT copy its topic", "ONLY when this video is a tutorial", "the app adds it"):
        assert want in msg, want
    assert "LOCKED HOOK" in msg and "<locked_hook>\nSixty five is the top score.\n</locked_hook>" in msg and "Chapter 6" in msg
    assert "the take goes in every chapter" in msg and "in the VOICE your system instructions" in msg
    assert msg.index("<locked_hook>") < msg.index("<reference_script>")
    old = pw.build_pro_user_message("T", "B")                              # the hosted agent's request: as before
    assert "<golden_reference>" in old and "LOCKED HOOK" not in old and "voice exactly" in old
    # The classic writer sends the direct prompt and the hook.
    import anthropic
    seen = {}

    class FakeStream:
        def __init__(self, **kw):
            seen.update(kw)
            self.text_stream = iter(["FINAL HOOK:\nHost:\nSixty five is the top score.\n"])

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="FINAL HOOK:\nHost:\nSixty five is the top score.\n")])
    keep, key = anthropic.Anthropic, os.environ.get("ANTHROPIC_API_KEY")
    anthropic.Anthropic = lambda **kw: SimpleNamespace(messages=SimpleNamespace(stream=lambda **k: FakeStream(**k)))
    os.environ["ANTHROPIC_API_KEY"] = "test-key"
    try:
        pw.write_pro_script("T", "B", hook={"text": "Sixty five is the top score.", "payoff": ""})
    finally:
        anthropic.Anthropic = keep
        if key is None:
            os.environ.pop("ANTHROPIC_API_KEY", None)
        else:
            os.environ["ANTHROPIC_API_KEY"] = key
    assert seen["system"] == d and "<locked_hook>" in seen["messages"][0]["content"]
    print("ok    the one-pass writer: matter of fact, a take in every chapter, no metaphors or cute closers, no verdict "
          "saved for the end; the old script is a format reference only; the hook picked first goes in word for word; "
          "the hosted agent's prompt and request are unchanged")


def check_pick_first() -> None:
    """User 2026-12-01: "focus WAY more on getting the right hook and title right before we even finalized the
    script". The Pro one-pass run: the pick from the brief, then the writer, then the rest."""
    import web_gui
    from linedrive_azure.agents import enhanced_autogen_system as eas
    fake = FakeClaude()
    web_gui._get_anthropic_client = lambda timeout=None: fake
    web_gui._recent_scripts_for_style_context = lambda **kw: [{"title": "Old", "excerpt": "Weapon one. Speed of steel."}]
    out_root = Path(tempfile.mkdtemp(prefix="cht-run-"))
    web_gui._get_run_output_dir = lambda script_title, create=True: (out_root / script_title.replace("?", "_"))
    web_gui._persist_version_artifacts = lambda *a, **k: None
    asked = {}
    written = RAW.replace("Benchmarks are a scoreboard. But who is keeping score? Let us look at the numbers.",
                          "Sixty five is the top score, and the writer changed a word.")

    class FakeSystem:
        def __init__(self, **kw):
            pass

        async def run_complete_script_workflow_sequential(self, **kw):
            asked.update(kw)
            return {"success": True, "script_content": written}
    keep = eas.EnhancedAutoGenSystem
    eas.EnhancedAutoGenSystem = FakeSystem
    sid = "create-first-1"
    streamer = web_gui.ProgressStreamer(sid)
    web_gui.progress_streams[sid] = streamer
    run = threading.Thread(target=lambda: asyncio.run(web_gui.process_script_creation(
        sid, "Can AI Benchmarks Predict Your Real Life", "general", "direct", "10 minutes", "video", "",
        checkboxes={"script": True}, description="Artificial Analysis Intelligence Index, effort settings",
        script_format="pro", pro_writer="classic")), daemon=True)
    run.start()
    try:
        for _ in range(200):
            if sid in web_gui._CREATE_PICKS:
                break
            time.sleep(0.05)
        assert sid in web_gui._CREATE_PICKS and web_gui._CREATE_PICKS[sid]["before"], "the run waits before the writer"
        assert not asked, "the writer has not started"
        system = fake.calls[-1]["system"]
        assert "The script is NOT written yet" in system and fake.calls[-1]["output_config"]["effort"] == "high"
        assert fake.calls[-1]["messages"][0]["content"].startswith("TITLE IDEA: Can AI Benchmarks")
        c = web_gui.app.test_client()
        r = c.post(f"/api/create/{sid}/pick", json={"action": "more"})
        assert r.get_json()["choose"]["before"] and "NOT written yet" in fake.calls[-1]["system"]
        c.post(f"/api/create/{sid}/pick", json={"action": "pick", "hook_index": 0, "hook": HOOKS[0]["text"].replace(" —", ","),
                                               "title": TITLES[1]["title"]})
        run.join(60)
    finally:
        eas.EnhancedAutoGenSystem = keep
    assert not run.is_alive(), "the run finished"
    res = streamer.result
    assert res and res["success"], res
    assert asked["script_topic"] == TITLES[1]["title"] and asked["pro_hook"]["text"].startswith("Sixty five. That is the top score,")
    assert asked["pro_hook"]["payoff"] == "Chapter 6"
    assert "FORMAT REFERENCE: recent scripts" in asked["topic_description"] and "GOLDEN REFERENCE SCRIPT" not in asked["topic_description"]
    script = res["enhanced_script"]
    assert hto.current_hook(script) == hto._voice_safe(HOOKS[0]["text"]), "the picked hook word for word"
    assert res["script_title"] == TITLES[1]["title"] and TITLES[1]["title"] in script.split("\n")[0]
    assert len([m for m in fake.calls if "NOT written yet" not in m["system"]]) == 0, "no second pick after the writer"
    assert "hook" in res["stages_run"] and "title" in res["stages_run"]
    # Every hook written for the run is saved with the script (user 2026-12-02), never spoken.
    saved = hto.saved_hooks(script)
    assert "=== ALTERNATE HOOKS ===" in script and len(saved["hooks"]) == 3, saved
    assert [h["angle"] for h in saved["hooks"]] == ["The stakes", "The surprise", "The verdict"]
    assert saved["hooks"][0]["image"].endswith(GROK_IMAGINE_STYLE_TAG.strip()) and saved["hooks"][0]["payoff"] == "Chapter 6"
    assert saved["titles"] == [t["title"] for t in TITLES]
    from console_ui.text_processing import spoken_text
    assert "Google says it won" not in spoken_text(script), "the saved hooks are not spoken"
    print("ok    Pro one-pass run: three hooks and titles from the brief (high effort) before the writer; the writer gets "
          "the picked title and hook (format-only references); the hook stays word for word; no second pick after")


def check_saved_and_switch() -> None:
    """User 2026-12-02: "Please store all of the hooks moving forward so I can switch them out if I want"."""
    import web_gui
    from console_ui.text_processing import spoken_word_count
    base = RAW + "\n=== SUPPORTING RESEARCH AND EXPERT PERSPECTIVES ===\nNotes.\n"
    hooks = [{"angle": "The claim", "text": "Every new AI launch comes with a chart of scores. OpenAI, Google and "
              "Anthropic all publish these charts. By the end, you will know your three scores.", "payoff": "Chapter 2",
              "image": "A launch chart on a stage. " + GROK_IMAGINE_STYLE_TAG, "verify": []},
             {"angle": "The stakes", "text": "You pay twenty dollars a month for an AI plan. OpenAI and Google sell "
              "those plans with charts of scores. By the end, you will know the scores to check.", "payoff": "",
              "image": "", "verify": ["Confirm the twenty dollar price."]}]
    s1 = hto.with_saved_hooks(base, hooks, ["Only 3 AI Benchmark Scores Matter for Your Work"])
    assert spoken_word_count(s1) == spoken_word_count(base), "the section is never spoken"
    assert hto.current_hook(s1) == hto.current_hook(base) and s1.rstrip().endswith("Titles offered: Only 3 AI Benchmark Scores Matter for Your Work")
    assert web_gui._extract_script_title_for_output(s1) == "Can AI Benchmarks Predict Your Real Life"
    again = hto.with_saved_hooks(s1, hooks[:1])
    assert again.count("=== ALTERNATE HOOKS ===") == 1 and len(hto.saved_hooks(again)["hooks"]) == 2, "no repeats"
    # Switching: the chosen hook goes in (its image and VERIFY lines), the old one is saved.
    s2 = hto.switch_hook(s1, hooks[1]["text"], image="", verify=hooks[1]["verify"])
    assert hto.current_hook(s2) == hooks[1]["text"]
    assert "[VERIFY BEFORE RENDER] Confirm the twenty dollar price." in s2 and "old hook's number" not in s2.split("=== ALTERNATE")[0]
    old = hto.saved_hooks(s2)["hooks"][-1]
    assert old["angle"] == "Earlier hook" and old["text"].startswith("Benchmarks are a scoreboard")
    assert old["image"].startswith("A scoreboard in a dark room") and old["verify"] == ["Confirm the old hook's number."]
    back = hto.switch_hook(s2, old["text"], image=old["image"], verify=old["verify"])
    assert hto.current_hook(back) == old["text"] and "A scoreboard in a dark room" in back.split("=== ALTERNATE")[0], "switch back"
    # The route: list, apply, generate.
    fake = FakeClaude()
    web_gui._get_anthropic_client = lambda timeout=None: fake
    c = web_gui.app.test_client()
    d = c.post("/api/script/hooks", json={"script": s1, "action": "list"}).get_json()
    assert d["success"] and len(d["hooks"]) == 2 and d["current"].startswith("Benchmarks are") and not any(h["in_use"] for h in d["hooks"])
    assert all("ok" in (h["check"] or {}) for h in d["hooks"])
    d = c.post("/api/script/hooks", json={"script": s1, "action": "apply", "index": 0, "hook": hooks[0]["text"]}).get_json()
    assert d["success"] and hto.current_hook(d["script"]) == hooks[0]["text"] and d["hooks"][0]["in_use"]
    assert "[GROK IMAGINE / RESOLVE] A launch chart on a stage." in d["script"]
    assert d["hooks"][-1]["text"].startswith("Benchmarks are a scoreboard"), "the replaced hook is saved"
    d = c.post("/api/script/hooks", json={"script": RAW, "action": "generate"}).get_json()
    assert d["success"] and len(d["hooks"]) == 3 and "SCRIPT:" in fake.calls[-1]["messages"][0]["content"]
    assert c.post("/api/script/hooks", json={"script": " ", "action": "list"}).status_code == 400
    print("ok    every hook is saved with the script in an ALTERNATE HOOKS section (never spoken, no repeats, titles "
          "too); 🎯 Switch hook puts one in (its image and VERIFY lines) and saves the one it replaces; six more on request")


def check_hook_craft_and_learning() -> None:
    """User 2026-12-02: "The hooks are still not great. For example the word 'scores' is repeated
    over and over again ... you need to do more research on what will work and let's get this
    right moving forward. It should be to the point but it still needs to flow, be punchy, and a
    bit clever without being corny"."""
    import web_gui
    draft, fixed = hto.SEED_EXAMPLES["edits"][0]
    assert hto.repeated_words(draft) == [["scores", 4]] and hto.repeated_words(fixed) == []
    c = hto.check_hook(draft)
    assert not c["ok"] and c["repeats"] == [["scores", 4]], c
    assert "“scores” 4 times" in web_gui._hook_check_note(draft)
    sp = hto.system_prompt(True)
    for want in ("HOOK CRAFT", "Confirm the click", "the \"wait, what?\" moment", "a short punch of two to five words",
                 "Use a content word at most twice", "Clever, never corny", "works on mute",
                 "the four hook killers", "HOOKS THIS CREATOR WROTE OR APPROVED", "WHAT THE CREATOR CHANGED", fixed):
        assert want in sp, want
    assert sp.index("HOOK CRAFT") < sp.index("PLAIN SPEECH RULES")
    mine = hto.system_prompt(True, examples={"approved": ["A brand new approved hook with enough words in it here."],
                                             "edits": [("old draft words", "new final words")]})
    assert mine.index("A brand new approved hook") < mine.index(fixed), "the creator's newest come first"
    # A hook that leans on one word is rewritten by one short call; the others stay.
    calls = []

    class Fixer:
        def __init__(self):
            self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

        def create(self, **kw):
            calls.append(kw)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"hooks": [fixed]}))],
                                   usage=SimpleNamespace(input_tokens=5, output_tokens=5))
    hooks = [{"angle": "The claim", "text": draft, "image": "pic"}, {"angle": "The fit", "text": "A clean hook here."}]
    out = hto.repair_repeats(Fixer(), hooks)
    assert out[0]["text"] == fixed and out[0]["image"] == "pic" and out[1]["text"] == "A clean hook here."
    assert len(calls) == 1 and calls[0]["system"] == hto.REPAIR_PROMPT and "(scores, chart)" in calls[0]["messages"][0]["content"]
    # The creator's picks, switches and hand edits are saved and teach the next round.
    web_gui._save_scriptcraft_settings({})
    web_gui._record_hook(fixed, draft, "pick")
    web_gui._record_hook("Too short.", "", "pick")
    ex = web_gui._hook_examples()
    assert ex["approved"] == [fixed] and ex["edits"] == [(draft, fixed)], ex
    c2 = web_gui.app.test_client()
    before = "FINAL HOOK:\nHost:\n" + draft + "\n____\n"
    after = "FINAL HOOK:\nHost:\nYou pay twenty dollars a month for an AI plan. OpenAI and Google sell it with a chart. Few of those numbers are about you.\n____\n"
    d = c2.post("/api/script/hooks", json={"action": "learn", "script": after, "before": before}).get_json()
    assert d["learned"] and web_gui._hook_examples()["approved"][0].startswith("You pay twenty dollars")
    assert not c2.post("/api/script/hooks", json={"action": "learn", "script": after, "before": after}).get_json()["learned"]
    fake = FakeClaude()
    web_gui._get_anthropic_client = lambda timeout=None: fake
    c2.post("/api/script/hooks", json={"script": RAW, "action": "generate"})
    assert "You pay twenty dollars a month" in fake.calls[-1]["system"], "saved hooks reach the next generation"
    page = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert "action: 'learn', script: text, before: before" in page and "r[1] + ' times'" in page
    print("ok    hook craft (confirm the click, the turn, the promise; flow and a short punch; no leaning on one word; "
          "clever, not corny); repeats flagged and fixed by one short call; the creator's picks, switches and edits "
          "are saved and teach the next hooks")


def check_dialog() -> None:
    import web_gui
    sys.path.insert(0, str(ROOT / APPS[0]))
    import explainer_video as xv
    if not xv.find_chrome():
        print("skip  dialog: no Chrome")
        return
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    choose = {"hooks": [{**h, "text": h["text"].replace("—", ",")} for h in (HOOKS[0], HOOKS[1], HOOKS[3])],
              "titles": TITLES, "current_hook": "Old hook.", "current_title": "Working Title"}
    choose["hooks"][0]["check"] = {"ok": True, "proof_points": 3, "proof_points_needed": 2, "hedges": [],
                                   "logo_before_payoff": False, "words": 44}
    choose["hooks"][1]["check"] = {"ok": False, "proof_points": 1, "proof_points_needed": 2, "hedges": ["might"],
                                   "logo_before_payoff": True, "words": 30}

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            for _ in range(200):
                if await ch.evaluate("document.readyState === 'complete' && typeof openCreatePicker === 'function'"):
                    break
                await asyncio.sleep(0.1)
            await ch.evaluate("""(() => { window.__sent = []; const real = window.fetch; window.__realFetch = real;
                window.fetch = async (url, o) => { if (String(url).includes('/api/create/')) { window.__sent.push([url, JSON.parse(o.body)]);
                    return new Response(JSON.stringify({success: true}), {status: 200, headers: {'Content-Type': 'application/json'}}); }
                    return real(url, o); }; return true; })()""")
            await ch.evaluate(f"openCreatePicker('sid-x', {json.dumps(choose)})")
            first = json.loads(await ch.evaluate("""JSON.stringify({
                hooks: document.querySelectorAll('#createPickModal input[name="cpHook"]').length,
                titles: document.querySelectorAll('#createPickModal input[name="cpTitle"]').length,
                text: document.querySelector('#createPickModal .cp-hook-text').value,
                checks: Array.from(document.querySelectorAll('#createPickModal .cp-hooks label')).map(l => l.textContent.replace(/\s+/g, ' ')),
                len: document.querySelector('#createPickModal .cp-hook-len').textContent})"""))
            # Pick the third hook, edit it, pick the second title, use them.
            await ch.evaluate("""(() => { const m = document.getElementById('createPickModal');
                const r = m.querySelector('input[name="cpHook"][value="2"]'); r.checked = true; r.dispatchEvent(new Event('change'));
                const ta = m.querySelector('.cp-hook-text'); ta.value = ta.value + ' You decide.'; ta.dispatchEvent(new Event('input'));
                m.querySelector('input[name="cpTitle"][value="1"]').checked = true;
                m.querySelector('.cp-apply').click(); return true; })()""")
            for _ in range(50):
                if await ch.evaluate("!document.getElementById('createPickModal')"):
                    break
                await asyncio.sleep(0.1)
            sent = json.loads(await ch.evaluate("JSON.stringify(window.__sent)"))
            # Skip, on a second dialog.
            await ch.evaluate(f"openCreatePicker('sid-y', {json.dumps(choose)})")
            # Skip asks first (user 2026-12-02: a pick was lost to Skip on an iPhone): No keeps the dialog.
            await ch.evaluate("window.__asked = []; window.confirm = (m) => { window.__asked.push(m); return false; }; "
                              "document.querySelector('#createPickModal .cp-skip').click()")
            await asyncio.sleep(0.3)
            kept = json.loads(await ch.evaluate("JSON.stringify({open: !!document.getElementById('createPickModal'), "
                                                "n: window.__sent.length, asked: window.__asked})"))
            await ch.evaluate("window.confirm = () => true; document.querySelector('#createPickModal .cp-skip').click()")
            await asyncio.sleep(0.5)
            sent2 = json.loads(await ch.evaluate("JSON.stringify(window.__sent)"))
            # User 2026-12-02: "this modal keeps timing out and I have no way to close it".
            # ✕ asks while the run waits (No keeps it, Yes skips); Esc does the same.
            await ch.evaluate(f"openCreatePicker('sid-c', {json.dumps(choose)})")
            await ch.evaluate("window.confirm = () => false; document.querySelector('#createPickModal .cp-close').click()")
            await asyncio.sleep(0.2)
            closing = {"kept": await ch.evaluate("!!document.getElementById('createPickModal')"),
                       "wait": await ch.evaluate("document.querySelector('#createPickModal .cp-wait').textContent")}
            await ch.evaluate("window.confirm = () => true; document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))")
            await asyncio.sleep(0.4)
            closing["esc_closed"] = await ch.evaluate("!document.getElementById('createPickModal')")
            closing["esc_sent"] = json.loads(await ch.evaluate("JSON.stringify(window.__sent[window.__sent.length - 1])"))
            # The run moved on (a timeout): the stream closes the dialog.
            await ch.evaluate(f"openCreatePicker('sid-t', {json.dumps(choose)})")
            await ch.evaluate("window._createPick.runMovedOn('timed out'); true")
            closing["moved_closed"] = await ch.evaluate("!document.getElementById('createPickModal') && !window._createPick")
            # A pick for a run that is gone: it says so and closes.
            await ch.evaluate("""(() => { const real = window.fetch; window.fetch = async (url, o) => String(url).includes('/api/create/')
                ? new Response(JSON.stringify({success: false, error: 'This run is no longer waiting for a pick (it ended, timed out, or the app restarted). Press Create again.'}), {status: 404, headers: {'Content-Type': 'application/json'}})
                : real(url, o); return true; })()""")
            await ch.evaluate(f"openCreatePicker('sid-g', {json.dumps(choose)})")
            await ch.evaluate("document.querySelector('#createPickModal .cp-apply').click()")
            await asyncio.sleep(0.5)
            closing["gone_note"] = await ch.evaluate("(document.querySelector('#createPickModal .cp-status') || {}).textContent || ''")
            await asyncio.sleep(2.6)
            closing["gone_closed"] = await ch.evaluate("!document.getElementById('createPickModal')")
            # 🎯 Switch hook on a loaded script (the real /api/script/hooks; cloud save stubbed).
            await ch.evaluate("""(() => { window.fetch = window.__realFetch || window.fetch;
                window.__saved = 0; window._saveScriptCopyToCloud = async () => { window.__saved++; };
                window.renderMarkdownContent = () => {}; return true; })()""")
            await ch.evaluate(f"window.currentScript = {json.dumps(SWITCH_SCRIPT)}; openSwitchHook()")
            for _ in range(50):
                if await ch.evaluate("document.querySelectorAll('#switchHookModal input[name=\"shHook\"]').length > 1"):
                    break
                await asyncio.sleep(0.1)
            listed = json.loads(await ch.evaluate("""JSON.stringify({n: document.querySelectorAll('#switchHookModal input[name="shHook"]').length,
                cur: (document.querySelector('#switchHookModal .sh-current') || {}).textContent || ''})"""))
            await ch.evaluate("document.querySelector('#switchHookModal .sh-apply').click()")
            for _ in range(50):
                if await ch.evaluate("window.__saved > 0"):
                    break
                await asyncio.sleep(0.1)
            switched = json.loads(await ch.evaluate("""JSON.stringify({saved: window.__saved, script: window.currentScript,
                before: window._prePolishScript, status: document.querySelector('#switchHookModal .sh-status').textContent})"""))
            assert kept["open"] and kept["n"] == 1 and "Skip the pick?" in kept["asked"][0], kept
            return first, sent, sent2, listed, switched, closing
    try:
        first, sent, sent2, listed, switched, closing = asyncio.run(go())
    finally:
        srv.shutdown()
    assert first["hooks"] == 4 and first["titles"] == 5, first                  # 3 + keep; 3 + keep + your own
    assert first["text"] == choose["hooks"][0]["text"] and "words" in first["len"], first
    assert "✅ Passes the hook rules: 3 proof points" in first["checks"][0], first["checks"][0]
    assert ("⚠️ Hook rules: 1 of 2 proof points · hedges: might · channel name before the payoff"
            in first["checks"][1]), first["checks"][1]
    url, body = sent[0]
    assert url.endswith("/api/create/sid-x/pick"), url
    assert body == {"action": "pick", "hook_index": 2, "hook": choose["hooks"][2]["text"] + " You decide.",
                    "title": TITLES[1]["title"]}, body
    assert sent2[1][1] == {"action": "pick", "hook_index": -1, "hook": "", "title": ""}, sent2
    assert closing["kept"] and "The run waits for your pick until" in closing["wait"], closing
    assert closing["esc_closed"] and closing["esc_sent"][1] == {"action": "pick", "hook_index": -1, "hook": "", "title": ""}, closing
    assert closing["moved_closed"] and "no longer waiting" in closing["gone_note"] and closing["gone_closed"], closing
    assert listed["n"] == 3 and "IN USE NOW" in listed["cur"] and "Benchmarks are a scoreboard" in listed["cur"], listed
    assert switched["saved"] == 1 and switched["before"] == SWITCH_SCRIPT and "Hook switched" in switched["status"], switched
    assert hto.current_hook(switched["script"]).startswith("Every new AI launch"), switched["script"][:200]
    print("ok    the dialog: three hooks + keep the writer's, the picked hook editable with its length, three titles + "
          "keep + your own; ✅ Use these sends the pick; Skip keeps both")


def check_sources() -> None:
    for app in APPS:
        for rel in ("linedrive_azure/agents/hook_title_options.py", "web_gui.py", "templates/index.html"):
            assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / app / rel).read_bytes(), (app, rel)
    s = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    assert 'elif _picked_first is None and checkboxes.get("pick_hook_title", True):' in s
    i, j = s.index("# Pick a hook and a title (user 2026-12-01)"), s.index("tool_links = extract_tool_links_and_info(final_script_content)")
    assert i < j, "picked before the YouTube details, thumbnails and B-roll"
    f, w = s.index("_picked_first = _create_pick_first("), s.index("system.run_complete_script_workflow_sequential(")
    assert f < w, "the Pro one-pass pick comes before the writer"
    print("ok    the create run picks before the later stages; the container copy matches")


if __name__ == "__main__":
    check_hook_block()
    check_options()
    check_pick_flow()
    check_direct_voice()
    check_pick_first()
    check_saved_and_switch()
    check_hook_craft_and_learning()
    check_dialog()
    check_sources()
    print("PASS  three hooks and three titles to pick from when a script is created")
