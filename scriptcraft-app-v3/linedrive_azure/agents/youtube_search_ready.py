"""Search-ready checks for AI with Roz upload details.

Pure functions: no network unless a caller passes a fetch, no model, no
Azure import. The upload-details client applies these after every reply.
Christian chooses the final title, so title problems are flagged and
suggested. They are not written over a title he picked.
"""
from __future__ import annotations

import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

TITLE_TARGET_MIN = 55
TITLE_TARGET_MAX = 65
TITLE_HARD_MAX = 70
TAGS_TARGET_CHARS = 450
TAGS_MIN_COUNT = 12
TAGS_MAX_COUNT = 15
HASHTAGS_EXACT = 3
HASHTAGS_REJECT_OVER = 5

_STOP = frozenset(
    "a an the and or of to in on for with is are vs versus how what why your you "
    "it this that at by from as be do does can will who else".split()
)
_ACRONYMS = frozenset({"ai", "cia", "fbi", "nsa", "cisa", "gpt", "api", "us", "uk"})
_COMPANIES = ("OpenAI", "Anthropic", "Google", "Meta", "xAI", "Microsoft", "Amazon", "Apple")
_CATEGORY_NOUN = re.compile(r"\bAI\s+(?:labs|companies|firms)\b", re.I)
_INTEL_WORD = re.compile(r"\bIntel\b")
_INTEL_COMPANY = re.compile(r"\bIntel\b(?:\s+\w+){0,3}\s+\b(?:Core|chip|chips|processor|CPU|GPU|Arc|Xeon|foundry)\b", re.I)
_SINGULAR_BARE = re.compile(
    r"\b(?:the\s+)?(?:CIA|FBI|NSA|CISA)\s+(?:give|share|brief|get|say|do|go|have)\b",
    re.I,
)
_NO_PROMPTS = re.compile(
    r"(?im)^[ \t>*_`-]*No AI prompts identified in this episode\.?[ \t]*\n?"
)
_OTHER_BUSINESS = re.compile(
    r"\bthe\s+line\s+drive\b|thelinedrive\.com|https?://(?:www\.)?linedrive\.com\S*|\blinedrive\.com\b",
    re.I,
)
_URL = re.compile(r"https?://[^\s<>)\]\"']+")
_HASHTAG_ONLY = re.compile(r"(?:#[^\W_]\w*[ \t]*)+")
_NEWS_HOSTS = frozenset({
    "washingtonpost.com", "foxnews.com", "techspot.com", "aa.com.tr", "scmp.com",
    "nytimes.com", "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "cnn.com",
    "theguardian.com", "wsj.com", "bloomberg.com", "telegraph.co.uk", "ndtv.com",
    "gizmodo.com", "foreignaffairs.com", "theverge.com", "arstechnica.com",
    "techcrunch.com", "wired.com", "anadoluajansi.com",
})
_HOME_PATHS = frozenset({"", "en", "en-us", "en-gb", "index.html", "index.htm", "home", "news"})
_PADS = ("This Week", "Right Now", "for Viewers", "in Detail", "in Plain Words")


def _words(text: str) -> List[str]:
    return re.findall(r"[A-Za-z0-9]+", text or "")


def _title_case_phrase(phrase: str) -> str:
    out = []
    for raw in _words(phrase)[:8]:
        low = raw.lower()
        if low in _ACRONYMS or (raw.isupper() and len(raw) <= 5):
            out.append(raw.upper() if low in _ACRONYMS else raw)
        else:
            out.append(raw[:1].upper() + raw[1:].lower())
    return " ".join(out)


def _fit_title(text: str) -> str:
    """Land a suggestion in the 55-65 character band when a short pad can do it."""
    text = " ".join((text or "").split())
    if len(text) > TITLE_TARGET_MAX:
        words = text.split()
        while len(" ".join(words)) > TITLE_TARGET_MAX and len(words) > 3:
            words.pop()
        text = " ".join(words)
        if len(text) > TITLE_TARGET_MAX:
            cut = text[:TITLE_TARGET_MAX].rsplit(" ", 1)[0]
            text = cut or text[:TITLE_TARGET_MAX]
    for pad in _PADS:
        if len(text) >= TITLE_TARGET_MIN:
            break
        nxt = f"{text} {pad}"
        if len(nxt) <= TITLE_TARGET_MAX:
            text = nxt
    return text


