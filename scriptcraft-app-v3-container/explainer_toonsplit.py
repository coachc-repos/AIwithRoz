"""✂️ One scene a shot: a drawn cartoon scene with several shots becomes several scenes, one shot each.

The user (2026-12-27): "we need to break up the cartoon scene into smaller scenes as I'm having to re-animate more
than once and it would be MUCH easier to do in smaller parts as some parts of the animations are fine and I don't
want to re-render those spots", then "also break up the cartoon scenes on the existing script".

A drawn cartoon scene is a <section> whose shots are <div class="toon-shot"> elements, each from its words to the
next shot's. The split puts every drawn shot in a section of its own, which starts on that shot's words; a lettered
card stays with the shot before it. Nothing is drawn or animated again: a shot keeps its drawing and its clip (they
are filed under the shot's own key, and the split writes that key on the shot so it cannot change). The first part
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

PIN = "data-pin"                    # on a shot: "<key>:<take>", the drawing it had when its scene was split
_PIN_RE = re.compile(r"^([0-9a-f]{14}):(.*)$")
_OPEN_RE = re.compile(r"<section\b[^>]*>", re.I)
_DIV_RE = re.compile(r"<(/?)div\b[^>]*>", re.I)
_SHOT_OPEN_RE = re.compile(r'<div\b[^>]*\bclass="[^"]*\btoon-shot\b[^"]*"[^>]*>', re.I)
AT_WORDS = 5                        # words of a new part's data-at, when its shot gave a time and no words
WINDOW_SLACK = 0.75                 # seconds a shot's window may move at a split (a scene starts a little before its words)


def pin_of(value) -> tuple:
    """("key", "take") of a shot's data-pin, or ("", "")."""
    m = _PIN_RE.match(str(value or "").strip())
    return (m.group(1), m.group(2)) if m else ("", "")


def _attr(tag: str, name: str) -> Optional[str]:
    """The attribute's text as it is written (still escaped), or None."""
    m = re.search(r'(?<![\w-])' + re.escape(name) + r'="([^"]*)"', tag)
    return m.group(1) if m else None


def _set(tag: str, name: str, written: str) -> str:
    """`tag` with the attribute set to `written` (text that is escaped already)."""
    pat = re.compile(r'(?<![\w-])' + re.escape(name) + r'="[^"]*"')
    if pat.search(tag):
        return pat.sub(lambda _m: f'{name}="{written}"', tag, count=1)
    return tag[:-1].rstrip() + f' {name}="{written}">'


def shots_in(inner: str) -> Optional[list]:
    """[{"a", "b", "tag", "card"}] for the shots of a section, in order: where each starts and ends in `inner`.
    None when the section holds anything but shots at its top level (it is then left as it is)."""
    out, depth, start, tag0, last = [], 0, 0, "", 0
    for m in _DIV_RE.finditer(inner or ""):
        if not m.group(1):
            if depth == 0:
                if inner[last:m.start()].strip() or not _SHOT_OPEN_RE.fullmatch(m.group(0)):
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
    if depth != 0 or (inner or "")[last:].strip():
        return None
    return out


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


