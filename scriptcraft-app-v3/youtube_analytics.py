"""YouTube Analytics for the channel: per-video performance and retention.

Uses its own read-only Google sign-in (youtube_analytics_token.json, scopes
yt-analytics.readonly and youtube.readonly), separate from the publishing
token, so connecting analytics never changes what publishing runs with. The
OAuth client is the same one publishing uses (youtube_client_secret.json); its
Google Cloud project needs the YouTube Analytics API enabled.

The Analytics API has no thumbnail impressions or impressions click-through
rate. They come from two places, merged into the report by video ID:
  * the YouTube Reporting API's daily reach report (channel_reach_basic_a1),
    once start_daily_reach() has created its reporting job. YouTube posts the
    first reports within 48 hours, covering the 30 days before the job, then
    one per day; sync_daily_reach() keeps them in youtube_reach_daily.json.
  * YouTube Studio's own export (Analytics > Advanced mode > Export current
    view > CSV), imported with import_studio_export(). Used for lifetime and
    for windows that start before the daily reports.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
import zipfile
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from youtube_publisher import CLIENT_SECRET_PATH, SCRIPTCRAFT_DIR, _import_google_libs

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/yt-analytics.readonly",
          "https://www.googleapis.com/auth/youtube.readonly"]
TOKEN_PATH = SCRIPTCRAFT_DIR / "youtube_analytics_token.json"
REACH_PATH = SCRIPTCRAFT_DIR / "youtube_studio_reach.json"   # imported impressions + CTR
DAILY_REACH_PATH = SCRIPTCRAFT_DIR / "youtube_reach_daily.json"   # Reporting API reach days
REACH_REPORT_TYPE = "channel_reach_basic_a1"
REACH_SYNC_HOURS = 6

# Report windows the dialog offers. "lifetime" starts before YouTube existed.
RANGES = {"7": 7, "28": 28, "90": 90, "365": 365, "lifetime": None}
VIDEO_METRICS = ["views", "estimatedMinutesWatched", "averageViewDuration",
                 "averageViewPercentage", "likes", "comments", "shares",
                 "subscribersGained"]
SUMMARY_METRICS = "views,averageViewDuration,averageViewPercentage"

# Subscribers gained per 1,000 views. The Analytics API can sort a page by views
# or by subscribersGained, not by the ratio, so the ratio is applied after the
# page comes back. Fewer than RANK_MIN_VIEWS views is the same noise cutoff the
# dialog already uses for averages.
RANK_MIN_VIEWS = 10
_TOPIC_LIMIT = 12
_TOPIC_CHARS = 80


# ---------------------------------------------------------------------------
# Sign-in
# ---------------------------------------------------------------------------
def is_connected() -> bool:
    return TOKEN_PATH.exists()


def _save(creds) -> None:
    SCRIPTCRAFT_DIR.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    try:
        os.chmod(TOKEN_PATH, 0o600)
    except OSError:
        pass


def connect():
    """Run Google's consent flow in the browser on this computer and save the
    token. Blocks until the user finishes (or the flow times out)."""
    if not CLIENT_SECRET_PATH.exists():
        raise FileNotFoundError(
            "No Google OAuth client installed. Upload client_secret.json in "
            "🔑 API Keys > YouTube Publishing first; analytics uses the same one.")
    libs = _import_google_libs()
    flow = libs["InstalledAppFlow"].from_client_secrets_file(str(CLIENT_SECRET_PATH), SCOPES)
    creds = flow.run_local_server(
        port=0, prompt="consent",
        authorization_prompt_message="Allow read-only access to the channel's YouTube Analytics in the browser window that opened.",
        success_message="YouTube Analytics connected. You can close this tab and return to Podcast Generator.",
        timeout_seconds=300,
    )
    _save(creds)
    return creds


def disconnect() -> bool:
    if TOKEN_PATH.exists():
        TOKEN_PATH.unlink()
        return True
    return False


def _credentials():
    libs = _import_google_libs()
    if not TOKEN_PATH.exists():
        raise PermissionError("YouTube Analytics is not connected yet.")
    creds = libs["Credentials"].from_authorized_user_file(str(TOKEN_PATH), SCOPES)
    if not creds.valid and creds.expired and creds.refresh_token:
        creds.refresh(libs["Request"]())
        _save(creds)
    return creds


def _services():
    libs = _import_google_libs()
    creds = _credentials()
    build = libs["build"]
    return (build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False),
            build("youtube", "v3", credentials=creds, cache_discovery=False))


def explain_error(e: Exception) -> str:
    """A plain-language message for the common Google API failures."""
    text = str(e)
    if "accessNotConfigured" in text or "has not been used in project" in text or "is disabled" in text:
        return ("The YouTube Analytics API is not enabled for this Google Cloud project. "
                "Enable 'YouTube Analytics API' in the Google Cloud Console for the project "
                "that owns client_secret.json, then try again.")
    if "invalid_grant" in text or "Token has been expired or revoked" in text:
        return "The analytics sign-in expired or was revoked. Connect YouTube Analytics again."
    if "insufficientPermissions" in text or "Insufficient Permission" in text:
        return "The analytics sign-in is missing a permission. Disconnect and connect again."
    return text[:400]


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
def window(range_key: str, today: Optional[date] = None) -> tuple:
    """(startDate, endDate) as YYYY-MM-DD. Analytics data lags about two days."""
    end = (today or date.today()) - timedelta(days=1)
    days = RANGES.get(str(range_key), 28)
    start = date(2005, 4, 1) if days is None else end - timedelta(days=days - 1)
    return start.isoformat(), end.isoformat()


def _iso_duration_seconds(iso: str) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _summary(r: dict) -> dict:
    return {"views": int(r.get("views") or 0),
            "avg_view_duration": int(r.get("averageViewDuration") or 0),
            "avg_view_percentage": round(float(r.get("averageViewPercentage") or 0), 1)}


def _rows(resp: dict) -> List[dict]:
    """Analytics API rows as dicts keyed by column name."""
    names = [c.get("name") for c in resp.get("columnHeaders", [])]
    return [dict(zip(names, row)) for row in resp.get("rows", []) or []]


def _finite_number(value: Any) -> Optional[float]:
    """A finite int or float, or a numeric string. None for blanks and booleans."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        text = value.strip().replace(",", "")
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
    else:
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _whole_count(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    if float(value).is_integer() and abs(value) < 1e15:
        return int(value)
    return round(float(value), 2)


def subscribers_per_1k(subscribers_gained: Any, views: Any) -> Optional[float]:
    """Subscribers gained per 1,000 views.

    None when views are missing, not a number, or not positive, and when
    subscribers gained is missing or not a number. Zero subscribers on a
    positive view count is a real rate of 0, not a missing rate.
    """
    views_n = _finite_number(views)
    if views_n is None or views_n <= 0:
        return None
    if subscribers_gained is None or subscribers_gained == "":
        return None
    subs_n = _finite_number(subscribers_gained)
    if subs_n is None:
        return None
    return round(subs_n / views_n * 1000, 2)


def topic_labels(video: dict) -> List[str]:
    """Topic names for one video: an explicit topics list, else YouTube tags.

    Titles are not turned into topics. A guessed topic would rank the video twice.
    """
    if not isinstance(video, dict):
        return []
    raw = video.get("topics")
    if not isinstance(raw, list) or not raw:
        raw = video.get("tags")
    if not isinstance(raw, list):
        return []
    labels: List[str] = []
    seen = set()
    for item in raw:
        if not isinstance(item, str):
            continue
        label = " ".join(item.split())
        if not label:
            continue
        if len(label) > _TOPIC_CHARS:
            label = label[:_TOPIC_CHARS].rstrip()
        key = label.casefold()
        if not label or key in seen:
            continue
        seen.add(key)
        labels.append(label)
        if len(labels) >= _TOPIC_LIMIT:
            break
    return labels


def _rate_of(video: dict) -> Optional[float]:
    if "subscribers_per_1k" in video:
        raw = video.get("subscribers_per_1k")
        if raw is None:
            return None
        return _finite_number(raw)
    return subscribers_per_1k(video.get("subscribers_gained"), video.get("views"))


def _video_counts(video: dict) -> tuple:
    """(views or None, subscribers or None, subscribers_missing)."""
    views_n = _finite_number(video.get("views"))
    subs_raw = video.get("subscribers_gained")
    if subs_raw is None or subs_raw == "":
        return views_n, None, True
    return views_n, _finite_number(subs_raw), False


def conversion_ranking(videos: List[dict], min_views: int = RANK_MIN_VIEWS) -> dict:
    """Rank videos and topic tags by subscribers gained per 1,000 views.

    A row with missing or zero views, or with fewer than min_views, is listed
    under videos_unranked / topics_unranked and gets no rank. Topic rates sum
    the videos that carry the tag (a video with two tags counts in both) and
    skip videos that have no usable views, so a zero-view row cannot inflate
    the rate. Videos with no topic tags are counted in untagged_videos and are
    not assigned a title-as-topic.
    """
    floor = RANK_MIN_VIEWS if min_views is None else max(1, int(min_views))
    ranked: List[dict] = []
    unranked: List[dict] = []
    buckets: Dict[str, dict] = {}
    untagged = 0
    for video in videos or []:
        if not isinstance(video, dict):
            continue
        views_n, subs_n, subs_missing = _video_counts(video)
        rate = _rate_of(video)
        entry = {
            "id": video.get("id"),
            "title": str(video.get("title") or ""),
            "views": _whole_count(views_n),
            "subscribers_gained": None if subs_missing else _whole_count(subs_n),
            "subscribers_per_1k": rate,
            "topics": topic_labels(video),
        }
        if views_n is None or views_n <= 0:
            entry["reason"] = "no_views"
            unranked.append(entry)
        elif views_n < floor:
            entry["reason"] = "few_views"
            unranked.append(entry)
        elif rate is None:
            entry["reason"] = "missing_subscribers"
            unranked.append(entry)
        else:
            ranked.append(entry)
        labels = entry["topics"]
        if not labels:
            untagged += 1
            continue
        usable = views_n is not None and views_n > 0 and not subs_missing and subs_n is not None
        for label in labels:
            bucket = buckets.setdefault(label.casefold(), {
                "topic": label, "videos": 0, "views": 0.0, "subscribers_gained": 0.0, "counted": 0,
            })
            bucket["videos"] += 1
            if usable:
                bucket["views"] += views_n
                bucket["subscribers_gained"] += subs_n
                bucket["counted"] += 1
    ranked.sort(key=lambda row: (
        -row["subscribers_per_1k"],
        -(row["subscribers_gained"] or 0),
        -(row["views"] or 0),
        row["title"].casefold(),
    ))
    for index, row in enumerate(ranked, 1):
        row["rank"] = index
    reason_order = {"few_views": 0, "missing_subscribers": 1, "no_views": 2}
    unranked.sort(key=lambda row: (reason_order.get(row["reason"], 9), row["title"].casefold()))
    topics_ranked: List[dict] = []
    topics_unranked: List[dict] = []
    for bucket in buckets.values():
        rate = subscribers_per_1k(bucket["subscribers_gained"], bucket["views"]) if bucket["counted"] else None
        topic_row = {
            "topic": bucket["topic"],
            # videos is how many rows entered the rate. tagged counts every video
            # that carries the tag, including ones with no usable views.
            "videos": bucket["counted"],
            "tagged": bucket["videos"],
            "views": _whole_count(bucket["views"]) if bucket["counted"] else 0,
            "subscribers_gained": _whole_count(bucket["subscribers_gained"]) if bucket["counted"] else 0,
            "subscribers_per_1k": rate,
        }
        views_n = bucket["views"] if bucket["counted"] else 0
        if rate is None or views_n <= 0:
            topic_row["reason"] = "no_views"
            topics_unranked.append(topic_row)
        elif views_n < floor:
            topic_row["reason"] = "few_views"
            topics_unranked.append(topic_row)
        else:
            topics_ranked.append(topic_row)
    topics_ranked.sort(key=lambda row: (
        -row["subscribers_per_1k"],
        -(row["subscribers_gained"] or 0),
        -(row["views"] or 0),
        row["topic"].casefold(),
    ))
    for index, row in enumerate(topics_ranked, 1):
        row["rank"] = index
    topics_unranked.sort(key=lambda row: (
        reason_order.get(row["reason"], 9), row["topic"].casefold()))
    return {
        "metric": "subscribers_per_1k",
        "min_views": floor,
        "videos_ranked": ranked,
        "videos_unranked": unranked,
        "topics_ranked": topics_ranked,
        "topics_unranked": topics_unranked,
        "untagged_videos": untagged,
    }


def insights_performance_text(videos: List[dict], start: Any = None, end: Any = None,
                              limit: int = 60) -> str:
    """The user message for the analytics insights call: ranking, then the table.

    Uses only the rows it is given. Rates are computed when a row has no
    subscribers_per_1k yet. At most `limit` videos are included.
    """
    def _cell(value: Any) -> str:
        return "n/a" if value is None or value == "" else str(value)

    def _rate_cell(rate: Optional[float]) -> str:
        if rate is None:
            return "n/a"
        number = float(rate)
        if number.is_integer() and abs(number) < 1e15:
            return str(int(number))
        return f"{number:.2f}".rstrip("0").rstrip(".")

    def _clock(seconds: int) -> str:
        return f"{seconds // 60}:{seconds % 60:02d}"

    rows = [v for v in (videos or []) if isinstance(v, dict)][:max(0, int(limit))]
    ranking = conversion_ranking(rows)
    lines = [f"Window: {start or '?'} to {end or '?'}."]
    lines.append(
        "Rank videos and topics by subscribers gained per 1,000 views, not by raw views. "
        f"A rate is ranked only when it rests on at least {ranking['min_views']} views. "
        "A blank rate means views were missing or zero, or subscribers gained was missing. "
        "A topic is a YouTube tag. A video with more than one tag counts toward each tag, "
        "so topic rows are not slices of one total. Videos with no tags are not given a guessed topic."
    )
    lines.append("")
    lines.append("Videos ranked by subscribers per 1,000 views:")
    if ranking["videos_ranked"]:
        for row in ranking["videos_ranked"]:
            title = " ".join(row["title"].split())
            lines.append(
                f"{row['rank']}. {title} | {_rate_cell(row['subscribers_per_1k'])} per 1k | "
                f"{row['subscribers_gained']} subs | {row['views']} views"
            )
    else:
        lines.append("(none with enough views)")
    if ranking["videos_unranked"]:
        bits = []
        for row in ranking["videos_unranked"][:20]:
            title = " ".join((row["title"] or "(untitled)").split())
            if row["reason"] == "few_views":
                why = f"{row['views']} views"
            elif row["reason"] == "missing_subscribers":
                why = "subscribers gained missing"
            else:
                why = "no views"
            bits.append(f"{title} ({why})")
        extra = "" if len(ranking["videos_unranked"]) <= 20 else f", and {len(ranking['videos_unranked']) - 20} more"
        lines.append("Not ranked: " + "; ".join(bits) + extra + ".")
    lines.append("")
    lines.append("Topics (YouTube tags) ranked by subscribers per 1,000 views:")
    if ranking["topics_ranked"]:
        for row in ranking["topics_ranked"]:
            lines.append(
                f"{row['rank']}. {row['topic']} | {_rate_cell(row['subscribers_per_1k'])} per 1k | "
                f"{row['videos']} videos | {row['subscribers_gained']} subs | {row['views']} views"
            )
    else:
        lines.append("(none with enough views)")
    if ranking["topics_unranked"]:
        bits = [f"{row['topic']} ({row['views']} views)" for row in ranking["topics_unranked"][:20]]
        extra = "" if len(ranking["topics_unranked"]) <= 20 else f", and {len(ranking['topics_unranked']) - 20} more"
        lines.append("Topics not ranked: " + "; ".join(bits) + extra + ".")
    if ranking["untagged_videos"]:
        lines.append(f"Videos with no topic tags: {ranking['untagged_videos']}.")
    lines.append("")
    lines.append(
        "title | published | length | impressions | CTR % | views | avg view duration | avg viewed % | subs gained"
        " | subs per 1k | lifetime views | lifetime avg view duration | lifetime avg viewed %"
    )

    for video in rows:
        duration = int(_finite_number(video.get("duration_seconds")) or 0)
        average = int(_finite_number(video.get("avg_view_duration")) or 0)
        life = video.get("lifetime") if isinstance(video.get("lifetime"), dict) else {}
        life_average = int(_finite_number(life.get("avg_view_duration")) or 0)
        lines.append(" | ".join([
            " ".join(str(video.get("title") or "").split())[:120],
            str(video.get("published_at") or "")[:10],
            _clock(duration),
            _cell(video.get("impressions")),
            _cell(video.get("ctr")),
            _cell(video.get("views")),
            _clock(average),
            _cell(video.get("avg_view_percentage")),
            _cell(video.get("subscribers_gained")),
            _rate_cell(_rate_of(video)),
            _cell(life.get("views")),
            _clock(life_average) if life else "n/a",
            _cell(life.get("avg_view_percentage")),
        ]))
    return "\n".join(lines)


def video_report(range_key: str = "28", max_results: int = 200, services=None) -> dict:
    """Per-video metrics for the window, newest metadata from the Data API, and
    impressions + CTR merged in from the last Studio import.

    The query is still sorted by views: that is how the API pages the channel.
    subscribers_per_1k and ranking reorder those rows by subscribers gained
    per 1,000 views."""
    yta, yt = services or _services()
    start, end = window(range_key)
    resp = yta.reports().query(
        ids="channel==MINE", startDate=start, endDate=end,
        metrics=",".join(VIDEO_METRICS), dimensions="video",
        sort="-views", maxResults=max(1, min(max_results, 200))).execute()
    rows = _rows(resp)
    ids = [r["video"] for r in rows]
    reach_videos, reach_info = _pick_reach(start, end)
    # A short window can hold a handful of views that left within a second, so
    # each video also carries its lifetime average for comparison.
    lifetime: Dict[str, dict] = {}
    if RANGES.get(str(range_key), 28) is not None:
        ls, le = window("lifetime")
        for r in _rows(yta.reports().query(
                ids="channel==MINE", startDate=ls, endDate=le, metrics=SUMMARY_METRICS,
                dimensions="video", sort="-views", maxResults=200).execute()):
            lifetime[r["video"]] = _summary(r)
    meta: Dict[str, dict] = {}
    for i in range(0, len(ids), 50):
        batch = yt.videos().list(part="snippet,contentDetails", id=",".join(ids[i:i + 50]),
                                 maxResults=50).execute()
        for it in batch.get("items", []):
            sn, cd = it.get("snippet", {}), it.get("contentDetails", {})
            thumbs = sn.get("thumbnails", {})
            meta[it["id"]] = {
                "title": sn.get("title", ""),
                "published_at": sn.get("publishedAt", ""),
                "thumbnail": (thumbs.get("medium") or thumbs.get("default") or {}).get("url", ""),
                "duration_seconds": _iso_duration_seconds(cd.get("duration", "")),
                "topics": topic_labels({"topics": sn.get("tags") or []}),
            }
    videos = []
    for r in rows:
        vid = r["video"]
        m = meta.get(vid, {})
        rc = reach_videos.get(vid, {})
        views = int(r.get("views") or 0)
        # The metric was requested, so a missing cell is zero rather than unknown.
        subs = int(r.get("subscribersGained") or 0)
        videos.append({
            "id": vid, "url": f"https://youtu.be/{vid}",
            "title": m.get("title", vid), "published_at": m.get("published_at", ""),
            "thumbnail": m.get("thumbnail", ""), "duration_seconds": m.get("duration_seconds", 0),
            "topics": m.get("topics") or [],
            "views": views,
            "watch_minutes": float(r.get("estimatedMinutesWatched") or 0),
            "watch_hours": round(float(r.get("estimatedMinutesWatched") or 0) / 60, 1),
            "avg_view_duration": int(r.get("averageViewDuration") or 0),
            "avg_view_percentage": round(float(r.get("averageViewPercentage") or 0), 1),
            "likes": int(r.get("likes") or 0), "comments": int(r.get("comments") or 0),
            "shares": int(r.get("shares") or 0), "subscribers_gained": subs,
            "subscribers_per_1k": subscribers_per_1k(subs, views),
            "impressions": rc.get("impressions"), "ctr": rc.get("ctr"),
            "lifetime": lifetime.get(vid),
        })
    return {"start": start, "end": end, "range": str(range_key), "videos": videos,
            "totals": totals(videos), "ranking": conversion_ranking(videos),
            "reach": reach_info}


def _pick_reach(start: str, end: str) -> tuple:
    """Impressions and CTR for the window: the daily reach reports when they
    reach back to the window's start (or there is no Studio import), otherwise
    the Studio import. Returns (videos, info for the dialog)."""
    state, studio = load_daily_reach(), load_reach()
    daily = daily_reach_for(start, end, state)
    covers = bool(daily["first"]) and daily["first"] <= (
        date.fromisoformat(start) + timedelta(days=2)).isoformat()
    info = {"daily_job": bool(state.get("job_id")), "daily_since": state.get("job_created"),
            "daily_last": max(state["days"]) if state.get("days") else None}
    if daily["videos"] and (covers or not studio.get("videos")):
        return daily["videos"], {**info, "source": "daily", "first": daily["first"],
                                 "last": daily["last"], "covers_window": covers}
    if studio.get("videos"):
        return studio["videos"], {**info, "source": "studio", "file": studio.get("source"),
                                  "imported_at": studio.get("imported_at"),
                                  "first": studio.get("first"), "last": studio.get("last")}
    return {}, {**info, "source": None}


def totals(videos: List[dict]) -> dict:
    views = sum(v["views"] for v in videos)
    # Raw minutes: each video's watch_hours is rounded to 0.1 hours (6 minutes).
    minutes = sum(v.get("watch_minutes", v["watch_hours"] * 60) for v in videos)
    watch_hours = minutes / 60
    with_reach = [v for v in videos if v.get("impressions")]
    impressions = sum(v["impressions"] for v in with_reach)
    clicks = sum(v["impressions"] * (v["ctr"] or 0) / 100 for v in with_reach)
    subs = sum(v["subscribers_gained"] for v in videos)
    return {
        "videos": len(videos), "views": views, "watch_hours": round(watch_hours, 1),
        "avg_view_duration": round(minutes * 60 / views) if views else 0,
        "subscribers_gained": subs,
        "subscribers_per_1k": subscribers_per_1k(subs, views),
        "impressions": impressions or None,
        "ctr": round(clicks / impressions * 100, 1) if impressions else None,
    }


def retention(video_id: str, range_key: str = "lifetime", services=None) -> dict:
    """The audience retention curve: share of viewers still watching at each
    point (audienceWatchRatio) and how that compares with similar-length videos
    (relativeRetentionPerformance, 0 to 1)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", video_id or ""):
        raise ValueError("Invalid video ID")
    yta, _yt = services or _services()
    start, end = window(range_key)
    resp = yta.reports().query(
        ids="channel==MINE", startDate=start, endDate=end,
        metrics="audienceWatchRatio,relativeRetentionPerformance",
        dimensions="elapsedVideoTimeRatio", filters=f"video=={video_id}").execute()
    points = [{"t": float(r["elapsedVideoTimeRatio"]),
               "watch": float(r.get("audienceWatchRatio") or 0),
               "relative": float(r.get("relativeRetentionPerformance") or 0)}
              for r in _rows(resp)]
    points.sort(key=lambda p: p["t"])
    # The video's own average over the same window as the curve.
    rows = _rows(yta.reports().query(
        ids="channel==MINE", startDate=start, endDate=end, metrics=SUMMARY_METRICS,
        filters=f"video=={video_id}").execute())
    return {"video_id": video_id, "points": points, "drops": biggest_drops(points),
            **(_summary(rows[0]) if rows else {})}


def biggest_drops(points: List[dict], n: int = 3) -> List[dict]:
    """The n steepest falls in retention between neighbouring points, outside
    the first and last 5 percent (the opening and the end screen always drop)."""
    falls = []
    for a, b in zip(points, points[1:]):
        if a["t"] < 0.05 or b["t"] > 0.95:
            continue
        falls.append({"t": b["t"], "drop": round(a["watch"] - b["watch"], 4)})
    falls = [f for f in falls if f["drop"] > 0]
    falls.sort(key=lambda f: f["drop"], reverse=True)
    return sorted(falls[:n], key=lambda f: f["t"])


# ---------------------------------------------------------------------------
# YouTube search terms: what viewers typed before they watched
# ---------------------------------------------------------------------------
# The YouTube Analytics API's traffic source detail report: with
# filters=insightTrafficSourceType==YT_SEARCH, insightTrafficSourceDetail is
# "the search term that led viewers to the video", at most 25 rows a query
# (developers.google.com/youtube/analytics/channel_reports, /dimensions).
# The upload-details agent uses these as real search wording for keywords.
SEARCH_TERM_WINDOWS = ("90", "365", "lifetime")   # widened in turn, never narrowed
SEARCH_TERMS_ENOUGH = 12                          # stop widening once this many are found
SEARCH_TERMS_MAX = 25                             # the API's limit for this report


def search_terms(range_key: str = "90", max_results: int = SEARCH_TERMS_MAX, services=None) -> dict:
    """The channel's top YouTube search terms in one window, most views first:
    {"start", "end", "range", "terms": [{"term", "views", "minutes"}]}."""
    yta, _yt = services or _services()
    start, end = window(range_key)
    resp = yta.reports().query(
        ids="channel==MINE", startDate=start, endDate=end,
        metrics="views,estimatedMinutesWatched",
        dimensions="insightTrafficSourceDetail",
        filters="insightTrafficSourceType==YT_SEARCH",
        sort="-views", maxResults=max(1, min(int(max_results or SEARCH_TERMS_MAX), SEARCH_TERMS_MAX))).execute()
    terms = []
    for r in _rows(resp):
        term = " ".join(str(r.get("insightTrafficSourceDetail") or "").split())
        if term:
            terms.append({"term": term, "views": int(r.get("views") or 0),
                          "minutes": round(float(r.get("estimatedMinutesWatched") or 0), 1)})
    return {"start": start, "end": end, "range": str(range_key), "terms": terms}


def channel_search_terms(windows=SEARCH_TERM_WINDOWS, max_results: int = SEARCH_TERMS_MAX,
                         services=None) -> dict:
    """Search terms from the most recent window first, widened to longer windows
    until SEARCH_TERMS_ENOUGH are found (a short window on a small channel can be
    empty). Never raises: with no terms, "reason" says why, and "tried" lists the
    windows searched.

    Returns {"terms", "span", "start", "end", "tried", "reason"}."""
    if services is None and not is_connected():
        return {"terms": [], "tried": [], "reason": (
            "YouTube Analytics is not connected (📊 Analytics > Connect), so the channel's "
            "own search terms were not read.")}
    tried: List[str] = []
    terms: List[dict] = []
    seen = set()
    start = end = ""
    widest = ""
    try:
        services = services or _services()
        for key in windows:
            found = search_terms(key, max_results, services=services)
            tried.append(f"{found['start']} to {found['end']}")
            end = found["end"]
            for t in found["terms"]:
                k = t["term"].casefold()
                if k not in seen:
                    seen.add(k)
                    terms.append(t)
            if found["terms"]:
                start, widest = found["start"], str(key)
            if len(terms) >= min(SEARCH_TERMS_ENOUGH, max(1, int(max_results or SEARCH_TERMS_MAX))):
                break
    except Exception as e:
        if not terms:
            return {"terms": [], "tried": tried,
                    "reason": "Reading the channel's YouTube search terms failed: " + explain_error(e)}
        logger.warning(f"⚠️ search terms: kept {len(terms)}, a longer window failed: {explain_error(e)}")
    if not terms:
        return {"terms": [], "tried": tried,
                "reason": "No views came from YouTube search in " + "; ".join(tried) + "."}
    span = f"all time to {end}" if RANGES.get(widest, 0) is None else f"{start} to {end}"
    return {"terms": terms[:SEARCH_TERMS_MAX], "span": span, "start": start, "end": end,
            "tried": tried, "reason": ""}


# ---------------------------------------------------------------------------
# Impressions and CTR from a YouTube Studio export
# ---------------------------------------------------------------------------
def load_reach() -> dict:
    try:
        return json.loads(REACH_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _num(text) -> Optional[float]:
    t = str(text or "").strip().replace(",", "").replace("%", "")
    try:
        return float(t)
    except ValueError:
        return None


def _export_range(z: Optional[zipfile.ZipFile], filename: str) -> tuple:
    """(first, last) day the export covers: the Date column of its Totals.csv
    (or Chart data.csv), else the dates in Studio's file name ('Content
    2026-05-28_2026-10-29 AI with Roz.zip'), else (None, None)."""
    for want in ("totals.csv", "chart data.csv"):
        name = z and next((n for n in z.namelist() if n.lower().endswith(want)), None)
        if name:
            days = sorted({(r.get("Date") or "").strip() for r in csv.DictReader(
                io.StringIO(z.read(name).decode("utf-8-sig", errors="replace")))} - {""})
            days = [d for d in days if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)]
            if days:
                return days[0], days[-1]
    m = re.search(r"(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})", filename or "")
    return (m.group(1), m.group(2)) if m else (None, None)


