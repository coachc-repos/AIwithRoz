"""✂️ One scene a shot: a drawn cartoon scene with several shots becomes several scenes, one shot each.

The user (2026-12-27): "we need to break up the cartoon scene into smaller scenes as I'm having to re-animate more
than once and it would be MUCH easier to do in smaller parts as some parts of the animations are fine and I don't
want to re-render those spots", then "also break up the cartoon scenes on the existing script".

A drawn cartoon scene is a <section> whose shots are <div class="toon-shot"> elements, each from its words to the
next shot's. The split puts every drawn shot in a section of its own, which starts on that shot's words; a lettered
card stays with the shot before it. Nothing is drawn or animated again: a shot keeps its drawing and its clip (they
are filed under the shot's own key; a drawing whose key came from the whole scene's words is kept for the part by
its brief, project.data["toon_pins"], until the brief, the people's looks or the take change). The first part
keeps the scene's id; the other parts take the next free ids (the page numbers scenes in the order they play, so
the numbers on screen stay in order). One version, one ↶ Undo step.

Only the standard library is imported at load.
"""
from __future__ import annotations

import copy
import html as _html
import json
import re
import time
from typing import Optional

PINS = "toon_pins"                  # project.data: {the shot's own key: the drawing it had when its scene was split}
PART = "data-part"                  # on the 2nd, 3rd ... part of a scene: the scene it was cut from (its cut counts as no scene change)
_ATTRS = r"""(?:"[^"]*"|'[^']*'|[^>"'])*"""
_OPEN_RE = re.compile(r"<section\b" + _ATTRS + ">", re.I)
_DIV_RE = re.compile(r"<(/?)div\b" + _ATTRS + ">", re.I)
_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
_CLASS_RE = re.compile(r"""(?<![\w-])class=(?:"([^"]*)"|'([^']*)')""", re.I)
AT_WORDS = 5                        # words of a new part's data-at, when its shot gave a time and no words
WINDOW_SLACK = 0.75                 # seconds a shot or its lettering may move at a split (a scene starts a little before its words)


def _attr(tag: str, name: str) -> Optional[str]:
    """The attribute's text as it is written (still escaped), or None."""
    m = re.search(r"(?<![\w-])" + re.escape(name) + r"""=(?:"([^"]*)"|'([^']*)')""", tag)
    return None if not m else m.group(1) if m.group(1) is not None else m.group(2)


def _set(tag: str, name: str, written: str) -> str:
    """`tag` with the attribute set to `written` (text that is escaped already)."""
    pat = re.compile(r"(?<![\w-])" + re.escape(name) + r"""=(?:"[^"]*"|'[^']*')""")
    if pat.search(tag):
        return pat.sub(lambda _m: f'{name}="{written}"', tag, count=1)
    return tag[:-1].rstrip() + f' {name}="{written}">'


def _is_shot(tag: str) -> bool:
    m = _CLASS_RE.search(tag)
    return bool(m) and "toon-shot" in (m.group(1) or m.group(2) or "").split()


def shots_in(inner: str) -> Optional[list]:
    """[{"a", "b", "tag", "card"}] for the shots of a section, in order: where each starts and ends in `inner`.
    None when the section holds anything but shots at its top level (it is then left as it is)."""
    inner = _COMMENT_RE.sub(lambda m: " " * len(m.group(0)), inner or "")       # (a note between shots is not a thing on screen)
    out, depth, start, tag0, last = [], 0, 0, "", 0
    for m in _DIV_RE.finditer(inner):
        if not m.group(1):
            if depth == 0:
                if inner[last:m.start()].strip() or not _is_shot(m.group(0)):
                    return None
                start, tag0 = m.start(), m.group(0)
            depth += 1
        else:
            depth -= 1
            if depth < 0:
                return None
            if depth == 0:
                kind = (_attr(tag0, "data-shot") or "wide").strip().lower()
                out.append({"a": start, "b": m.end(), "tag": tag0, "card": kind == "card"})
                last = m.end()
    if depth != 0 or inner[last:].strip():
        return None
    return out


