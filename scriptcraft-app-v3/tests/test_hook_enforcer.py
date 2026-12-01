"""Hook enforcer: proof points, hedges, logo after the payoff, hook-card slides.

Offline. No model calls and no network. Both documented hook ranges are
acceptable; the checks must pass for either one.

    python scriptcraft-app-v3/tests/test_hook_enforcer.py
"""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = tempfile.mkdtemp(prefix="xv-channel-")
os.environ.setdefault("SCRIPTCRAFT_AGENT_BACKEND", "maf")
sys.path.insert(0, str(ROOT / APPS[0]))

# The checker is pure. The client module imports the Azure SDK, which this
# offline run does not have. Stub only the names that module imports.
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

from linedrive_azure.agents.hook_and_summary_agent_client import (  # noqa: E402
    build_hook_request_message,
    enforce_hook,
    hook_enforcer_prompt_clause,
    words_in_seconds,
)
from linedrive_azure.agents.hook_length import (  # noqa: E402
    HOOK_DURATION_NOTE,
    HOOK_RANGE_AGENT,
    HOOK_RANGE_PRO,
)
from linedrive_azure.speaking_pace import HEYGEN_WPM, words_for_minutes  # noqa: E402
import explainer_video as xv  # noqa: E402


def load_explainer(name: str, app: str):
    path = ROOT / app / "explainer_video.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def words(text: str) -> list:
    return text.split()


AGENT_HOOK = (
    "Nvidia added two hundred billion in one week. "
    "OpenAI lost three safety leads on Monday. "
    "That is why this race just turned on them now."
)
PRO_HOOK = (
    "Nvidia added two hundred billion in one week. "
    "OpenAI lost three safety leads on Monday. "
    "Google cut prices by half during the same week. "
    "Meta froze hiring across the lab after that report. "
    "That is why this race just turned on them now today."
)


def test_clock_and_ranges() -> None:
    assert HEYGEN_WPM == 175
    assert words_in_seconds(60) == HEYGEN_WPM == words_for_minutes(1)
    assert words_in_seconds(15) == words_for_minutes(15 / 60)
    assert words_in_seconds(30) == words_for_minutes(30 / 60)
    # 15s is inside a 40-55 word hook and past a 25-35 word hook.
    assert HOOK_RANGE_AGENT[1] < words_in_seconds(15) < HOOK_RANGE_PRO[1]
    assert HOOK_RANGE_PRO[1] < words_in_seconds(30)
    clause = hook_enforcer_prompt_clause()
    assert HOOK_DURATION_NOTE in clause
    assert "25-35" in clause and "40-55" in clause
    assert "30 seconds" in clause and "15 seconds" in clause
    assert "do not lock the hook to one length" in clause
    assert "8-10 seconds" not in clause
    for hook_words in (None, "agent", "pro", (25, 35), (40, 55)):
        message = build_hook_request_message("SCRIPT", "Title", hook_words=hook_words)
        assert clause in message
        assert "25-35" in message and "40-55" in message
        assert HOOK_DURATION_NOTE in message
        assert "Total: 25-35 words spoken naturally" not in message
    print("ok    both hook ranges stay in the prompt; timing uses HEYGEN_WPM")


