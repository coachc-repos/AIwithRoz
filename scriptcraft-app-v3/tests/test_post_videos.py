"""🎬 The videos in the posts (user, 2026-12-19: "pull the video clips that he replies to or references in his weekly
tweets ... include it in the explainer by default"): the script's posts are read on X's public embed page, the post
he answers or shows is asked for its video before his own, and a clip of it goes on the slide about that post.
Nothing here touches the network: the page reader, the video check and the download are stand-ins."""
import json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
import explainer_postvideos as pv

SCRIPT = """Title: Elon on AI This Week
FINAL HOOK:
Host:
[PRODUCTION BEGIN]
[VERIFY] Counts: https://x.com/i/status/111111111111, https://x.com/i/status/222222222222, https://x.com/i/status/333333333333
[PRODUCTION END]
Elon posted two hundred ten times this week. One post, about a cat and a Cybercab, cuts against the rest.

Heading: Chapter 1 - Grok Bot
Host:
[SRC: https://x.com/elonmusk/status/222222222222]
Grok Bot got a long list of upgrades this week, and Elon pointed at a video that walks through them.
"""
posts = pv.script_posts(SCRIPT)
assert [p["id"] for p in posts] == ["111111111111", "333333333333", "222222222222"], posts     # (by the LAST place each is named)
assert posts[-1]["url"] == "https://x.com/elonmusk/status/222222222222"
assert pv.near_words(SCRIPT, posts[-1]["pos"]).startswith("Grok Bot got a long list of upgrades")

# ---- the embed page: who he answers, what he shows, his own words
page = {"text": "Elon Musk\n@elonmusk\n·\nFollow\nReplying to @Barket\n\nImprovements are coming\n3:21 PM · Dec 12, 2026\n10.3K\nReply",
        "links": ["https://x.com/elonmusk/status/111111111111?ref_src=x", "https://twitter.com/Barket/status/999000111222"]}
got = pv.parse_embed("111111111111", page)
assert got["text"] == "Improvements are coming" and got["served"], got
assert got["refs"] == [{"id": "999000111222", "handle": "Barket", "url": "https://x.com/Barket/status/999000111222", "how": "reply"}], got
quote = pv.parse_embed("222222222222", {"text": "Elon Musk\n@elonmusk\n·\nFollow\nGrok @Bot upgrades\nmatt palmer\n@mattyp\nWhat's new\n11:44 AM · Dec 16, 2026",
                                         "links": ["https://x.com/mattyp/status/888000111222?ref_src=x"]})
assert quote["refs"][0]["how"] == "quote" and quote["refs"][0]["handle"] == "mattyp"
assert not pv.parse_embed("5", {})["served"]

# ---- find: the post he answers or shows first, then his own; a post X does not show is listed
pages = {"111111111111": page, "222222222222": {"text": "Elon Musk\n@elonmusk\n·\nFollow\nGrok @Bot upgrades\n11:44 AM · Dec 16, 2026",
                                                  "links": ["https://x.com/mattyp/status/888000111222"]}, "333333333333": {}}
videos = {"https://x.com/Barket/status/999000111222": {"seconds": 115.1, "title": "Dylan Barket - Cybercab held hostage by a cat"},
          "https://x.com/mattyp/status/888000111222": {"seconds": 491.3, "title": "matt palmer - What's new in Grok @Bot"}}
asked = []
def prober(url):
    asked.append(url)
    return videos.get(url)
res = pv.find(SCRIPT, reader=lambda ids: pages, prober=prober)
assert res["posts"] == 3 and res["unread"] == ["333333333333"], res
assert [(f["how"], f["handle"]) for f in res["found"]] == [("reply", "Barket"), ("quote", "mattyp")], res["found"]
assert asked[0] == "https://x.com/Barket/status/999000111222"            # (before his own post)
assert pv.label_of(res["found"][0]) == "@Barket: the video he replied to"
assert pv.label_of({"handle": "i", "how": "own"}) == "His video"

# ---- the slide about the post: by the words the narration shares with the video's title
slides = [{"id": "s01", "spoken": "Elon posted two hundred ten times this week."},
          {"id": "s02", "spoken": "One post, about a cat and a Cybercab, cuts against the rest."},
          {"id": "s03", "spoken": "Grok Bot got a long list of upgrades this week, and Elon pointed at a video that walks through them."}]
assert pv.keyword_slide("Cybercab held hostage by a cat", slides) == "s02"
assert pv.keyword_slide("What's new in Grok @Bot", slides) == "s03"
assert pv.keyword_slide("A walk in the park", slides) == ""
assert pv.place_for(res["found"][0], SCRIPT, SCRIPT, slides) == "s02"
assert pv.place_for(res["found"][1], SCRIPT, SCRIPT, slides) == "s03"

# ---- the app: a job in its own lane, started once by itself when the dialog opens the video, and a button
gui = (ROOT / "web_gui.py").read_text(); tpl = (ROOT / "templates/index.html").read_text()
for need in ('"/api/explainer/<pid>/post-videos"', "_xv_post_videos_start(p, auto=True)", "lane=_xpv.LANE", '"post_videos":',
             'SCRIPTCRAFT_POST_VIDEOS'):
    assert need in gui, need
for need in ('id="xvPostVideos"', "function _xvRenderPostVideos()", "xvPostVideos()"):
    assert need in tpl, need
for f in ("explainer_postvideos.py", "web_gui.py", "templates/index.html"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
# 🔊 a post's video plays as its own scene after the post's own words (the creator, 2026-12-23)
_sl = [{"id": "s01", "spoken": "The hook."},
       {"id": "vi_1", "new_slide": True, "spoken": "On Monday, December 21, Elon shared a post from SpaceX."},
       {"id": "vi_2", "new_slide": True, "spoken": 'SpaceX wrote: "Our factory in Texas builds the kits."'},
       {"id": "vi_3", "new_slide": True, "spoken": 'Elon added his own words: "K3 or bust!"'},
       {"id": "vi_4", "new_slide": True, "spoken": "He shared it to highlight the plan."},
       {"id": "vi_5", "new_slide": True, "spoken": "The same day, Elon answered a post from Rothmus. He laughed at it."},
       {"id": "vi_6", "new_slide": True, "spoken": "So, this week in short: Elon said many things."}]
assert pv.video_spot(_sl, "vi_1") == "vi_2" and pv.video_spot(_sl, "vi_4") == "vi_2" and pv.video_spot(_sl, "vi_2") == "vi_2"
assert pv.video_spot(_sl, "vi_5") == "vi_5" and pv.video_spot(_sl, "s01") == "s01"
assert "made = as_video_slide(project, clip[\"id\"], slide, None, log)" in (ROOT / "explainer_postvideos.py").read_text() and "_xpv.to_video_slides(proj, _xv_log)" in gui
print("PASS  videos in the posts: the post he answers or shows before his own, a clip on the slide about it, no network in the checks")