_PLUS_AT_RE = re.compile(r"""(?<![\w-])(data-(?:out-)?at)=(["'])\+([\d.]+)\2""")
_CAM_RE = re.compile(r"""(?<![\w-])(data-cam)=("[^"]*"|'[^']*')""")


def shift_seconds(html: str, by: float) -> str:
    """Times written as seconds from the scene's start ("+2.0"), for a scene that starts `by` seconds later."""
    def less(n: str) -> str:
        return "+" + f"{max(0.0, float(n) - by):.2f}".rstrip("0").rstrip(".")
    html = _PLUS_AT_RE.sub(lambda m: f"{m.group(1)}={m.group(2)}{less(m.group(3))}{m.group(2)}", html)
    return _CAM_RE.sub(lambda m: m.group(1) + "=" + re.sub(r"(^[\"']|;)(\s*)\+([\d.]+)(?=\s*:)",
                                                         lambda k: k.group(1) + k.group(2) + less(k.group(3)), m.group(2)), html)


def groups_of(shots: list) -> list:
    """The shots as parts: every drawn shot starts a part; a lettered card stays with the shot before it (cards
    in front of the first drawn shot stay with it)."""
    parts: list = []
    for k, s in enumerate(shots):
        if s["card"] and parts:
            parts[-1].append(k)
        elif s["card"]:
            parts.append([k])
        elif parts and all(shots[j]["card"] for j in parts[-1]):
            parts[-1].append(k)             # (the cards in front of the first drawn shot)
        else:
            parts.append([k])
    return parts


def _words_from(project, compiled: dict, t: float) -> tuple:
    """(the narration's words from about the second `t` of the video on, for a part's data-at; the second the part
    then starts)."""
    import explainer_video as xv
    n = float(t) - xv.narr_lag(compiled.get("clock"), float(t))
    words = xv.load_words(project)
    # (a scene starts LEAD seconds before its first word: the word whose scene would start nearest to this moment)
    k = min(range(len(words)), key=lambda i: abs(float(words[i].get("start") or 0) - xv.LEAD - n), default=0)
    words = words[k:]
    start = float(words[0].get("start") or 0) - xv.LEAD + (float(t) - n) if words else float(t)
    return " ".join(str(w.get("text") or "").strip() for w in words[:AT_WORDS]).strip(), start


