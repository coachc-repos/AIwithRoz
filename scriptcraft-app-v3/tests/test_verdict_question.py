"""Feature 12: a specific end question plus a pinned-reply draft.

The Pro writer already ends on one comment prompt, and the upload-details
agent already suggests a pinned comment. These checks lock the new part:
the prompt is a verdict question tied to the claim, a teaching explainer
asks which the viewer would try first instead, and the publish dialog
shows a seed reply for approval. Nothing posts unless a separate call
sets confirm=true.

No model and no YouTube account are called.

    python3 scriptcraft-app-v3/tests/test_verdict_question.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(
    Path(tempfile.mkdtemp(prefix="verdict-settings-")) / "settings.json"
)

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
os.chdir(ROOT / APPS[0])

from linedrive_azure.agents.comment_engagement import (  # noqa: E402
    approve_for_post,
    build_comment_engagement,
    episode_is_teaching,
    is_generic_comment_prompt,
    is_verdict_ask,
    parse_comment_engagement,
    resolve_comment_engagement,
    upload_details_section,
    writer_user_addon,
)
from linedrive_azure.agents.pro_script_writer import (  # noqa: E402
    SCRIPT_WRITER_PRO_SYSTEM,
    build_pro_user_message,
)
import youtube_publisher as yp  # noqa: E402


TEACHING_BRIEF = (
    "FORMAT (REQUIRED): This is a TEACHING EXPLAINER / TUTORIAL episode, not an "
    "opinion piece. It walks through each benchmark and ends with one thing to "
    "try, not a verdict."
)
VERDICT_BRIEF = (
    "We argue OpenAI loses the consumer race. The video takes a side and "
    "builds to a verdict."
)
DETAILS = """
## VIDEO TITLE
OpenAI Will Lose the AI Race

## DESCRIPTION
OpenAI loses the consumer race on price.

## COMMENT QUESTION AND PINNED REPLY
Kind: verdict
Question: The claim is OpenAI loses the consumer race. Do you agree, yes or no, and what is the one reason?
Pinned reply: I agree. The one reason is price. If you disagree, say no and give the one reason you would bet the other way.

## TAGS
openai, ai
"""
TEACHING_DETAILS = """
## VIDEO TITLE
12 AI Benchmarks Explained

## COMMENT QUESTION AND PINNED REPLY
Kind: teaching
Question: Of MMLU, GPQA, and SWE-bench, which would you try first, and on what task?
Pinned reply: I would try MMLU first, because a beginner can read one score today. If you would start somewhere else, name it and the task you would use it on.
"""
GENERIC_DETAILS = """
## VIDEO TITLE
OpenAI Will Lose the AI Race