def _intel_is_shorthand(text: str, script: str = "") -> bool:
    """'Intel' standing in for intelligence, not the chip company."""
    if not text or not _INTEL_WORD.search(text):
        return False
    if _INTEL_COMPANY.search(text) or _INTEL_COMPANY.search(script or ""):
        return False
    if re.search(r"\bintelligence\b", script or "", re.I):
        return True
    return bool(re.search(r"\b(?:CIA|FBI|NSA|China|classified|secret)\b", text, re.I))


def _named(text: str) -> List[str]:
    return [name for name in _COMPANIES if re.search(r"\b" + re.escape(name) + r"\b", text or "")]


def partial_company_list(title: str, script: str = "") -> bool:
    """A title that lists some of the companies when the story names more than three."""
    in_script = _named(script)
    in_title = _named(title)
    if len(in_script) <= 3 or not in_title or len(in_title) >= len(in_script):
        return False
    return _CATEGORY_NOUN.search(title or "") is None


def title_search_flags(title: str, script: str = "", phrase: str = "") -> List[str]:
    """Problems to show beside a title. Does not rewrite the title."""
    title = " ".join((title or "").split())
    if not title:
        return []
    flags: List[str] = []
    n = len(title)
    if n < TITLE_TARGET_MIN or n > TITLE_TARGET_MAX:
        extra = " Never over 70." if n > TITLE_HARD_MAX else ""
        flags.append(
            f"{n} characters; a news title is {TITLE_TARGET_MIN} to {TITLE_TARGET_MAX} "
            f"characters, with the subject in the first 40.{extra}"
        )
    if _intel_is_shorthand(title, script):
        flags.append('says "Intel" where the story says intelligence. Use the word people search.')
    if partial_company_list(title, script):
        flags.append(
            "names some of the companies and leaves the others out. Use the category noun "
            '("AI labs" or "AI companies") when the story names more than three.'
        )
    if phrase:
        words = [w.lower() for w in _words(phrase) if w.lower() not in _STOP]
        head = title[:40].lower()
        if words and not any(w in head for w in words):
            flags.append(f'the subject "{phrase}" is not in the first 40 characters.')
    return flags


def suggested_titles(phrase: str, script: str = "") -> List[str]:
    """Three title options. The caller does not write these over the chosen title."""
    display = _title_case_phrase(phrase)
    if not display:
        return []
    if _intel_is_shorthand(display, script):
        display = _INTEL_WORD.sub("Intelligence", display)
    if partial_company_list(display, script):
        display = "AI Labs"
    raw = (
        f"{display}: Who Wins, Who Pays, and Why",
        f"{display}: The Part Nobody Checked",
        f"What {display} Changes, and Who Pays",
    )
    out: List[str] = []
    seen = set()
    for item in raw:
        title = _fit_title(item)
        key = title.casefold()
        if title and key not in seen:
            seen.add(key)
            out.append(title)
    return out[:3]


def sentence_problems(line: str) -> List[str]:
    """Light checks for the description's first line. Not a full grammar parser."""
    text = " ".join((line or "").split())
    if not text:
        return ["is empty"]
    problems: List[str] = []
    if text[0] in "`\"'“‘#>":
        problems.append("starts with a code fence, quote mark, or symbol")
    if len(text) > 150:
        problems.append(f"is {len(text)} characters; it must be one sentence under 150")
    body = re.sub(r"\b(?:Mr|Mrs|Ms|Dr|U\.S|U\.K|Inc|vs)\.", lambda m: m.group(0).replace(".", ""), text)
    terminals = re.findall(r"[.!?]", body)
    if len(terminals) != 1 or text[-1] not in ".!?":
        problems.append("must be one grammatical sentence")
    if _SINGULAR_BARE.search(text):
        problems.append(
            "the subject and the verb do not agree (for example \"CIA give\" should be "
            "\"The CIA is giving\" or \"CIA gives\")"
        )
    return problems


def strip_leading_fence(text: str) -> Tuple[str, bool]:
    """Remove a code fence that would become the description's first line."""
    if not text:
        return text, False
    match = re.match(r"^(\s*)```[^\n]*\n", text)
    if not match:
        return text, False
    rest = text[match.end():]
    rest = re.sub(r"\n```[ \t]*$", "", rest, count=1)
    return match.group(1) + rest, True


def drop_no_prompts_line(text: str) -> Tuple[str, int]:
    """Remove the public 'no prompts' boilerplate. Real prompts stay."""
    new, count = _NO_PROMPTS.subn("", text or "")
    return (text or "", 0) if count == 0 else (new, count)