def test_proof_hedges_logo() -> None:
    agent = enforce_hook(AGENT_HOOK, hook_words="agent")
    pro_as_agent = enforce_hook(PRO_HOOK, hook_words="agent")
    pro = enforce_hook(PRO_HOOK, hook_words="pro")
    short_as_pro = enforce_hook(AGENT_HOOK, hook_words="pro")
    for report in (agent, pro, pro_as_agent, short_as_pro):
        assert report["ok"], report
        assert report["wpm"] == HEYGEN_WPM
        assert report["proof_points_needed"] == 2
        assert len(report["proof_points"]) >= 2
        assert report["hedges"] == []
        assert report["logo_before_payoff"] == []
        assert report["note"] == HOOK_DURATION_NOTE
    assert agent["in_selected_range"] and agent["in_documented_range"]
    assert HOOK_RANGE_AGENT[0] <= agent["word_count"] <= HOOK_RANGE_AGENT[1]
    assert pro["in_selected_range"] and pro["in_documented_range"]
    assert HOOK_RANGE_PRO[0] <= pro["word_count"] <= HOOK_RANGE_PRO[1]
    # The longer hook is outside the agent range and still passes the checks.
    assert not pro_as_agent["in_selected_range"] and pro_as_agent["in_documented_range"]
    # The shorter hook is outside the pro range and still passes the checks.
    assert not short_as_pro["in_selected_range"] and short_as_pro["ok"]
    custom = enforce_hook(AGENT_HOOK, hook_words=(22, 40))
    assert custom["ok"] and custom["hook_words"] == [22, 40]

    hedged = enforce_hook(
        "You might watch this anyway. " + AGENT_HOOK, hook_words="pro"
    )
    assert not hedged["ok"] and "might" in hedged["hedges"]
    month = enforce_hook(
        "OpenAI lost three leads in May. Nvidia added two hundred billion this week. "
        "That is why this race just turned.",
        hook_words="agent",
    )
    assert month["ok"] and month["hedges"] == [], month
    modal = enforce_hook(
        "The lab may miss the date. Nvidia added two hundred billion. "
        "That is why this race just turned on them.",
        hook_words="agent",
    )
    assert not modal["ok"] and "may" in modal["hedges"]
    covers = enforce_hook(
        "This video covers how Nvidia added two hundred billion. "
        "OpenAI lost three safety leads. That is why this race just turned.",
        hook_words="agent",
    )
    assert not covers["ok"] and any("this video covers" in h for h in covers["hedges"])

    early_logo = enforce_hook(
        "Welcome to AI with Roz. " + AGENT_HOOK, hook_words="agent"
    )
    assert not early_logo["ok"] and early_logo["logo_before_payoff"]
    assert "welcome" in early_logo["hedges"]
    late_logo = enforce_hook(AGENT_HOOK + " I am Roz.", hook_words="pro")
    assert late_logo["ok"] and late_logo["logo_before_payoff"] == [], late_logo
    only_logo = enforce_hook("I am Roz.", hook_words="agent")
    assert not only_logo["ok"] and only_logo["logo_before_payoff"]

    budget = words_in_seconds(15)
    head = (
        "Nvidia added two hundred billion in one week. "
        "OpenAI lost three safety leads on Monday."
    )
    pad = words(head)
    while len(pad) < budget:
        pad.append("today")
    late_hedge = " ".join(pad) + " might see a reversal later."
    # "might" is the first word after the 15-second budget.
    assert words(late_hedge)[budget].lower() == "might"
    late = enforce_hook(late_hedge, hook_words="pro")
    assert late["ok"] and late["hedges"] == [], late
    early_cut = " ".join(pad[: budget - 1]) + " might today."
    assert "might" in enforce_hook(early_cut, hook_words="agent")["hedges"]
    print("ok    proof points, hedges before 0:15, and logo after the payoff")


def test_opening_statement_inside_fifteen() -> None:
    # A short hook ends before 0:15, so a hedge in the opening still counts.
    report = enforce_hook(
        AGENT_HOOK,
        opening="This video covers the other tools you might skip.",
        hook_words="agent",
    )
    assert not report["ok"]
    assert any("this video covers" in h for h in report["hedges"])
    clean = enforce_hook(
        AGENT_HOOK,
        opening="Next, the three labs that moved the market this week.",
        hook_words="agent",
    )
    assert clean["ok"], clean
    print("ok    a hedge in the opening still fails when the hook is the short range")


def _cards():
    return [
        {"id": "h1", "kind": "hook-card", "section": "Hook", "section_key": "hook",
         "t0": 0.0, "t1": 4.0, "idea": "Nvidia added two hundred billion"},
        {"id": "h2", "kind": "hook-card", "section": "Hook", "section_key": "hook",
         "t0": 4.0, "t1": 8.0, "idea": "OpenAI lost three safety leads"},
        {"id": "pay", "kind": "slide", "section": "Hook", "section_key": "hook",
         "t0": 8.0, "t1": 12.0, "idea": "PAYOFF: that is why the race turned"},
        {"id": "ch", "kind": "chapter", "section": "The drop", "section_key": "c1",
         "t0": 12.0, "t1": 13.5, "idea": "Chapter card"},
        {"id": "body", "kind": "slide", "section": "The drop", "section_key": "c1",
         "t0": 13.5, "t1": 20.0, "idea": "The story"},
    ]


