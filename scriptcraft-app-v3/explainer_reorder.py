"""↥ Move a run of scenes to the very start of a video (user, 2026-12-24: "move scenes 13, 14, and 15 at the
very beginning with the intro right after that. Then after the intro the current scene 001 will start ...
Renumber the scenes up scene 16 after the move").

A scene plays over its own stretch of the narration, so the move is a move of the SOUND: the stretch the scenes
speak is cut out at the silence before its first word and the silence after its last, and put in front. Their
word times, sections, plan entries and everything kept under a scene's id move with it; the scenes are numbered
again in playing order (the scenes after the moved run keep their ids). Nothing is read again, nothing is paid for.
One ↶ Undo step (the narration from before is kept, as for a script change).
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path
from typing import Optional

import explainer_reread as rr

OPEN_LEAD = 0.15                # seconds of quiet before the video's first word (a long pause in front of the moved scenes is not kept)
SKIP_KEYS = ("versions", "script_edits")        # (history: its words stay as they were written)
_PAIR_RE = re.compile(r"^(s\d+[a-z]*)>(s\d+[a-z]*)$")


class MoveError(ValueError):
    """The scenes cannot be moved as asked (the message is for the user)."""


def _rows(compiled: dict) -> list:
    return [m for m in (compiled or {}).get("slides") or []
            if m.get("kind") not in ("intro", "end", "video", "credibility") and not m.get("insert") and not m.get("new_slide")]


def id_map(ids: list, i0: int, i1: int) -> dict:
    """{old id: new id} when ids[i0..i1] go to the front: the scenes up to i1 share the ids they had, in the new order."""
    order = ids[i0:i1 + 1] + ids[:i0]
    return {old: ids[k] for k, old in enumerate(order) if old != ids[k]}


def rename_ids(obj, mapping: dict):
    """`obj` with every scene id (a key, a value, or the two sides of 'a>b') changed by `mapping`, all at once."""
    def one(s):
        if s in mapping:
            return mapping[s]
        m = _PAIR_RE.match(s)
        if m and (m.group(1) in mapping or m.group(2) in mapping):
            return f"{mapping.get(m.group(1), m.group(1))}>{mapping.get(m.group(2), m.group(2))}"
        return s
    if isinstance(obj, dict):
        return {(one(k) if isinstance(k, str) else k): rename_ids(v, mapping) for k, v in obj.items()}
    if isinstance(obj, list):
        return [rename_ids(v, mapping) for v in obj]
    if isinstance(obj, str):
        return one(obj)
    return obj


def retag_id(raw: str, new: str) -> str:
    """A section's markup with its id set to `new` (its opening tag only)."""
    m = rr._OPEN_TAG_RE.search(raw or "")
    if not m:
        return raw
    tag = re.sub(r'\bid="[^"]*"', f'id="{new}"', m.group(0), count=1)
    return raw[:m.start()] + tag + raw[m.end():]


def _first_word(words: list, t: float) -> int:
    return next((k for k, w in enumerate(words) if float(w["start"]) >= t - 0.03), len(words))


def _cut_at(narration: Path, words: list, k: int) -> float:
    """Where to cut before word k: the middle of the real silence between it and the word before."""
    before, first = float(words[k - 1]["end"]), float(words[k]["start"])
    q0, q1 = rr.quiet_span(narration, max(0.0, before - 0.12), first + 0.08)
    mid = (q0 + q1) / 2 if q1 - q0 >= 0.04 else (before + first) / 2
    return round(min(max(mid, before - 0.1), first + 0.05), 3)


def plan_move(project, first: str, last: str, compiled: Optional[dict] = None) -> dict:
    """What moving the scenes first..last to the very start means: {first, last, ids, map, w0, w1, a, b, text}."""
    compiled = compiled or project.compile()
    ids = [str(m.get("id")) for m in _rows(compiled)]
    if first not in ids or last not in ids:
        raise MoveError("Those are not narration scenes of this version.")
    i0, i1 = ids.index(first), ids.index(last)
    if i1 < i0:
        raise MoveError("The last scene to move comes before the first.")
    if i0 == 0:
        raise MoveError("Those scenes already open the video.")
    if i1 + 1 >= len(ids):
        raise MoveError("The scenes to move run to the end of the video.")
    if (project.data.get("host") or {}).get("parts"):
        raise MoveError("This video has presenter clips timed to the narration: they would no longer match her words.")
    words = json.loads(project.read("words.json") or "[]")
    w0 = _first_word(words, rr.scene_window(project, compiled, first)[0])
    w1 = _first_word(words, rr.scene_window(project, compiled, ids[i1 + 1])[0])
    if not (0 < w0 < w1 < len(words)):
        raise MoveError("The words of those scenes were not found in the narration.")
    wav = project.dir / "narration.wav"
    a = _cut_at(wav, words, w0)
    return {"first": first, "last": last, "ids": ids, "i0": i0, "i1": i1, "map": id_map(ids, i0, i1), "w0": w0, "w1": w1,
            "a": a, "lead": round(max(a, float(words[w0]["start"]) - OPEN_LEAD), 3), "b": _cut_at(wav, words, w1),
            "text": " ".join(str(w.get("text") or "") for w in words[w0:w1])}