_PLACEHOLDER_LINK = re.compile(r"(?:watch\?v=EXAMPLE|list=PLEXAMPLE)", re.IGNORECASE)


def drop_placeholder_links(text: str) -> Tuple[str, int]:
    """Take out every line that carries one of the series file's stand-in links (the example best video and the
    example playlist of channel_series.json: they open nothing). The creator, 2026-12-24: "please automatically
    take these out of the generated youtube details". The other lines of a Watch Next block stay."""
    lines = (text or "").split("\n")
    kept = [line for line in lines if not _PLACEHOLDER_LINK.search(line)]
    return ("\n".join(kept), len(lines) - len(kept)) if len(kept) != len(lines) else (text or "", 0)


def strip_other_business(text: str) -> Tuple[str, int]:
    """Take The Line Drive and linedrive links out of AI with Roz copy."""
    new, count = _OTHER_BUSINESS.subn("", text or "")
    if count == 0:
        return text or "", 0
    new = re.sub(r"[ \t]{2,}", " ", new)
    new = re.sub(r"\n{3,}", "\n\n", new)
    return new, count


def _hashtag_line_tags(line: str) -> Optional[List[str]]:
    stripped = re.sub(r"^[*_`]+|[*_`]+$", "", (line or "").strip()).strip()
    if not stripped or not re.fullmatch(_HASHTAG_ONLY, stripped):
        return None
    tags = re.findall(r"#([^\W_]\w*)", stripped)
    return tags or None


def _hashtag_parts(tag: str) -> List[str]:
    return re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", tag or "")


def lead_hashtag_problem(tag: str, phrase: str) -> str:
    """The lead hashtag should be a phrase people type, not a mashed string."""
    if not tag:
        return ""
    parts = _hashtag_parts(tag)
    if (len(parts) >= 4) or (len(parts) >= 3 and len(tag) >= 18) or (len(parts) <= 1 and len(tag) >= 16):
        return f"#{tag} is an invented one-word string. Lead with a phrase people search, such as #CIABriefing."
    phrase_words = [w.lower() for w in _words(phrase) if w.lower() not in _STOP and len(w) > 2]
    part_cf = {p.lower() for p in parts}
    if phrase_words and not any(
        w in part_cf or any(w.startswith(p) or p.startswith(w) for p in part_cf) for w in phrase_words
    ):
        return f"#{tag} does not match the main phrase. Put that phrase in the lead hashtag."
    return ""


def phrase_to_hashtag(phrase: str) -> str:
    parts: List[str] = []
    for raw in _words(phrase):
        low = raw.lower()
        if low in _STOP:
            continue
        if low in _ACRONYMS or (raw.isupper() and len(raw) <= 5):
            parts.append(raw.upper() if low in _ACRONYMS else raw)
        else:
            parts.append(raw[:1].upper() + raw[1:].lower())
        if len(parts) == 3:
            break
    return "#" + "".join(parts) if parts else ""


def normalize_hashtags(description: str, phrase: str = "") -> Dict[str, Any]:
    """Collapse a repeated hashtag block and keep exactly three when there are some.

    Unique count is taken after the repeat is removed and before the trim, so a
    rejection still names the count the model wrote.
    """
    description = description or ""
    lines = description.split("\n")
    parsed: List[Tuple[int, List[str]]] = []
    for index, line in enumerate(lines):
        tags = _hashtag_line_tags(line)
        if tags:
            parsed.append((index, tags))
    drop = set()
    seen_blocks = set()
    repeated = 0
    for index, tags in parsed:
        key = tuple(tag.casefold() for tag in tags)
        if key in seen_blocks:
            drop.add(index)
            repeated += 1
        else:
            seen_blocks.add(key)
    ordered: List[str] = []
    seen_tags = set()
    for index, tags in parsed:
        if index in drop:
            continue
        for tag in tags:
            if tag.casefold() in seen_tags:
                continue
            seen_tags.add(tag.casefold())
            ordered.append(tag)
    unique = len(ordered)
    lead_problem = lead_hashtag_problem(ordered[0], phrase) if ordered else ""
    desired = list(ordered)
    if desired and lead_problem:
        replacement = phrase_to_hashtag(phrase)
        if replacement and replacement[1:].casefold() != desired[0].casefold():
            desired[0] = replacement[1:]
    if len(desired) > HASHTAGS_EXACT:
        desired = desired[:HASHTAGS_EXACT]
    notes: List[str] = []
    if repeated:
        notes.append(f"removed {repeated} repeated hashtag block(s)")
    if len(desired) == HASHTAGS_EXACT and unique > HASHTAGS_REJECT_OVER:
        notes.append(f"rejected {unique} unique hashtags and kept {HASHTAGS_EXACT}")
    elif len(desired) == HASHTAGS_EXACT and unique > HASHTAGS_EXACT:
        notes.append(f"kept exactly {HASHTAGS_EXACT} hashtags")
    if lead_problem and desired and ordered and desired[0].casefold() != ordered[0].casefold():
        notes.append("put a searched phrase in the lead hashtag")
    new_lines = [line for index, line in enumerate(lines) if index not in drop]
    if desired and (drop or desired != ordered[: len(desired)] or unique != len(desired)):
        replaced = False
        rebuilt: List[str] = []
        for line in new_lines:
            if not replaced and _hashtag_line_tags(line):
                rebuilt.append(" ".join("#" + tag for tag in desired))
                replaced = True
                continue
            if replaced and _hashtag_line_tags(line):
                continue
            rebuilt.append(line)
        if not replaced:
            rebuilt.append(" ".join("#" + tag for tag in desired))
        new_lines = rebuilt
    new_text = "\n".join(new_lines)
    return {
        "text": description if new_text == description else new_text,
        "notes": notes,
        "unique": unique,
        "repeated": repeated,
        "lead_problem": lead_problem,
        "changed": new_text != description,
    }