def _words_from(project, compiled: dict, t: float) -> str:
    """The narration's words from the second `t` of the video on, for a part's data-at."""
    import explainer_video as xv
    n = float(t) - xv.narr_lag(compiled.get("clock"), float(t))
    words = [w for w in xv.load_words(project) if float(w.get("start") or 0) >= n - 0.05]
    return " ".join(str(w.get("text") or "").strip() for w in words[:AT_WORDS]).strip()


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
    {"parts": {scene id: [{"at", "shots": [index in the scene], "keys": [...]}]}, "skipped": {scene id: why}}.
    `slides`: only these scenes."""
    import explainer_toondraw as td
    import explainer_video as xv
    compiled = compiled or project.compile()
    only = {str(x) for x in (slides or [])}
    recs: dict = {}
    for r in compiled.get("toon_shots") or []:
        recs.setdefault(str(r.get("slide")), []).append(r)
    t0_of = {w["key"]: float(w["t0"]) for w in td.shot_windows(compiled)}
    parts, skipped = {}, {}
    for sec in xv.split_sections(project.composition()):
        sid = sec["id"]
        if (only and sid not in only) or "toon-shot" not in sec["inner"]:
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
            first = shots[idx[0]]
            at = _attr(_OPEN_RE.search(sec["raw"]).group(0), "data-at") if g == 0 else _attr(first["tag"], "data-at")
            if g and (not at or at.strip().lower() == "start" or at.strip().startswith("+")):
                key = mine[idx[0]].get("key")
                words = _words_from(project, compiled, t0_of[key]) if key in t0_of else ""
                at = _html.escape(words, quote=True)
            if not (at or "").strip():
                why = f"shot {idx[0] + 1} has no words to start on"
                break
            if any(str(_attr(shots[j]["tag"], "data-at") or "").strip().startswith("+") for j in idx[1:]) and g:
                why = f"a card after shot {idx[0] + 1} is timed in seconds from the scene's start"
                break
            rows.append({"at": at, "shots": idx, "keys": [mine[j].get("key") for j in idx if mine[j].get("key")]})
        if why:
            skipped[sid] = why
        else:
            parts[sid] = rows
    return {"parts": parts, "skipped": skipped}


def split(project, slides: Optional[list] = None) -> dict:
    """Split the drawn cartoon scenes (`slides`: only these) into one scene a shot. Nothing is drawn or animated.
    Returns {"version", "split": {scene id: [its parts' ids]}, "skipped": {scene id: why}, "moved": the most a
    shot's window moved, in seconds}; "version" is 0 and nothing is changed when there is nothing to split or
    the result would not play the same shots."""
    import explainer_toondraw as td
    import explainer_video as xv
    with project.lock:
        compiled = project.compile()
        plan = plan_split(project, compiled, slides)
        if not plan["parts"]:
            return {"version": 0, "split": {}, "skipped": plan["skipped"], "moved": 0.0}
        sections = xv.split_sections(project.composition())
        was = {w["key"]: (float(w["t0"]), float(w["t1"])) for w in td.shot_windows(compiled)}
        recs: dict = {}
        for r in compiled.get("toon_shots") or []:
            recs.setdefault(str(r.get("slide")), []).append(r)
        takes = dict(project.data.get("toon_takes") or {})
        new_ids = iter(_next_ids(project, sections, sum(len(rows) - 1 for rows in plan["parts"].values())))
        out, made = [], {}
        for sec in sections:
            rows = plan["parts"].get(sec["id"])
            if not rows:
                out.append(sec)
                continue
            shots, mine = shots_in(sec["inner"]), recs[sec["id"]]
            open_tag = _OPEN_RE.search(sec["raw"]).group(0)
            ids = [sec["id"]] + [next(new_ids) for _ in rows[1:]]
            made[sec["id"]] = ids
            for g, row in enumerate(rows):
                chunks = []
                for n, j in enumerate(row["shots"]):
                    s = shots[j]
                    tag = s["tag"]
                    if g and n == 0:
                        tag = _set(tag, "data-at", "start")
                    key = mine[j].get("key")
                    if key and td.path_of(project.dir, key).is_file():
                        tag = _set(tag, PIN, f"{key}:{_html.escape(str(takes.get(sec['id']) or ''), quote=True)}")
                    chunks.append(tag + sec["inner"][s["a"] + len(s["tag"]):s["b"]])
                raw = _set(_set(open_tag, "id", ids[g]), "data-at", row["at"]) + "\n  " + "\n  ".join(chunks) + "\n</section>"
                out.append(xv.split_sections(raw)[0])

        # try it: the new version is written and compiled, and kept only when it plays the same shots
        before, plan_before = copy.deepcopy(project.data), project.read("plan.json")
        versions = project.data.setdefault("versions", [])
        n = max([v["n"] for v in versions] or [0]) + 1
        name = project.version_name(n)
        note = "; ".join(f"{sid} is now {len(ids)} scenes ({', '.join(ids)})" for sid, ids in made.items())
        try:
            project.write(name, xv.join_sections(out))
            versions.append({"n": n, "kind": "split", "note": ("One scene a shot: " + note)[:300], "created": time.time(),
                             "slides": len(out)})
            project.data.update(current=n, approved=None)
            # what the video keeps under a scene's id goes to each of its parts
            for sid, ids in made.items():
                for key in ("toon_takes", "scenes3d_pick"):
                    table = project.data.get(key)
                    if isinstance(table, dict) and sid in table:
                        for new in ids[1:]:
                            table[new] = copy.deepcopy(table[sid])
                mix = project.data.get("mix")
                if isinstance(mix, dict) and isinstance(mix.get("plan"), dict) and sid in mix["plan"]:
                    for new in ids[1:]:
                        mix["plan"][new] = mix["plan"][sid]
                for key in ("toon_still", "hidden_slides"):
                    lst = project.data.get(key)
                    if isinstance(lst, list) and sid in lst:
                        lst.extend(i for i in ids[1:] if i not in lst)
            project._compiled = None
            now = project.compile()
            got = {w["key"]: (float(w["t0"]), float(w["t1"])) for w in td.shot_windows(now)}
            keys = [k for rows in plan["parts"].values() for row in rows for k in row["keys"]]
            lost = [k for k in keys if k not in got]
            moved = max([max(abs(got[k][0] - was[k][0]), abs(got[k][1] - was[k][1])) for k in keys if k in got and k in was] or [0.0])
            scenes = {str(m.get("id")) for m in now.get("slides") or []}
            gone = [i for ids in made.values() for i in ids if i not in scenes]
            if lost or gone or moved > WINDOW_SLACK:
                raise ValueError(("a shot would lose its drawing" if lost else "a part would not play" if gone
                                  else f"a shot would move by {moved:.1f} seconds") + ": nothing was changed")
        except Exception as e:  # noqa: BLE001 - the video is put back exactly as it was
            project.data.clear()
            project.data.update(before)
            project._compiled = None
            try:
                (project.dir / name).unlink()
            except OSError:
                pass
            if plan_before:
                project.write("plan.json", plan_before)
            return {"version": 0, "split": {}, "skipped": dict(plan["skipped"], **{sid: str(e) for sid in made}), "moved": 0.0}

        # the plan's rows follow (a part is planned like its scene)
        try:
            pl = project.plan()
            rows_pl = list(pl.get("slides") or [])
            new_rows = []
            for row in rows_pl:
                new_rows.append(row)
                ids = made.get(str(row.get("id")))
                if ids:
                    for g, new in enumerate(ids[1:], 1):
                        new_rows.append(dict(row, id=new, at=_html.unescape(plan["parts"][ids[0]][g]["at"])))
            if len(new_rows) != len(rows_pl):
                pl["slides"] = new_rows
                project.write("plan.json", json.dumps(pl, indent=1, ensure_ascii=False))
        except Exception:  # noqa: BLE001 - the plan is a record: the video plays from its sections
            pass
        project.save()                      # (one ↶ Undo step)
    return {"version": n, "split": made, "skipped": plan["skipped"], "moved": round(moved, 3)}