## COMMENT QUESTION AND PINNED REPLY
Kind: verdict
Question: Let me know what you think.
Pinned reply: Drop a comment below.
"""


def _fn_after(html: str, name: str) -> str:
    token = f"function {name}("
    start = html.find(token)
    assert start >= 0, name
    nxt = html.find("\n      async function ", start + len(token))
    nxt2 = html.find("\n      function ", start + len(token))
    ends = [i for i in (nxt, nxt2) if i > start]
    return html[start: min(ends) if ends else len(html)]


def test_writer_rules() -> None:
    system = SCRIPT_WRITER_PRO_SYSTEM
    assert "one comment prompt" in system
    assert "COMMENT QUESTION AND PINNED REPLY" in system
    assert "let me know what you think" in system
    assert "would try first" in system
    assert "no side, no verdict" in system
    assert "Nothing in this section is posted automatically" in system

    teaching = build_pro_user_message("12 AI Benchmarks Explained", TEACHING_BRIEF)
    assert "COMMENT PROMPT OVERRIDE" in teaching
    assert "would try first" in teaching
    assert "Kind: teaching" in teaching
    assert "Kind: verdict" not in teaching.split("COMMENT PROMPT OVERRIDE", 1)[1]
    assert episode_is_teaching(brief=TEACHING_BRIEF)

    verdict = build_pro_user_message("OpenAI Will Lose the AI Race", VERDICT_BRIEF)
    tail = verdict.split("COMMENT PROMPT OVERRIDE", 1)[1]
    assert "verdict question" in tail
    assert "Kind: verdict" in tail
    assert "Kind: teaching" not in tail
    assert "let me know what you think" in tail
    assert writer_user_addon(TEACHING_BRIEF) in teaching
    assert writer_user_addon(VERDICT_BRIEF) in verdict


def test_upload_details_section_stays_local() -> None:
    teaching = upload_details_section("explainer")
    verdict = upload_details_section("list")
    choose = upload_details_section("")
    assert "COMMENT QUESTION AND PINNED REPLY" in teaching
    assert "Kind MUST be teaching" in teaching
    assert "would try first" in teaching
    assert "no side, no verdict" in teaching
    assert "Kind MUST be verdict" not in teaching
    assert "Kind MUST be verdict" in verdict
    assert "Kind MUST be teaching" not in verdict
    assert "Decide the kind from the script" in choose
    for block in (teaching, verdict, choose):
        assert "let me know what you think" in block
        assert "Nothing in this section posts automatically" in block
        assert "end screen" not in block.lower()
    client = (ROOT / APPS[0] / "linedrive_azure/agents/youtube_upload_details_agent_client.py").read_text()
    assert "upload_details_section(idea_format)" in client
    assert "{comment_block}" in client


def test_parse_and_fallback() -> None:
    parsed = parse_comment_engagement(DETAILS)
    meta = yp.parse_youtube_details_markdown(DETAILS)
    assert "Pinned reply" not in meta.description
    assert "yes or no" not in meta.description
    assert parsed["kind"] == "verdict"
    assert parsed["question"].startswith("The claim is OpenAI loses")
    assert "price" in parsed["pinned_reply"]

    kept = resolve_comment_engagement(DETAILS, title="OpenAI Will Lose the AI Race")
    assert kept["kind"] == "verdict"
    assert kept["source"] == "details"
    assert kept["posts_automatically"] is False
    assert kept["needs_approval"] is True
    assert not is_generic_comment_prompt(kept["question"])

    taught = resolve_comment_engagement(TEACHING_DETAILS, title="12 AI Benchmarks Explained")
    assert taught["kind"] == "teaching"
    assert "would you try first" in taught["question"]
    assert not is_verdict_ask(taught["question"])
    assert not is_verdict_ask(taught["pinned_reply"])

    # A teaching explainer must not keep a verdict question.
    forced = resolve_comment_engagement(DETAILS, idea_format="explainer", title="12 AI Benchmarks Explained")
    assert forced["kind"] == "teaching"
    assert "would you try first" in forced["question"]
    assert is_verdict_ask(forced["question"]) is False
    assert "Replaced" in forced["replaced_reason"]

    generic = resolve_comment_engagement(GENERIC_DETAILS, title="OpenAI Will Lose the AI Race")
    assert generic["source"] == "fallback"
    assert "OpenAI Will Lose the AI Race" in generic["question"]
    assert "yes or no" in generic["question"]
    assert not is_generic_comment_prompt(generic["question"])
    assert not is_generic_comment_prompt(generic["pinned_reply"])
    assert "let me know what you think" not in generic["question"].lower()

    missing = resolve_comment_engagement("## VIDEO TITLE\nHow To Read An AI Score\n", title="How To Read An AI Score")
    assert missing["kind"] == "teaching"
    assert "would you try first" in missing["question"]
    assert "yes or no" not in missing["question"]

    verdict_title = resolve_comment_engagement(
        "## VIDEO TITLE\nOpenAI Will Lose the AI Race\n",
        title="OpenAI Will Lose the AI Race",
    )
    assert verdict_title["kind"] == "verdict"
    assert "OpenAI Will Lose the AI Race" in verdict_title["question"]
    assert "would you try first" not in verdict_title["question"]

    script = (
        "=== COMMENT QUESTION AND PINNED REPLY ===\n"
        "Kind: teaching\n"
        "Question: Of Copilot and Claude, which would you try first, and on what task?\n"
        "Pinned reply: I would try Copilot first, because the sheet is already open. "
        "If you would start somewhere else, name it and the task you would use it on.\n"
        "===\n"
    )
    from_script = parse_comment_engagement(script)
    assert from_script["kind"] == "teaching"
    assert "Copilot and Claude" in from_script["question"]

    built = build_comment_engagement(
        "meal planning", teaching=True, items=["Copilot", "Claude", "Gemini"]
    )
    assert built["kind"] == "teaching"
    assert "Copilot, Claude, Gemini" in built["question"]
    assert not is_verdict_ask(built["question"])
    assert not is_generic_comment_prompt(built["pinned_reply"])


def test_post_is_explicit() -> None:
    bad = approve_for_post("let me know what you think", "I agree.", "verdict")
    assert bad["ok"] is False
    teaching_bad = approve_for_post(
        "Do you agree, yes or no?",
        "I would try the first step first.",
        "teaching",
    )
    assert teaching_bad["ok"] is False
    ok = approve_for_post(
        "The claim is OpenAI loses on price. Do you agree, yes or no, and what is the one reason?",
        "I agree. The one reason is price. If you disagree, say no and give the one reason you would bet the other way.",
        "verdict",
    )
    assert ok["ok"] is True

    calls = []

    class _Exec:
        def __init__(self, payload):
            self.payload = payload

        def execute(self):
            return self.payload

    class _Threads:
        def insert(self, **kwargs):
            calls.append(("thread", kwargs))
            return _Exec({"snippet": {"topLevelComment": {"id": "top1"}}})

    class _Comments:
        def insert(self, **kwargs):
            calls.append(("reply", kwargs))
            return _Exec({"id": "reply1"})

    class _Service:
        def commentThreads(self):
            return _Threads()

        def comments(self):
            return _Comments()

    def _boom():
        raise AssertionError("generic text must not reach YouTube")

    yp._build_service = _boom
    try:
        yp.post_seed_reply("abcdefghijk", "let me know what you think", "hello")
        raise AssertionError("generic post should fail")
    except ValueError:
        pass
    try:
        yp.post_seed_reply("nope", ok["question"], ok["pinned_reply"], kind="verdict")
        raise AssertionError("bad video id should fail")
    except ValueError:
        pass

    yp._build_service = lambda: _Service()
    posted = yp.post_seed_reply(
        "abcdefghijk", ok["question"], ok["pinned_reply"], kind="verdict"
    )
    assert posted["posted"] is True
    assert posted["pinned"] is False
    assert posted["question_comment_id"] == "top1"
    assert posted["reply_comment_id"] == "reply1"
    assert "studio.youtube.com/video/abcdefghijk/comments" in posted["studio_comments_url"]
    assert calls[0][0] == "thread"
    assert calls[0][1]["body"]["snippet"]["topLevelComment"]["snippet"]["textOriginal"] == ok["question"]
    assert calls[1][0] == "reply"
    assert calls[1][1]["body"]["snippet"]["textOriginal"] == ok["pinned_reply"]
    assert "post_seed_reply" not in yp.upload_video.__code__.co_names
    assert "commentThreads" not in yp.upload_video.__code__.co_names


def test_dialog_and_routes() -> None:
    import web_gui

    posted = []

    def _fake_post(**kwargs):
        posted.append(kwargs)
        return {
            "video_id": kwargs["video_id"],
            "question_comment_id": "top1",
            "reply_comment_id": "reply1",
            "reply_error": None,
            "pinned": False,
            "posted": True,
            "studio_comments_url": "https://studio.youtube.com/video/abcdefghijk/comments",
            "note": "Posted.",
        }

    yp.post_seed_reply = _fake_post
    client = web_gui.app.test_client()

    preview = client.post("/api/youtube/preview-metadata", json={"youtube_details_md": DETAILS})
    body = preview.get_json()
    assert preview.status_code == 200 and body["success"], body
    ce = body["comment_engagement"]
    assert ce["kind"] == "verdict"
    assert ce["posts_automatically"] is False
    assert "yes or no" in ce["question"]
    assert ce["pinned_reply"]

    taught = client.post(
        "/api/youtube/preview-metadata",
        json={"youtube_details_md": "## VIDEO TITLE\nHow To Read An AI Score\n## DESCRIPTION\nA lesson.\n"},
    ).get_json()
    assert taught["comment_engagement"]["kind"] == "teaching"
    assert "would you try first" in taught["comment_engagement"]["question"]

    refused = client.post("/api/youtube/post-pinned-reply", json={
        "video_id": "abcdefghijk",
        "question": ce["question"],
        "pinned_reply": ce["pinned_reply"],
        "kind": "verdict",
        "confirm": False,
    })
    assert refused.status_code == 400
    assert refused.get_json()["posted"] is False
    assert posted == []

    generic = client.post("/api/youtube/post-pinned-reply", json={
        "video_id": "abcdefghijk",
        "question": "what do you think",
        "pinned_reply": "same",
        "kind": "verdict",
        "confirm": True,
    })
    assert generic.status_code == 400
    assert posted == []

    accepted = client.post("/api/youtube/post-pinned-reply", json={
        "video_id": "abcdefghijk",
        "question": ce["question"],
        "pinned_reply": ce["pinned_reply"],
        "kind": "verdict",
        "confirm": True,
    })
    assert accepted.status_code == 200, accepted.get_json()
    assert accepted.get_json()["pinned"] is False
    assert len(posted) == 1
    assert posted[0]["question"] == ce["question"]

    # Publish must ignore the draft even if the client sends it.
    video = Path(tempfile.mkdtemp(prefix="verdict-video-")) / "episode.mp4"
    video.write_bytes(b"not a real video")
    uploads = []

    class _SyncThread:
        def __init__(self, target=None, args=(), kwargs=None, daemon=None):
            self.target = target
            self.args = args or ()
            self.kwargs = kwargs or {}

        def start(self):
            self.target(*self.args, **self.kwargs)

    web_gui._threading.Thread = _SyncThread
    yp.has_client_secret = lambda: True
    yp.upload_video = lambda *args, **kwargs: uploads.append((args, kwargs)) or {"video_id": "abcdefghijk"}
    before = len(posted)
    published = client.post("/api/youtube/publish", json={
        "video_path": str(video),
        "youtube_details_md": DETAILS,
        "privacy_status": "private",
        "question": ce["question"],
        "pinned_reply": ce["pinned_reply"],
        "confirm": True,
    })
    assert published.status_code == 200, published.get_json()
    assert len(uploads) == 1
    assert len(posted) == before

    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert 'id="ytCommentQuestion"' in html
        assert 'id="ytCommentReply"' in html
        assert 'id="ytCommentApprove"' in html
        assert "postApprovedPinnedReply" in html
        assert "Publish does not post it" in html
        publish_fn = _fn_after(html, "submitPublishToYouTube")
        assert "post-pinned-reply" not in publish_fn
        assert "ytCommentQuestion" not in publish_fn
        assert "confirm: true" not in publish_fn
        post_fn = _fn_after(html, "postApprovedPinnedReply")
        assert "post-pinned-reply" in post_fn
        assert "confirm: true" in post_fn
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert '"/api/youtube/post-pinned-reply"' in gui
        assert "resolve_comment_engagement" in gui
        assert "posted only by /api/youtube/post-pinned-reply" in gui
        writer = (ROOT / app / "linedrive_azure/agents/pro_script_writer.py").read_text(encoding="utf-8")
        assert "COMMENT PROMPT RULES" in writer
        assert "writer_user_addon" in writer
        details = (ROOT / app / "linedrive_azure/agents/youtube_upload_details_agent_client.py").read_text(encoding="utf-8")
        assert "upload_details_section(idea_format)" in details
    same = (
        (ROOT / APPS[0] / "linedrive_azure/agents/comment_engagement.py").read_text(encoding="utf-8")
        == (ROOT / APPS[1] / "linedrive_azure/agents/comment_engagement.py").read_text(encoding="utf-8")
    )
    assert same


def main() -> None:
    test_writer_rules()
    test_upload_details_section_stays_local()
    test_parse_and_fallback()
    test_post_is_explicit()
    test_dialog_and_routes()
    print("PASS  verdict question and pinned reply")


if __name__ == "__main__":
    main()