def _host(url: str) -> str:
    host = urllib.parse.urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _clean_url(url: str) -> str:
    return (url or "").rstrip(".,);")


def is_publisher_home(url: str) -> bool:
    """A bare publisher front page, not an article path."""
    path = urllib.parse.urlparse(_clean_url(url)).path.strip("/")
    return path.lower() in _HOME_PATHS


def _news_host(url: str) -> bool:
    host = _host(url)
    return host in _NEWS_HOSTS or any(host.endswith("." + name) for name in _NEWS_HOSTS)


def _section_body_loose(text: str, name: str) -> str:
    match = re.search(
        r"(?is)^##[^\n]*\b" + re.escape(name) + r"\b[^\n]*\n(.*?)(?=^##[ \t]|\Z)",
        text or "",
        re.M,
    )
    return match.group(1) if match else ""


def source_urls(text: str) -> List[str]:
    """Article-source URLs: news hosts anywhere, plus every URL under SOURCES."""
    found: List[str] = []
    seen = set()

    def add(url: str) -> None:
        url = _clean_url(url)
        if not url or url in seen:
            return
        if not url.lower().startswith(("http://", "https://")):
            return
        seen.add(url)
        found.append(url)

    for url in _URL.findall(text or ""):
        if _news_host(url):
            add(url)
    for url in _URL.findall(_section_body_loose(text, "SOURCES")):
        add(url)
    return found


def source_link_findings(text: str, fetch: Optional[Callable[[str], Any]] = None) -> List[Dict[str, str]]:
    """Home pages are always flagged. HTTP status runs only when fetch is passed.

    fetch is a callable returning a status code, or None to skip the network.
    Tests pass a stand-in. Set YOUTUBE_DETAILS_SKIP_LINK_CHECK to skip in production.
    """
    findings: List[Dict[str, str]] = []
    for url in source_urls(text):
        if is_publisher_home(url):
            findings.append({
                "level": "error",
                "field": "Sources",
                "message": f"{url} is a publisher home page, not the article.",
            })
            continue
        if fetch is None:
            continue
        try:
            status = int(fetch(url))
        except Exception:
            findings.append({
                "level": "error",
                "field": "Sources",
                "message": f"{url} could not be checked for HTTP 200.",
            })
            continue
        if status != 200:
            findings.append({
                "level": "error",
                "field": "Sources",
                "message": f"{url} returned HTTP {status}, not 200.",
            })
    return findings


