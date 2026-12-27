"""The Pro writer says why it gave no script, and tries again when its thinking used the budget.

The creator, 2026-12-12 (cloud app): a run ended after 7 minutes with "Pro single-pass writer
returned no/short output (check ANTHROPIC_API_KEY and the claude-opus-5-5 model alias)". The key
was fine (the call answered 200); the writer returned no text and the reason was never recorded.

- How every call ended (stop reason, output tokens, characters) is in the log.
- No script and stop reason max_tokens: one more try at a lower effort.
- The page's error is the writer's own reason, not a guess about the key.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_pro_writer_no_script.py
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import types
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import anthropic  # noqa: E402
from linedrive_azure.agents import pro_script_writer as psw  # noqa: E402

SCRIPT = "TITLE: T\n\nFINAL HOOK: words.\n\n" + "Heading: Chapter 1\nHost: " + ("A sentence of the script. " * 80)


class FakeStream:
    def __init__(self, text, stop, out):
        self.text, self.stop, self.out = text, stop, out

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    @property
    def text_stream(self):
        return iter([self.text] if self.text else [])

    def get_final_message(self):
        return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=self.text)] if self.text else [],
                                     stop_reason=self.stop, usage=types.SimpleNamespace(output_tokens=self.out))


def run(replies):
    """write_pro_script against a fake Claude that answers with `replies` in turn: (script, log, calls)."""
    calls = []

    class Client:
        def __init__(self, **kw):
            self.messages = self

        def stream(self, **kw):
            calls.append(kw)
            r = replies[min(len(calls), len(replies)) - 1]
            if isinstance(r, Exception):
                raise r
            return FakeStream(*r)
    real, anthropic.Anthropic = anthropic.Anthropic, Client
    os.environ["ANTHROPIC_API_KEY"] = "test-key-not-real"
    real_lit, psw._literalize_grok_prompts = psw._literalize_grok_prompts, lambda t: t
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            out = psw.write_pro_script("A title", "A brief")
    finally:
        anthropic.Anthropic, psw._literalize_grok_prompts = real, real_lit
    return out, buf.getvalue(), calls


def check() -> None:
    out, log, calls = run([(SCRIPT, "end_turn", 9000)])
    assert out and out.startswith("TITLE: T") and len(calls) == 1 and psw.LAST_FAILURE == ""
    assert "Pro writer ended: stop=end_turn, 9,000 output tokens (limit 128,000)" in log, log
    assert psw.PRO_MAX_TOKENS == 128000 and calls[0]["max_tokens"] == 128000
    # The creator, 2026-12-27: "change the models used moving forward to opus 5.6 max".
    assert psw.PRO_WRITER_MODEL == "claude-opus-5-6" and psw.PRO_WRITER_EFFORT == "max" and calls[0]["model"] == "claude-opus-5-6"
    assert "It thinks the whole script through first" in log
    print("ok    a normal run: one call, how it ended is in the log")

    # The thinking used the whole budget and no script came: once more at a lower effort.
    out, log, calls = run([("", "max_tokens", 48000), (SCRIPT, "end_turn", 12000)])
    assert out and len(calls) == 2 and psw.LAST_FAILURE == "", (log, psw.LAST_FAILURE)
    assert calls[0]["output_config"] == {"effort": psw.PRO_WRITER_EFFORT}
    assert calls[1]["output_config"] == {"effort": psw.PRO_RETRY_EFFORT} and calls[1]["thinking"] == {"type": "adaptive"}
    assert "the output budget ran out (48,000 tokens, most of it thinking)" in log and "script is missing" in log
    assert "writing it again at effort=high" in log and psw.PRO_RETRY_EFFORT == "high"
    print("ok    no script because the thinking used the budget: tried again with less thinking")

    # A script cut off part way (one chapter came back, 2026-12-12) is not a finished script.
    cut = SCRIPT[:1500]
    out, log, calls = run([(cut, "max_tokens", 96000), (SCRIPT, "end_turn", 14000)])
    assert out == SCRIPT.strip() and len(calls) == 2 and "cut off part way" in log and psw.LAST_FAILURE == ""
    out, log, calls = run([(cut, "max_tokens", 96000)])
    assert out is None and len(calls) == 2 and "cut off part way, twice" in psw.LAST_FAILURE
    print("ok    a script cut off part way is written again, and never handed back as finished")

    out, log, calls = run([("", "max_tokens", 48000)])
    assert out is None and len(calls) == 2 and "whole output budget" in psw.LAST_FAILURE and "twice" in psw.LAST_FAILURE
    out, log, calls = run([("", "refusal", 12)])
    assert out is None and len(calls) == 1 and "declined" in psw.LAST_FAILURE
    out, log, calls = run([RuntimeError("overloaded_error: try later")])
    assert out is None and "the call to Claude failed: overloaded_error" in psw.LAST_FAILURE and "❌ Pro writer:" in log
    out, log, calls = run([("short", "end_turn", 3)])
    assert out is None and "5 characters of script (stop reason: end_turn" in psw.LAST_FAILURE
    print("ok    a run with no script records the real reason")

    for app in APPS:
        system = (ROOT / app / "linedrive_azure/agents/enhanced_autogen_system.py").read_text(encoding="utf-8")
        assert '"The Pro writer gave no script: " + _why' in system and "_psw.LAST_FAILURE" in system, app
        assert (ROOT / app / "linedrive_azure/agents/pro_script_writer.py").read_text(encoding="utf-8") == \
            (ROOT / APPS[0] / "linedrive_azure/agents/pro_script_writer.py").read_text(encoding="utf-8"), app
    print("ok    the page shows the writer's reason, in both apps")


if __name__ == "__main__":
    check()
    print("\nAll Pro-writer no-script checks passed.")
