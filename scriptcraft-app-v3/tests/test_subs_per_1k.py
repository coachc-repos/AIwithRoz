"""Rank videos and topic tags by subscribers gained per 1,000 views.

No network and no channel export. Every id, title, and count below is invented.
The dialog script is syntax-checked, and the insights route is called with the
model stubbed.

    python3 scriptcraft-app-v3/tests/test_subs_per_1k.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import types
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("PORT", "0")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = tempfile.mkdtemp(prefix="subs-per-1k-channel-")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="subs-per-1k-settings-")) / "settings.json")

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "scriptcraft-app-v3"
CONTAINER = ROOT / "scriptcraft-app-v3-container"
sys.path.insert(0, str(APP))

import youtube_analytics as ya  # noqa: E402


def rates() -> None:
    assert ya.subscribers_per_1k(20, 1000) == 20
    assert ya.subscribers_per_1k(12, 903) == round(12 / 903 * 1000, 2)
    assert ya.subscribers_per_1k(0, 500) == 0
    assert ya.subscribers_per_1k("20", "1,000") == 20
    for views in (0, -3, None, "", "none", True, float("nan"), float("inf")):
        assert ya.subscribers_per_1k(5, views) is None, views
    for subs in (None, "", "n/a", True):
        assert ya.subscribers_per_1k(subs, 100) is None, subs
    # A title is not a topic. Tags are, and the explicit list wins over tags.
    assert ya.topic_labels({"title": "Launch day", "tags": []}) == []
    assert ya.topic_labels({"topics": ["Launch"], "tags": ["Other"]}) == ["Launch"]
    assert ya.topic_labels({"tags": [" Launch ", "launch", "", 3, "Tools"]}) == ["Launch", "Tools"]


def ranking() -> None:
    videos = [
        {"id": "vid0000000a", "title": "Wide and quiet", "views": 2000, "subscribers_gained": 10,
         "topics": ["Tools"]},
        {"id": "vid0000000b", "title": "Small and strong", "views": 400, "subscribers_gained": 20,
         "topics": ["launch", "Tools"]},
        {"id": "vid0000000c", "title": "No views yet", "views": 0, "subscribers_gained": 9,
         "topics": ["Launch"]},
        {"id": "vid0000000d", "title": "One lucky view", "views": 1, "subscribers_gained": 1,
         "topics": ["Tools"]},
        {"id": "vid0000000e", "title": "Subscribers missing", "views": 80, "topics": ["Quiet"]},
        {"id": "vid0000000f", "title": "Nobody subscribed", "views": 50, "subscribers_gained": 0},
        {"id": "vid0000000g", "title": "Same rate, fewer subs", "views": 1000, "subscribers_gained": 5,
         "topics": ["Tools"]},
        "not-a-row",
    ]
    # Same rate as "Wide and quiet" (5 per 1k) but fewer subscribers, so it sorts after.
    assert ya.subscribers_per_1k(5, 1000) == ya.subscribers_per_1k(10, 2000) == 5
    report = ya.conversion_ranking(videos)
    assert report["min_views"] == 10 and report["metric"] == "subscribers_per_1k"
    order = [row["title"] for row in report["videos_ranked"]]
    assert order == [
        "Small and strong",       # 50 per 1k
        "Wide and quiet",         # 5 per 1k, 10 subs, 2000 views
        "Same rate, fewer subs",  # 5 per 1k, 10 subs, 1000 views
        "Nobody subscribed",      # 0 per 1k, still a real rate
    ], order
    assert [row["rank"] for row in report["videos_ranked"]] == [1, 2, 3, 4]
    reasons = {row["title"]: row["reason"] for row in report["videos_unranked"]}
    assert reasons == {
        "One lucky view": "few_views",
        "Subscribers missing": "missing_subscribers",
        "No views yet": "no_views",
    }
    assert report["videos_unranked"][0]["subscribers_per_1k"] == 1000
    topics = {row["topic"]: row for row in report["topics_ranked"]}
    # launch + Launch fold together. The zero-view video does not add its 9 subs.
    assert topics["launch"]["subscribers_per_1k"] == 50
    assert topics["launch"]["views"] == 400 and topics["launch"]["subscribers_gained"] == 20
    assert topics["launch"]["videos"] == 1 and topics["launch"]["tagged"] == 2
    # Tools sums every video with views, including the 1-view row. The minimum
    # applies to that sum, so one view cannot win on its own and cannot be dropped
    # from a tag that already has enough views.
    assert topics["Tools"]["views"] == 3401 and topics["Tools"]["subscribers_gained"] == 36
    assert topics["Tools"]["videos"] == 4 and topics["Tools"]["tagged"] == 4
    assert topics["Tools"]["subscribers_per_1k"] == round(36 / 3401 * 1000, 2)
    assert [row["topic"] for row in report["topics_ranked"]] == ["launch", "Tools"]
    quiet = report["topics_unranked"]
    assert [row["topic"] for row in quiet] == ["Quiet"] and quiet[0]["reason"] == "no_views"
    assert report["untagged_videos"] == 1
    assert "subscribers_per_1k" not in videos[4]

    totals = ya.totals([
        {"views": 0, "watch_minutes": 0, "watch_hours": 0, "subscribers_gained": 4},
        {"views": 0, "watch_minutes": 0, "watch_hours": 0, "subscribers_gained": 1},
    ])
    assert totals["subscribers_gained"] == 5 and totals["subscribers_per_1k"] is None
    empty = ya.conversion_ranking([])
    assert empty["videos_ranked"] == [] and empty["topics_ranked"] == [] and empty["untagged_videos"] == 0


def insights_text() -> None:
    videos = [
        {"id": "vid0000000a", "title": "Wide and quiet", "views": 2000, "subscribers_gained": 10,
         "duration_seconds": 300, "published_at": "2026-03-01T12:00:00Z", "topics": ["Tools"],
         "impressions": 9000, "ctr": 4.5, "avg_view_duration": 90, "avg_view_percentage": 30},
        {"id": "vid0000000b", "title": "Small and strong", "views": 400, "subscribers_gained": 20,
         "duration_seconds": 120, "topics": ["Launch"]},
        {"id": "vid0000000d", "title": "One lucky view", "views": 1, "subscribers_gained": 1},
        {"id": "vid0000000c", "title": "No views yet", "views": 0, "subscribers_gained": 9},
    ]
    text = ya.insights_performance_text(videos, start="2026-03-01", end="2026-03-28")
    assert text.startswith("Window: 2026-03-01 to 2026-03-28.")
    assert "not by raw views" in text and "subs per 1k" in text
    ranked, _, rest = text.partition("Topics (YouTube tags)")
    assert ranked.index("1. Small and strong") < ranked.index("2. Wide and quiet")
    assert "One lucky view" not in ranked.split("Not ranked:")[0]
    assert "One lucky view (1 views)" in ranked and "No views yet (no views)" in ranked
    assert "1. Launch | 50" in rest and "2. Tools |" in rest
    assert "Videos with no topic tags: 2." in text
    # The table keeps the lifetime columns the older insights check looks for,
    # with the new rate between subscribers gained and those columns.
    assert "| subs gained | subs per 1k | lifetime views |" in text
    row = next(line for line in text.splitlines() if line.startswith("Wide and quiet"))
    assert "| 4.5 |" in row and "| 10 | 5 | n/a | n/a | n/a" in row, row
    blank = next(line for line in text.splitlines() if line.startswith("No views yet"))
    assert "| n/a |" in blank
    many = [{"title": f"Row {i:02d}", "views": 100, "subscribers_gained": 1} for i in range(61)]
    limited = ya.insights_performance_text(many)
    assert "Row 59" in limited and "Row 60" not in limited


def video_report() -> None:
    class Exec:
        def __init__(self, value):
            self.value = value

        def execute(self):
            return self.value

    calls = []

    def query(**kw):
        calls.append(kw)
        if kw.get("startDate") == "2005-04-01":
            headers = ["video", "views", "averageViewDuration", "averageViewPercentage"]
            return Exec({"columnHeaders": [{"name": n} for n in headers], "rows": []})
        headers = ["video"] + ya.VIDEO_METRICS
        rows = [
            ["vid0000000a", 2000, 400, 80, 40, 1, 0, 0, 10],
            ["vid0000000b", 400, 80, 40, 20, 1, 0, 0, 20],
            ["vid0000000c", 0, 0, 0, 0, 0, 0, 0, 3],
            ["vid0000000d", 100, 10, 5, 10, 0, 0, 0, None],
        ]
        return Exec({"columnHeaders": [{"name": n} for n in headers], "rows": rows})

    yta = types.SimpleNamespace(reports=lambda: types.SimpleNamespace(query=query))
    meta = {"items": [
        {"id": "vid0000000a", "snippet": {"title": "Wide and quiet", "publishedAt": "2026-02-01T00:00:00Z",
                                          "tags": ["Tools"], "thumbnails": {}},
         "contentDetails": {"duration": "PT8M20S"}},
        {"id": "vid0000000b", "snippet": {"title": "Small and strong", "publishedAt": "2026-02-02T00:00:00Z",
                                          "tags": ["Launch", "Tools"], "thumbnails": {}},
         "contentDetails": {"duration": "PT4M"}},
        {"id": "vid0000000c", "snippet": {"title": "No views yet", "publishedAt": "2026-02-03T00:00:00Z",
                                          "tags": ["Launch"], "thumbnails": {}},
         "contentDetails": {"duration": "PT1M"}},
        {"id": "vid0000000d", "snippet": {"title": "Metric missing", "publishedAt": "2026-02-04T00:00:00Z",
                                          "tags": [], "thumbnails": {}},
         "contentDetails": {"duration": "PT2M"}},
    ]}
    yt = types.SimpleNamespace(videos=lambda: types.SimpleNamespace(list=lambda **kw: Exec(meta)))
    with tempfile.TemporaryDirectory() as tmp:
        real = (ya.REACH_PATH, ya.TOKEN_PATH, ya.DAILY_REACH_PATH)
        ya.REACH_PATH = Path(tmp) / "reach.json"
        ya.TOKEN_PATH = Path(tmp) / "token.json"
        ya.DAILY_REACH_PATH = Path(tmp) / "daily.json"
        try:
            report = ya.video_report("28", services=(yta, yt))
        finally:
            ya.REACH_PATH, ya.TOKEN_PATH, ya.DAILY_REACH_PATH = real
    assert calls[0]["sort"] == "-views" and calls[0]["dimensions"] == "video"
    # The API page stays in view order. The ranking does not.
    assert [row["title"] for row in report["videos"]] == [
        "Wide and quiet", "Small and strong", "No views yet", "Metric missing"]
    by_id = {row["id"]: row for row in report["videos"]}
    assert by_id["vid0000000a"]["subscribers_per_1k"] == 5
    assert by_id["vid0000000a"]["topics"] == ["Tools"]
    assert by_id["vid0000000b"]["subscribers_per_1k"] == 50
    assert by_id["vid0000000c"]["subscribers_per_1k"] is None
    # A requested metric that comes back empty counts as zero, not as unknown.
    assert by_id["vid0000000d"]["subscribers_gained"] == 0
    assert by_id["vid0000000d"]["subscribers_per_1k"] == 0
    assert report["videos"][0]["lifetime"] is None
    ranked = [row["id"] for row in report["ranking"]["videos_ranked"]]
    assert ranked[0] == "vid0000000b" and "vid0000000c" not in ranked
    assert report["ranking"]["videos_unranked"][0]["reason"] == "no_views"
    assert report["totals"]["views"] == 2500
    assert report["totals"]["subscribers_gained"] == 33
    assert report["totals"]["subscribers_per_1k"] == round(33 / 2500 * 1000, 2)
    launch = next(row for row in report["ranking"]["topics_ranked"] if row["topic"] == "Launch")
    assert launch["subscribers_per_1k"] == 50 and launch["tagged"] == 2 and launch["videos"] == 1


def dialog_and_route() -> None:
    for name in ("web_gui.py", "templates/index.html"):
        assert (APP / name).read_bytes() == (CONTAINER / name).read_bytes(), name
    html = (APP / "templates" / "index.html").read_text(encoding="utf-8")
    for marker in (
        "sortKey: 'subscribers_per_1k'",
        "function renderRanking()",
        "Ranked by subscribers per 1,000 views",
        "Subs / 1k views",
        "subscribers_per_1k",
        "These videos have no topic tags, so there is no topic ranking.",
    ):
        assert marker in html, marker
    source = (APP / "web_gui.py").read_text(encoding="utf-8")
    assert "ya.insights_performance_text(" in source
    assert "Rank videos and topics by " in source and "not by raw views" in source
    start = html.rfind("<script>")
    end = html.find("</script>", start)
    script = html[start + len("<script>"):end]
    path = Path(tempfile.mkdtemp(prefix="subs-per-1k-js-")) / "analytics.js"
    path.write_text(script, encoding="utf-8")
    check = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
    assert check.returncode == 0, check.stderr

    import web_gui  # noqa: PLC0415
    seen = {}

    def fake_complete(system, user, **kw):
        seen["system"] = system
        seen["user"] = user
        return "What drives clicks\nNamed topics."

    real = web_gui._anthropic_complete
    web_gui._anthropic_complete = fake_complete
    try:
        client = web_gui.app.test_client()
        empty = client.post("/api/analytics/insights", json={})
        assert empty.status_code == 400
        body = {"videos": [
            {"title": "Small and strong", "views": 400, "subscribers_gained": 20, "topics": ["Launch"]},
            {"title": "Wide and quiet", "views": 2000, "subscribers_gained": 10, "topics": ["Tools"]},
            {"title": "No views yet", "views": 0, "subscribers_gained": 9},
        ], "start": "2026-04-01", "end": "2026-04-28"}
        response = client.post("/api/analytics/insights", json=body)
    finally:
        web_gui._anthropic_complete = real
    payload = response.get_json()
    assert response.status_code == 200 and payload["success"], payload
    assert "not by raw views" in seen["system"] and "subs per 1k" in seen["system"]
    assert "1. Small and strong | 50" in seen["user"]
    assert seen["user"].index("1. Small and strong") < seen["user"].index("2. Wide and quiet")
    assert "No views yet (no views)" in seen["user"]
    assert "1. Launch | 50 per 1k" in seen["user"]


def main() -> None:
    rates()
    ranking()
    insights_text()
    video_report()
    dialog_and_route()
    print("ok    subscribers per 1,000 views: rate, video rank, topic rank, zero and missing views")
    print("PASS  subscribers per 1,000 views ranking")


if __name__ == "__main__":
    main()
