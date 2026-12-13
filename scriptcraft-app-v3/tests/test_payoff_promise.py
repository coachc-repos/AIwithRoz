"""Payoff-promise lines are banned in a non-tutorial hook.

The creator, 2026-12-13: stop using "by the end" or saying the viewer will
learn something, unless the episode is a tutorial. The screenshot hook ended
on "By the end, you will know what to check."

Offline. No model calls and no network.

    python scriptcraft-app-v3/tests/test_payoff_promise.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = tempfile.mkdtemp(prefix="xv-channel-")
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

from linedrive_azure.agents import channel_performance as cp  # noqa: E402
from linedrive_azure.agents import hook_title_options as hto  # noqa: E402
from linedrive_azure.agents.hook_and_summary_agent_client import (  # noqa: E402
    build_hook_request_message,
    enforce_hook,
    hook_enforcer_prompt_clause,
)

SCREENSHOT = (
    "Sixty Minutes asked Anthropic's CEO if AI is treason. Dario Amodei did not say no. "
    "He said Anthropic is absolutely committed not to do that. The same week, Anthropic raised "
    "one of its own risk ratings, from low to uncertain. So can you believe him? "
    "By the end, you will know what to check."
)
SCREENSHOT_QUESTION = SCREENSHOT.replace(" By the end, you will know what to check.", "")

RULE = cp.PAYOFF_PROMISE_RULE


def test_phrases_and_tutorial_signal() -> None:
    assert "by the end" in RULE and "you will know" in RULE and "unless the episode is a tutorial" in RULE
    assert "So can you believe him?" in RULE
    hits = cp.payoff_promise_hits(
        "By the end of this video, you'll learn the check. Stick around to find out. "
        "In this video you will learn the rest."
    )
    for phrase in ("by the end", "you'll learn", "stick around", "in this video you will learn"):
        assert phrase in hits, hits
    assert cp.payoff_promise_hits("So can you believe him?") == []
    assert cp.episode_is_tutorial(format="teaching")
    assert cp.episode_is_tutorial(format="explainer")
    assert cp.episode_is_tutorial(format="how-to")
    assert not cp.episode_is_tutorial(format="predictions")
    assert not cp.episode_is_tutorial(format="list")
    assert not cp.episode_is_tutorial(format="pro")
    assert cp.episode_is_tutorial(is_tutorial=True, format="predictions")
    assert not cp.episode_is_tutorial(is_tutorial=False, format="teaching")
    brief = "FORMAT (REQUIRED): This is a TEACHING EXPLAINER / TUTORIAL episode."
    assert cp.episode_is_tutorial(brief=brief, format="pro")
    assert cp.episode_is_tutorial(script="Kind: teaching\nQuestion: which prompt?")
    assert not cp.episode_is_tutorial(script="Kind: verdict\nThis is not a tutorial.")
    assert cp.episode_is_tutorial(title="How to Read the Three AI Scores")
    assert not cp.episode_is_tutorial(title="Can You Believe Anthropic's CEO?")
    for teaching in (False, True):
        body = cp.retention_rules_body(teaching)
        assert RULE in body, teaching
        assert "payoff-promise line" in body
    assert RULE in cp.script_rules() and RULE in cp.script_rules(teaching=True)
    print("ok    phrases flagged; teaching, explainer, Kind: teaching, and a how-to title are tutorials")


def test_hook_check_and_screenshot() -> None:
    plain = (
        "Nvidia added two hundred billion in one week. "
        "OpenAI lost three safety leads on Monday. "
        "So which lab do you trust?"
    )
    promised = plain + " By the end, you will know what to check."
    news = enforce_hook(promised)
    teach = enforce_hook(promised, is_tutorial=True)
    assert not news["ok"] and news["payoff_promises"]
    assert "by the end" in news["payoff_promises"] and "you will know" in news["payoff_promises"]
    assert teach["ok"] and teach["payoff_promises"] == [] and teach["is_tutorial"]
    opening = enforce_hook(plain, opening="Stick around to find out what it means.")
    assert not opening["ok"] and "stick around" in opening["payoff_promises"]
    opening_ok = enforce_hook(plain, opening="Stick around to find out what it means.", is_tutorial=True)
    assert opening_ok["ok"] and opening_ok["payoff_promises"] == []
    shot = enforce_hook(SCREENSHOT)
    assert not shot["ok"], shot
    assert "by the end" in shot["payoff_promises"] and "you will know" in shot["payoff_promises"]
    assert enforce_hook(SCREENSHOT_QUESTION)["ok"], enforce_hook(SCREENSHOT_QUESTION)
    assert enforce_hook(SCREENSHOT, is_tutorial=True)["ok"]
    picked = hto.check_hook(SCREENSHOT)
    assert picked and not picked["ok"] and "you will know" in picked["payoff_promises"]
    assert hto.check_hook(SCREENSHOT, is_tutorial=True)["ok"]
    clause = hook_enforcer_prompt_clause()
    assert RULE in clause and "This episode is not a tutorial" in clause
    assert "This episode is a tutorial or how-to" in hook_enforcer_prompt_clause(True)
    request = build_hook_request_message("Kind: verdict\nHost: A news hook.", "Can You Believe Him")
    assert RULE in request and "This episode is not a tutorial" in request
    teaching_request = build_hook_request_message("Kind: teaching\nHost: A lesson.", "How to Read the Scores")
    assert "This episode is a tutorial or how-to" in teaching_request
    system = hto.system_prompt(False)
    assert RULE in system
    assert "what the viewer will learn or be able to do by the end" not in system
    assert "By the end, you will know which scores matter for you." not in system
    assert "So can you believe him?" in system
    assert "By the end, you will know" not in hto.SEED_EXAMPLES["approved"][0]
    assert "By the end, you will know" in hto.SEED_EXAMPLES["edits"][0][0]
    assert "By the end, you will know" not in hto.SEED_EXAMPLES["edits"][0][1]
    assert "This episode is a tutorial or how-to" in hto.system_prompt(True, is_tutorial=True)
    print("ok    non-tutorial hook and the screenshot are flagged; a tutorial may keep the line")


def test_repair_rewrites_a_flagged_hook() -> None:
    calls = []

    class Client:
        def __init__(self, rewritten: str):
            self.rewritten = rewritten
            self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

        def create(self, **kw):
            calls.append(kw["system"])
            text = self.rewritten if kw["system"] == hto.PAYOFF_REPAIR_PROMPT else SCREENSHOT
            body = {"hooks": [text]} if kw["system"] == hto.PAYOFF_REPAIR_PROMPT else {
                "hooks": [{"angle": "The question", "text": SCREENSHOT, "payoff": "", "image": "", "verify": []}],
                "titles": [{"title": "Can You Believe Anthropic", "why": "the question"}],
            }
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text=json.dumps(body))],
                stop_reason="end_turn", usage=SimpleNamespace(input_tokens=3, output_tokens=3),
            )

    fixed = hto.repair_payoff_promises(Client(SCREENSHOT_QUESTION), [{"angle": "The question", "text": SCREENSHOT}])
    assert fixed[0]["text"] == SCREENSHOT_QUESTION
    kept = hto.repair_payoff_promises(Client(SCREENSHOT), [{"angle": "The question", "text": SCREENSHOT}])
    assert kept[0]["text"] == SCREENSHOT
    got = hto.make_options(Client(SCREENSHOT_QUESTION), "Kind: verdict\n" + SCREENSHOT, "Can You Believe Anthropic")
    assert got["hooks"][0]["text"] == SCREENSHOT_QUESTION
    assert got["hooks"][0]["check"]["payoff_promises"] == []
    assert got["hooks"][0]["check"]["ok"]
    assert hto.PAYOFF_REPAIR_PROMPT in calls
    # A tutorial keeps the line and does not ask for a rewrite of it.
    before = len(calls)
    taught = hto.make_options(
        Client(SCREENSHOT_QUESTION), "", "How to Read the Three AI Scores",
        brief="FORMAT (REQUIRED): This is a TEACHING EXPLAINER / TUTORIAL episode.",
        before=True, is_tutorial=True,
    )
    assert taught["hooks"][0]["text"] == SCREENSHOT
    assert taught["hooks"][0]["check"]["is_tutorial"] and taught["hooks"][0]["check"]["ok"]
    assert calls[before:] == [calls[before]]  # the write call only; no payoff repair
    assert calls[before] != hto.PAYOFF_REPAIR_PROMPT
    print("ok    a flagged hook is rewritten; a rewrite that keeps the line is not; a tutorial is left")


def test_copies_share_the_rule() -> None:
    for app in APPS:
        for rel in (
            "linedrive_azure/agents/channel_performance.py",
            "linedrive_azure/agents/hook_title_options.py",
            "linedrive_azure/agents/hook_and_summary_agent_client.py",
            "linedrive_azure/agents/pro_script_writer.py",
            "agent_instructions/channel_playbook.md",
        ):
            text = (ROOT / app / rel).read_text(encoding="utf-8")
            assert "by the end" in text.lower() and "tutorial" in text.lower(), rel
        src = (ROOT / app / "linedrive_azure/agents/channel_performance.py").read_text(encoding="utf-8")
        assert "NO PAYOFF-PROMISE LINE" in src and "So can you believe him?" in src
    v3 = (ROOT / APPS[0] / "linedrive_azure/agents/channel_performance.py").read_bytes()
    assert v3 == (ROOT / APPS[1] / "linedrive_azure/agents/channel_performance.py").read_bytes()
    sentence = 'Do not use "by the end", "you will learn", "you will know", or "stick around to find out"'
    for rel in (
        "scriptcraft-app-v2/linedrive_azure/agents/hook_and_summary_agent_client.py",
        "scriptcraft-app-v2-container/linedrive_azure/agents/hook_and_summary_agent_client.py",
        "scriptcraft-app-v2/maf/agents/hook_summary.py",
        "scriptcraft-app/linedrive_azure/agents/hook_and_summary_agent_client.py",
        "scriptcraft-app/scriptcraft-enhanced-debug-package/linedrive_azure/agents/hook_and_summary_agent_client.py",
    ):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert sentence in text, rel
    for name in (
        "Script-Writer-Agent.md", "Script-Writer-List-Agent.md",
        "Script-Writer-Predictions-Agent.md", "Script-Writer-Pro-Agent.md",
        "Script-Hook-and-Summary-Agent.md",
    ):
        text = (ROOT / "scriptcraft-app-v2/agent_instructions" / name).read_text(encoding="utf-8")
        assert "by the end" in text.lower() and "tutorial" in text.lower(), name
    print("ok    v2, v3, and the container copies carry the same ban")


if __name__ == "__main__":
    test_phrases_and_tutorial_signal()
    test_hook_check_and_screenshot()
    test_repair_rewrites_a_flagged_hook()
    test_copies_share_the_rule()
    print("PASS  payoff-promise lines are flagged except on a tutorial")