def test_intro_anchor(mod) -> None:
    hook = [
        {"id": "h1", "kind": "scene", "section": "Hook", "section_key": "hook", "t0": 0.0, "t1": 4.0},
        {"id": "h2", "kind": "slide", "section": "Hook", "section_key": "hook", "t0": 4.0, "t1": 7.0},
        {"id": "ch", "kind": "chapter", "section": "One bad day", "section_key": "c1", "t0": 7.0, "t1": 8.5},
        {"id": "body", "kind": "slide", "section": "One bad day", "section_key": "c1", "t0": 8.5, "t1": 14.0},
    ]
    assert mod.intro_anchor_index(hook) == 1
    assert mod.intro_anchor_index(hook, after="ch") == 2
    plain = [
        {"id": "a", "kind": "slide", "section": "Markets", "section_key": "m", "t0": 0.0, "t1": 3.0},
        {"id": "b", "kind": "slide", "section": "Markets", "section_key": "m", "t0": 3.0, "t1": 8.0},
    ]
    assert mod.intro_anchor_index(plain) == 0
    opened = [
        {"id": "s01", "kind": "scene", "section": "Hook", "section_key": "hook", "t0": 0.0, "t1": 2.0},
        {"id": "s02", "kind": "slide", "section": "Setup", "section_key": "setup", "t0": 2.0, "t1": 4.0},
        {"id": "s03", "kind": "slide", "section": "Setup", "section_key": "setup", "t0": 4.0, "t1": 6.0},
        {"id": "s04", "kind": "slide", "section": "Setup", "section_key": "setup", "t0": 6.0, "t1": 8.0},
        {"id": "ch", "kind": "chapter", "section": "The drop", "section_key": "c1", "t0": 8.0, "t1": 9.0},
    ]
    assert mod.intro_anchor_index(opened) == 0

    cards = _cards()
    assert mod.intro_anchor_index(cards) == 2  # after the payoff, not after the first card
    no_mark = [dict(s) for s in cards]
    no_mark[2]["idea"] = "A quiet bridge"
    no_mark[2]["section"] = "Setup"
    no_mark[2]["section_key"] = "setup"
    assert mod.intro_anchor_index(no_mark) == 1  # last hook card, still after the proof stack
    late = [dict(s) for s in cards]
    late[3] = dict(late[3], kind="slide", section="Hook", section_key="hook")
    # No chapter yet: the payoff is still the anchor, not a later body slide.
    assert mod.intro_anchor_index(late[:3]) == 2
    print("ok    logo follows the payoff; older hook sections stay put")


def test_hook_cards(mod) -> None:
    assert "hook-card" in mod.PLAN_SCHEMA["properties"]["slides"]["items"]["properties"]["kind"]["enum"]
    assert 'data-kind="hook-card"' in mod.SYSTEM_PROMPT
    assert "PAYOFF:" in mod.SYSTEM_PROMPT
    assert "25-35" in mod.SYSTEM_PROMPT and "40-55" in mod.SYSTEM_PROMPT
    assert HOOK_DURATION_NOTE in mod.SYSTEM_PROMPT
    assert "single word count" in mod.SYSTEM_PROMPT
    task = mod._plan_task(600.0, {})
    assert "hook-card" in task and "PAYOFF:" in task
    assert HOOK_DURATION_NOTE in task
    report = mod.check_hook_opening(_cards())
    assert report["ok"] and report["logo_after_payoff"] and report["hook_cards"] == ["h1", "h2"], report
    assert report["logo_index"] == 2 and report["payoff_index"] == 2
    crowded = _cards()
    crowded[0]["idea"] = 'Nvidia added $200 billion and OpenAI lost 3. He said "go" and "stop".'
    bad = mod.check_hook_opening(crowded)
    assert not bad["ok"] and "h1" in bad["crowded"], bad
    assert mod.figure_groups("two hundred billion") == 1
    assert mod.figure_groups("two hundred and fifty") == 1
    assert mod.figure_groups("two hundred billion and three") == 2
    assert mod.hook_card_artifact_ok("Nvidia added two hundred billion")
    assert not mod.hook_card_artifact_ok("Nvidia $200 and OpenAI 3")
    one = _cards()[:1] + _cards()[3:]
    thin = mod.check_hook_opening(one)
    assert thin["applies"] and not thin["ok"] and thin["hook_cards"] == ["h1"]
    quiet = [
        {"id": "a", "kind": "slide", "section": "Markets", "section_key": "m", "t0": 0.0, "t1": 4.0},
        {"id": "b", "kind": "slide", "section": "Markets", "section_key": "m", "t0": 4.0, "t1": 8.0},
    ]
    assert mod.check_hook_opening(quiet)["ok"] and not mod.check_hook_opening(quiet)["applies"]
    late_cards = _cards()
    late_cards[0]["t0"] = 31.0
    late_cards[1]["t0"] = 35.0
    missed = mod.check_hook_opening(late_cards)
    assert missed["hook_cards"] == [] and not missed["ok"]
    print("ok    hook-card kind, one artifact, stack inside the first 30 seconds")


