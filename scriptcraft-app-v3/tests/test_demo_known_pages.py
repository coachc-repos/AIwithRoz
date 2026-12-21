"""🤖 A demo plan knows the posts the video already has (user, 2026-12-21, with "No steps for s64: Claude needs
X (x.com): the yabbanx post ... (post URL)": "this doesn't make sense"). No paid call: Claude is a stand-in."""
import json, sys, threading
from pathlib import Path
from types import SimpleNamespace as NS
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import explainer_postshots as ps, explainer_demo as xd


class P:
    def __init__(self, script, data):
        self.dir, self.data, self.lock, self._script = Path("/nonexistent"), data, threading.RLock(), script
    def read(self, name): return self._script if name == "script.txt" else ""


script = ("[POST: https://x.com/elonmusk/status/213400002222]\nOn Sunday, December twentieth, he shared it and wrote that all Teslas "
          "made in the last five years can do this.\n\n[POST: https://x.com/elonmusk/status/213400003333]\nA third post, not read yet, is still linked here.\n")
store = {"213400002222": {"file": "posts/213400002222.png", "name": "Elon Musk", "handle": "elonmusk", "how": "own",
                  "text": "All Teslas made in the last ~5 years can do this"},
         "213400001111": {"file": "posts/213400001111.png", "name": "Yabba", "handle": "yabbanx", "how": "quote", "of": "213400002222",
                  "text": "Tesla's tech is not from this planet bro"},
         "bad": {"handle": "x y"}, "9": "junk"}
pages = ps.known_pages(P(script, {"post_shots": store}))
urls = [g["url"] for g in pages]
assert urls == ["https://x.com/elonmusk/status/213400002222", "https://x.com/elonmusk/status/213400003333",
                "https://x.com/yabbanx/status/213400001111"], urls                  # the script's posts, then the answered ones
assert pages[2]["who"] == "Yabba @yabbanx" and pages[2]["how"] == "quote" and "not from this planet" in pages[2]["text"]
assert pages[0]["note"].startswith("On Sunday, December twentieth") and pages[1]["text"] == ""
assert ps.known_pages(P("no posts here", {})) == []

block = xd.pages_block(pages + [{"url": "javascript:1"}, {"url": ""}])
assert block.startswith("PAGES WHOSE ADDRESS IS KNOWN") and block.count("\n- https://x.com/") == 3, block
assert "(the post that was quoted)" in block and "Tesla's tech is not from this planet bro" in block
assert xd.pages_block([]) == "" and xd.pages_block(None) == ""
assert "PAGES WHOSE ADDRESS IS KNOWN" in xd.PLAN_PROMPT and "Never name such a slide in `missing`" in xd.PLAN_PROMPT

seen = {}
reply = {"start_url": "https://x.com/yabbanx/status/213400001111", "allowed_sites": ["x.com"], "missing": [],
         "steps": [{"slide": "s64", "say": "not from this planet", "do": "Open https://x.com/yabbanx/status/213400001111", "user": False},
                   {"slide": "s64", "say": "planet bro", "do": "Highlight the sentence that begins 'Tesla's tech'", "user": False}]}


def create(**kw):
    seen.update(kw)
    return NS(content=[NS(type="text", text=json.dumps(reply))], stop_reason="end_turn",
              usage=NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0))


client = NS(beta=NS(messages=NS(create=create)))
slides = [{"id": "s64", "spoken": "The yabbanx post reads Tesla's tech is not from this planet bro.", "note": ""}]
plan = xd.plan_steps(client, title="Elon weekly", slides=slides, pages=pages)
user = seen["messages"][0]["content"]
assert "https://x.com/yabbanx/status/213400001111 | Yabba @yabbanx" in user, user
assert user.index("PAGES WHOSE ADDRESS IS KNOWN") < user.index("SLIDES IN THE DEMO")
assert len(plan["steps"]) == 2 and plan["missing"] == [] and plan["steps"][0]["do"].startswith("Open https://x.com/yabbanx")
seen.clear()
xd.plan_steps(client, title="t", slides=slides)                          # no posts: the request is as before
assert "PAGES WHOSE ADDRESS" not in seen["messages"][0]["content"]

src = (ROOT / "web_gui.py").read_text(encoding="utf-8")
assert "pages=_xv_known_pages(p)" in src and "def _xv_known_pages(p)" in src
print("OK demo known pages")