def rotate_sound(narration: Path, a: float, b: float, out_wav: Path, lead: Optional[float] = None) -> None:
    """The narration with lead..b put in front of 0..a (48 kHz stereo; soft edges at the joins, so no click).
    `lead` (a..b's own start, at or after a) leaves out the rest of the pause that was in front of the moved words."""
    a0, a = a, max(a, float(lead if lead is not None else a))
    f = rr.EDGE_FADE
    fmt = "aresample=48000,aformat=channel_layouts=stereo"
    graph = (f"[0:a]atrim=start={a:.4f}:end={b:.4f},asetpts=PTS-STARTPTS,afade=t=in:d={f:.4f},afade=t=out:st={max(0.0, b - a - f):.4f}:d={f:.4f},{fmt}[x];"
             f"[0:a]atrim=end={a0:.4f},asetpts=PTS-STARTPTS,afade=t=in:d={f:.4f},afade=t=out:st={max(0.0, a0 - f):.4f}:d={f:.4f},{fmt}[y];"
             f"[0:a]atrim=start={b:.4f},asetpts=PTS-STARTPTS,afade=t=in:d={f:.4f},{fmt}[z];"
             f"[x][y][z]concat=n=3:v=0:a=1[out]")
    subprocess.run(["ffmpeg", "-y", "-nostats", "-hide_banner", "-loglevel", "error", "-i", str(narration),
                    "-filter_complex", graph, "-map", "[out]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)],
                   check=True, capture_output=True, timeout=900)


def moved_words(words: list, w0: int, w1: int, a: float, b: float, lead: Optional[float] = None) -> list:
    """The word times after lead..b (words w0..w1) went to the front of 0..a."""
    lead = max(a, float(lead if lead is not None else a))
    def at(w, d):
        return {**w, "start": round(max(0.0, float(w["start"]) + d), 3), "end": round(max(0.0, float(w["end"]) + d), 3)}
    return [at(w, -lead) for w in words[w0:w1]] + [at(w, b - lead) for w in words[:w0]] + [at(w, a - lead) for w in words[w1:]]


def moved_text(spoken: str, words: list, w0: int, w1: int) -> str:
    """The read text with the words w0..w1 in front; the text as it was when they are not found in it."""
    pos, starts = 0, []
    for w in words[:w1 + 1]:
        k = spoken.find(str(w.get("text") or ""), pos)
        if k < 0:
            return spoken
        starts.append(k)
        pos = k + len(str(w.get("text") or ""))
    c0, c1 = starts[w0], starts[w1]
    return (spoken[c0:c1].strip() + " " + spoken[:c0].strip() + " " + spoken[c1:].strip()).strip() + ("\n" if spoken.endswith("\n") else "")


def apply(project, plan: dict, *, new_wav: Path, new_m4a: Path, intro_after_them: bool = True) -> dict:
    """Put the move in the project (`plan` is plan_move()'s; the two files are the rotated narration)."""
    import hashlib
    xv = rr._xv()
    mapping, i0, i1, ids = plan["map"], plan["i0"], plan["i1"], plan["ids"]
    src_of = lambda raw: hashlib.sha1(raw.strip().encode("utf-8")).hexdigest()[:16]      # noqa: E731
    with project.lock:
        try:
            rr.pin_subscribe(project, project.compile())
        except Exception:  # noqa: BLE001
            pass
        words = json.loads(project.read("words.json") or "[]")
        rev = int(project.data.get("narration_rev") or 0)
        rr.keep_copy(project, rev)                       # the narration from before, for ↶ Undo
        rr._set_files_rev(project, rev)
        for later in (project.dir / "narration_edits").glob("r[0-9][0-9][0-9]"):
            if int(later.name[1:]) > rev:
                import shutil
                shutil.rmtree(later, ignore_errors=True)

        new_words = moved_words(words, plan["w0"], plan["w1"], plan["a"], plan["b"], plan.get("lead"))
        cut = round(max(0.0, float(plan.get("lead") or plan["a"]) - float(plan["a"])), 3)      # (the pause left out)
        Path(new_wav).replace(project.dir / "narration.wav")
        Path(new_m4a).replace(project.dir / "narration.m4a")
        project.write("words.json", json.dumps(new_words))
        spoken = project.read("spoken.txt")
        if spoken:
            project.write("spoken.txt", moved_text(spoken, words, plan["w0"], plan["w1"]))

        # the sections: the moved ones first, every one under its new number
        sections = xv.split_sections(project.composition())
        by = {s["id"]: s for s in sections}
        moved, head = ids[i0:i1 + 1], ids[:i0]
        was_src = {s["id"]: src_of(s["raw"]) for s in sections}
        front = [by[i] for i in moved + head if i in by]
        taken = {s["id"] for s in front}
        first_at = min((k for k, s in enumerate(sections) if s["id"] in taken), default=0)
        rest = [s for s in sections if s["id"] not in taken]
        out = rest[:first_at] + front + rest[first_at:]
        new_src = {}
        for k, s in enumerate(out):
            old = s["id"]
            if old in mapping:
                raw = retag_id(s["raw"], mapping[old])
                out[k] = {**s, "id": mapping[old], "raw": raw, "attrs": {**(s.get("attrs") or {}), "id": mapping[old]}}
                new_src[mapping[old]] = (was_src[old], src_of(raw))

        # everything kept under a scene's id follows its scene
        for key in list(project.data):
            if key not in SKIP_KEYS:
                project.data[key] = rename_ids(project.data[key], mapping)
        for sid, (was, now) in new_src.items():          # (its 3D scene is still this section's scene)
            rec = (project.data.get("scenes3d") or {}).get(sid)
            if isinstance(rec, dict) and rec.get("src") == was:
                rec["src"] = now
        pl = rename_ids(project.plan(), mapping)
        rows = {str(e.get("id")): e for e in pl.get("slides") or []}
        order = [mapping.get(i, i) for i in moved + head]
        pl["slides"] = [rows[i] for i in order if i in rows] + [e for e in pl.get("slides") or [] if str(e.get("id")) not in set(order)]
        project.write("plan.json", json.dumps(pl, indent=1, ensure_ascii=False))

        if intro_after_them:                             # the intro clip plays right after the moved scenes
            books = dict(project.data.get("bookends") or {})
            books["intro"] = {**(books.get("intro") or {}), "after": mapping.get(plan["last"], plan["last"])}
            project.data["bookends"] = books
        timing = dict(project.data.get("timing") or {})
        timing.update(words=len(new_words), edits=int(timing.get("edits") or 0) + 1)
        project.data.update(timing=timing, narration_rev=rev + 1,
                            audio_seconds=round(float(project.data.get("audio_seconds") or 0) - cut, 3))
        log = list(project.data.get("script_edits") or [])
        log.append({"slide": mapping.get(plan["first"], plan["first"]), "was": "", "now": f"moved to the start: {plan['text'][:500]}",
                    "at": 0.0, "delta": -cut, "rev": rev + 1, "when": time.time()})
        project.data["script_edits"] = log[-rr.EDIT_LOG:]
        project._compiled = None
        note = f"Scenes {plan['first']} to {plan['last']} moved to the start; scenes numbered again up to {ids[i1]}"
        n = project.add_version(out, "script", note)     # (saves; one ↶ Undo step)
        rr.keep_copy(project, rev + 1)                   # the narration from now on, for ↷ Redo
        rr._set_files_rev(project, rev + 1)
        rr.prune(project)
    return {"version": n, "map": mapping, "a": plan["a"], "b": plan["b"]}


def move_to_front(project, first: str, last: str, status=None, intro_after_them: bool = True) -> dict:
    """Do the whole move: plan, rotate the sound, put it in the project."""
    import tempfile
    plan = plan_move(project, first, last)
    if status:
        status("audio", f"Moving {first} to {last} to the start of the narration…", 0.2)
    with tempfile.TemporaryDirectory(dir=str(project.dir)) as td:
        new_wav, new_m4a = Path(td) / "narration.new.wav", Path(td) / "narration.new.m4a"
        rotate_sound(project.dir / "narration.wav", plan["a"], plan["b"], new_wav, plan.get("lead"))
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(new_wav), "-c:a", "aac", "-b:a", "160k",
                        "-movflags", "+faststart", str(new_m4a)], check=True, capture_output=True, timeout=900)
        return {**apply(project, plan, new_wav=new_wav, new_m4a=new_m4a, intro_after_them=intro_after_them), "text": plan["text"]}