def test_compile_keeps_kind(mod) -> None:
    spoken = "Nvidia added two hundred billion in one week today now"
    words_ = []
    t = 0.0
    for word in spoken.split():
        words_.append({"text": word, "start": round(t, 3), "end": round(t + 0.35, 3)})
        t += 0.4
    timeline = mod.Timeline(words_, t)
    raw = (
        '<section id="s01" data-at="Nvidia added two" data-kind="hook-card" data-section="hook">'
        '<div class="huge">200</div></section>'
    )
    plan = {"slides": [{"id": "s01", "kind": "hook-card", "section": "hook"}], "sections": [],
            "logos": [], "inserts": []}
    comp = mod.compile_composition(
        raw, timeline, duration=t, plan=plan, logos={}, values={}, logo_choices={}
    )
    assert comp["slides"][0]["kind"] == "hook-card", comp["slides"][0]
    assert 'data-kind="hook-card"' in comp["html"]
    hosted = raw.replace("data-kind=\"hook-card\"", "data-kind=\"hook-card\" data-host=\"full\"")
    hosted_comp = mod.compile_composition(
        hosted, timeline, duration=t, plan=plan, logos={}, values={}, logo_choices={}, host_on=True
    )
    warnings = hosted_comp["slides"][0]["warnings"]
    assert any("hook card" in w["msg"] for w in warnings), warnings
    print("ok    compile keeps a hook card and warns when the presenter covers it")


def test_generate_reports() -> None:
    from linedrive_azure.agents.hook_and_summary_agent_client import HookAndSummaryAgentClient
    client = HookAndSummaryAgentClient()
    reply = (
        "HOOK OPTION 1\n" + AGENT_HOOK + "\n\n"
        "HOOK OPTION 2\nYou might skip this. " + AGENT_HOOK + "\n\n"
        "HOOK OPTION 3\nWelcome to AI with Roz. " + AGENT_HOOK + "\n\n"
        "OPENING STATEMENT\nThe three labs moved the market this week.\n\n"
        "SUMMARY/CONCLUSION\nThat is the list.\n\n"
        "FLOW ANALYSIS\nfine\n"
    )
    client.send_message = lambda **kw: {"success": True, "response": reply, "sources": [], "error": None}
    result = client.generate_hook_and_summary("Host: hi", "T", hook_words="pro")
    reports = result["hook_enforcement"]
    assert len(reports) == 3
    assert reports[0]["ok"] and reports[0]["hook_words"] == [40, 55]
    assert not reports[1]["ok"] and "might" in reports[1]["hedges"]
    assert not reports[2]["ok"] and reports[2]["logo_before_payoff"]
    print("ok    parsed hooks carry an enforcement report for the episode range")


def test_trees_match() -> None:
    pairs = [
        "linedrive_azure/agents/hook_and_summary_agent_client.py",
        "explainer_video.py",
    ]
    for rel in pairs:
        a = (ROOT / APPS[0] / rel).read_bytes()
        b = (ROOT / APPS[1] / rel).read_bytes()
        assert a == b, rel
    other = load_explainer("explainer_f01_container", APPS[1])
    test_intro_anchor(other)
    test_hook_cards(other)
    test_compile_keeps_kind(other)
    print("ok    both app trees carry the same hook enforcer")


def main() -> None:
    test_clock_and_ranges()
    test_proof_hedges_logo()
    test_opening_statement_inside_fifteen()
    test_intro_anchor(xv)
    test_hook_cards(xv)
    test_compile_keeps_kind(xv)
    test_generate_reports()
    test_trees_match()
    print("PASS  hook enforcer")


if __name__ == "__main__":
    main()
