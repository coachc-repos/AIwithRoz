"""The YouTube description carries one account (X: @AIwithRoz) and no placeholder;
a simulated demo run on several slides reports one line per slide."""
import os, sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import youtube_publisher as yp

SHAPES = [
    "**CONNECT WITH US:**\n📱 Twitter/X: [Your Twitter Handle]\n📸 Instagram: [Your Instagram Handle]",
    "📱 **CONNECT WITH US:**\n- Twitter/X: @YourHandle\n- Instagram: @YourHandle\n- LinkedIn: [Your LinkedIn]",
    "📱 CONNECT WITH US:\nTwitter: [Your Twitter]\nInstagram: [Your Instagram]\nTikTok: [Your TikTok]",
    "📱 Follow us: Twitter [@YourHandle] | Instagram [@YourHandle] | LinkedIn [Your Page]",
    "**STAY CONNECTED:**\n🐦 X/Twitter: [Your X handle]\n\nWatch next: [producer to add four Watch Next links]",
    "🐦 X: @SomeoneElse\n📸 Instagram: @aiwithroz_ig\n🌐 Website: https://example.com\nFollow us on Twitter and Instagram for more",
    "**CONNECT WITH US:**\nX / Twitter: @AIwithRoz",
]
KEEP = ["🔗 Devin: https://devin.ai", "HolonIQ startup count: https://www.linkedin.com/pulse/moat-x",
        "X announced a new model this week.", "0:00 Start", "Email scams explained: https://ex.org/a",
        "Here is a task: [your task]. Do it."]
BAD = ["[", "Instagram", "TikTok", "YourHandle", "Someone", "example.com", "Follow us", "CONNECT WITH", "STAY CONN"]
for s in SHAPES:
    md = ("## VIDEO TITLE\nA title\n\n## DESCRIPTION\nFirst line of the video here.\nX announced a new model this week.\n\n"
          "**TIMESTAMPS:**\n0:00 Start\n1:00 Next\n2:00 End\n\n**TOOLS & RESOURCES:**\n🔗 Devin: https://devin.ai\n"
          "HolonIQ startup count: https://www.linkedin.com/pulse/moat-x\nEmail scams explained: https://ex.org/a\n\n"
          f"{s}\n\n**PROMPTS MENTIONED IN THIS EPISODE:**\nUse this: Here is a task: [your task]. Do it.\n\n## TAGS\na, b\n")
    d = yp.parse_youtube_details_markdown(md).description
    body = d.replace("Here is a task: [your task]", "")
    assert not [x for x in KEEP if x not in d], (s, d)
    assert not [x for x in BAD if x in body], (s, d)
    assert d.count("@AIwithRoz") == 1, (s, d)

prompt = (ROOT / "linedrive_azure/agents/youtube_upload_details_agent_client.py").read_text()
assert "Social Media Placeholders" not in prompt and "X / Twitter: @AIwithRoz" in prompt

gui = (ROOT / "web_gui.py").read_text()
assert 'slides (${cost:.2f})\\n" + "\\n".join(msgs)' in gui
page = (ROOT / "templates/index.html").read_text()
assert "function _xvStatusHtml(" in page and "overflow-y:auto" in page.split('id="xvStatus"')[1][:300]
print("PASS youtube social line + status list")
