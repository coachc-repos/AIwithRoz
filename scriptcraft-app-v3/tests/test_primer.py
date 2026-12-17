"""🎓 A primer for a beginner (user, 2026-12-16: a request to teach AI to family who do not understand it came
back as a news list of statistics): the request is recognised, the batch and the brief become primers, every
writer gets the primer rules, and a primer's hook never promises what the viewer will have by the end."""
import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
from linedrive_azure.agents import channel_performance as cp, pro_script_writer as pw, hook_title_options as ht

ASK = ("My intent was to actually try to come up with a script that is good for teaching AI to family members, like my "
       "mother or my father or someone in the family who doesn't understand AI and maybe fearful of AI. So it's a primer "
       "for those family members that you can discuss over Christmas.")
for text in (ASK, "Explain AI to my mom", "AI 101", "a video for total beginners", "My dad is afraid of AI, help me explain it",
             "What is AI, really", "teach chatgpt to grandparents this Christmas", "FORMAT: PRIMER FOR A BEGINNER. The learner ..."):
    assert cp.wants_primer(text), text
for text in ("Musk will win the AI race", "The report says Nvidia is overvalued", "Explain why OpenAI is losing to Anthropic",
             "5 AI tools I use every day", "Will AI take my job?", "", None):
    assert not cp.wants_primer(text), text
assert cp.wants_primer("", "Christmas", ASK), "any of the texts"

rules = cp.primer_rules()
for needle in ("PRIMER FOR A BEGINNER", "REPLACE the channel's news rules", "ONE QUESTION PER SECTION", "What is it?",
               "The answer in plain words first", "ONE everyday example", "What is true in the fear and what is not",
               "No survey percentages, layoff counts", "THE OCCASION IS THE SETTING", "It has no statistic",
               "does not promise what the viewer will learn or have by the end", "three things to try together"):
    assert needle in rules, needle
assert cp.script_rules(teaching=True, primer=True).startswith("CHANNEL SCRIPT RULES for this primer:") and rules in cp.script_rules(teaching=True, primer=True)
assert "contradiction with a real number" not in cp.script_rules(teaching=True, primer=True), "a primer does not open on a number"
assert "contradiction with a real number" in cp.script_rules(teaching=True), "the other teaching videos are as they were"

# A primer explains: for the hook's payoff-promise rule it is never a tutorial.
assert cp.episode_is_tutorial(format="explainer") and not cp.episode_is_tutorial(format="explainer", brief="FORMAT: PRIMER FOR A BEGINNER")
assert not cp.episode_is_tutorial(brief="TEACHING EXPLAINER / TUTORIAL. " + ASK)
assert cp.payoff_promise_hits("So what is the one sentence? By the end, you will have five one-line answers."), "the line in the bad script is caught"

# Every writer has it.
assert "WHEN THE VIDEO IS A PRIMER (read the brief for this FIRST)" in pw.SCRIPT_WRITER_PRO_SYSTEM and rules in pw.SCRIPT_WRITER_PRO_SYSTEM
assert "win over THE POINT IS THE BIGGEST CONSEQUENCE" in pw.SCRIPT_WRITER_PRO_SYSTEM
assert "WHEN THE VIDEO IS A PRIMER" in ht.SYSTEM and "it has no statistic" in ht.SYSTEM
hosted = (ROOT.parent / "scriptcraft-app-v2" / "agent_instructions" / "Script-Writer-Pro-Agent.md").read_text()
assert pw.SCRIPT_WRITER_PRO_SYSTEM.strip() in hosted, "run maf/agents/pro_writer.py --sync"

import web_gui
assert cp.PRIMER_MARK in web_gui.IDEA_PRIMER_BRIEF_FORMAT and "THE LEARNER" in web_gui.IDEA_PRIMER_BRIEF_FORMAT
on, off = web_gui._explainer_ideas_system("", primer=True), web_gui._explainer_ideas_system("")
assert on.startswith("THIS BATCH IS PRIMERS") and rules in on and "Do NOT turn the request into a news report" in on and on.endswith(off)
src = (ROOT / "web_gui.py").read_text()
assert "primer = _cp.wants_primer(user_request)" in src and 'if primer and idea_format in ("auto", "explainer"):' in src
assert "fmt_block = IDEA_PRIMER_BRIEF_FORMAT" in src and "_cp.script_rules(teaching=True, primer=primer)" in src

for f in ("web_gui.py", "linedrive_azure/agents/channel_performance.py", "linedrive_azure/agents/pro_script_writer.py",
          "linedrive_azure/agents/hook_title_options.py"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  a primer request is recognised; ideas, brief, hook and script writers follow the primer rules")