def parse_studio_export(data: bytes, filename: str = "") -> Dict[str, dict]:
    """Impressions and CTR per video ID from Studio's export: the .zip it
    downloads (its 'Table data.csv') or that CSV on its own."""
    return _parse_studio_export(data, filename)[0]


def _parse_studio_export(data: bytes, filename: str = "") -> tuple:
    """(videos, (first, last) day covered)."""
    text, span = None, (None, None)
    if filename.lower().endswith(".zip") or data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            name = next((n for n in z.namelist() if n.lower().endswith("table data.csv")), None) \
                or next((n for n in z.namelist() if n.lower().endswith(".csv")), None)
            if not name:
                raise ValueError("No CSV found in the zip.")
            text = z.read(name).decode("utf-8-sig", errors="replace")
            span = _export_range(z, filename)
    else:
        text = data.decode("utf-8-sig", errors="replace")
        span = _export_range(None, filename)
    reader = csv.DictReader(io.StringIO(text))
    cols = reader.fieldnames or []
    low = {c: c.lower() for c in cols}
    id_col = next((c for c in cols if low[c] in ("content", "video", "video id")), None)
    # Studio has used 'Impressions' / 'Impressions click-through rate (%)' and,
    # since 2026, 'Thumbnail impressions' / 'Thumbnail click-through rate (%)'.
    imp_col = next((c for c in cols if "impressions" in low[c]
                    and "click" not in low[c] and "ctr" not in low[c]), None)
    ctr_col = next((c for c in cols if "click-through" in low[c] or "ctr" in low[c]), None)
    if not (id_col and imp_col and ctr_col):
        raise ValueError("This CSV has no impressions and click-through rate columns. In Studio, open "
                         "Analytics > Advanced mode, keep Thumbnail impressions and Thumbnail click-through "
                         "rate in the table, then Export current view > Comma-separated values (.csv).")
    out = {}
    for row in reader:
        vid = (row.get(id_col) or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
            continue          # the Total row and anything that is not a video
        imp, ctr = _num(row.get(imp_col)), _num(row.get(ctr_col))
        if imp is None:
            continue
        out[vid] = {"impressions": int(imp), "ctr": ctr}
    if not out:
        raise ValueError("No video rows with impressions were found in this CSV.")
    return out, span


# ---------------------------------------------------------------------------
# Impressions and CTR from the YouTube Reporting API's daily reach report
# ---------------------------------------------------------------------------
def _reporting():
    return _import_google_libs()["build"]("youtubereporting", "v1",
                                          credentials=_credentials(), cache_discovery=False)


def load_daily_reach() -> dict:
    try:
        return json.loads(DAILY_REACH_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_daily_reach(state: dict) -> None:
    SCRIPTCRAFT_DIR.mkdir(parents=True, exist_ok=True)
    DAILY_REACH_PATH.write_text(json.dumps(state), encoding="utf-8")


def start_daily_reach(yr=None) -> dict:
    """Ask YouTube to generate the channel's daily reach report: one reporting
    job, read-only, reused if it already exists."""
    yr = yr or _reporting()
    jobs = yr.jobs().list().execute().get("jobs", [])
    job = next((j for j in jobs if j.get("reportTypeId") == REACH_REPORT_TYPE), None) \
        or yr.jobs().create(body={"reportTypeId": REACH_REPORT_TYPE,
                                  "name": "ScriptCraft daily reach"}).execute()
    state = load_daily_reach()
    state.update({"job_id": job["id"], "job_created": job.get("createTime", "")})
    _save_daily_reach(state)
    return state


def _parse_reach_csv(data: bytes) -> Dict[str, Dict[str, list]]:
    """{YYYY-MM-DD: {video_id: [impressions, ctr as reported]}} from one report."""
    out: Dict[str, Dict[str, list]] = {}
    for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig", errors="replace"))):
        d, vid = (row.get("date") or "").strip(), (row.get("video_id") or "").strip()
        imp = _num(row.get("video_thumbnail_impressions"))
        if not (re.fullmatch(r"\d{8}", d) and vid and imp):
            continue
        ctr = _num(row.get("video_thumbnail_impressions_ctr")) or 0.0
        day = out.setdefault(f"{d[:4]}-{d[4:6]}-{d[6:]}", {})
        if vid in day:      # one row per video and day is expected; merge a repeat
            i0, c0 = day[vid]
            ctr = (i0 * c0 + imp * ctr) / (i0 + imp)
            imp += i0
        day[vid] = [int(imp), ctr]
    return out


def sync_daily_reach(yr=None, fetch=None, force: bool = False) -> dict:
    """Download the reach reports YouTube has posted since the last sync (at
    most every REACH_SYNC_HOURS). Each day keeps the rows of its newest report,
    since YouTube reposts a day it corrects. Reports expire after 30 to 60 days,
    so the days are kept in DAILY_REACH_PATH."""
    from datetime import datetime, timezone
    state = load_daily_reach()
    if not state.get("job_id"):
        return state
    now = datetime.now(timezone.utc)
    last = state.get("synced_at")
    if not force and last and (now - datetime.fromisoformat(last)).total_seconds() < REACH_SYNC_HOURS * 3600:
        return state
    yr = yr or _reporting()
    if fetch is None:
        from google.auth.transport.requests import AuthorizedSession
        session = AuthorizedSession(_credentials())

        def fetch(url):
            r = session.get(url, timeout=60)
            r.raise_for_status()
            return r.content
    days = state.setdefault("days", {})
    seen = set(state.get("report_ids", []))
    token = None
    while True:
        kw = {"jobId": state["job_id"], **({"pageToken": token} if token else {})}
        resp = yr.jobs().reports().list(**kw).execute()
        for rep in resp.get("reports", []):
            if rep.get("id") in seen:
                continue
            created = rep.get("createTime", "")
            parsed = _parse_reach_csv(fetch(rep["downloadUrl"]))
            if not parsed and rep.get("startTime"):
                parsed = {rep["startTime"][:10]: {}}      # a day with no impressions
            for day, vids in parsed.items():
                if created >= days.get(day, {}).get("created", ""):
                    days[day] = {"created": created, "videos": vids}
            seen.add(rep.get("id"))
        token = resp.get("nextPageToken")
        if not token:
            break
    state["report_ids"] = sorted(seen)
    state["synced_at"] = now.isoformat(timespec="seconds")
    _save_daily_reach(state)
    return state


def _ctr_scale(state: dict) -> float:
    """100 when the reports give CTR as a 0-1 fraction, 1 when as a percentage.
    The docs call it a percentage but define it as clicks / impressions. A
    fraction never passes 1; a percentage passes 1 on almost any day with a
    few clicks."""
    vals = [c for day in (state.get("days") or {}).values()
            for imp, c in (day.get("videos") or {}).values() if imp]
    return 1.0 if any(v > 1 for v in vals) else 100.0


def daily_reach_for(start: str, end: str, state: Optional[dict] = None) -> dict:
    """Impressions and impression-weighted CTR (percent) per video over the
    reported days between start and end."""
    state = load_daily_reach() if state is None else state
    days = sorted(d for d in (state.get("days") or {}) if start <= d <= end)
    if not days:
        return {"videos": {}, "first": None, "last": None, "days": 0}
    scale = _ctr_scale(state)
    sums: Dict[str, list] = {}
    for d in days:
        for vid, (imp, ctr) in state["days"][d].get("videos", {}).items():
            acc = sums.setdefault(vid, [0, 0.0])
            acc[0] += imp
            acc[1] += imp * ctr * scale / 100      # clicks
    videos = {vid: {"impressions": imp, "ctr": round(clicks / imp * 100, 1) if imp else None}
              for vid, (imp, clicks) in sums.items()}
    return {"videos": videos, "first": days[0], "last": days[-1], "days": len(days)}


def import_studio_export(data: bytes, filename: str = "") -> dict:
    from datetime import datetime
    videos, (first, last) = _parse_studio_export(data, filename)
    record = {"imported_at": datetime.now().isoformat(timespec="seconds"),
              "source": filename or "studio export", "first": first, "last": last,
              "videos": videos}
    SCRIPTCRAFT_DIR.mkdir(parents=True, exist_ok=True)
    REACH_PATH.write_text(json.dumps(record), encoding="utf-8")
    return {"videos": len(videos), "imported_at": record["imported_at"],
            "first": first, "last": last}