def _ids_in(obj, found: set) -> None:
    """Every scene id kept in `obj`: a key or a value that is an id by itself, 'id:n' or 'a>b'."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            _ids_in(k, found)
            _ids_in(v, found)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _ids_in(v, found)
    elif isinstance(obj, str) and len(obj) < 40:
        for piece in re.split(r"[:>]", obj):
            m = re.fullmatch(r"s(\d{1,4})[a-z]*", piece.strip())
            if m:
                found.add(int(m.group(1)))


def _next_ids(project, sections: list, count: int) -> list:
    """`count` scene ids that nothing in the video uses: after the highest s-number among the scenes, the plan
    and everything the project keeps under a scene's id (a deleted or hidden scene's id is not used again)."""
    found: set = set()
    _ids_in([s.get("id") for s in sections], found)
    try:
        _ids_in({k: v for k, v in project.data.items() if k not in ("versions", "script_edits", "usage")}, found)
        _ids_in(project.plan(), found)
    except Exception:  # noqa: BLE001
        pass
    top = max(found or {0})
    return [f"s{top + 1 + k:02d}" for k in range(count)]


def plan_split(project, compiled: Optional[dict] = None, slides: Optional[list] = None) -> dict:
    """What a split would do, with nothing changed:
    {"parts": {scene id: [{"at", "start", "shots": [index in the scene], "keys": [...]}]}, "skipped": {scene id: why}}.
    `slides`: only these scenes."""
    import explainer_toondraw as td
    import explainer_video as xv
    compiled = compiled or project.compile()
    only = {str(x) for x in (slides or [])}
    deleted = set(xv.deleted_slides_of(project.data))
    recs: dict = {}
    for r in compiled.get("toon_shots") or []:
        recs.setdefault(str(r.get("slide")), []).append(r)
    t0_of = {w["key"]: float(w["t0"]) for w in td.shot_windows(compiled)}
    parts, skipped = {}, {}
    for sec in xv.split_sections(project.composition()):
        sid = sec["id"]
        if (only and sid not in only) or "toon-shot" not in sec["inner"]:
            continue
        if sid in deleted:                  # (a scene that is out of the video stays one scene, so putting it back is one press)
            if only:
                skipped[sid] = "it is deleted from the video"
            continue
        shots = shots_in(sec["inner"])
        if shots is None:
            skipped[sid] = "it holds more than its shots, so it is left as one scene"
            continue
        mine = recs.get(sid) or []
        if len(mine) != len(shots):
            skipped[sid] = "its shots could not be matched to the video as it plays now"
            continue
        groups = groups_of(shots)
        if len(groups) < 2:
            if only:
                skipped[sid] = "it has one shot already"
            continue
        rows, why = [], ""
        for g, idx in enumerate(groups):
            first, start = shots[idx[0]], None
            at = _attr(_OPEN_RE.search(sec["raw"]).group(0), "data-at") if g == 0 else _attr(first["tag"], "data-at")
            if g and (not at or at.strip().lower() == "start" or at.strip().startswith("+")):
                key = mine[idx[0]].get("key")
                words, start = _words_from(project, compiled, t0_of[key]) if key in t0_of else ("", None)
                at = _html.escape(words, quote=True)
            if not (at or "").strip():
                why = f"shot {idx[0] + 1} has no words to start on"
                break
            rows.append({"at": at, "start": start, "shots": idx, "keys": [mine[j].get("key") for j in idx if mine[j].get("key")]})
        if why:
            skipped[sid] = why
        else:
            parts[sid] = rows
    return {"parts": parts, "skipped": skipped}


def _letter_times(compiled: dict, ids: list) -> list:
    """The time of everything that comes on in these scenes, in the order it is written (the shots and their lettering)."""
    out = []
    for sid in ids:
        m = re.search(r'<section\b[^>]*\bid="' + re.escape(sid) + r'"' + _ATTRS + r">(.*?)</section>", compiled.get("html") or "", re.S)
        out += [float(x) for x in re.findall(r'(?<![\w-])data-t(?:out)?="([\d.]+)"', m.group(1))] if m else []
    return out


def _entrances(compiled: dict, skip: set) -> list:
    """[(scene, transition)] as the video plays them, without the parts (their cut is new)."""
    return [(str(m.get("id")), str(m.get("fx") or "")) for m in compiled.get("slides") or [] if str(m.get("id")) not in skip]


def _try(project, compiled: dict, parts: dict, keep: bool) -> dict:
    """Write and compile the video with these scenes split. {"n", "made", "moved"} when it plays the same shots at
    the same times (`keep`: and leave it in the project, not saved yet); {"why"} when not. Without `keep`, and
    whenever it fails, the project is as it was: its data, its plan and every version file."""
    import explainer_reread as rr
    import explainer_toondraw as td
    import explainer_video as xv
    sections = xv.split_sections(project.composition())
    was = {w["key"]: (float(w["t0"]), float(w["t1"])) for w in td.shot_windows(compiled)}
    metas = {str(m.get("id")): m for m in compiled.get("slides") or []}
    recs: dict = {}
    for r in compiled.get("toon_shots") or []:
        recs.setdefault(str(r.get("slide")), []).append(r)
    cast = td.cast_of(project)
    new_ids = iter(_next_ids(project, sections, sum(len(rows) - 1 for rows in parts.values())))
    out, made, pins = [], {}, {}
    for sec in sections:
        rows = parts.get(sec["id"])
        if not rows:
            out.append(sec)
            continue
        shots, mine, meta = shots_in(sec["inner"]), recs[sec["id"]], metas.get(sec["id"]) or {}
        open_tag = _OPEN_RE.search(sec["raw"]).group(0)
        for name, val in (("data-kind", meta.get("kind")), ("data-section", meta.get("section_key"))):
            if val and not _attr(open_tag, name):       # (a scene that took these from its plan row says them itself now)
                open_tag = _set(open_tag, name, _html.escape(str(val), quote=True))
        ids = [sec["id"]] + [next(new_ids) for _ in rows[1:]]
        made[sec["id"]] = ids
        for g, row in enumerate(rows):
            # how much later this part starts than its scene did: its first shot's time, less a scene's lead
            first = was.get(str(mine[row["shots"][0]].get("key") or ""))
            starts = row.get("start") if row.get("start") is not None else first[0] - xv.LEAD if first else None
            by = max(0.0, starts - float(meta.get("t0") or 0)) if g and starts is not None else 0.0
            chunks = []
            for n, j in enumerate(row["shots"]):
                s = shots[j]
                tag, rest = s["tag"], sec["inner"][s["a"] + len(s["tag"]):s["b"]]
                if g:
                    tag, rest = shift_seconds(tag, by), shift_seconds(rest, by)
                    if n == 0:
                        tag = _set(tag, "data-at", "start")
                rec = mine[j]
                if rec.get("key"):                      # (the key the shot has by itself, without its scene's words)
                    own = td.shot_key({k: v for k, v in rec.items() if k not in ("said", "tesla", "key")}, cast)
                    if own != rec["key"] and td.path_of(project.dir, rec["key"]).is_file():
                        pins[own] = rec["key"]
                chunks.append(tag + rest)
            head = _set(_set(open_tag, "id", ids[g]), "data-at", row["at"])
            if g:
                head = _set(head, PART, _html.escape(_attr(open_tag, PART) or sec["id"], quote=True))
            out.append(xv.split_sections(head + "\n  " + "\n  ".join(chunks) + "\n</section>")[0])

    before, plan_before = copy.deepcopy(project.data), project.read("plan.json")
    versions = project.data.setdefault("versions", [])
    n = max([v["n"] for v in versions] or [0]) + 1
    path = project.dir / project.version_name(n)
    # (after an Undo the undone version's file is still there under this number: Redo needs it)
    file_before = path.read_bytes() if path.is_file() else None

    def back() -> None:
        project.data.clear()
        project.data.update(before)
        project._compiled = None
        if file_before is not None:
            path.write_bytes(file_before)
        elif path.is_file():
            path.unlink()
        if plan_before:
            project.write("plan.json", plan_before)

    try:
        rr.pin_subscribe(project, compiled)             # (the subscribe slide stays where it is)
        project.write(project.version_name(n), xv.join_sections(out))
        note = "; ".join(f"{sid} is now {len(ids)} scenes ({', '.join(ids)})" for sid, ids in made.items())
        versions.append({"n": n, "kind": "split", "note": ("One scene a shot: " + note)[:300], "created": time.time(),
                         "slides": len(out)})
        project.data.update(current=n, approved=None)
        if pins:
            project.data[PINS] = {**(project.data.get(PINS) or {}), **pins}
        for sid, ids in made.items():
            last = ids[-1]
            # what the video keeps under a scene's id goes to each of its parts ...
            for key in ("toon_takes", "scenes3d_pick", "slide_surfaces", "slide_grain"):
                table = project.data.get(key)
                if isinstance(table, dict) and sid in table:
                    for new in ids[1:]:
                        table[new] = copy.deepcopy(table[sid])
            mix = project.data.get("mix")
            if isinstance(mix, dict) and isinstance(mix.get("plan"), dict) and sid in mix["plan"]:
                for new in ids[1:]:
                    mix["plan"][new] = mix["plan"][sid]
            days = project.data.get("trim_days") if isinstance(project.data.get("trim_days"), dict) else {}
            for lst in (project.data.get("toon_still"), project.data.get("hidden_slides"), project.data.get("slide_sfx_off"),
                        days.get("ids"), days.get("hid")):
                if isinstance(lst, list) and sid in lst:
                    lst.extend(i for i in ids[1:] if i not in lst)
            # ... and what plays after the scene plays after its last part
            for v in project.data.get("inserts") or []:
                if isinstance(v, dict) and v.get("after") == sid:
                    v["after"] = last
            intro = (project.data.get("bookends") or {}).get("intro") if isinstance(project.data.get("bookends"), dict) else None
            if isinstance(intro, dict) and intro.get("after") == sid:
                intro["after"] = last
            gaps = project.data.get("gap_fx")
            if isinstance(gaps, dict):
                for key in [k for k in gaps if str(k).startswith(sid + ">")]:
                    gaps[last + key[len(sid):]] = gaps.pop(key)
        # the plan has a row for each part, with that part's own picture as its idea
        pl = project.plan()
        rows_pl = []
        for row in pl.get("slides") or []:
            rows_pl.append(row)
            sid = str(row.get("id"))
            for g, new in enumerate(made.get(sid, [])[1:], 1):
                j = parts[sid][g]["shots"][0]
                rows_pl.append(dict(row, id=new, at=_html.unescape(parts[sid][g]["at"]), logos=[], part_of=sid,
                                    idea=str(recs[sid][j].get("draw") or row.get("idea") or "")[:140]))
        if len(rows_pl) != len(pl.get("slides") or []):
            pl["slides"] = rows_pl
            project.write("plan.json", json.dumps(pl, indent=1, ensure_ascii=False))
        project._compiled = None
        now = project.compile()

        got = {w["key"]: (float(w["t0"]), float(w["t1"])) for w in td.shot_windows(now)}
        keys = [k for rows in parts.values() for row in rows for k in row["keys"]]
        if [k for k in keys if k not in got]:
            raise ValueError("a shot would lose its drawing")
        scenes = {str(m.get("id")) for m in now.get("slides") or []}
        if [i for ids in made.values() for i in ids if i not in scenes]:
            raise ValueError("a part would not play")
        moved = max([max(abs(got[k][0] - was[k][0]), abs(got[k][1] - was[k][1])) for k in was if k in got] or [0.0])
        if moved > WINDOW_SLACK:
            raise ValueError(f"a shot would move by {moved:.1f} seconds")
        for sid, ids in made.items():
            old_t, new_t = _letter_times(compiled, [sid]), _letter_times(now, ids)
            if len(old_t) != len(new_t) or any(abs(x - y) > WINDOW_SLACK for x, y in zip(old_t, new_t)):
                raise ValueError(f"the lettering of {sid} would come on at another time")
        fresh = {i for ids in made.values() for i in ids[1:]}
        if _entrances(compiled, set()) != _entrances(now, fresh):
            raise ValueError("a transition somewhere else in the video would change")
    except Exception as e:  # noqa: BLE001 - the video is put back exactly as it was
        back()
        return {"why": str(e) + ": nothing was changed"}
    if not keep:
        back()
    return {"n": n, "made": made, "moved": round(moved, 3)}


def split(project, slides: Optional[list] = None) -> dict:
    """Split the drawn cartoon scenes (`slides`: only these) into one scene a shot. Nothing is drawn or animated.
    Returns {"version", "split": {scene id: [its parts' ids]}, "skipped": {scene id: why}, "moved": the most a
    shot's window moved, in seconds}; "version" is 0 and nothing is changed when there is nothing to split. A scene
    whose split would not play the same shots at the same times is left as it is, with its own reason; the others
    are split."""
    with project.lock:
        compiled = project.compile()
        plan = plan_split(project, compiled, slides)
        parts, skipped = plan["parts"], dict(plan["skipped"])
        if not parts:
            return {"version": 0, "split": {}, "skipped": skipped, "moved": 0.0}
        res = _try(project, compiled, parts, keep=True)
        if res.get("why") and len(parts) > 1:           # one scene is in the way: find it, and split the others
            good = {}
            for sid, rows in parts.items():
                one = _try(project, compiled, {sid: rows}, keep=False)
                if one.get("why"):
                    skipped[sid] = one["why"]
                else:
                    good[sid] = rows
            res = _try(project, compiled, good, keep=True) if good else {}
            parts = good
        if not res.get("n"):
            skipped.update({sid: res.get("why") or "nothing was changed" for sid in parts})
            return {"version": 0, "split": {}, "skipped": skipped, "moved": 0.0}
        project.save()                      # (one ↶ Undo step)
    return {"version": res["n"], "split": res["made"], "skipped": skipped, "moved": res["moved"]}