def fetch_http_status(url: str, timeout: float = 8.0) -> int:
    """Final HTTP status for one public article URL. Does not return the body."""
    if os.environ.get("YOUTUBE_DETAILS_SKIP_LINK_CHECK", "").strip().lower() in {"1", "true", "yes", "skip"}:
        return 200
    if not (url or "").lower().startswith(("http://", "https://")):
        return 0
    headers = {"User-Agent": "AI-with-Roz-source-check"}
    for method in ("HEAD", "GET"):
        request = urllib.request.Request(url, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                if method == "GET":
                    response.read(1)
                return int(getattr(response, "status", 0) or 0)
        except urllib.error.HTTPError as exc:
            if method == "HEAD" and exc.code in (403, 405, 501):
                continue
            return int(exc.code)
        except Exception:
            if method == "HEAD":
                continue
            return 0
    return 0


def _has_section(text: str, label: str) -> bool:
    return _section_body_loose(text, label) != "" or bool(
        re.search(r"(?im)^##[^\n]*\b" + re.escape(label) + r"\b", text or "")
    )


def publish_extra_findings(text: str) -> List[Dict[str, str]]:
    """Pinned comment, Short idea, and the post-publish checklist."""
    findings: List[Dict[str, str]] = []
    pinned = _section_body_loose(text, "PINNED COMMENT").strip()
    if not pinned:
        findings.append({
            "level": "warn", "field": "Pinned comment",
            "message": "No pinned-comment suggestion. Add one that ends with a question.",
        })
    elif not re.search(r"\?\s*$", pinned):
        findings.append({
            "level": "warn", "field": "Pinned comment",
            "message": "The pinned comment must end with a question.",
        })
    else:
        findings.append({"level": "ok", "field": "Pinned comment", "message": "ends with a question."})

    short = _section_body_loose(text, "SHORT IDEA").strip()
    short_low = short.lower()
    if not short:
        findings.append({
            "level": "warn", "field": "Short",
            "message": "No Short idea. Add a 45 to 60 second Short that ends on the long video link.",
        })
    elif "45" not in short_low or "60" not in short_low or "long video" not in short_low:
        findings.append({
            "level": "warn", "field": "Short",
            "message": "The Short idea must be 45 to 60 seconds and end with the long video link.",
        })
    else:
        findings.append({"level": "ok", "field": "Short", "message": "45 to 60 seconds, ending on the long video."})

    checklist = _section_body_loose(text, "POST-PUBLISH").strip().lower()
    needed = (
        ("caption", "captions"),
        ("category", "category"),
        ("playlist", "a playlist"),
        ("48", "a re-search at 48 hours"),
        ("7 day", "a re-search at 7 days"),
    )
    if not checklist:
        findings.append({
            "level": "warn", "field": "Post-publish",
            "message": "No post-publish checklist. Include captions, category, playlist, and a re-search at 48 hours and at 7 days.",
        })
    else:
        missing = [label for token, label in needed if token not in checklist]
        if missing:
            findings.append({
                "level": "warn", "field": "Post-publish",
                "message": "The checklist is missing " + ", ".join(missing) + ".",
            })
        else:
            findings.append({
                "level": "ok", "field": "Post-publish",
                "message": "captions, category, playlist, and re-search at 48 hours and 7 days.",
            })
    return findings


def ensure_publish_extras(text: str, phrase: str = "", title: str = "") -> Tuple[str, List[str]]:
    """Add the three extra outputs when the model left them out. A second call changes nothing."""
    text = text or ""
    subject = " ".join((phrase or title or "this story").split())
    notes: List[str] = []
    blocks: List[str] = []
    if not _has_section(text, "PINNED COMMENT"):
        blocks.append(
            "## 📌 PINNED COMMENT\n"
            f"The short version of {subject} is in the video, and the sources are in the description. "
            f"What should change about {subject}?"
        )
        notes.append("added a pinned-comment suggestion that ends with a question")
    if not _has_section(text, "SHORT IDEA"):
        blocks.append(
            "## 📱 SHORT IDEA\n"
            f"A 45 to 60 second Short. Open on {subject}, then end with the long video link."
        )
        notes.append("added a 45 to 60 second Short idea that ends with the long video link")
    if not _has_section(text, "POST-PUBLISH"):
        blocks.append(
            "## ✅ POST-PUBLISH CHECKLIST\n"
            "- [ ] Captions: upload the script as an English caption file\n"
            "- [ ] Category: News & Politics for a news video, or the category chosen above\n"
            "- [ ] Playlist: add the video to a playlist\n"
            "- [ ] Re-search the main phrase on YouTube at 48 hours. If the video is not in the top 10, adjust the title or the description.\n"
            "- [ ] Re-search the main phrase on YouTube at 7 days. If the video is not in the top 10, adjust the title or the description."
        )
        notes.append("added a post-publish checklist (captions, category, playlist, re-search at 48 hours and 7 days)")
    if not blocks:
        return text, []
    addition = "\n\n".join(blocks)
    return text.rstrip() + "\n\n" + addition + "\n", notes
