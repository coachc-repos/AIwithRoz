"""The channel playbook is on disk and the loaders return it.

load_channel_playbook() and _channel_playbook_block() used to return ""
because agent_instructions/channel_playbook.md was never committed. Both
app trees must ship the same file. The loaders do not truncate, so the
injected body stays short enough to sit beside the golden reference.

No model is called.

    python3 scriptcraft-app-v3/tests/test_channel_playbook.py
"""
from __future__ import annotations

import ast
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")

# Public findings stay as patterns. These are the report's raw counts,
# channel IDs, and secret-shaped strings, which must not be in the file.
BANNED = (
    "UCESLZhusAkFfsNsApnjF_Cg",
    "UCXl4i9dYBrFOabk0xGmbkRA",
    "UCSHZKyawb77ixDdsGog4iWA",
    "UCSI7h9hydQ40K5MJHnCrQvw",
    "UCxBcwypKK-W3GHd_RZ9FZrQ",
    "4,644",
    "4644",
    "417K",
    "137K",
    "187K",
    "subscribers",
    "impressions",
    "api_key",
    "client_secret",
    "ya29",
    "AIza",
    "BEGIN PRIVATE",
    "sk-",
)

# load_channel_playbook() returns the whole body. Keep it well under the
# golden reference's 9,000-character style-block trim so both still fit.
MAX_BODY_CHARS = 5000


def _load_writer(app: str):
    path = ROOT / app / "linedrive_azure" / "agents" / "pro_script_writer.py"
    name = "pro_script_writer_" + app.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _playbook_block(app: str) -> str:
    """Run the real _channel_playbook_block source against that app's loader.

    Importing web_gui pulls Flask and the explainer stack. The function
    itself only calls load_channel_playbook, so execute that function alone
    with the app directory on sys.path.
    """
    src_path = ROOT / app / "web_gui.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_channel_playbook_block")
    module = ast.Module(body=[fn], type_ignores=[])
    ast.fix_missing_locations(module)
    ns: dict = {}
    exec(compile(module, str(src_path), "exec"), ns)
    app_dir = str(ROOT / app)
    sys.path.insert(0, app_dir)
    stale = [k for k in sys.modules if k == "linedrive_azure" or k.startswith("linedrive_azure.")]
    saved = {k: sys.modules.pop(k) for k in stale}
    try:
        return ns["_channel_playbook_block"]()
    finally:
        sys.path.remove(app_dir)
        sys.modules.update(saved)


def main() -> None:
    paths = [ROOT / app / "agent_instructions" / "channel_playbook.md" for app in APPS]
    raws = [p.read_text(encoding="utf-8") for p in paths]
    assert raws[0] == raws[1], "playbook copies differ"
    raw = raws[0]
    assert raw.startswith("<!--"), "keep the note inside the stripped HTML comment"
    assert "golden_reference_script.md" in raw
    for banned in BANNED:
        assert banned not in raw, banned
    assert not re.search(r"[\U0001F300-\U0001FAFF]", raw), "no emoji"

    for app in APPS:
        writer = _load_writer(app)
        text = writer.load_channel_playbook()
        assert text.strip(), app
        assert not text.lstrip().startswith("<!--"), "HTML comment must be stripped"
        assert len(text) <= MAX_BODY_CHARS, len(text)
        assert text.startswith("# Channel playbook"), text[:80]
        # Precedence is the first thing the model reads, in the body.
        head = text.split("## Hook", 1)[0]
        # User 2026-12-01 (after this PR): the golden reference sets the format, not the voice;
        # the take goes in every chapter, and a teaching explainer still gives the host's opinion.
        assert "golden_reference_script.md sets the script's format" in head and "It does not set the voice" in head
        assert "a lesson and a take in every chapter" in head and "no metaphors, nicknames, or cute closers" in head
        assert "This playbook wins for topic choice and packaging" in head
        for phrase in (
            "proof-point stack",
            "logo sting after the payoff",
            "No hedges before 0:15",
            "one loop only",
            "conflict, news, and verdict topics outperform family how-to",
            "How-to belongs in Shorts or its own playlist",
            "Musk Will Win the AI Race - Here is Why",
            "Provocative, not false",
            "Do not reframe it as a fight, a bet, or a winner and a loser",
            "It still gives the host's opinion where it helps",
            "Do not hold the opinion back for the end",
            "one thing to try",
            "four Watch Next",
            "last 5 to 20 seconds",
            "one specific question",
            "fixed weekly slot",
            "plain-speech rules",
            "One focal idea",
            "what it proves and what comes next",
            "contradiction in line 1",
            "40 plus years combined",
            "Not in the hook",
            "by 0:20",
            "Keep setup under 20 seconds",
            "pick-a-side",
            "No boilerplate outro",
        ):
            assert phrase in text, (app, phrase)
        msg = writer.build_pro_user_message("Test title", "Test brief")
        assert "<channel_playbook>" in msg and text in msg and "<golden_reference>" in msg
        block = _playbook_block(app)
        assert block.strip(), app
        assert block.startswith("\n\nCHANNEL PLAYBOOK") and text in block, app
        print(f"ok    {app}: loader {len(text)} chars, playbook block and Pro prompt include it")

    print("PASS  channel playbook loads in both trees")


if __name__ == "__main__":
    main()
