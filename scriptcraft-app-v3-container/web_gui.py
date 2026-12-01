#!/usr/bin/env python3
"""
ScriptCraft Web GUI - Clean Console Capture Version
Fixed implementation that displays real-time EnhancedAutoGenSystem messages in browser
"""

# CRITICAL: Add repo root to path FIRST (before any other imports)
import queue as _queue
import threading as _threading
import re
import os
import hmac
import json
import time
import queue
import uuid
import asyncio
import threading
import logging
import urllib.parse
from datetime import datetime
from io import BytesIO
from flask import Flask, render_template, request, jsonify, Response, make_response, send_file, stream_with_context
import requests
import sys
from pathlib import Path
from typing import Callable, Optional

# Add paths for imports - prioritize local scriptcraft-app directory
current_dir = Path(__file__).parent
sys.path.insert(0, str(current_dir))  # Prioritize local directory FIRST
print(f"✅ Prioritized local dir in sys.path: {current_dir}")

REPO_ROOT = Path(__file__).parent.parent
if str(REPO_ROOT) not in sys.path:
    # Add parent as backup (position 1, not 0)
    sys.path.insert(1, str(REPO_ROOT))
    print(f"✅ Added to sys.path: {REPO_ROOT}")

# Load all API keys from the single root .env (GOOGLE_API_KEY, XAI_API_KEY,
# HEYGEN_API_KEY, HEYGEN_VOICE_ID, ELEVENLABS_API_KEY, X_* ...). Does not override anything already
# set in the real environment, so per-shell overrides still win.
try:
    from dotenv import load_dotenv
    _env_file = REPO_ROOT / ".env"
    if _env_file.exists():
        load_dotenv(_env_file)
        print(f"🔧 Loaded environment variables from {_env_file}")
except ImportError:
    pass  # python-dotenv not installed; rely on the real environment


# v3 = the v2 GUI (build 15.39-broll-regenerate) with every migrated agent running
# on its Microsoft Agent Framework hosted agent ("<portal name>-MAF"); see README.md.
VERSION = "3.0-maf"

# Verify Google API key availability for thumbnail generation.
if "GOOGLE_API_KEY" in os.environ and os.environ.get("GOOGLE_API_KEY"):
    print("🔑 Using GOOGLE_API_KEY from environment")
else:
    print("⚠️ GOOGLE_API_KEY is not set; thumbnail generation will fail until provided")


# Set up logging
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# v3: SCRIPTCRAFT_SETTINGS_FILE points the GUI at another settings file, e.g.
# to send outputs to a test folder. The default file is shared with v2.
SCRIPTCRAFT_SETTINGS_PATH = Path(
    os.environ.get("SCRIPTCRAFT_SETTINGS_FILE")
    or (Path.home() / ".scriptcraft" / "web_gui_settings.json")
).expanduser()
DEFAULT_OUTPUT_PARENT = Path.home() / "Dev" / "Videos" / "Edited" / "Final"


def _load_scriptcraft_settings() -> dict:
    try:
        if SCRIPTCRAFT_SETTINGS_PATH.exists():
            with open(SCRIPTCRAFT_SETTINGS_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        logger.warning(f"⚠️ Could not load ScriptCraft settings: {e}")
    return {}


def _save_scriptcraft_settings(settings: dict) -> bool:
    try:
        SCRIPTCRAFT_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(SCRIPTCRAFT_SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
        return True
    except Exception as e:
        logger.error(f"❌ Could not save ScriptCraft settings: {e}")
        return False


# On startup, copy keys saved in the API Keys dialog into the environment, so
# any module that reads os.getenv(...) (e.g. GOOGLE_API_KEY for Gemini) uses
# them. A saved key overrides .env and the shell, as the dialog says. (v3 fix:
# it used to fill only unset variables, and .env loads first, so a key changed
# in the dialog reverted to the .env value at the next restart while the dialog
# still showed the new one.)
def _hydrate_env_from_settings() -> None:
    try:
        s = _load_scriptcraft_settings()
        mapping = {
            "google_api_key": "GOOGLE_API_KEY",
            "heygen_api_key": "HEYGEN_API_KEY",
            "heygen_voice_id": "HEYGEN_VOICE_ID",
            "elevenlabs_api_key": "ELEVENLABS_API_KEY",
            "topaz_api_key": "TOPAZ_API_KEY",
            "grok_api_key": "XAI_API_KEY",
            "anthropic_api_key": "ANTHROPIC_API_KEY",
            "x_api_key": "X_API_KEY",
            "x_api_secret": "X_API_SECRET",
            "x_access_token": "X_ACCESS_TOKEN",
            "x_access_secret": "X_ACCESS_SECRET",
            "x_bearer_token": "X_BEARER_TOKEN",
            # Saved by 🔗 Reconnect LinkedIn; replaces an expired .env token.
            "linkedin_access_token": "LINKEDIN_ACCESS_TOKEN",
        }
        for setting_key, env_var in mapping.items():
            val = (s.get(setting_key) or "").strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1].strip()
            # A masked hint or the documented placeholder must not replace a
            # real environment key. The container restores this file from blob
            # storage on every boot, so a hint saved by mistake would otherwise
            # hide the deployed key.
            if val and not val.startswith("\u2022") and val != "your-xai-api-key-here":
                os.environ[env_var] = val
    except Exception as e:
        logger.warning(f"⚠️ Could not hydrate env from saved settings: {e}")


_hydrate_env_from_settings()


# ---- API key masking ----
# The browser never gets a full API key. Pages and /api/keys return a masked
# hint (4 dots + last 4 chars); routes that receive a key from the browser
# swap a blank or masked value for the saved/env key on the server.
_KEY_MASK_PREFIX = "\u2022" * 4


def _mask_key(val: str) -> str:
    val = (val or "").strip()
    if not val:
        return ""
    return (_KEY_MASK_PREFIX + val[-4:]) if len(val) >= 8 else _KEY_MASK_PREFIX


def _is_masked_key(val: str) -> bool:
    return (val or "").strip().startswith(_KEY_MASK_PREFIX)


_XAI_KEY_PLACEHOLDER = "your-xai-api-key-here"


def _usable_api_key(val: str) -> str:
    """Return a key safe to send to a provider, or "" if it is not one.

    Drops blanks, the documented xAI placeholder, and masked hints (the page
    only ever holds those). Strips one pair of surrounding quotes: python-dotenv
    does that for the desktop .env, but a Container App env value can keep them,
    and xAI then rejects the key.
    """
    val = (val or "").strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        val = val[1:-1].strip()
    if not val or _is_masked_key(val) or val == _XAI_KEY_PLACEHOLDER:
        return ""
    return val


def _redact_secret(text: str, secret: str) -> str:
    """Remove a resolved key from an error string before it is logged or shown."""
    secret = _usable_api_key(secret)
    if secret and secret in (text or ""):
        return text.replace(secret, _mask_key(secret))
    return text or ""


def _env_key(env_var: str) -> str:
    """Environment key. XAI_API_KEY also accepts GROK_API_KEY.

    The desktop app loads XAI_API_KEY from the repo-root .env. The container
    deploy stores that same credential as GROK_API_KEY (the v2 container env
    name) and does not set XAI_API_KEY, so a reader that only checks
    XAI_API_KEY reports the key missing in the cloud. XAI_API_KEY wins when
    both are set, which keeps a local .env unchanged.
    """
    names = (env_var, "GROK_API_KEY") if env_var == "XAI_API_KEY" else (env_var,)
    for name in names:
        key = _usable_api_key(os.getenv(name) or "")
        if key:
            return key
    return ""


def _alias_grok_env_key() -> None:
    """Point XAI_API_KEY at a usable Grok credential.

    Keeps a real XAI_API_KEY (desktop .env or a saved dialog key). If that
    value is only usable once surrounding quotes are removed, store the
    unquoted key: the container env can keep the quotes that python-dotenv
    strips locally, and xAI rejects the quoted string. Otherwise copy
    GROK_API_KEY, the name older container deploys used.
    """
    raw = os.getenv("XAI_API_KEY") or ""
    cleaned = _usable_api_key(raw)
    if cleaned:
        if cleaned != raw.strip():
            os.environ["XAI_API_KEY"] = cleaned
        return
    grok = _usable_api_key(os.getenv("GROK_API_KEY") or "")
    if grok:
        os.environ["XAI_API_KEY"] = grok


def _saved_or_env_key(setting_key: str, env_var: str) -> str:
    try:
        saved = _usable_api_key(_load_scriptcraft_settings().get(setting_key) or "")
    except Exception:
        saved = ""
    return saved or _env_key(env_var)


def _effective_key(provided, setting_key: str, env_var: str) -> str:
    """Key the browser sent, unless blank or masked; then the saved/env key."""
    val = _usable_api_key(provided or "")
    if not val:
        return _saved_or_env_key(setting_key, env_var)
    return val


_alias_grok_env_key()


def _get_output_parent_dir() -> Path:
    """Return configured output directory as-is, or Final root as fallback."""
    try:
        s = _load_scriptcraft_settings()
        raw = (s.get("output_dir") or "").strip()
        base = Path(raw).expanduser().resolve(
        ) if raw else DEFAULT_OUTPUT_PARENT
    except Exception:
        base = DEFAULT_OUTPUT_PARENT
    if base.exists() and not base.is_dir():
        logger.warning(
            f"⚠️ Configured output path is not a directory: {base}. Using default.")
        base = DEFAULT_OUTPUT_PARENT
    base.mkdir(parents=True, exist_ok=True)
    return base


def _get_output_base_dir() -> Optional[Path]:
    """Back-compat helper: returns the output parent directory."""
    try:
        return _get_output_parent_dir()
    except Exception:
        return None


def _get_run_output_dir(script_title: str, create: bool = True) -> Path:
    """Resolve run directory for this execution.

    Rules:
    - If configured output_dir is the bare Final root, derive Final/<safe_title>.
    - If configured output_dir is any subdirectory/custom path, use it exactly.
    """
    configured_dir = _get_output_parent_dir()
    default_root = DEFAULT_OUTPUT_PARENT.resolve()

    try:
        configured_is_default_root = configured_dir.resolve() == default_root
    except Exception:
        configured_is_default_root = False

    if configured_is_default_root:
        run_dir = configured_dir / _safe_title_for_paths(script_title)
    else:
        run_dir = configured_dir

    if create:
        run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def _save_broll_table_as_docx(broll_table_md: str, out_path: Path) -> bool:
    """Render a B-roll markdown table to a Word document at out_path.

    Strips ``` fences, finds the pipe-table block, builds a styled docx.
    Any non-table preamble/tail (e.g. **Stock Footage Search String:** ...)
    is added as bold/plain paragraphs. Returns True on success.
    """
    try:
        from docx import Document
        from docx.shared import Pt
    except ImportError as e:
        logger.error(f"❌ python-docx not available for broll docx: {e}")
        return False

    if not broll_table_md or not broll_table_md.strip():
        logger.warning("⚠️ Empty broll table, skipping docx save")
        return False

    text = re.sub(r'^[ \t]*```[\w-]*[ \t]*$', '',
                  broll_table_md, flags=re.MULTILINE)
    lines = [ln.rstrip() for ln in text.replace('\r\n', '\n').split('\n')]

    # Locate header + separator (any two consecutive lines starting with |
    # where the second is a separator row).
    header_idx = -1
    for i in range(len(lines) - 1):
        a = lines[i].strip()
        b = lines[i + 1].strip()
        if (a.startswith('|') and b.startswith('|')
                and set(b.replace('|', '').strip()) <= set('-: ')):
            header_idx = i
            break

    doc = Document()

    def _add_paragraph(raw: str) -> None:
        if not raw.strip():
            return
        p = doc.add_paragraph()
        # Render **bold** spans inline.
        parts = raw.split('**')
        for idx, part in enumerate(parts):
            if not part:
                continue
            run = p.add_run(part)
            if idx % 2 == 1:
                run.bold = True

    if header_idx < 0:
        # No table detected — just dump the text.
        for ln in lines:
            _add_paragraph(ln)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            doc.save(str(out_path))
            return True
        except Exception as e:
            logger.error(f"❌ Failed to save broll docx: {e}")
            return False

    # Preamble (everything before the header)
    for ln in lines[:header_idx]:
        _add_paragraph(ln)

    def _split_row(row: str):
        cells = [c.strip() for c in row.split('|')]
        if cells and not cells[0]:
            cells = cells[1:]
        if cells and not cells[-1]:
            cells = cells[:-1]
        return cells

    headers = _split_row(lines[header_idx])
    body_rows = []
    j = header_idx + 2
    while j < len(lines):
        ln = lines[j].strip()
        if not ln.startswith('|'):
            break
        cells = _split_row(ln)
        if cells:
            body_rows.append(cells)
        j += 1

    if headers and body_rows:
        table = doc.add_table(rows=1 + len(body_rows), cols=len(headers))
        try:
            table.style = 'Light Grid Accent 1'
        except Exception:
            pass
        for c, h in enumerate(headers):
            cell = table.rows[0].cells[c]
            cell.text = h
            for para in cell.paragraphs:
                for run in para.runs:
                    run.bold = True
        for r, row in enumerate(body_rows, start=1):
            for c, val in enumerate(row):
                if c < len(headers):
                    table.rows[r].cells[c].text = val
        doc.add_paragraph()

    # Tail (everything after the table)
    for ln in lines[j:]:
        _add_paragraph(ln)

    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(out_path))
        return True
    except Exception as e:
        logger.error(f"❌ Failed to save broll docx: {e}")
        return False


def _script_excerpt_for_row(script: str, row: dict, idx: int, total: int,
                            wpm: int = 150, window_words: int = 80) -> str:
    """Return the ~160-word slice of the script the given b-roll row illustrates,
    so the Grok prompt engineer can ground the visual in the ACTUAL moment (not a
    generic stock version). Locates the moment by the row's timecode → word index
    (at `wpm`), falling back to the row's chronological position. Best-effort;
    returns "" when there's no script."""
    if not script or not script.strip():
        return ""
    words = script.split()
    n = len(words)
    if n == 0:
        return ""
    center = None
    tc = (row.get("timecode") or "").strip()
    m = re.match(r'(\d+):(\d+):(\d+)', tc)
    if m:
        secs = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        center = int((secs / 60.0) * wpm)
    if not center or center <= 0:
        center = int(((idx + 0.5) / max(1, total)) * n)
    center = max(0, min(center, n - 1))
    lo = max(0, center - window_words)
    hi = min(n, center + window_words)
    return " ".join(words[lo:hi]).strip()


def _grok_prompts_for_broll_rows(parsed_data, theme: str = "", max_workers: int = 8,
                                 builder=None, script: str = "") -> dict:
    """Generate a grok-imagine-friendly video prompt for every parsed b-roll row
    via Claude (Opus 4.8), so the saved B-roll table carries a ready-to-use,
    copy-paste prompt for regenerating any scene whose Grok clip didn't turn out.

    ``builder`` picks the style: default ``_grok_build_video_prompt`` (cinematic /
    photoreal-or-motion-graphics), or pass ``_grok_build_chalk_prompt`` for
    the chalk column. ``script`` (the full script text) grounds each prompt in the
    exact scene it illustrates. Returns ``{row_index: prompt}``. Best-effort —
    a failing row yields an empty string rather than breaking the batch.
    """
    prompts: dict = {}
    if not parsed_data:
        return prompts
    _builder = builder or _grok_build_video_prompt
    total = len(parsed_data)

    def _one(item):
        idx, row = item
        desc = (row.get("description") or "").strip()
        if not desc:
            return idx, ""
        excerpt = _script_excerpt_for_row(script, row, idx, total)
        try:
            return idx, (_builder(
                desc, row.get("scene_context", ""), theme,
                script_excerpt=excerpt) or "")
        except Exception as e:
            logger.warning(f"⚠️ Grok table prompt failed (row {idx}): {e}")
            return idx, ""

    items = list(enumerate(parsed_data))
    try:
        from concurrent.futures import ThreadPoolExecutor
        workers = max(1, min(max_workers, len(items)))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for idx, prompt in ex.map(_one, items):
                prompts[idx] = prompt
    except Exception as e:
        logger.warning(
            f"⚠️ Grok prompt batch failed ({e}); running sequentially")
        for item in items:
            idx, prompt = _one(item)
            prompts[idx] = prompt
    return prompts


def _save_broll_table_with_prompts_as_docx(
    parsed_data,
    grok_prompts: dict,
    out_path: Path,
    search_string: str = "",
    chalk_prompts: "Optional[dict]" = None,
) -> bool:
    """Build a Word doc of the B-roll table with copy-paste Grok prompt columns:
    a cinematic 'Grok Imagine Prompt' and a 'Grok Chalk Prompt' (clean 2D/3D
    animated business graphic) for each scene. Returns True on success, False if
    python-docx is missing or there are no rows.
    """
    try:
        from docx import Document
    except ImportError as e:
        logger.error(f"❌ python-docx not available for broll docx: {e}")
        return False
    if not parsed_data:
        return False
    chalk_prompts = chalk_prompts or {}

    has_timecode = any((r.get("timecode") or "").strip() for r in parsed_data)
    headers = (["Timecode"] if has_timecode else []) + [
        "Search Term", "Description", "Scene Context",
        "Grok Imagine Prompt", "Grok Chalk Prompt"]

    doc = Document()
    doc.add_heading("B-Roll Table", level=1)
    note = doc.add_paragraph()
    note.add_run(
        "'Grok Imagine Prompt' is a ready-to-use cinematic grok-imagine-video "
        "prompt; 'Grok Chalk Prompt' is a rough white-chalk-on-black hand-drawn "
        "sketch version of the same scene. Copy either cell to (re)generate "
        "that clip."
    ).italic = True

    table = doc.add_table(rows=1 + len(parsed_data), cols=len(headers))
    try:
        table.style = 'Light Grid Accent 1'
    except Exception:
        pass
    for c, h in enumerate(headers):
        cell = table.rows[0].cells[c]
        cell.text = h
        for para in cell.paragraphs:
            for run in para.runs:
                run.bold = True
    for r, row in enumerate(parsed_data, start=1):
        vals = []
        if has_timecode:
            vals.append(row.get("timecode", "") or "")
        vals.extend([
            row.get("search_term", "") or "",
            row.get("description", "") or "",
            row.get("scene_context", "") or "",
            grok_prompts.get(r - 1, "") or "",
            chalk_prompts.get(r - 1, "") or "",
        ])
        for c, val in enumerate(vals):
            if c < len(headers):
                table.rows[r].cells[c].text = val

    if (search_string or "").strip():
        doc.add_paragraph()
        p = doc.add_paragraph()
        p.add_run("Stock Footage Search String: ").bold = True
        p.add_run(search_string.strip())

    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(out_path))
        return True
    except Exception as e:
        logger.error(f"❌ Failed to save broll docx: {e}")
        return False


def _persist_broll_table_artifacts(
    broll_table: str,
    parsed_data,
    broll_dir: Path,
    theme: str = "",
    script: str = "",
) -> None:
    """Persist the B-roll table into ``broll_dir`` as broll_table.md (raw) plus
    broll_table.docx enriched with a Claude-generated 'Grok Imagine Prompt'
    column. This is the same folder Grok videos are saved to, so the Word table
    sits next to the clips and its prompts can be copied to regenerate any weak
    scene. ``script`` (the full script text) grounds each Grok prompt in the exact
    scene it illustrates. Best-effort — logs and swallows errors so generation
    never breaks.
    """
    # 1) Generate the Grok Imagine prompts and attach one to each row (in place)
    #    FIRST, independent of any disk write. This runs even when local-fs
    #    writes are disabled (e.g. the cloud container), so the UI still receives
    #    a grok_prompt per row in the broll_rows payload to show + copy.
    grok_prompts: dict = {}
    chalk_prompts: dict = {}
    if parsed_data:
        try:
            grok_prompts = _grok_prompts_for_broll_rows(
                parsed_data, theme, script=script)
            # Chalk = the SAME cinematic visual, redrawn in chalk, so the two
            # columns always match (one idea, two styles).
            chalk_prompts = _grok_chalk_prompts_from_cinematic(grok_prompts)
            for i, row in enumerate(parsed_data):
                if not isinstance(row, dict):
                    continue
                if not (row.get("grok_prompt") or "").strip():
                    row["grok_prompt"] = grok_prompts.get(i, "") or ""
                if not (row.get("grok_chalk_prompt") or "").strip():
                    row["grok_chalk_prompt"] = \
                        chalk_prompts.get(i, "") or ""
        except Exception as e:
            logger.warning(f"⚠️ Grok prompt generation for broll rows failed: {e}")

    # 2) Persist md + docx to disk (best-effort; may be a no-op in the container).
    try:
        broll_dir.mkdir(parents=True, exist_ok=True)
        md_path = broll_dir / "broll_table.md"
        md_path.write_text(broll_table or "", encoding="utf-8")
        logger.info(f"💾 Saved broll table md → {md_path}")

        docx_path = broll_dir / "broll_table.docx"
        if parsed_data:
            # Pull the "Stock Footage Search String" tail (if any) for the docx.
            search_string = ""
            m = re.search(
                r"\*\*Stock Footage Search String:\*\*\s*(.+)",
                broll_table or "", flags=re.DOTALL)
            if m:
                search_string = m.group(1).strip()
            if _save_broll_table_with_prompts_as_docx(
                    parsed_data, grok_prompts, docx_path, search_string,
                    chalk_prompts=chalk_prompts):
                logger.info(
                    f"💾 Saved broll table docx (+Grok prompts) → {docx_path}")
                return
        # Fallback: no parsed rows — save the plain markdown table as docx.
        if _save_broll_table_as_docx(broll_table, docx_path):
            logger.info(f"💾 Saved broll table docx → {docx_path}")
    except Exception as e:
        logger.warning(f"⚠️ Failed to persist broll table artifacts: {e}")


def _copy_to_output_subfolder(src, subfolder: str, script_title: Optional[str] = None) -> Optional[Path]:
    """Copy a source file into {output_base}/{subfolder}/ if a base dir is configured.

    Returns the destination path on success; None if no base dir, src missing, or copy fails.
    Best-effort: errors are logged but never raised so generation flows aren't disrupted.
    """
    try:
        base = _get_run_output_dir(
            script_title, create=True) if script_title else _get_output_parent_dir()
        if not base:
            return None
        if not src:
            return None
        src_path = Path(src).expanduser()
        if not src_path.exists() or not src_path.is_file():
            return None
        dst_dir = base / subfolder
        # If the file already lives inside the destination folder, nothing to do.
        try:
            if src_path.resolve().parent == dst_dir.resolve():
                return src_path
        except Exception:
            pass
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / src_path.name
        # Skip identical re-copies
        if dst.exists() and dst.stat().st_size == src_path.stat().st_size:
            return dst
        import shutil as _shutil
        _shutil.copy2(src_path, dst)
        return dst
    except Exception as e:
        logger.warning(f"⚠️ Could not auto-copy '{src}' → {subfolder}/: {e}")
        return None


def _save_curl_commands_live(curl_commands, script_title: str) -> Optional[Path]:
    """Write curl commands to {output_base}/curls/<safe_title>_curls.sh as soon as they are generated.

    Returns the destination path on success, or None if no base dir / nothing to write / failure.
    """
    try:
        if not curl_commands:
            return None
        base = _get_run_output_dir(script_title, create=True)
        safe_title = re.sub(r'[^A-Za-z0-9._-]+', '_',
                            (script_title or 'script').strip()).strip('._') or 'script'
        curl_dir = base / "curls"
        curl_dir.mkdir(parents=True, exist_ok=True)
        if isinstance(curl_commands, str):
            dst = curl_dir / f"{safe_title}_curls.sh"
            dst.write_text(curl_commands, encoding="utf-8")
        else:
            import json as _json
            dst = curl_dir / f"{safe_title}_curls.json"
            dst.write_text(_json.dumps(
                curl_commands, indent=2), encoding="utf-8")
        return dst
    except Exception as e:
        logger.warning(f"⚠️ Live curl save failed: {e}")
        return None


def _sync_generated_media_to_project(project_path: Path) -> dict:
    """Copy generated media into DaVinci project folders.

    - Grok videos: {project}/broll -> {project}/bRoll
    - Generated images: fallback copy from ~/Dev/brollimages -> {project}/images
      (only used when project/images does not already contain generated files)
    """
    import shutil as _shutil

    project_path = Path(project_path)
    broll_src = project_path / "broll"
    broll_dst = project_path / "bRoll"
    images_dst = project_path / "images"

    broll_dst.mkdir(parents=True, exist_ok=True)
    images_dst.mkdir(parents=True, exist_ok=True)

    videos_copied = 0
    images_copied = 0

    # Sync Grok videos into DaVinci bRoll folder.
    if broll_src.exists() and broll_src.is_dir():
        for src in broll_src.rglob('*'):
            if not src.is_file():
                continue
            if src.suffix.lower() not in {'.mp4', '.mov', '.m4v'}:
                continue
            dst = broll_dst / src.name
            try:
                if dst.exists() and dst.stat().st_size == src.stat().st_size:
                    continue
                _shutil.copy2(src, dst)
                videos_copied += 1
            except Exception as copy_err:
                logger.warning(
                    f"⚠️ Could not copy Grok video {src.name}: {copy_err}")

    # If images are already generated into project/images, leave them as-is.
    local_generated_images = []
    for pattern in ('*.png', '*.jpg', '*.jpeg', '*.webp'):
        local_generated_images.extend(images_dst.glob(pattern))

    # Back-compat fallback: copy from legacy global brollimages folder.
    if len(local_generated_images) == 0:
        legacy_images_src = Path.home() / "Dev" / "brollimages"
        if legacy_images_src.exists() and legacy_images_src.is_dir():
            for src in legacy_images_src.iterdir():
                if not src.is_file() or src.suffix.lower() not in {'.png', '.jpg', '.jpeg', '.webp'}:
                    continue
                dst = images_dst / src.name
                try:
                    if dst.exists() and dst.stat().st_size == src.stat().st_size:
                        continue
                    _shutil.copy2(src, dst)
                    images_copied += 1
                except Exception as copy_err:
                    logger.warning(
                        f"⚠️ Could not copy legacy image {src.name}: {copy_err}")

    return {
        "videos_copied": videos_copied,
        "images_copied": images_copied,
        "broll_source": str(broll_src),
        "broll_target": str(broll_dst),
        "images_target": str(images_dst),
    }


# Paths already added above - no need to duplicate

# Import text processing functions

app = Flask(__name__)
# Allow large audio/video uploads (Whisper transcription, gallery uploads, etc.)
# — 16 GiB cap. Override with MAX_UPLOAD_GB env var if you need more/less.
_max_upload_gb = int(os.environ.get("MAX_UPLOAD_GB", "16"))
app.config["MAX_CONTENT_LENGTH"] = _max_upload_gb * 1024 * 1024 * 1024


@app.errorhandler(413)
def _too_large(_e):
    """Return a JSON error for oversize uploads so the frontend can show it
    instead of a silent HTML 413 page."""
    from flask import jsonify as _jsonify
    return _jsonify({
        "success": False,
        "error": (f"File exceeds the server upload limit of "
                  f"{_max_upload_gb} GiB. Set MAX_UPLOAD_GB or compress the file."),
    }), 413

# ---------------------------------------------------------------------------
# Optional token-based auth gate.
#
# When env APP_AUTH_TOKEN is set, every request OUTSIDE the public allowlist
# must supply the token via one of:
#   - X-App-Token: <token>      header
#   - ?app_token=<token>        query string
#   - app_token=<token>         cookie  (set by GET /login?token=...)
#
# When unset, the app is open (current behavior — used for local dev).
#
# Public paths (always allowed) live in PUBLIC_PREFIXES below. The video
# share page /videos and its read-only API stay public; the upload endpoint
# is explicitly protected even though it shares the same prefix.
# ---------------------------------------------------------------------------
APP_AUTH_TOKEN = os.environ.get("APP_AUTH_TOKEN", "").strip()
PUBLIC_PREFIXES = (
    "/videos",
    "/api/finished-videos",   # GET list (and local-mode file stream)
    "/static/",
    "/favicon.ico",
    "/login",
    "/healthz",
)
PROTECTED_OVERRIDES = ("/api/finished-videos/upload",)


def _request_app_token() -> str:
    return (
        request.headers.get("X-App-Token", "").strip()
        or request.args.get("app_token", "").strip()
        or request.cookies.get("app_token", "").strip()
    )


@app.before_request
def _enforce_app_auth_token():
    if not APP_AUTH_TOKEN:
        return None
    p = request.path or ""
    # Protect upload endpoint first (it lives under a public prefix).
    if any(p.startswith(x) for x in PROTECTED_OVERRIDES):
        if _request_app_token() != APP_AUTH_TOKEN:
            return jsonify({"success": False, "error": "Unauthorized"}), 401
        return None
    # Public allowlist.
    if any(p == x or p.startswith(x) for x in PUBLIC_PREFIXES):
        return None
    # Everything else: require the token.
    if _request_app_token() != APP_AUTH_TOKEN:
        if p.startswith("/api/"):
            return jsonify({"success": False, "error": "Unauthorized"}), 401
        from flask import redirect as _redirect
        return _redirect("/login")
    return None


@app.route("/login", methods=["GET", "POST"])
def app_login_page():
    """Set the app_token cookie from the sign-in form (or ?token=...) and redirect to /."""
    from flask import redirect as _redirect
    # The form POSTs so the token stays out of the access log's request line.
    token = (request.values.get("token") or "").strip()
    if APP_AUTH_TOKEN and token and hmac.compare_digest(token, APP_AUTH_TOKEN):
        resp = make_response(_redirect("/", code=303))
        resp.set_cookie(
            "app_token", token,
            max_age=30 * 24 * 3600,
            httponly=True,
            samesite="Lax",
            # Container Apps ingress ends TLS, so the app itself sees http.
            secure=(request.is_secure
                    or request.headers.get("X-Forwarded-Proto", "") == "https"),
        )
        return resp
    html = """<!doctype html><html><head><meta charset="utf-8"><title>Sign in</title>
<style>
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:#0b1220;color:#e5e7eb;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}
form{background:#111827;padding:24px;border-radius:10px;border:1px solid #1f2937;display:flex;gap:8px;flex-direction:column;min-width:300px}
input,button{padding:8px 10px;border-radius:6px;border:1px solid #334155;background:#0f172a;color:#e5e7eb;font-size:14px}
button{cursor:pointer;background:#1d4ed8;border-color:#1d4ed8}
h1{margin:0 0 6px;font-size:16px}
.hint{color:#94a3b8;font-size:12px;margin-top:4px}
</style></head><body>
<form method="post" action="/login">
<h1>🔒 Sign in</h1>
<input type="password" name="token" placeholder="Access token" autofocus />
<button type="submit">Continue</button>
<div class="hint">The /videos share page is always public.</div>
</form></body></html>"""
    return Response(html, mimetype="text/html")


progress_streams = {}
results = {}
running_tasks = {}
# Per-session cancel events for long-running, cancellable steps.
broll_image_cancel_events: "dict[str, _threading.Event]" = {}
thumbnail_cancel_events: "dict[str, _threading.Event]" = {}
grok_video_cancel_events: "dict[str, _threading.Event]" = {}
# Whole-workflow cancellation: per-session asyncio loop + task handles so a
# separate Flask request thread can call task.cancel() on the running coroutine
# (cooperative — propagates CancelledError at the next await point), plus a
# coarse Event mirror for any future cooperative cancel checks.
workflow_cancel_events: "dict[str, _threading.Event]" = {}
workflow_loops: "dict[str, asyncio.AbstractEventLoop]" = {}
workflow_async_tasks: "dict[str, asyncio.Task]" = {}


def _run_cancellable_workflow(session_id: str, coro_factory):
    """Run an async coroutine in its own event loop so it can be cancelled from
    another thread via :func:`workflow_async_tasks` + ``task.cancel()``.

    ``coro_factory`` is a zero-arg callable that returns a fresh coroutine each
    call. Using a factory (rather than passing the coroutine itself) lets this
    helper own coroutine creation so cleanup is always consistent.
    """
    loop = asyncio.new_event_loop()
    workflow_loops[session_id] = loop
    asyncio.set_event_loop(loop)
    task = loop.create_task(coro_factory())
    workflow_async_tasks[session_id] = task
    try:
        loop.run_until_complete(task)
    except asyncio.CancelledError:
        # User-initiated cancel — already announced via /api/cancel-workflow.
        logger.info(f"🛑 Workflow cancelled for session {session_id}")
    finally:
        workflow_loops.pop(session_id, None)
        workflow_async_tasks.pop(session_id, None)
        try:
            loop.close()
        except Exception:
            pass
grok_video_streams: "dict[str, _queue.Queue]" = {}
grok_video_results: "dict[str, dict]" = {}
audio_render_streams: "dict[str, _queue.Queue]" = {}
audio_render_results: "dict[str, dict]" = {}
transcribe_streams: "dict[str, _queue.Queue]" = {}
transcribe_results: "dict[str, dict]" = {}
thumbnail_test_streams: "dict[str, _queue.Queue]" = {}
thumbnail_test_results: "dict[str, dict]" = {}
# Background video-upload/transcode jobs. Keyed by job_id (uuid4 hex).
# Shape: {state, percent, duration, out_time, error, video, filename, blob_name, started, finished}
video_upload_jobs: "dict[str, dict]" = {}
video_upload_jobs_lock = _threading.Lock()


@app.route('/api/proxy')
def proxy_external_page():
    """
    Lightweight HTML proxy used by the Shutterstock split-pane preview.

    Some sites (e.g. shutterstock.com) refuse to render in iframes via X-Frame-Options
    or Content-Security-Policy. We fetch the page server-side and strip those headers
    so the result can be embedded in our preview pane. We also inject a <base> tag so
    relative URLs (CSS/JS/images) continue to resolve against the original origin.

    Only http/https URLs from a small allow-list are proxied to avoid being abused as
    an open redirector or generic SSRF surface.
    """
    from urllib.parse import urlparse, urljoin

    target = (request.args.get('url') or '').strip()
    if not target:
        return Response("Missing url parameter", status=400)

    parsed = urlparse(target)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return Response("Invalid url", status=400)

    allowed_hosts = {
        "www.shutterstock.com",
        "shutterstock.com",
    }
    if parsed.netloc not in allowed_hosts:
        return Response("Host not allowed for proxy", status=403)

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    try:
        upstream = requests.get(target, headers=headers,
                                timeout=15, allow_redirects=True)
    except Exception as fetch_err:
        return Response(f"Proxy fetch failed: {fetch_err}", status=502)

    content_type = upstream.headers.get(
        "Content-Type", "text/html; charset=utf-8")
    body = upstream.content

    # Only rewrite HTML responses; pass through other content types untouched.
    if "text/html" in content_type.lower():
        try:
            text = body.decode(upstream.encoding or "utf-8", errors="replace")
            base_href = f"{parsed.scheme}://{parsed.netloc}/"
            base_tag = f'<base href="{base_href}">'
            # Insert <base> right after <head> if present, otherwise prepend.
            if re.search(r"<head[^>]*>", text, re.IGNORECASE):
                text = re.sub(r"(<head[^>]*>)", r"\1" + base_tag,
                              text, count=1, flags=re.IGNORECASE)
            else:
                text = base_tag + text
            # Strip any inline CSP meta tags that would block embedded scripts/styles.
            text = re.sub(
                r"<meta[^>]+http-equiv=['\"]Content-Security-Policy['\"][^>]*>",
                "",
                text,
                flags=re.IGNORECASE,
            )
            body = text.encode("utf-8")
            content_type = "text/html; charset=utf-8"
        except Exception:
            pass

    resp = Response(body, status=upstream.status_code,
                    content_type=content_type)
    # Explicitly drop framing-related headers so the iframe can render the response.
    for hdr in ("X-Frame-Options", "Content-Security-Policy", "Content-Security-Policy-Report-Only"):
        if hdr in resp.headers:
            del resp.headers[hdr]
    return resp


def _extract_broll_table_from_script(script_text: str) -> str:
    """
    Find a B-roll markdown table already embedded in a script.

    The B-roll agent emits tables shaped like:
        | Timecode | Search Term | Description | Scene Context |
        |----------|-------------|-------------|---------------|
        | 00:00:05 | ...         | ...         | ...           |

    Some scripts only have the 3-column variant (Search Term | Description | Scene Context).
    Returns the contiguous block of pipe-prefixed lines that contains the header, or "" if
    no plausible B-roll table is present.
    """
    if not script_text:
        return ""

    lines = script_text.splitlines()
    n = len(lines)
    header_idx = -1
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s.startswith("|"):
            continue
        low = s.lower()
        # Header heuristic: pipe row that names recognizable B-roll columns.
        if ("search term" in low) or ("timecode" in low and "description" in low):
            header_idx = i
            break

    if header_idx < 0:
        return ""

    # Walk forward collecting contiguous table rows (allow blank lines between rows? no — agents emit them solid).
    end_idx = header_idx
    for j in range(header_idx, n):
        if lines[j].strip().startswith("|"):
            end_idx = j
        else:
            break

    block = "\n".join(lines[header_idx:end_idx + 1]).strip()
    # Require at least one data row beyond header + separator.
    data_rows = [
        ln for ln in block.splitlines()
        if ln.strip().startswith("|") and not ln.strip().startswith("|---")
        and "search term" not in ln.lower() and "timecode" not in ln.lower()
    ]
    if not data_rows:
        return ""
    return block


def _extract_animation_suggestion_rows(script_text: str) -> list:
    """
    Parse the '## Animation Suggestions ...' section of a script into
    broll-row-shaped dicts that downstream Grok video generation can consume.

    Recognized headings (case-insensitive, allow any heading level):
        ## Animation Suggestions
        ## Animation Suggestions for Complex Concepts
        ### Animations / Animation Ideas

    Each '- bullet' becomes one row. Bullets shaped like
        '- AI hiding in apps: overlay glowing AI nodes …'
    are split on the first colon into search_term (the label) and description
    (the animation prompt). Bullets without a colon use the whole text for
    both fields.

    Returns a list of dicts with the same shape as B-roll table rows so the
    Grok worker and the B-roll selection UI can treat them identically:
        {timecode, search_term, description, scene_context}
    The scene_context is set to 'Animation Suggestion' so they're visually
    distinguishable from real B-roll rows.
    """
    if not script_text:
        return []

    lines = script_text.splitlines()
    # Find heading
    heading_re = re.compile(
        r'^\s{0,3}#{1,6}\s+animation\s+(?:suggestions?|ideas?)\b',
        re.IGNORECASE,
    )
    start = -1
    for i, ln in enumerate(lines):
        if heading_re.match(ln):
            start = i + 1
            break
    if start < 0:
        return []

    # Walk forward until next heading (any level) or EOF
    bullets: list[str] = []
    for ln in lines[start:]:
        if re.match(r'^\s{0,3}#{1,6}\s+\S', ln):
            break
        s = ln.strip()
        if not s:
            continue
        # Accept '- ', '* ', '+ ' bullets and numbered bullets like '1. '
        m = re.match(r'^[-*+]\s+(.+)$', s)
        if not m:
            m = re.match(r'^\d+[\.\)]\s+(.+)$', s)
        if not m:
            continue
        text = m.group(1).strip().strip('*_').strip()
        if text:
            bullets.append(text)

    rows = []
    for b in bullets:
        if ':' in b:
            label, prompt = b.split(':', 1)
            label = label.strip().strip('*_').strip()
            prompt = prompt.strip().strip('*_').strip()
        else:
            label = b
            prompt = b
        if not label and not prompt:
            continue
        rows.append({
            'timecode': '',
            'search_term': label or prompt,
            'description': prompt or label,
            'scene_context': 'Animation Suggestion',
        })
    return rows


def _animation_rows_to_markdown(rows: list) -> str:
    """Render synthetic Animation Suggestion rows as a labeled markdown
    table that matches the B-roll table schema, so the GUI's existing
    table renderer / selection logic can pick them up without changes."""
    if not rows:
        return ""
    out = [
        "**🎞️ Animation Suggestions (for Grok video generation)**",
        "",
        "| Timecode | Search Term | Description | Scene Context |",
        "|----------|-------------|-------------|---------------|",
    ]
    for r in rows:
        def _cell(v: str) -> str:
            return (v or "").replace("|", "\\|").replace("\n", " ").strip()
        out.append(
            f"| {_cell(r.get('timecode'))} "
            f"| {_cell(r.get('search_term'))} "
            f"| {_cell(r.get('description'))} "
            f"| {_cell(r.get('scene_context'))} |"
        )
    return "\n".join(out) + "\n"


@app.after_request
def add_no_cache_headers(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


EMOTION_BY_VARIATION = {
    1: "ANGRY/FRUSTRATED",
    2: "SHOCKED/SURPRISED",
    3: "SCARED/WORRIED",
    4: "EXCITED/ENERGETIC",
    5: "SKEPTICAL/DOUBTFUL",
    6: "DETERMINED/INTENSE",
}


def _safe_title_for_paths(script_title: str) -> str:
    """Normalize script title to filesystem-safe folder/file name."""
    normalized = (script_title or '').strip()
    normalized = re.sub(r'^\s*#\s*', '', normalized)
    normalized = re.sub(r'^\s*Direct\s+Video\s*-\s*', '',
                        normalized, flags=re.IGNORECASE)
    # Strip Visual Cue / Heading-style label prefixes that occasionally leak
    # in when title extraction falls back to a non-title line.
    normalized = re.sub(
        r'^\s*(?:VISUAL\s*CUE|HEADING|VISUAL|B-?ROLL|HOOK|SUMMARY|HOST)\s*[:\-]\s*',
        '', normalized, flags=re.IGNORECASE)
    safe_title = re.sub(r'[<>:"/\\|?*\x00-\x1F]', '', normalized)
    safe_title = re.sub(r'\s+', '_', safe_title).strip('_.')
    # macOS/APFS allows 255 bytes per path component but the script also
    # appends suffixes ("_curls.sh", "_heygen_curls.json", etc.) so cap at
    # 80 chars and trim back to a word boundary to keep names readable.
    _MAX_COMPONENT = 80
    if len(safe_title) > _MAX_COMPONENT:
        _trim = safe_title[:_MAX_COMPONENT]
        _last_us = _trim.rfind('_')
        if _last_us > _MAX_COMPONENT // 2:
            _trim = _trim[:_last_us]
        safe_title = _trim.strip('_.') or safe_title[:_MAX_COMPONENT]
    return safe_title or "untitled_script"


def _extract_script_title_for_output(script_text: str, fallback: str = "Untitled Script") -> str:
    """Extract a stable script title from generated markdown content."""
    text = script_text or ""

    # HIGHEST priority: explicit "Title: ..." line (plain or **Title:** Foo).
    # Wins over per-chapter Heading: lines and any H1/Chapter-1 fallback.
    title_match = re.search(
        r'^[ \t]*\**[ \t]*Title[ \t]*\**[ \t]*:[ \t]*\**[ \t]*(.+?)[ \t]*\**[ \t]*$',
        text,
        re.MULTILINE | re.IGNORECASE,
    )
    if title_match:
        title = title_match.group(1).strip().strip('*').strip()
        if title:
            return title

    direct_video_match = re.search(
        r'^\s*#\s*Direct\s+Video\s*-\s*(.+)$',
        text,
        re.MULTILINE | re.IGNORECASE,
    )
    if direct_video_match:
        return direct_video_match.group(1).strip() or fallback

    heading_match = re.search(r'^\s*Heading:\s*(.+)$',
                              text, re.MULTILINE | re.IGNORECASE)
    if heading_match:
        _val = heading_match.group(1).strip().strip('*').strip()
        # Skip chapter / structural / direction labels that occasionally
        # appear as the first Heading: line in malformed agent output.
        if _val and not re.match(
            r'^(?:chapter\s+\d+|visual\s*cue|b-?roll|host|narrator|hook|summary|scene|transition|cut\s+to|fade\s+(?:in|out)|voice\s*over|vo)\b',
            _val, re.IGNORECASE,
        ):
            return _val

    # Pick the first H1 that isn't a structural label / chapter marker.
    _H1_SKIP_RE = re.compile(
        r'^\s*(?:chapter\s+\d+|visual\s*cue|b-?roll|host|narrator|hook|summary|scene|transition|cut\s+to|fade\s+(?:in|out)|voice\s*over|vo|opening\s+hook|final\s+hook|hook\s+options|flow\s+analysis|analysis\s+report|hook\s+summary|thumbnail|demo\s+package|youtube\s+details|heygen|curl\s+commands)\b',
        re.IGNORECASE,
    )
    for _h1 in re.finditer(r'^#+\s+(.+)$', text, re.MULTILINE):
        candidate = _h1.group(1).strip()
        # Normalize: strip leading emojis + bold/italic wrappers before testing.
        _norm = re.sub(r'^[^\w]+', '', candidate)
        _norm = re.sub(r'^[\*_]+\s*', '', _norm)
        if _H1_SKIP_RE.match(_norm):
            continue
        title = re.sub(r'^\s*Direct\s+Video\s*-\s*',
                       '', candidate, flags=re.IGNORECASE)
        return title or fallback

    for raw_line in text.splitlines()[:20]:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(("#", "*", "-", "[")):
            continue
        # Never treat the machine id lines as a title.
        if _SCRIPT_ID_RE.match(line) or _SCRIPT_VERSION_RE.match(line):
            continue
        if all(c in "_=-~" for c in line):
            continue
        if len(line) > 150:
            continue
        return line

    return fallback


# --- Script identity: permanent collection id + per-processing version -------
# Both live as plain labeled lines directly under the Title: line so they
# survive Word export / round-trips. Script-ID is assigned once and never
# changes (Grok videos accumulate under it). Script-Version bumps on every
# processing run; all other artifacts are tied to the current version.
_SCRIPT_ID_RE = re.compile(
    r'^[ \t]*\**[ \t]*Script-ID[ \t]*\**[ \t]*:[ \t]*\**[ \t]*([A-Za-z0-9\-]+)',
    re.MULTILINE | re.IGNORECASE,
)
_SCRIPT_VERSION_RE = re.compile(
    r'^[ \t]*\**[ \t]*Script-Version[ \t]*\**[ \t]*:[ \t]*\**[ \t]*([A-Za-z0-9\-]+)',
    re.MULTILINE | re.IGNORECASE,
)
_TITLE_LINE_RE = re.compile(
    r'^[ \t]*\**[ \t]*Title[ \t]*\**[ \t]*:', re.IGNORECASE)


def _new_ld_id(prefix: str) -> str:
    """Short, URL/blob-safe id, e.g. 'ld-9f3a1c7b22' or 'v-4b8e0a17de'."""
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def _parse_script_ids(text: str) -> "tuple[Optional[str], Optional[str]]":
    """Return (script_id, version_id) found in the script, else (None, None)."""
    t = text or ""
    sid = _SCRIPT_ID_RE.search(t)
    vid = _SCRIPT_VERSION_RE.search(t)
    return (sid.group(1) if sid else None, vid.group(1) if vid else None)


def _ensure_script_ids(
    text: str,
    bump_version: bool = False,
    script_id: "Optional[str]" = None,
    version_id: "Optional[str]" = None,
) -> "tuple[str, str, str]":
    """Ensure Script-ID (permanent) + Script-Version lines sit directly under
    the Title: line. Returns (new_text, script_id, version_id).

    - script_id/version_id, when given, are forced onto the text (used to
      re-stamp a script after agents may have stripped the lines, keeping the
      ids stable across a processing run).
    - Otherwise: missing Script-ID -> a fresh permanent id; missing
      Script-Version or bump_version=True -> a fresh version (processing runs
      pass bump_version=True; manual edits never reach here).
    Existing id lines are rewritten in place (de-duplicated).
    """
    t = text or ""
    cur_id, cur_version = _parse_script_ids(t)
    script_id = script_id or cur_id or _new_ld_id("ld")
    if version_id:
        pass
    elif bump_version or not cur_version:
        version_id = _new_ld_id("v")
    else:
        version_id = cur_version

    lines = t.split("\n")
    # Drop any existing id lines so we reinsert a single clean pair.
    kept = [ln for ln in lines
            if not _SCRIPT_ID_RE.match(ln) and not _SCRIPT_VERSION_RE.match(ln)]

    # Insert right after the Title: line if present, else at the very top.
    insert_at = 0
    for i, ln in enumerate(kept[:40]):
        if _TITLE_LINE_RE.match(ln):
            insert_at = i + 1
            break
    id_lines = [f"Script-ID: {script_id}", f"Script-Version: {version_id}"]
    new_lines = kept[:insert_at] + id_lines + kept[insert_at:]
    return ("\n".join(new_lines), script_id, version_id)


def _ensure_title_heading(text: str, title: str) -> str:
    """Keep a '# Title' heading at the top of a processed script.

    The voiceovers and explainer projects are found by the script's title. On
    2026-11-29 the shorten agent turned '# Can AI Benchmarks…' into
    '**Can AI Benchmarks…**'; the next load from the cloud then read the first
    section heading ('FINAL HOOK') as the title, so the explainer made from the
    shortened script vanished and a second one was built under 'FINAL HOOK'.
    A bold or plain title line becomes '# Title'; a missing one is added."""
    title = (title or "").strip()
    if not title or title == "Untitled Script":
        return text
    norm = lambda v: re.sub(r"\s+", " ", re.sub(r"[*_#`]+", "", v or "")).strip().lower()
    lines = (text or "").split("\n")
    for i, ln in enumerate(lines[:40]):
        st = ln.strip()
        if not st or _SCRIPT_ID_RE.match(ln) or _SCRIPT_VERSION_RE.match(ln):
            continue
        head = re.match(r"^#{1,6}\s+(.*)$", st)
        if head and norm(head.group(1)) == norm(title):
            return text
        if _TITLE_LINE_RE.match(ln) and norm(ln.split(":", 1)[1]) == norm(title):
            return text
        if norm(st) == norm(title):
            lines[i] = f"# {title}"
            return "\n".join(lines)
        break
    return f"# {title}\n\n" + (text or "").lstrip()


async def _save_script_md_and_docx(script_title: str, script_content: str) -> tuple[Optional[str], Optional[str]]:
    """Save script outputs as .md and .docx in {run_folder}/Script/."""
    run_dir = _get_run_output_dir(script_title, create=True)
    script_dir = run_dir / "Script"
    script_dir.mkdir(parents=True, exist_ok=True)
    safe_title = _safe_title_for_paths(script_title)

    md_path = script_dir / f"{safe_title}.md"
    md_path.write_text(script_content or "", encoding="utf-8")

    docx_path = script_dir / f"{safe_title}.docx"
    try:
        sys.path.insert(0, str(Path(__file__).parent.parent / "console_ui"))
        from word_processing import convert_markdown_to_word

        await convert_markdown_to_word(
            markdown_content=script_content or "",
            output_file_path=str(docx_path),
            template_path=None,
            title=script_title,
        )
        return str(md_path), str(docx_path)
    except Exception as e:
        logger.warning(f"⚠️ Could not save DOCX output: {e}")
        return str(md_path), None


def _make_thumbnail_generator(output_dir=None, engine=None):
    """The thumbnail generator for a run.

    "grok" (default): tools/media/grok_thumbnail_generator.py, Grok Imagine
    renders in the channel's style from the reference thumbnails in
    tools/media/thumbnail_refs/. "gemini": the classic emotional generator.
    SCRIPTCRAFT_THUMBNAIL_ENGINE sets the default; the Thumbnails tool can pick
    per run. Falls back to Gemini when Grok can't start (for example, no xAI key).
    """
    choice = (engine or os.getenv("SCRIPTCRAFT_THUMBNAIL_ENGINE") or "grok").strip().lower()
    if choice != "gemini":
        try:
            from tools.media.grok_thumbnail_generator import GrokThumbnailGenerator
            gen = GrokThumbnailGenerator(output_dir=output_dir)
            logger.info(f"🖼️ Thumbnail engine: Grok Imagine ({gen.model}), "
                        f"{len(gen.refs)} style references")
            return gen
        except Exception as e:
            logger.warning(f"⚠️ Grok thumbnail generator unavailable ({e}); using Gemini")
    from tools.media.emotional_thumbnail_generator import EmotionalThumbnailGenerator
    logger.info("🖼️ Thumbnail engine: Gemini (classic)")
    return EmotionalThumbnailGenerator(output_dir=output_dir) if output_dir \
        else EmotionalThumbnailGenerator()


def _guess_emotion_from_filename(filename: str) -> str:
    """Infer variation emotion label from filename pattern like *_v2_*.png."""
    match = re.search(r'_v(\d+)_', filename)
    if not match:
        return "EXISTING THUMBNAIL"
    return EMOTION_BY_VARIATION.get(int(match.group(1)), "EXISTING THUMBNAIL")


def _collect_all_thumbnail_entries(script_title: str, thumbnail_results: dict | None = None) -> list[dict]:
    """Return all thumbnails present in the script's thumbnails directory."""
    thumbnail_results = thumbnail_results or {}
    generated_variations = thumbnail_results.get("variations") or []
    output_dir_hint = thumbnail_results.get("output_dir")

    thumbnail_dir = None
    if output_dir_hint:
        thumbnail_dir = Path(output_dir_hint)
    else:
        thumbnail_dir = _get_run_output_dir(
            script_title, create=False) / "thumbnails"

    generated_by_filename = {}
    for variation in generated_variations:
        filename = variation.get("filename")
        if not filename and variation.get("filepath"):
            filename = Path(variation.get("filepath")).name
        if filename:
            generated_by_filename[filename] = variation

    if not thumbnail_dir.exists() or not thumbnail_dir.is_dir():
        return []

    image_paths = sorted(
        [
            p for p in thumbnail_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}
        ],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    thumbnails = []
    for image_path in image_paths:
        variation = generated_by_filename.get(image_path.name, {})
        thumbnails.append({
            "emotion": variation.get("emotion") or variation.get("mood") or _guess_emotion_from_filename(image_path.name),
            "text": variation.get("text") or variation.get("thumbnail_text") or "Existing thumbnail",
            "filename": image_path.name,
        })

    return thumbnails


def _extract_thumbnail_hook_text_options(hook_result: dict | None = None, script_text: str = "") -> list[str]:
    """Extract up to three thumbnail hook text options from hook agent result or script text blocks."""
    hook_result = hook_result or {}

    options: list[str] = []

    direct_options = hook_result.get("thumbnail_hook_text_options") or []
    if isinstance(direct_options, list):
        for option in direct_options:
            text = (option or "").strip().strip('"').strip()
            if text and text not in options:
                options.append(text)

    direct_single = (hook_result.get("thumbnail_hook_text")
                     or "").strip().strip('"').strip()
    if direct_single and direct_single not in options:
        options.append(direct_single)

    if options:
        return options[:3]

    def _add_option(text: str):
        cleaned = (text or "").strip().strip('"').strip()
        if cleaned and cleaned not in options:
            options.append(cleaned)

    raw_candidates = [
        hook_result.get("full_response", ""),
        hook_result.get("raw_response", ""),
        script_text,
    ]

    for raw in raw_candidates:
        if not raw:
            continue

        numbered = re.findall(
            r'THUMBNAIL_HOOK_TEXT_(\d+)\s*:\s*"?([^"\n]+)"?',
            raw,
            flags=re.IGNORECASE,
        )
        if numbered:
            for _, text in sorted(numbered, key=lambda item: int(item[0])):
                _add_option(text)
            if options:
                return options[:3]

        match = re.search(
            r'THUMBNAIL_HOOK_TEXT\s*:\s*"?([^"\n]+)"?',
            raw,
            flags=re.IGNORECASE,
        )
        if match:
            _add_option(match.group(1))
            if options:
                return options[:3]

    return options[:3]


def _extract_thumbnail_hook_text(hook_result: dict | None = None, script_text: str = "") -> str:
    """Extract the first available thumbnail hook text option."""
    options = _extract_thumbnail_hook_text_options(
        hook_result=hook_result,
        script_text=script_text,
    )
    return options[0] if options else ""


class ConsoleCapture:
    """Captures console output and redirects to progress streamer"""

    def __init__(self, streamer):
        self.streamer = streamer
        self.original_stdout = sys.stdout
        self.buffer = []
        self.long_operation_start = None
        self.last_chapter_revision = None
        self.last_progress = None  # v3: lets "[maf]" lines show at the current progress

    def write(self, message):
        """Write to both original stdout and the progress streamer"""
        if not message.strip():
            return

        # Debug: Add marker to identify when write method is called
        if "TEST 5" in message or "Minimal rapid" in message:
            self.original_stdout.write(f"🔍 WRITE DEBUG: {message.strip()}\n")
            self.original_stdout.flush()

        # Write to original stdout first
        self.original_stdout.write(message)
        self.original_stdout.flush()

        # Filter Azure SDK noise that can cause blocking
        if self._should_filter_azure_sdk_logging(message):
            return

        # Extract progress and send to web interface
        progress = self._extract_progress(message)
        if progress is not None:
            if 0 <= progress < 100:  # never replay a finished or failed state
                self.last_progress = progress
        elif "[maf]" in message:
            # v3: MAF hosted-agent lines (which agent ran, its web searches, timing)
            # are shown at the current progress instead of being dropped.
            progress = self.last_progress
        if progress is not None and self.streamer:
            # Only send updates when we have explicit progress values
            try:
                self.streamer.send_update(message.strip(), progress)
            except Exception as e:
                self.original_stdout.write(
                    f"⚠️ Stream update failed: {e}\n")
                self.original_stdout.flush()
        # Don't send messages without progress - they would default to 50%

    def _track_long_operations(self, message):
        """Track when long operations start for timing purposes"""
        import time

        # Track when chapter revision starts
        if "Reviewing Chapter" in message and "revision failed" not in message:
            chapter_match = re.search(r'Chapter (\d+)', message)
            if chapter_match:
                chapter_num = int(chapter_match.group(1))
                self.last_chapter_revision = {
                    'chapter': chapter_num,
                    'start_time': time.time()
                }

        # Track other long operations
        elif any(phrase in message for phrase in [
            "Script Reviewer", "Script review", "Reviewing", "Revising"
        ]) and "failed" not in message and "completed" not in message:
            if self.long_operation_start is None:
                self.long_operation_start = time.time()

    def _enhance_message_with_timing(self, primary_text, fallback_text):
        """Add timing information to progress messages"""
        import time

        msg = primary_text if len(primary_text) > 10 else fallback_text

        # Add elapsed time for chapter revisions
        if self.last_chapter_revision and "revised" in msg:
            elapsed = time.time() - self.last_chapter_revision['start_time']
            if elapsed > 30:  # Only show timing after 30 seconds
                chapter_num = self.last_chapter_revision['chapter']
                mins, secs = divmod(int(elapsed), 60)
                if mins > 0:
                    msg = f"{msg} (Chapter {chapter_num} took {mins}m {secs}s)"
                else:
                    msg = f"{msg} (Chapter {chapter_num} took {secs}s)"

        # Add elapsed time for other long operations
        elif self.long_operation_start and any(phrase in msg for phrase in [
            "reviewing", "revising", "processing"
        ]):
            elapsed = time.time() - self.long_operation_start
            if elapsed > 60:  # Show timing after 1 minute
                mins, secs = divmod(int(elapsed), 60)
                msg = f"{msg} (running {mins}m {secs}s)"

        return msg

    def _should_filter_initialization_message(self, message):
        """Filter out initialization messages not relevant to script work"""
        initialization_patterns = [
            "TournamentAgentClient initialized",
            "TournamentAgent model client created",
            "AITipsAgentClient initialized",
            "AITipsAgent model client created",
            "📡 AUTOGEN SYSTEM TRACE: Initializing agents",
            "🤖 AUTOGEN SYSTEM TRACE: Creating model clients",
            "🎯 AUTOGEN SYSTEM TRACE: System fully initialized"
        ]

        return any(pattern in message for pattern in initialization_patterns)

    def _should_filter_azure_sdk_logging(self, message):
        """Filter out Azure AI SDK internal logging that can block operations"""
        # Only filter very specific Azure SDK internal messages that cause blocking
        blocking_patterns = [
            "INFO - ManagedIdentityCredential will use IMDS",
            "INFO - Request URL:",
            "Request method:",
            "Request headers:",
            "No body was attached to the request",
            "A body is sent with the request",
            "INFO - Response status:",
            "Response headers:",
            "INFO - DefaultAzureCredential acquired a token",
            "User-Agent': 'azsdk-python-identity",
            "User-Agent': 'AIProjectClient azsdk-python-ai-agents",
            "Authorization': 'REDACTED'",
            "x-ms-client-request-id':",
            "Content-Type': 'application/json'",
            "openai-processing-ms':",
            "Date': 'Fri, 26 Sep 2025",
            "No environment configuration found."
        ]

        # Keep important workflow messages even if they contain Azure terms
        important_workflow_patterns = [
            "STEP 1:", "STEP 2:", "STEP 3:", "STEP 4:",
            "Topic enhanced", "Chapter", "Script", "Writing", "Reviewing", "Revising",
            "completed", "revised", "Assembling", "WORKFLOW", "DEBUG:"
        ]

        # Don't filter if it's an important workflow message
        if any(pattern in message for pattern in important_workflow_patterns):
            return False

        return any(pattern in message for pattern in blocking_patterns)

    def _extract_progress(self, message):
        """
        Extract progress based on actual workflow messages.

        Progress Distribution (matches actual workflow timeline):
        - 0-10%: Initialization (system startup)
        - 10-20%: Topic Enhancement (STEP 1)
        - 20-30%: Start Chapter Writing (STEP 2 begins)
        - 30-55%: Chapter Writing Progress (based on completed chapters)
        - 55-65%: Script Review (STEP 3)
        - 65-80%: Chapter-by-Chapter Review Progress
        - 80-83%: YouTube Metadata
        - 83-86%: B-roll Search Terms
        - 86-89%: Demo Packages
        - 89-90%: B-roll Terms (second generation)
        - 90-100%: Thumbnail Generation & Completion
        """
        import re

        # ========== INITIALIZATION (0-10%) ==========
        if "Starting script creation" in message:
            return 1
        elif "Initializing script creation system" in message:
            return 3
        elif "Console capture test" in message:
            return 5
        elif "Creating EnhancedAutoGenSystem" in message:
            return 6
        elif "Initializing Enhanced AutoGen" in message:
            return 7
        elif "All 6 agents initialized successfully" in message:
            return 10

        # ========== PRO single-pass path (8-90%) ==========
        elif "Pro mode" in message:
            return 8
        elif "PRO SINGLE-PASS SCRIPT WRITER" in message:
            return 12
        elif ("writing the ENTIRE script" in message
              or "Pro writer:" in message
              or "Loading the golden reference" in message):
            return 18
        elif "📝 writing" in message:  # streaming word-count ticks
            return 55
        elif "Pro script complete" in message:
            return 90

        # ========== STEP 1: TOPIC ENHANCEMENT (10-20%) ==========
        elif "STEP 1: Topic Enhancement" in message or "Topic Enhancement & Chapter Planning" in message:
            return 12
        elif "Running Script-Topic-Assistant-Agent" in message:
            return 14
        elif "Topic enhanced" in message and "chars" in message:
            return 20

        # Chapter extraction debug and breakdown display (20-21%)
        elif "DEBUG: Found" in message and "chapter matches" in message:
            return 20  # Show debug info right after topic enhanced
        elif "Raw Match" in message or "Skipped:" in message or "Trimming from" in message:
            return 20  # Show all debug messages
        elif "Chapter Planning Complete [21%]" in message:
            return 21
        elif "📋 CHAPTER BREAKDOWN:" in message:
            return 21
        elif "Chapter" in message and ":" in message and "/" not in message and "completed" not in message:
            # Matches "Chapter 1: Title" but not "Chapter 1/5" or "Chapter 1 completed"
            return 21

        # ========== STEP 2: CHAPTER WRITING (20-55%) ==========
        elif "STEP 2: Chapter-by-Chapter Script Writing" in message:
            return 22
        elif "Fetching style references" in message:
            return 24
        elif "Retrieved transcript style references" in message:
            return 26

        # Filter out "Writing Chapter X/Y" - don't update progress when starting
        elif "Writing Chapter" in message and "/" in message:
            return None  # Don't change progress while starting to write

        # Track individual chapter completion ONLY when done (26% to 55%)
        elif "Chapter" in message and "completed" in message and "chars" in message:
            match = re.search(r'Chapter (\d+)/(\d+)', message)
            if match:
                completed_num, total = int(match.group(1)), int(match.group(2))
                # Progress from 26% to 55%
                chapter_progress = int(26 + (completed_num * 29 / total))
                return min(chapter_progress, 55)
            return 40

        elif "Combined all" in message and "chapters into full script" in message:
            return 55

        # ========== STEP 3: SCRIPT REVIEW (55-80%) ==========
        elif "STEP 3: Script Review" in message:
            return 57
        elif "Running Script-Review-Agent" in message and "Script-Review-Agent" in message:
            return 59
        elif "Script reviewed" in message and "chars" in message:
            return 62
        elif "Retrying with chapter-by-chapter revision" in message:
            return 64

        # Filter out "Reviewing Chapter X/Y" - don't update progress when starting
        elif "Reviewing Chapter" in message and "/" in message:
            return None  # Don't change progress while starting review

        # Reviewer debug output (show what reviewer returned)
        elif "🔍 DEBUG - Reviewer Response Preview" in message:
            return 65  # Show during review phase
        elif "Contains '" in message and "': " in message:
            return 65  # Show debug checks

        # Track chapter-by-chapter review progress ONLY when complete (65% to 78%)
        elif "Chapter" in message and "revised" in message and "chars" in message:
            match = re.search(r'Chapter (\d+)/(\d+)', message)
            if match:
                completed_num, total = int(match.group(1)), int(match.group(2))
                # Progress from 65% to 78%
                review_progress = int(65 + (completed_num * 13 / total))
                return min(review_progress, 78)
            return 70

        elif "Assembling" in message and "revised chapters" in message:
            return 79
        elif "All" in message and "chapters revised individually" in message:
            return 80

        # Step 3 failure/skip paths (previously invisible to the UI)
        elif "Script Review failed or timed out" in message:
            return 58
        elif "FALLBACK: Skipping review" in message:
            return 58
        elif "revision failed, using original" in message:
            return 70
        elif "Script Review skipped" in message:
            return 80

        # Review feedback summary
        elif "📋 REVIEW FEEDBACK SUMMARY" in message:
            return 80
        elif "Total chapters reviewed:" in message:
            return 80
        elif "Full review feedback saved to:" in message:
            return 80

        # ========== STEP 3.5: QUOTES & STATISTICS (80-81%) ==========
        elif "STEP 3.5: Quotes & Statistics Generation" in message:
            return 80
        elif "Quotes & Statistics generated" in message and "chars" in message:
            return 81
        elif "Quotes/Stats generation failed" in message:
            return 81
        elif "Exception in Quotes/Stats generation" in message:
            return 81
        elif "Continuing workflow without quotes/stats" in message:
            return 81
        elif "Quotes & Statistics section inserted" in message:
            return 81

        # ========== STEP 4: HOOK & SUMMARY (81-83%) ==========
        elif "STEP 4: Hook & Summary Generation" in message:
            return 81
        elif "Hook generated" in message and "chars" in message:
            return 82
        elif "Summary generated" in message and "chars" in message:
            return 82
        elif "Hook prepended to script" in message:
            return 82
        elif "Summary appended to script" in message:
            return 83

        # ========== POST-PROCESSING (83-90%) ==========
        elif "SEQUENTIAL WORKFLOW COMPLETED" in message:
            return 83
        elif "Script enhanced with formatting" in message:
            return 83

        # YouTube Metadata (83-85%)
        elif "Generating YouTube upload metadata" in message:
            return 83
        elif "YouTube metadata generated" in message:
            return 85

        # B-roll Search Terms (85-87%)
        elif "Generating B-roll search terms" in message:
            return 85
        elif "B-roll table generated" in message:
            return 87

        # Demo Packages (87-90%)
        elif "Creating demo packages" in message:
            return 88
        elif "Demo packages generated" in message:
            return 90

        # ========== THUMBNAIL GENERATION (90-100%) ==========
        elif "Generating" in message and "thumbnail" in message:
            return 92
        elif "Generated" in message and "thumbnails" in message:
            return 98
        elif "Script creation completed" in message:
            return 100

        return None  # Don't change progress for unrecognized messages

    def flush(self):
        self.original_stdout.flush()

    def fileno(self):
        """Return file descriptor for compatibility"""
        return self.original_stdout.fileno()

    def isatty(self):
        """Return whether this is a terminal"""
        return self.original_stdout.isatty()

    def readable(self):
        """Return whether file is readable"""
        return False

    def writable(self):
        """Return whether file is writable"""
        return True

    def seekable(self):
        """Return whether file is seekable"""
        return False

    def __getattr__(self, name):
        """Delegate unknown attributes to original stdout"""
        return getattr(self.original_stdout, name)


class ProgressStreamer:
    """Handles Server-Sent Events progress streaming"""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.queue = queue.Queue()
        self.result = None
        self.done = False

    def send_update(self, message: str, progress: int = None):
        """Send a progress update"""
        # Don't send updates with no progress - they would reset to default
        if progress is None:
            return

        # Treat progress<0 as a terminal failure so the SSE stream closes and
        # the UI spinner stops (otherwise the client waits forever).
        is_terminal = (progress == 100) or (progress is not None and progress < 0)
        update = {
            "message": message,
            "progress": progress,
            "timestamp": time.time(),
            "done": is_terminal,
            "error": progress is not None and progress < 0,
        }

        try:
            logger.info(
                f"🔍 send_update: putting message in queue for session {self.session_id}")
            self.queue.put(json.dumps(update))
            logger.info(f"🔍 send_update: message queued successfully")
            if is_terminal:
                logger.info(
                    f"🔍 send_update: marking done=True for session {self.session_id} (progress={progress})")
                self.done = True
            logger.info(f"🔍 send_update: method completed successfully")
        except Exception as e:
            logger.error(f"Failed to send update: {e}")


def _artifact_stages(result: dict) -> set:
    """Pipeline stages a finished run's artifacts show it ran.

    Keys match the data-stage attributes of the Pipeline reference panel in
    templates/index.html. Hook, Shorten, Flow, Grok Imagine and HeyGen are also
    recorded where they succeed, because some leave no artifact behind.
    """
    stages = set()
    if result.get("broll_table") or result.get("broll_rows"):
        stages.add("broll_table")
    if result.get("broll_images"):
        stages.add("broll_images")
    if result.get("grok_videos"):
        stages.add("grok")
    if result.get("curl_commands"):
        stages.add("heygen")
    if result.get("youtube_details"):
        stages.add("youtube")
    if result.get("demo_packages"):
        stages.add("demo")
    if result.get("flow_analysis_report"):
        stages.add("flow")
    return stages


async def process_script_creation(session_id, topic, audience, tone,
                                  video_length, production_type, goals,
                                  quick_test=False, checkboxes=None,
                                  heygen_template_id="", heygen_api_key="",
                                  heygen_voice_id="", grok_api_key="",
                                  description="", script_format="teaching",
                                  pro_writer="classic"):
    """Clean script creation with only console capture"""
    logger.info(f"🎬 SCRIPT CREATION STARTED: session={session_id}")
    _stages_run = set()  # stages this run completed (Pipeline reference panel)
    if quick_test:
        logger.info("⚡ QUICK TEST: 1-chapter mode enabled")

    # Default to script only if no checkboxes provided
    if checkboxes is None:
        checkboxes = {"script": True}

    try:
        if session_id not in progress_streams:
            logger.error(f"❌ Session {session_id} not found!")
            return

        streamer = progress_streams[session_id]
        resolved_script_title = topic
        run_output_dir = _get_run_output_dir(
            resolved_script_title, create=True)

        # Initial progress
        streamer.send_update("🚀 Initializing script creation system...", 5)

        # Import the system
        from linedrive_azure.agents.enhanced_autogen_system import (
            EnhancedAutoGenSystem
        )

        # Set up console capture
        console_capture = ConsoleCapture(streamer)
        original_stdout = sys.stdout

        # Note: Removed background progress updater thread as it was
        # interfering with message-based progress tracking

        try:
            # Redirect stdout to capture console output
            sys.stdout = console_capture

            # Send a test message to verify streaming works
            streamer.send_update(
                "🧪 Console capture test - starting script creation", 5)

            # Initialize system (this will be captured). Pro mode uses no
            # agents, so run it quietly (verbose=False) and print a Pro-specific
            # line instead of the multi-agent initialization chatter.
            _is_pro = (script_format == "pro")
            if _is_pro:
                system = EnhancedAutoGenSystem(
                    verbose=False, script_format=script_format)
            else:
                print("🔧 Creating EnhancedAutoGenSystem...")
                system = EnhancedAutoGenSystem(
                    verbose=True, script_format=script_format)
                print(f"🔧 All 6 agents initialized successfully "
                      f"(format: {script_format})")

            # Run the workflow with timeout to prevent hanging
            print("🚀 Starting script workflow with 20-minute timeout...")

            # DEBUG: Add detailed logging for hang investigation
            print("🔍 DEBUG: About to call async workflow method")
            print(f"📋 Checkboxes received: {checkboxes}")
            print(f"🎯 quick_test: {quick_test}, topic: {topic[:50]}...")
            print(
                f"🔍 DEBUG: Current thread: {threading.current_thread().name}")
            print(
                f"🔍 DEBUG: ConsoleCapture active: {isinstance(sys.stdout, ConsoleCapture)}")

            # Style memory: prepend recent saved scripts as a style reference so
            # the Script Writer keeps new scripts consistent in voice, structure,
            # and pacing. Built into a LOCAL copy of the brief only — the pure
            # `description` is what gets persisted, so style refs never
            # recursively feed themselves back into future generations.
            topic_description = description or ""
            try:
                _style_block = _build_style_context_block()
                if _style_block:
                    topic_description = (
                        (topic_description + _style_block)
                        if topic_description else _style_block.strip())
            except Exception as _e:
                logger.warning(f"⚠️ style context build failed: {_e}")

            try:
                print("🔍 DEBUG: Calling asyncio.wait_for with async method")
                result = await asyncio.wait_for(
                    system.run_complete_script_workflow_sequential(
                        script_topic=topic,
                        topic_description=topic_description,
                        audience=audience,
                        tone=tone,
                        script_length=video_length,
                        max_chapters=1 if quick_test else 8,
                        hook_summary=checkboxes.get("hook_summary", False),
                        script_format=script_format,
                        pro_writer=pro_writer,
                    ),
                    # 20 minutes - accounts for Script Writer (~5min) + Script Review (~12min)
                    timeout=1200
                )
                print("🔍 DEBUG: Async workflow completed successfully")
                if isinstance(result, dict) and result.get("hook_generated"):
                    _stages_run.add("hook")

            except asyncio.TimeoutError:
                print("🔍 DEBUG: AsyncIO timeout occurred")
                print("⚠️ Workflow timeout - using fallback approach")
                streamer.send_update(
                    "⚠️ Script creation taking longer than expected, "
                    "trying alternative approach...", 85
                )

                # Fallback: Create a simpler script without revision
                result = {
                    "success": False,
                    "error": "Workflow timeout - chapter revision taking too long",
                    "timeout": True
                }
            except asyncio.TimeoutError:
                print("⚠️ Workflow timeout - using fallback approach")
                streamer.send_update(
                    "⚠️ Script creation taking longer than expected, "
                    "trying alternative approach...", 85
                )

                # Fallback: Create a simpler script without revision
                result = {
                    "success": False,
                    "error": "Workflow timeout - chapter revision taking too long",
                    "timeout": True
                }

        finally:
            # Always restore stdout
            sys.stdout = original_stdout

        # Debug: Check what we actually got
        print(f"🔍 DEBUG: Result type: {type(result)}")
        if isinstance(result, dict):
            print(f"🔍 DEBUG: Result keys: {list(result.keys())}")
        else:
            print(f"🔍 DEBUG: Result value: {result}")
            # Convert string result to error format
            result = {"success": False, "error": str(result)}

        if result.get("success"):
            # EXACT COPY OF WORKING CONSOLE UI LOGIC
            print(f"\n🎉 COMPLETE 4-AGENT WORKFLOW FINISHED!")
            print("=" * 60)
            print(f"📋 Topic: {topic}")
            print(f"👥 Audience: {audience}")
            print(f"💬 Tone: conversational and educational")
            print(f"⏱️ Length: {video_length}")
            print("-" * 60)
            print(f"✅ Topic Enhanced by Topic Assistant")
            print(f"✅ Script Created by Script Writer")
            print(f"✅ Script Reviewed by Script Reviewer")
            print(f"✅ Sequential Workflow Completed Successfully")

            # Use script content directly (no boilerplate intro). Tidy the raw
            # writer output first: drop [Visual Cue: …] blocks (visuals are added
            # later by the Grok Imagine stage) and collapse the blank lines the
            # writer puts between every sentence into single-spaced Host blocks.
            raw_script_content = _tidy_generated_script(result["script_content"])

            # How well the spoken text kept the writers' ASD-STE100 plain speech rules.
            try:
                from linedrive_azure.agents.pro_script_writer import plain_speech_summary
                _ps = plain_speech_summary(raw_script_content)
                print(_ps)
                streamer.send_update(_ps, 98)
            except Exception as _pse:
                logger.warning(f"Plain speech check skipped: {_pse}")

            # Enhanced script with bold tool formatting (EXACT COPY - NO TIMEOUTS!)
            from console_ui.text_processing import (
                enhance_script_with_bold_tools,
                extract_tool_links_and_info,
            )

            enhanced_script_content = enhance_script_with_bold_tools(
                raw_script_content)
            print("✅ Script enhanced with bold tool formatting")
            # Force progress update for enhancement step
            streamer.send_update("✅ Script enhanced with formatting", 98)

            # Use enhanced script as final content (EXACT COPY)
            final_script_content = enhanced_script_content

            # OPTIONAL: Shorten script to fit requested video_length.
            # Same logic as in process_existing_script — agent-based condense.
            if checkboxes.get("shorten_script", False):
                try:
                    import re as _re_short
                    _vl_match = _re_short.search(r"(\d+(?:\.\d+)?)", str(video_length or ""))
                    _target_minutes = float(_vl_match.group(1)) if _vl_match else 10.0
                    _wpm = 150
                    _target_words = int(round(_target_minutes * _wpm))

                    def _host_word_count_create(text: str) -> int:
                        # Spoken words only (see _spoken_word_count).
                        return _spoken_word_count(text)

                    _before_host = _host_word_count_create(final_script_content)
                    # If user picked a percent reduction, compute target from current host words.
                    # Otherwise fall back to duration-derived target.
                    _percent_raw = str(checkboxes.get("shorten_percent", "")).strip().lower()
                    _target_words_override = None
                    if _percent_raw and _percent_raw != "target":
                        try:
                            _pct = int(_percent_raw)
                            if 0 < _pct < 100 and _before_host > 0:
                                _target_words_override = int(round(_before_host * (1 - _pct / 100.0)))
                        except Exception:
                            _target_words_override = None
                    _effective_target = _target_words_override if _target_words_override else _target_words
                    streamer.send_update(
                        f"✂️ Shortening to ~{_target_minutes:.0f} min (target ~{_effective_target} Host words, current {_before_host})",
                        98,
                    )
                    if _before_host > _effective_target * 1.05:
                        from linedrive_azure.agents.script_shorten_agent_client import (
                            ScriptShortenAgentClient,
                        )
                        _agent = ScriptShortenAgentClient()
                        # Shield [PRODUCTION …] blocks from the shorten agent.
                        _short_masked, _short_blocks = _mask_production_blocks(
                            final_script_content)
                        _r = _agent.shorten_to_target(
                            script_content=_short_masked,
                            target_minutes=_target_minutes,
                            wpm=_wpm,
                            timeout=600,
                            target_words_override=_target_words_override,
                            reduction_percent=(int(_percent_raw) if _target_words_override else None),
                            current_host_words=_before_host,
                        )
                        if _r.get("success") and _r.get("response"):
                            _short = _r["response"].strip()
                            _short = _re_short.sub(r"^```[a-zA-Z]*\n", "", _short)
                            _short = _re_short.sub(r"\n```\s*$", "", _short)
                            if _short:
                                final_script_content = _restore_or_keep(
                                    _short, _short_blocks, final_script_content)
                                _after = _host_word_count_create(final_script_content)
                                streamer.send_update(
                                    f"✅ Shortened: Host words {_before_host} → {_after}",
                                    98,
                                )
                                _stages_run.add("shorten")
                except Exception as _se:
                    logger.error(f"❌ Shorten (create flow) error: {_se}")

            # Use the user's requested topic for folder/file naming.
            # If topic is empty, fall back to a title extracted from the generated content.
            extracted_script_title = _extract_script_title_for_output(
                final_script_content, fallback=topic)
            resolved_script_title = (
                topic or extracted_script_title or "Untitled Script").strip()
            run_output_dir = _get_run_output_dir(
                resolved_script_title, create=True)
            print(f"📁 Using run folder: {run_output_dir}")

            # Extract tool links for YouTube description (EXACT COPY - NO TIMEOUTS!)
            tool_links = extract_tool_links_and_info(final_script_content)
            tool_count = len(tool_links.splitlines())
            print(f"📊 Extracted {tool_count} tool references")
            # Force progress update for tool extraction
            streamer.send_update(
                f"📊 Extracted {tool_count} tool references", 99)

            # Add tool links to the script content for YouTube description (EXACT COPY)
            final_script_with_tools = final_script_content + "\n\n" + "=" * 60 + "\n"
            final_script_with_tools += "� YOUTUBE VIDEO DESCRIPTION\n"
            final_script_with_tools += "=" * 60 + "\n"
            final_script_with_tools += (
                "Copy the section below for your YouTube video description:\n\n"
            )
            final_script_with_tools += f"🎥 {topic}\n\n"
            final_script_with_tools += tool_links
            final_script_with_tools += "\n\n🔔 Don't forget to SUBSCRIBE for more AI tools and productivity tips!"
            final_script_with_tools += "\n� What tools would you like to see featured next? Drop a comment below!"

            # Store result (SIMPLIFIED)
            # Initialize variables that will be used later
            youtube_upload_details = None
            curl_commands = None  # Initialize curl commands variable
            edl_content = None  # Initialize EDL content variable
            edl_filename = None  # Initialize EDL filename variable
            broll_table = None
            broll_rows = []

            # NEW: Generate B-roll Table using AI Agent (skip unless checkbox checked)
            print(
                f"🔍 DEBUG: Checking broll - checkbox: {checkboxes.get('broll', False)}, quick_test: {quick_test}")
            if not quick_test and checkboxes.get("broll", False):
                print("✅ DEBUG: B-roll condition TRUE - calling agent")
                try:
                    print("\n📊 Generating B-roll Search Terms Table...")
                    streamer.send_update(
                        "📊 Generating B-roll search terms...", 97.5)

                    try:
                        from linedrive_azure.agents import ScriptBRollAgentClient
                    except ImportError as import_err:
                        print(f"⚠️ B-roll agent not available: {import_err}")
                        raise

                    broll_agent = ScriptBRollAgentClient()
                    print("✅ B-roll agent initialized")

                    # Generate B-roll table WITH timecodes for EDL export
                    broll_result = broll_agent.generate_broll_table_with_timecodes(
                        script_content=final_script_content,
                        script_title=topic,
                        words_per_minute=150,  # Adjust based on speaking pace
                        timeout=300  # denser 48-60 row table needs more time
                    )

                    if broll_result.get("success", False):
                        broll_table = broll_result.get("table", "")
                        parsed_data = broll_result.get("parsed_data", [])
                        broll_rows = parsed_data

                        print(
                            f"✅ B-roll table generated ({len(broll_table)} characters, {len(parsed_data)} entries)")
                        streamer.send_update(
                            "✅ B-roll table generated", 98.5)

                        # Persist the broll table to {run}/broll/ (the same
                        # folder Grok videos are saved to): broll_table.md (raw)
                        # + broll_table.docx enriched with a Grok Imagine Prompt
                        # column so weak clips can be regenerated by copying the
                        # scene's prompt.
                        try:
                            streamer.send_update(
                                "🎨 Writing B-roll Word doc + Grok prompts...", 98.7)
                        except Exception:
                            pass
                        _persist_broll_table_artifacts(
                            broll_table, parsed_data,
                            run_output_dir / "broll", theme=topic,
                            script=final_script_content)

                        # Append B-roll table to script
                        broll_section = f"\n\n{'=' * 80}\n"
                        broll_section += "# 🎬 B-ROLL SEARCH TERMS TABLE WITH TIMECODES\n"
                        broll_section += f"{'=' * 80}\n\n"
                        broll_section += broll_table

                        final_script_with_tools += broll_section
                        print("✅ B-roll table appended to script")

                        # Generate EDL file for DaVinci Resolve
                        edl_content = None
                        edl_filename = None
                        if parsed_data:
                            try:
                                import time

                                # Create filename with timestamp
                                timestamp = time.strftime("%Y%m%d_%H%M%S")
                                edl_filename = f"broll_markers_{timestamp}.edl"
                                edl_dir = run_output_dir / "MDL"
                                edl_dir.mkdir(parents=True, exist_ok=True)
                                edl_path = edl_dir / edl_filename

                                edl_result = broll_agent.create_edl_markers(
                                    broll_data=parsed_data,
                                    output_file=str(edl_path),
                                    frame_rate='24'
                                )

                                if edl_result.get("success"):
                                    print(
                                        f"✅ EDL file created: {edl_filename} ({edl_result.get('marker_count')} markers)")
                                    streamer.send_update(
                                        f"✅ EDL file created: {edl_filename}", 98.7)

                                    # Read EDL content for frontend display
                                    try:
                                        with open(edl_path, 'r', encoding='utf-8') as f:
                                            edl_content = f.read()
                                        print(
                                            f"✅ EDL content read ({len(edl_content)} bytes)")
                                    except Exception as read_error:
                                        print(
                                            f"⚠️ Could not read EDL file: {read_error}")

                                    # Add EDL info to script
                                    edl_section = f"\n\n{'=' * 80}\n"
                                    edl_section += "# 📋 DAVINCI RESOLVE EDL MARKERS\n"
                                    edl_section += f"{'=' * 80}\n\n"
                                    edl_section += f"**EDL File Generated:** `{edl_filename}`\n\n"
                                    edl_section += f"**Total Markers:** {edl_result.get('marker_count')}\n\n"
                                    edl_section += "**Import Instructions:**\n"
                                    edl_section += "1. Open DaVinci Resolve\n"
                                    edl_section += "2. Go to File > Import > Timeline Markers from EDL\n"
                                    edl_section += f"3. Select the file: `{edl_filename}`\n"
                                    edl_section += "4. Markers will be placed at the specified timecodes\n"
                                    edl_section += "5. Each marker shows the B-roll search term and description\n\n"

                                    final_script_with_tools += edl_section
                                    print("✅ EDL instructions appended to script")
                                else:
                                    print(
                                        f"⚠️ EDL creation failed: {edl_result.get('error')}")

                            except Exception as edl_error:
                                print(f"⚠️ EDL generation error: {edl_error}")
                        else:
                            print("⚠️ No parsed data available for EDL generation")
                    else:
                        print(
                            f"⚠️ B-roll table generation failed: {broll_result.get('error')}")

                except Exception as broll_error:
                    print(f"⚠️ B-roll table generation error: {broll_error}")
            else:
                print("⚡ Quick test: Skipping B-roll table generation")

            # NEW: Generate B-roll Images using Gemini (only if broll_images checkbox checked)
            broll_images = None
            if not quick_test and checkboxes.get("broll_images", False) and broll_table:
                try:
                    print("\n🎨 Generating B-roll Images...")
                    streamer.send_update("🎨 Generating B-roll images...", 98.8)

                    from tools.media.broll_image_generator import BRollImageGenerator

                    broll_gen = BRollImageGenerator()
                    print("✅ B-roll image generator initialized")

                    def _create_broll_progress(message, current, total, image_info=None):
                        try:
                            streamer.send_update(message, 99)
                        except Exception:
                            pass
                        try:
                            if image_info and image_info.get("success"):
                                src = image_info.get(
                                    "filename") or image_info.get("filepath")
                                dst = _copy_to_output_subfolder(
                                    src, "images", script_title=resolved_script_title)
                                if dst:
                                    streamer.send_update(
                                        f"💾 Saved → {dst}", 99)
                        except Exception as copy_err:
                            logger.warning(
                                f"⚠️ live copy of B-roll image failed: {copy_err}")

                    # Generate images from ALL entries in the B-roll table
                    # max_images now refers to max ENTRIES (each gets 3 variations)
                    # Set to None to generate ALL entries with 3 variations each
                    _broll_out_dir = run_output_dir / "images"
                    image_results = broll_gen.generate_all_broll_images(
                        broll_table=broll_table,
                        script_title=topic,
                        # Generate all entries (matching script processing workflow)
                        max_images=None,
                        progress_callback=_create_broll_progress,
                        output_dir=_broll_out_dir,
                    )

                    if image_results.get("success"):
                        broll_images = image_results.get("images", [])
                        entries_count = image_results.get("total_entries", 0)
                        variations = image_results.get(
                            "variations_per_entry", 3)
                        print(
                            f"✅ Generated {len(broll_images)} B-roll images ({entries_count} entries × {variations} variations)")
                        streamer.send_update(
                            f"✅ Generated {len(broll_images)} B-roll images ({entries_count} entries × {variations} variations)", 99)
                    else:
                        print(
                            f"⚠️ B-roll image generation failed: {image_results.get('error')}")

                except Exception as broll_img_error:
                    print(
                        f"⚠️ B-roll image generation error: {broll_img_error}")

            # NEW: Defer Grok AI generation until user selects rows from B-roll table
            grok_videos = []
            if not quick_test and checkboxes.get("grok_videos", False):
                if not broll_table:
                    # Prefer reusing a B-roll table already embedded in the script before regenerating one.
                    try:
                        extracted_table = _extract_broll_table_from_script(
                            final_script_content)
                    except Exception:
                        extracted_table = ""
                    if extracted_table:
                        broll_table = extracted_table
                        print(
                            f"📋 Grok Videos: reusing existing B-roll table from script ({len(broll_table)} chars)")
                        streamer.send_update(
                            "📋 Grok Videos: using existing B-roll table from script", 98
                        )
                if not broll_table:
                    print(
                        "🤖 Grok Videos: broll_table not available, auto-generating...")
                    streamer.send_update(
                        "🤖 Grok Videos: generating B-roll table first...", 98)
                    try:
                        from linedrive_azure.agents import ScriptBRollAgentClient
                        broll_agent = ScriptBRollAgentClient()
                        broll_result = broll_agent.generate_broll_table_with_timecodes(
                            script_content=final_script_content,
                            script_title=topic,
                            words_per_minute=150,
                            timeout=300
                        )
                        if broll_result.get("success", False):
                            broll_table = broll_result.get("table", "")
                            broll_rows = broll_result.get("parsed_data", [])
                            print(
                                f"✅ Auto-generated broll_table ({len(broll_table)} chars) for Grok Videos")
                        else:
                            print(
                                "⚠️ Auto broll_table generation failed for Grok Videos")
                    except Exception as auto_broll_err:
                        print(f"❌ Auto broll_table error: {auto_broll_err}")

                if broll_table:
                    total_rows = len(broll_rows) if broll_rows else 0
                    streamer.send_update(
                        f"⏸️ Select B-roll rows for Grok generation ({total_rows} available)",
                        99
                    )

            # NEW: Generate HeyGen Ready Section (only if checkbox checked)
            if checkboxes.get("heygen", False):
                try:
                    print("\n🎬 Generating HeyGen Ready section...")
                    from console_ui.text_processing import (
                        extract_heygen_host_script,
                        scrub_heygen_text,
                    )

                    # Strip [PRODUCTION …] editing notes so the avatar never
                    # narrates them.
                    _hg_src = _strip_production_blocks(final_script_content)
                    heygen_script = extract_heygen_host_script(_hg_src)

                    # Fallback: if no Host: markers found, scrub the raw script
                    # (strips title, metadata, chapter headings, stage directions, etc.)
                    if not heygen_script:
                        print(
                            "⚠️ No Host: markers found - scrubbing full script for HeyGen section")
                        heygen_script = scrub_heygen_text(_hg_src)

                    if heygen_script:
                        _stages_run.add("heygen")
                        heygen_section = f"\n\n{'=' * 80}\n"
                        heygen_section += "# 🎬 HEYGEN READY SCRIPT\n"
                        heygen_section += f"{'=' * 80}\n\n"
                        heygen_section += heygen_script

                        final_script_with_tools += heygen_section
                        print(
                            f"✅ HeyGen section added ({len(heygen_script)} characters, {len(heygen_script.split())} words)")

                        # Generate curl commands only if curl checkbox is checked
                        print(
                            f"🔍 DEBUG: curl checkbox = {checkboxes.get('curl', False)}")
                        if checkboxes.get("curl", False):
                            try:
                                from console_ui.text_processing import generate_heygen_curl_commands

                                print("\n🔨 Generating HeyGen curl commands...")
                                curl_commands = generate_heygen_curl_commands(
                                    _strip_production_blocks(
                                        final_script_with_tools),
                                    topic,  # script_title
                                    heygen_api_key,
                                    heygen_template_id,
                                    heygen_voice_id
                                )

                                if curl_commands:
                                    # Store curl commands separately (don't append to script)
                                    print(
                                        f"✅ Generated {curl_commands.count('curl --request POST')} curl commands")
                                    _live_curl_dst = _save_curl_commands_live(
                                        curl_commands, resolved_script_title)
                                    if _live_curl_dst:
                                        print(
                                            f"💾 Saved curl commands → {_live_curl_dst}")
                                else:
                                    print("⚠️ No curl commands generated")
                                    curl_commands = None

                            except Exception as curl_error:
                                print(
                                    f"⚠️ Curl generation error: {curl_error}")
                                curl_commands = None
                    else:
                        print("⚠️ No host dialogue found for HeyGen section")

                except Exception as heygen_error:
                    print(
                        f"⚠️ HeyGen section generation error: {heygen_error}")

            # NEW: Generate Demo Packages (skip unless checkbox checked)
            demo_packages = None
            if not quick_test and checkboxes.get("demo", False):
                try:
                    print("\n🎥 Generating Demo Packages...")
                    streamer.send_update("🎥 Creating demo packages...", 96)

                    from linedrive_azure.agents.openai_demo_agent_client import OpenAIDemoAgentClient

                    demo_client = OpenAIDemoAgentClient()
                    demo_result = demo_client.generate_demo_packages(
                        final_script_content,
                        max_tokens=12000,
                        audience=audience
                    )

                    if demo_result.get("success"):
                        demo_packages = demo_result["response"]
                        print(
                            f"✅ Demo packages created ({len(demo_packages)} characters)")
                        streamer.send_update("✅ Demo packages generated", 97)

                        # Extract HeyGen content from demos
                        from console_ui.text_processing import (
                            extract_demo_heygen_content,
                            format_demo_steps_plain
                        )
                        demo_heygen_content = extract_demo_heygen_content(
                            demo_packages)

                        if demo_heygen_content:
                            print(
                                f"✅ Demo HeyGen section prepared ({len(demo_heygen_content)} characters)")

                        # Format demo packages - remove numbers/bullets from steps
                        formatted_demo_packages = format_demo_steps_plain(
                            demo_packages)

                        # Append demo packages to final script
                        demo_section = f"\n\n{'=' * 80}\n"
                        demo_section += "# 🎥 DEMO PACKAGES\n"
                        demo_section += f"{'=' * 80}\n\n"
                        demo_section += formatted_demo_packages

                        final_script_with_tools += demo_section
                        print("✅ Demo packages appended to script")
                    else:
                        print(
                            f"⚠️ Demo generation failed: {demo_result.get('error', 'Unknown error')}")

                except Exception as demo_error:
                    print(f"⚠️ Demo generation error: {demo_error}")
            else:
                print("⚡ Quick test: Skipping demo package generation")

            # Store the original script before flow analysis
            original_script_before_flow = final_script_with_tools
            flow_analysis_report = None

            # NEW: Flow & Repetition Analysis (only if checkbox checked)
            # IMPORTANT: This runs AFTER all content is assembled
            if checkboxes.get("flow_analysis", False):
                try:
                    print("\n🔄 Analyzing script for repetition and flow...")
                    streamer.send_update(
                        "🔄 Analyzing script for repetition and flow...", 96)

                    from linedrive_azure.agents import ScriptRepeatAndFlowAgentClient

                    flow_agent = ScriptRepeatAndFlowAgentClient()
                    # Shield [PRODUCTION …] blocks from the flow agent.
                    _flow_masked, _flow_blocks = _mask_production_blocks(
                        final_script_with_tools)
                    flow_result = flow_agent.analyze_and_improve_flow(
                        script_content=_flow_masked,
                        script_title=topic,
                        target_audience=audience,
                        timeout=300
                    )

                    logger.info(
                        f"📊 Flow agent result: success={flow_result.get('success')}, keys={list(flow_result.keys())}")

                    if flow_result.get("success", False):
                        improved_script = flow_result.get(
                            "improved_script", "")
                        repetition_analysis = flow_result.get(
                            "repetition_analysis", "")
                        flow_improvements = flow_result.get(
                            "flow_analysis", "")

                        logger.info(
                            f"📊 Improved script length: {len(improved_script)}, rep analysis: {len(repetition_analysis)}, flow: {len(flow_improvements)}")

                        if improved_script:
                            # Build analysis report
                            analysis_section = f"\n\n{'=' * 80}\n"
                            analysis_section += "# 🔄 FLOW & REPETITION ANALYSIS\n"
                            analysis_section += f"{'=' * 80}\n\n"

                            if repetition_analysis:
                                analysis_section += "## Repetition Analysis\n\n"
                                analysis_section += f"{repetition_analysis}\n\n"

                            if flow_improvements:
                                analysis_section += "## Flow Improvements\n\n"
                                analysis_section += f"{flow_improvements}\n\n"

                            # Store analysis for separate display
                            flow_analysis_report = analysis_section

                            # Update final_script_with_tools to improved version (WITHOUT analysis appended)
                            final_script_with_tools = _restore_or_keep(
                                improved_script, _flow_blocks,
                                final_script_with_tools)

                            streamer.send_update(
                                f"✅ Flow analysis complete - script improved ({len(improved_script)} chars)",
                                97
                            )
                            print(
                                f"✅ Flow analysis complete - script improved ({len(improved_script)} chars)")
                        else:
                            logger.warning(
                                "⚠️ Flow agent returned empty improved script")
                            print("⚠️ Flow agent returned empty improved script")
                    else:
                        logger.warning(
                            f"⚠️ Flow analysis failed - result: {flow_result}")
                        print(f"⚠️ Flow analysis failed")

                except Exception as flow_error:
                    logger.error(f"❌ Flow analysis error: {flow_error}")
                    print(f"⚠️ Flow analysis error: {flow_error}")
            else:
                print("⚡ Skipping flow & repetition analysis (not selected)")

            # NEW: Generate YouTube Upload Details (AFTER flow analysis)
            print(
                f"🔍 DEBUG: Checking youtube_details - checkbox: {checkboxes.get('youtube_details', False)}, quick_test: {quick_test}")
            if not quick_test and checkboxes.get("youtube_details", False):
                print("✅ DEBUG: YouTube Details condition TRUE - calling agent")
                try:
                    print("\n📺 Generating YouTube Upload Details...")
                    streamer.send_update(
                        "📺 Generating YouTube upload metadata...", 97)

                    from linedrive_azure.agents import YouTubeUploadDetailsAgentClient

                    youtube_agent = YouTubeUploadDetailsAgentClient()
                    youtube_result = youtube_agent.generate_upload_details(
                        script_content=final_script_content,
                        script_title=topic,
                        target_audience=audience,
                        video_length=video_length,
                        primary_keywords=None,
                        channel_focus=None,
                        timeout=180
                    )

                    if youtube_result.get("success", False):
                        youtube_upload_details = youtube_result.get(
                            "upload_details", "")
                        print(
                            f"✅ YouTube upload details generated ({len(youtube_upload_details)} characters)")
                        streamer.send_update(
                            "✅ YouTube metadata generated", 98)

                        # Append YouTube details to script
                        youtube_section = f"\n\n{'=' * 80}\n"
                        youtube_section += "# 📺 YOUTUBE UPLOAD DETAILS\n"
                        youtube_section += f"{'=' * 80}\n\n"
                        youtube_section += youtube_upload_details

                        final_script_with_tools += youtube_section
                        print("✅ YouTube details appended to script")
                    else:
                        print(
                            f"⚠️ YouTube generation failed: {youtube_result.get('error')}")

                except Exception as youtube_error:
                    print(f"⚠️ YouTube upload details error: {youtube_error}")
            else:
                print("⚡ Quick test: Skipping YouTube details generation")

            # NEW: Generate Emotional Thumbnails (only if checkbox checked)
            thumbnail_results = None
            if checkboxes.get("thumbnails", False):
                try:
                    thumbnail_hook_text_options = _extract_thumbnail_hook_text_options(
                        hook_result=result,
                        script_text=final_script_with_tools
                    )
                    thumbnail_hook_text = thumbnail_hook_text_options[
                        0] if thumbnail_hook_text_options else ""
                    print("\n" + "="*70)
                    print("🖼️  THUMBNAIL GENERATION STARTING")
                    print("="*70)
                    print(f"📝 Topic: {resolved_script_title}")
                    print(
                        f"📄 Script length: {len(final_script_content)} chars")
                    print(
                        f"🎥 YouTube details: {'Available' if youtube_upload_details else 'None'}")
                    if thumbnail_hook_text_options:
                        print(
                            f"🏷️ Thumbnail hook text options: {thumbnail_hook_text_options}")
                        streamer.send_update(
                            f"🏷️ Thumbnail hook options: {', '.join(thumbnail_hook_text_options)}", 98
                        )
                    else:
                        print(
                            "⚠️ Thumbnail hook text not found; using script title fallback")
                        streamer.send_update(
                            "⚠️ Thumbnail hook text not found; using script title", 98
                        )

                    expected_thumbnails = 6 * \
                        len(thumbnail_hook_text_options) if thumbnail_hook_text_options else 6
                    streamer.send_update(
                        f"🖼️ Generating {expected_thumbnails} thumbnail variations...", 98)

                    from tools.media.emotional_thumbnail_generator import (
                        EmotionalThumbnailGenerator,
                    )

                    print(f"\n🔧 Initializing EmotionalThumbnailGenerator...")
                    # Let generator get API key from environment (same as test page)
                    api_key = os.getenv("GOOGLE_API_KEY", "")
                    print(
                        f"   Environment API key: {api_key[:20]}... (length: {len(api_key)})")

                    # Route thumbnails into configured output_dir/thumbnails when available.
                    _thumb_out_dir = run_output_dir / "thumbnails"
                    # No api_key param - use environment
                    thumbnail_gen = _make_thumbnail_generator(
                        output_dir=_thumb_out_dir)
                    print(f"✅ Generator initialized successfully")
                    print(f"   Template: {thumbnail_gen.template_path}")
                    print(f"   Output: {thumbnail_gen.output_dir}")
                    print(
                        f"   API Key set: {'Set' if thumbnail_gen.api_key else 'MISSING'}")
                    print(
                        f"   API Key matches: {thumbnail_gen.api_key == api_key}")

                    print(f"\n🎬 Calling generate_all_thumbnails()...")
                    # always fresh — never reuse a stale cancelled event
                    thumb_cancel_evt = _threading.Event()
                    thumbnail_cancel_events[session_id] = thumb_cancel_evt
                    thumbnail_results = thumbnail_gen.generate_all_thumbnails(
                        script_title=resolved_script_title,
                        script_content=final_script_content,
                        youtube_upload_details=youtube_upload_details,
                        headline_text=thumbnail_hook_text or None,
                        headline_options=thumbnail_hook_text_options or None,
                        progress_callback=lambda msg: streamer.send_update(
                            msg, 98),
                        cancel_check=thumb_cancel_evt.is_set,
                    )

                    print(f"\n🔍 THUMBNAIL GENERATION RESULTS:")
                    print(f"   Type: {type(thumbnail_results)}")
                    print(f"   Is None: {thumbnail_results is None}")

                    if thumbnail_results:
                        print(f"   Keys: {list(thumbnail_results.keys())}")
                        output_dir = thumbnail_results.get("output_dir")
                        variations = thumbnail_results.get("variations") or []
                        if variations:
                            if output_dir:
                                print(
                                    f"   📁 Thumbnails saved to: {output_dir}")
                                streamer.send_update(
                                    f"📁 Thumbnails saved to: {output_dir}", 99
                                )
                            print(f"   Variations count: {len(variations)}")
                            print(
                                f"\n✅ Generated {len(variations)} thumbnail variations")

                            # Show details of each variation
                            for i, var in enumerate(variations, 1):
                                print(
                                    f"      #{i}: {var.get('emotion')} - {var.get('filename')}")

                            streamer.send_update(
                                f"✅ Generated {len(variations)} thumbnails", 99
                            )
                            if thumbnail_results.get("cancelled"):
                                streamer.send_update(
                                    f"🛑 Thumbnail generation stopped — keeping {len(variations)} thumbnails so far",
                                    99,
                                )
                        else:
                            print(
                                "   ⚠️ Thumbnail directory created, but no thumbnails were generated")
                            if output_dir:
                                print(f"   📁 Directory: {output_dir}")
                                streamer.send_update(
                                    f"⚠️ No thumbnails generated (directory only): {output_dir}", 99
                                )
                            attempted = thumbnail_results.get(
                                "total_attempted", 0)
                            streamer.send_update(
                                f"❌ Thumbnail generation failed (0/{attempted})", 99
                            )
                            if thumbnail_results.get("error"):
                                streamer.send_update(
                                    f"❌ Thumbnail API error: {thumbnail_results.get('error')}", 99
                                )
                            print(f"   Full results: {thumbnail_results}")
                    else:
                        print("   ⚠️ thumbnail_results is None")

                    print("="*70 + "\n")

                except Exception as thumb_error:
                    import traceback
                    err_msg = f"{type(thumb_error).__name__}: {thumb_error}"
                    print("\n" + "="*70)
                    print("❌ THUMBNAIL GENERATION ERROR")
                    print("="*70)
                    print(f"Error type: {type(thumb_error).__name__}")
                    print(f"Error message: {thumb_error}")
                    print("\n📋 Full traceback:")
                    traceback.print_exc()
                    print("="*70 + "\n")
                    streamer.send_update(
                        f"❌ Thumbnail generation error: {err_msg}", 99)
                finally:
                    thumbnail_cancel_events.pop(session_id, None)

            # Stamp a permanent Script-ID + initial Script-Version into the
            # script so every downstream artifact can be tied back to it.
            final_script_with_tools = _ensure_title_heading(final_script_with_tools, resolved_script_title)
            final_script_with_tools, _new_script_id, _new_script_version = (
                _ensure_script_ids(final_script_with_tools))

            saved_markdown_path, saved_docx_path = await _save_script_md_and_docx(
                resolved_script_title,
                final_script_with_tools,
            )

            streamer.result = {
                "success": True,
                "enhanced_script": final_script_with_tools,
                "script_title": resolved_script_title,
                "script_id": _new_script_id,
                "script_version": _new_script_version,
                # The creative brief that steered this run, persisted alongside
                # the script so it can be pulled back from the cloud later.
                "brief": description,
                "demo_packages": demo_packages,
                "youtube_details": youtube_upload_details,
                "thumbnail_results": thumbnail_results,
                "broll_images": broll_images,
                "grok_videos": grok_videos,
                "broll_table": broll_table,
                "broll_rows": broll_rows,
                # Spoken words only (what the avatar says), as everywhere else.
                "word_count": _spoken_word_count(final_script_with_tools),
                "reading_time": f"{round(_spoken_word_count(final_script_with_tools) / HEYGEN_WPM)} min",
                "audience": audience,
                "production_type": production_type,
                "comparison_file": result.get("comparison_file") if isinstance(result, dict) else None,
                "chapter_comparisons": result.get("chapter_comparisons") if isinstance(result, dict) else None,
                "flow_original_script": original_script_before_flow if checkboxes.get("flow_analysis") else None,
                "flow_improved_script": final_script_with_tools if checkboxes.get("flow_analysis") and flow_analysis_report else None,
                "flow_analysis_report": flow_analysis_report,
                "edl_content": edl_content,
                "edl_filename": edl_filename,
                "curl_commands": curl_commands,
                "markdown_path": saved_markdown_path,
                "docx_path": saved_docx_path,
            }
            streamer.result["stages_run"] = sorted(
                {"script"} | _stages_run | _artifact_stages(streamer.result))

            # Persist every artifact of this version so the script restores its
            # tabs when reopened later (Grok videos persist separately by id).
            try:
                _persist_version_artifacts(
                    _new_script_id, _new_script_version, streamer.result,
                    resolved_script_title)
            except Exception as _e:
                logger.warning(
                    f"⚠️ version artifact persist (create) failed: {_e}")

            # Debug: Log what's in the result
            print(
                f"🔍 DEBUG: Result object curl_commands = {curl_commands is not None} ({len(curl_commands) if curl_commands else 0} chars)")
            print(f"🔍 DEBUG: Result keys: {list(streamer.result.keys())}")

            # Send final completion message (SIMPLE)
            print("🎯 Sending completion message...")
            print(f"DEBUG: About to send completion for session {session_id}")
            print(
                f"DEBUG: Streamer done status before completion: {streamer.done}")

            # Send the completion message
            streamer.send_update("✅ Script creation complete!", 100)

            print("✅ Completion message sent successfully")
            print(
                f"DEBUG: Streamer done status after completion: {streamer.done}")
            print("🎉 Script creation completed successfully!")

        else:
            error_msg = result.get("error", "Unknown workflow error")
            streamer.send_update(f"❌ Script creation failed: {error_msg}", -1)
            streamer.result = {"success": False, "error": error_msg}
            print(f"❌ Script creation failed: {error_msg}")
            logger.error(
                f"❌ Script creation failed for session {session_id}: {error_msg}")

    except Exception as e:
        error_msg = f"Error: {str(e)}"
        logger.error(f"💥 Exception during script creation: {error_msg}")
        if session_id in progress_streams:
            streamer = progress_streams[session_id]
            streamer.send_update(f"❌ {error_msg}", -1)
            streamer.result = {"success": False, "error": error_msg}


async def process_existing_script(
    session_id, script_content, audience, tone,
    video_length, checkboxes, heygen_template_id="",
    heygen_api_key="", heygen_voice_id="", grok_api_key="",
    youtube_details_override: Optional[str] = None,
    broll_table_override: Optional[str] = None,
    script_filename: str = "",
    script_dir: str = "",
):
    """Process existing script with progress updates.

    youtube_details_override / broll_table_override let the caller pass
    pre-loaded artifacts (e.g. from a .docx loaded into the bottom tabs)
    so the corresponding agents are skipped entirely.
    """
    import re

    logger.info(f"📝 SCRIPT PROCESSING STARTED: session={session_id}")

    if session_id not in progress_streams:
        logger.error(f"❌ Session {session_id} not found!")
        return

    streamer = progress_streams[session_id]
    _stages_run = set()  # stages this run completed (Pipeline reference panel)

    # One-shot sanitizer: strip the legacy "Hi, I'm Roz's AI Digital Twin..."
    # boilerplate intro (and its trailing `---` rule) from any uploaded /
    # re-processed script so it doesn't keep propagating downstream.
    if script_content:
        _intro_re = re.compile(
            r"^\s*Hi[, ]\s*I[\u2019']m\s+Roz['\u2019]s\s+AI\s+Digital\s+Twin\.[\s\S]*?This\s+is,?\s+AI\s+with\s+Roz\.\s*\n+"
            r"(?:---+\s*\n+)?",
            flags=re.IGNORECASE,
        )
        _new = _intro_re.sub("", script_content, count=1)
        if _new != script_content:
            logger.info(
                "🧹 Stripped legacy 'AI Digital Twin' boilerplate intro from script_content")
            script_content = _new.lstrip()

    # Every processing run bumps the Script-Version (a no-op-bump is impossible
    # here since manual edits don't reach this path). The permanent Script-ID is
    # preserved if present, else assigned. We fix both ids for the whole run so
    # all artifacts produced below can be tied to this exact version, then
    # re-stamp the final script with the same ids at the end (agents may strip
    # the lines while rewriting).
    script_content, proc_script_id, proc_script_version = _ensure_script_ids(
        script_content, bump_version=True)
    logger.info(
        f"🆔 Processing run: Script-ID={proc_script_id} Version={proc_script_version}")

    try:
        # Initialize EDL variables
        edl_content = None
        edl_filename = None

        # Calculate total steps based on checkboxes
        total_steps = sum([
            checkboxes.get("hook_summary", False),
            checkboxes.get("youtube_details", False),
            checkboxes.get("broll", False),
            checkboxes.get("broll_images", False),
            checkboxes.get("heygen", False),
            checkboxes.get("curl", False),
            checkboxes.get("demo", False),
            checkboxes.get("thumbnails", False),
            checkboxes.get("flow_analysis", False),
            checkboxes.get("grok_videos", False),
            checkboxes.get("shorten_script", False),
            checkboxes.get("grok_imagine", False),
        ])

        if total_steps == 0:
            streamer.send_update("❌ No processing options selected", -1)
            streamer.result = {"success": False,
                               "error": "No options selected"}
            return

        completed_steps = 0
        progress_per_step = 90 / total_steps  # Reserve 10% for completion

        streamer.send_update("🚀 Initializing script processing...", 5)

        # Extract title from script
        script_title = "Untitled Script"
        logger.info("📰 Extracting title from script content...")

        # 1) Prefer an explicit "Heading:" line (first one wins), but skip
        #    chapter-style headings like "Heading: Chapter 1 - ..." so the
        #    real script title (top-of-doc) can be used instead. Also skip
        #    Visual Cue / B-Roll values that occasionally appear as the
        #    first Heading: in malformed scripts.
        heading_match = None
        for _hm in re.finditer(r'^\s*Heading:\s*(.+)$', script_content, re.MULTILINE | re.IGNORECASE):
            _val = _hm.group(1).strip().strip('*').strip()
            if re.match(r'^chapter\s+\d+\b', _val, re.IGNORECASE):
                continue
            if re.match(r'^(?:visual\s*cue|b-?roll|host|hook|summary)\b', _val, re.IGNORECASE):
                continue
            heading_match = _hm
            break
        if heading_match:
            script_title = heading_match.group(1).strip().strip('*').strip()
            logger.info(f"📰 ✅ Found 'Heading:' title: '{script_title}'")
        else:
            # 2) Fall back to first markdown H1, but skip known analysis/report headings
            _SKIP_TITLE_PATTERNS = (
                'flow analysis', 'flow analysis report', 'analysis report',
                'hook summary', 'b-roll', 'broll', 'thumbnail', 'demo package',
                'youtube details', 'heygen', 'curl commands',
                'opening hook', 'hook options',
                'final hook',
                # Direction / structural labels that sometimes appear as the
                # first H1 in agent output — never valid titles.
                'visual cue', 'visualcue', 'host', 'narrator',
                'scene', 'transition', 'cut to', 'fade in', 'fade out',
                'voiceover', 'voice over', 'vo',
            )
            for m in re.finditer(r'^#+\s+(.+)$', script_content, re.MULTILINE):
                candidate = m.group(1).strip()
                normalized = re.sub(r'[^a-z0-9 ]+', ' ',
                                    candidate.lower()).strip()
                if any(p in normalized for p in _SKIP_TITLE_PATTERNS):
                    continue
                # Skip chapter headings like 'Chapter 1 - ...' or 'Chapter 2:'
                if re.match(r'^chapter\s+\d+\b', normalized):
                    continue
                # Skip ALL-CAPS section-divider headings.
                _letters_h1 = re.sub(r'[^A-Za-z]', '', candidate)
                if len(_letters_h1) >= 3 and _letters_h1.isupper():
                    continue
                script_title = candidate
                logger.info(f"📰 ✅ Found H1 title: '{script_title}'")
                break
            else:
                lines = script_content.split('\n')
                for raw_line in lines[:15]:
                    line = raw_line.strip()
                    # Iteratively strip any combination of leading emoji,
                    # bold/italic markers, and whitespace. Handles patterns
                    # like '**🎬 **VISUAL CUE:**' (two `**` separated by an
                    # emoji) which a single-pass strip would leave with a
                    # stray '**' prefix and miss the skip-regex below.
                    for _ in range(6):
                        _before = line
                        line = re.sub(r'^[\*_]+\s*', '', line)
                        line = re.sub(r'\s*[\*_]+$', '', line)
                        # Strip any leading "symbol/pictograph" emoji + space.
                        line = re.sub(
                            r'^[\U0001F000-\U0001FFFF\u2600-\u27BF]\s*',
                            '', line,
                        )
                        if line == _before:
                            break
                    line = line.strip()
                    if not line or line.startswith(('#', '-', '[')):
                        continue
                    if all(c in '_=-~' for c in line):
                        continue
                    if len(line) > 150:
                        continue
                    # Skip chapter headings
                    if re.match(r'^chapter\s+\d+\b', line, re.IGNORECASE):
                        continue
                    # Skip script-structure label lines that aren't titles.
                    if re.match(
                        r'^(?:visual\s*cue|b-?roll|host|hook|summary|heading|final\s+hook|opening\s+hook|option\s*\d+)\s*[:\-]?',
                        line, re.IGNORECASE,
                    ):
                        continue
                    # Skip ALL-CAPS section-divider lines (e.g.
                    # 'SUPPORTING RESEARCH & EXPERT PERSPECTIVES',
                    # 'PART ONE', 'INTRO'). These are bold callouts the
                    # author uses as section breaks, never the script title.
                    _letters = re.sub(r'[^A-Za-z]', '', line)
                    if len(_letters) >= 3 and _letters.isupper():
                        continue
                    script_title = line
                    logger.info(f"📰 ✅ Using line as title: '{script_title}'")
                    break

                script_title = re.sub(
                    r'^\s*#\s*', '', (script_title or '').strip())
                script_title = re.sub(
                    r'^\s*Direct\s+Video\s*-\s*', '', script_title, flags=re.IGNORECASE)
                script_title = script_title or "Untitled Script"
                logger.info(f"📰 ✅ Using line as title: '{script_title}'")

        # 0) FINAL OVERRIDE: an explicit "Title: ..." line in the script always
        # wins over Heading: / H1 / first-line fallbacks. This keeps the
        # DaVinci project name and run output folder consistent with the
        # human-authored Title line (e.g. "Title: Homeschool Heroes with AI").
        _explicit_title_match = re.search(
            r'^[ \t]*\**[ \t]*Title[ \t]*\**[ \t]*:[ \t]*\**[ \t]*(.+?)[ \t]*\**[ \t]*$',
            script_content,
            re.MULTILINE | re.IGNORECASE,
        )
        if _explicit_title_match:
            _explicit_title = _explicit_title_match.group(
                1).strip().strip('*').strip()
            if _explicit_title:
                script_title = _explicit_title
                logger.info(
                    f"📰 ⭐ Overriding with explicit 'Title:' line: '{script_title}'")

        # Ensure run_output_dir is always set (regardless of which title branch was taken)
        run_output_dir = _get_run_output_dir(script_title, create=True)
        logger.info(f"📁 Using run folder: {run_output_dir}")

        # Clean the script
        streamer.send_update("🧹 Cleaning script formatting...", 10)
        # Drop [Visual Cue: …] blocks (added later via Grok Imagine) and collapse
        # between-sentence blank lines into single-spaced Host blocks before the
        # house-format pass below.
        cleaned_script = _tidy_generated_script(script_content)

        # Remove separator lines
        cleaned_script = re.sub(r'^[_\-=~]+\s*$', '', cleaned_script,
                                flags=re.MULTILINE)
        cleaned_script = re.sub(r'\n{3,}', '\n\n', cleaned_script)

        # Remove emojis
        cleaned_script = re.sub(r'🎬|📺|📊|🎥|🎯|💡|✨|🚀', '', cleaned_script)

        # Remove markdown formatting
        cleaned_script = re.sub(r'\*\*([^*]+)\*\*', r'\1', cleaned_script)
        cleaned_script = re.sub(r'\*([^*]+)\*', r'\1', cleaned_script)
        cleaned_script = re.sub(r'__([^_]+)__', r'\1', cleaned_script)
        cleaned_script = re.sub(r'_([^_]+)_', r'\1', cleaned_script)

        # Apply clean formatting
        cleaned_script = re.sub(r'^Host:\s*$', r'**Host:**\n\n',
                                cleaned_script, flags=re.MULTILINE)
        cleaned_script = re.sub(r'^VISUAL CUE:\s*(.+)$', r'\n**VISUAL CUE:** \1',
                                cleaned_script, flags=re.MULTILINE)

        # Remove the title from the beginning of cleaned_script to avoid duplication
        # since we'll prepend it separately with proper formatting
        if script_title and script_title in cleaned_script:
            # Remove markdown title format (# Title)
            cleaned_script = re.sub(
                r'^#\s+' + re.escape(script_title) + r'\s*\n*',
                '',
                cleaned_script,
                count=1,
                flags=re.MULTILINE
            )
            # Also remove plain title at the start
            if cleaned_script.strip().startswith(script_title):
                cleaned_script = cleaned_script.strip()[
                    len(script_title):].lstrip()

        # Initialize output variables (will build final_output after all sections are generated)
        final_output = ""
        hook_text = ""
        summary_text = ""
        flow_analysis = ""
        heygen_script = None
        curl_commands = None
        shortened_script = ""  # the Shorten stage's script, sent back to the script box
        hook_result = {}  # Initialize to empty dict to prevent undefined variable errors
        thumbnail_hook_text = ""
        thumbnail_hook_text_options: list[str] = []

        # OPTIONAL: Shorten script to fit requested video length.
        # When `shorten_script` is checked we call the script-review agent to
        # condense the Host: dialogue down to ~target_minutes * wpm words.
        if checkboxes.get("shorten_script", False):
            try:
                # Parse target minutes from video_length (e.g. "10 minutes")
                _vl_match = re.search(r"(\d+(?:\.\d+)?)", str(video_length or ""))
                _target_minutes = float(_vl_match.group(1)) if _vl_match else 10.0
                _wpm = 150
                _target_words = int(round(_target_minutes * _wpm))

                def _host_word_count(text: str) -> int:
                    # Spoken words only (see _spoken_word_count).
                    return _spoken_word_count(text)

                _before_host_words = _host_word_count(cleaned_script)
                # Resolve a target word count: percent (of current) takes precedence
                # over the duration-derived target so the user can ask for e.g. "-25%".
                _percent_raw = str(checkboxes.get("shorten_percent", "")).strip().lower()
                _target_words_override = None
                if _percent_raw and _percent_raw != "target":
                    try:
                        _pct = int(_percent_raw)
                        if 0 < _pct < 100 and _before_host_words > 0:
                            _target_words_override = int(round(_before_host_words * (1 - _pct / 100.0)))
                    except Exception:
                        _target_words_override = None
                _effective_target = _target_words_override if _target_words_override else _target_words

                def _mmss(words: int) -> str:
                    # Runtime at the measured HeyGen pace, as the page shows it.
                    return "%d:%02d" % divmod(round(words * 60 / HEYGEN_WPM), 60)

                if _target_words_override:
                    _goal = (f"by {_percent_raw}% (target ~{_effective_target} spoken words, "
                             f"about {_mmss(_effective_target)}")
                else:
                    _goal = (f"to ~{_target_minutes:.0f} min (target ~{_effective_target} "
                             f"spoken words")
                streamer.send_update(
                    f"✂️ Shortening script {_goal}; now {_before_host_words}, "
                    f"about {_mmss(_before_host_words)})",
                    12,
                )

                # Only call the agent when the current script is materially longer
                if _before_host_words > _effective_target * 1.05:
                    from linedrive_azure.agents.script_shorten_agent_client import (
                        ScriptShortenAgentClient,
                    )
                    _shorten_agent = ScriptShortenAgentClient()
                    # Shield [PRODUCTION …] blocks from the shorten agent.
                    _short_masked, _short_blocks = _mask_production_blocks(
                        cleaned_script)
                    _short_result = _shorten_agent.shorten_to_target(
                        script_content=_short_masked,
                        target_minutes=_target_minutes,
                        wpm=_wpm,
                        timeout=600,
                        target_words_override=_target_words_override,
                        reduction_percent=(int(_percent_raw) if _target_words_override else None),
                        current_host_words=_before_host_words,
                    )
                    if _short_result.get("success") and _short_result.get("response"):
                        _shortened = _short_result["response"].strip()
                        # Strip ``` code fences if the agent wrapped its reply.
                        _shortened = re.sub(r"^```[a-zA-Z]*\n", "", _shortened)
                        _shortened = re.sub(r"\n```\s*$", "", _shortened)
                        if _shortened:
                            cleaned_script = _restore_or_keep(
                                _shortened, _short_blocks, cleaned_script)
                            _after_host_words = _host_word_count(cleaned_script)
                            streamer.send_update(
                                f"✅ Shortened: {_before_host_words} → {_after_host_words} spoken words, "
                                f"about {_mmss(_before_host_words)} → {_mmss(_after_host_words)} "
                                f"(target ~{_effective_target})",
                                14,
                            )
                            _stages_run.add("shorten")
                            # The cleanup above drops a leading "# Title" line and the
                            # agent may restyle it (bold): keep a real heading so the
                            # next load still finds the title.
                            cleaned_script = _ensure_title_heading(cleaned_script, script_title)
                            shortened_script = cleaned_script
                            # Auto-save shortened script using the loaded
                            # filename + "_shortened" suffix. Prefer the
                            # source script's own directory (when the user
                            # picked the file via the native path browser);
                            # otherwise fall back to the run output folder.
                            try:
                                _src_name = (script_filename or "").strip()
                                if _src_name:
                                    _stem = Path(_src_name).stem or "script"
                                else:
                                    _stem = (script_title or "script")
                                _safe_stem = re.sub(r"[^\w\-. ]+", "_", _stem).strip() or "script"

                                _target_dir = None
                                _src_dir = (script_dir or "").strip()
                                if _src_dir:
                                    _cand = Path(_src_dir).expanduser()
                                    if _cand.exists() and _cand.is_dir():
                                        _target_dir = _cand
                                    else:
                                        logger.warning(
                                            f"⚠️ script_dir not found, falling back to run folder: {_src_dir}"
                                        )
                                if _target_dir is None:
                                    _target_dir = run_output_dir

                                _md_path = _target_dir / f"{_safe_stem}_shortened.md"
                                _md_path.write_text(cleaned_script, encoding="utf-8")
                                streamer.send_update(
                                    f"💾 Saved shortened script (.md): {_md_path}",
                                    14,
                                )
                                logger.info(f"💾 Shortened script .md saved → {_md_path}")

                                # Also write a .docx companion next to the .md.
                                try:
                                    from docx import Document as _DocxDocument
                                    _docx_path = _target_dir / f"{_safe_stem}_shortened.docx"
                                    _doc = _DocxDocument()
                                    for _ln in cleaned_script.splitlines():
                                        _stripped = _ln.rstrip()
                                        _heading_match = re.match(r"^(#{1,6})\s+(.*)$", _stripped)
                                        if _heading_match:
                                            _lvl = min(len(_heading_match.group(1)), 6)
                                            _doc.add_heading(_heading_match.group(2), level=_lvl)
                                        else:
                                            _doc.add_paragraph(_stripped)
                                    _doc.save(str(_docx_path))
                                    streamer.send_update(
                                        f"💾 Saved shortened script (.docx): {_docx_path}",
                                        14,
                                    )
                                    logger.info(f"💾 Shortened script .docx saved → {_docx_path}")
                                except Exception as _docx_err:
                                    logger.warning(
                                        f"⚠️ Could not save shortened .docx: {_docx_err}"
                                    )
                                    streamer.send_update(
                                        f"⚠️ .docx save skipped: {_docx_err}",
                                        14,
                                    )
                            except Exception as _save_err:
                                logger.error(f"⚠️ Failed to save shortened script: {_save_err}")
                                streamer.send_update(
                                    f"⚠️ Could not save shortened script file: {_save_err}",
                                    14,
                                )
                        else:
                            streamer.send_update("⚠️ Shorten agent returned empty content; keeping original", 14)
                    else:
                        _err = _short_result.get("error", "unknown error")
                        streamer.send_update(f"⚠️ Shorten agent failed: {_err}; keeping original", 14)
                else:
                    streamer.send_update(
                        f"✅ Script already at/under target length — no shortening needed",
                        14,
                    )
            except Exception as _shorten_err:
                logger.error(f"❌ Shorten step error: {_shorten_err}")
                streamer.send_update(f"⚠️ Shorten step error: {_shorten_err}", 14)

        # OPTIONAL: Add 3-4 Grok Imagine still-image prompts per chapter, inline,
        # so they can be copy-pasted into Grok Imagine. Runs after Shorten so the
        # prompts match the final wording; tops up chapters that already have some.
        # With "Replace existing prompts", the current prompts are removed first
        # and the whole script is rescanned.
        if checkboxes.get("grok_imagine", False):
            try:
                _gi_replace = bool(checkboxes.get("grok_imagine_replace", False))
                _gi_before = cleaned_script
                _gi_removed = 0
                if _gi_replace:
                    cleaned_script, _gi_removed = _remove_grok_imagine_prompts(
                        cleaned_script)
                    streamer.send_update(
                        f"🖼️ Removed {_gi_removed} existing Grok Imagine "
                        "prompt(s); rescanning the script for new ones…", 13)
                else:
                    streamer.send_update(
                        "🖼️ Adding Grok Imagine prompts per chapter…", 13)
                cleaned_script, _gi_added = _inject_grok_imagine_prompts(
                    cleaned_script, video_title=script_title)
                if _gi_removed and not _gi_added:
                    # The rescan produced nothing (e.g. the model call failed):
                    # keep the old prompts rather than leave the script bare.
                    cleaned_script = _gi_before
                    streamer.send_update(
                        "⚠️ Grok Imagine: no new prompts were generated, so the "
                        "existing prompts were kept", 14)
                else:
                    _stages_run.add("grok")
                    streamer.send_update(
                        f"✅ Replaced {_gi_removed} Grok Imagine prompt(s) with "
                        f"{_gi_added} new one(s)" if _gi_removed else
                        f"✅ Added {_gi_added} Grok Imagine prompt(s) across chapters"
                        if _gi_added else
                        "ℹ️ Grok Imagine: no chapters needed prompts (already at target)",
                        14)
            except Exception as _gi_err:
                logger.warning(f"⚠️ Grok Imagine step error: {_gi_err}")
                streamer.send_update(
                    f"⚠️ Grok Imagine step error: {_gi_err}", 14)

        # HOOK-ONLY MODE: when only the Hook checkbox is set (no other section
        # generators), we generate 3 hook options and return them to the UI for
        # interactive selection. The user picks one in a modal, then
        # /api/finalize-hook writes the final script with a single FINAL HOOK
        # section and strips any prior OPENING HOOK OPTIONS block.
        _section_flags = [
            "youtube_details", "broll", "broll_images", "heygen", "curl",
            "demo", "thumbnails", "flow_analysis", "grok_videos", "grok_imagine",
        ]
        _hook_only_mode = (
            checkboxes.get("hook_summary", False)
            and not any(checkboxes.get(_f, False) for _f in _section_flags)
        )

        # Generate Hook & Summary if requested
        if checkboxes.get("hook_summary", False):
            streamer.send_update("🎯 Generating Hook & Summary...", 15)
            try:
                from linedrive_azure.agents import HookAndSummaryAgentClient

                hook_agent = HookAndSummaryAgentClient()
                hook_result = hook_agent.generate_hook_and_summary(
                    script_content=cleaned_script,
                    script_title=script_title,
                    target_audience=audience,
                    tone=tone,
                    video_length=video_length,
                    timeout=180
                )

                if hook_result.get("success", False):
                    hook_text = hook_result.get("hook", "")
                    summary_text = hook_result.get("summary", "")
                    flow_analysis = hook_result.get("flow_analysis", "")
                    thumbnail_hook_text_options = _extract_thumbnail_hook_text_options(
                        hook_result=hook_result
                    )
                    thumbnail_hook_text = thumbnail_hook_text_options[
                        0] if thumbnail_hook_text_options else ""
                    logger.info(
                        f"🔍 DEBUG: process_existing_script hook_result keys: {list(hook_result.keys())}")
                    if thumbnail_hook_text_options:
                        logger.info(
                            f"🏷️ Thumbnail hook text options detected: {thumbnail_hook_text_options}")
                        print(
                            f"🏷️ Thumbnail hook text options detected: {thumbnail_hook_text_options}")
                        streamer.send_update(
                            f"🏷️ Thumbnail hook options: {', '.join(thumbnail_hook_text_options)}", 15
                        )
                    else:
                        logger.warning(
                            "⚠️ Thumbnail hook text missing in Hook-and-Summary response")
                        raw_response = hook_result.get(
                            "full_response", "") or hook_result.get("raw_response", "")
                        print(
                            "⚠️ Thumbnail hook text missing in Hook-and-Summary response")
                        print(
                            f"🔍 DEBUG: THUMBNAIL_HOOK_TEXT marker present: {'THUMBNAIL_HOOK_TEXT' in raw_response}")
                        print(
                            f"🔍 DEBUG: THUMBNAIL HOOK section present: {'THUMBNAIL HOOK' in raw_response.upper()}")
                        streamer.send_update(
                            "⚠️ Thumbnail hook text missing in Hook-and-Summary response",
                            15,
                        )
                    completed_steps += 1
                    progress = 15 + (completed_steps * progress_per_step)
                    streamer.send_update(
                        f"✅ Hook & Summary generated "
                        f"({len(hook_text)} + {len(summary_text)} chars)",
                        int(progress)
                    )
                else:
                    logger.warning(f"⚠️ Hook & summary failed")
            except Exception as e:
                logger.error(f"❌ Hook & summary error: {e}")

        # Build script with hooks and summary
        hook1_text = ""
        hook2_text = ""
        hook3_text = ""
        opening_statement = ""

        if hook_result.get("success", False):
            _stages_run.add("hook")
            # Extract all three hooks from the result
            # Use hook1 or fallback to hook (for backward compatibility)
            hook1_text = hook_result.get("hook1", hook_result.get("hook", ""))
            hook2_text = hook_result.get("hook2", "")
            hook3_text = hook_result.get("hook3", "")
            opening_statement = hook_result.get("opening_statement", "")

            # DEBUG: Log what we actually got
            logger.info(
                f"🔍 DEBUG: hook_result keys: {list(hook_result.keys())}")
            logger.info(
                f"🔍 DEBUG: hook1_text length: {len(hook1_text) if hook1_text else 0}")
            logger.info(
                f"🔍 DEBUG: hook2_text length: {len(hook2_text) if hook2_text else 0}")
            logger.info(
                f"🔍 DEBUG: hook3_text length: {len(hook3_text) if hook3_text else 0}")

            logger.info(
                f"📌 Adding {3 if hook3_text else (2 if hook2_text else 1)} hook option(s) to output")

            # HOOK-ONLY MODE: short-circuit here and return hooks to UI for
            # interactive selection instead of writing the full output file.
            if _hook_only_mode:
                _hooks_list = [h for h in (hook1_text, hook2_text, hook3_text) if h]

                # Defensive: if the agent returned success but produced zero
                # usable hook texts, surface an actionable error rather than
                # silently completing with nothing for the UI to render.
                if not _hooks_list:
                    _raw = (
                        hook_result.get("full_response")
                        or hook_result.get("raw_response")
                        or ""
                    )
                    # Common case: the source script contains an Azure content-
                    # filter refusal (e.g. "I'm sorry, but I cannot assist with
                    # that request.") so the Hook agent refused the whole job.
                    _refusal_marker = "cannot assist with that request"
                    if _refusal_marker in (script_content or "").lower():
                        _err = (
                            "Source script contains Azure content-filter refusal text "
                            "('I'm sorry, but I cannot assist with that request.'). "
                            "Remove those lines from the script (or re-run script "
                            "creation) before generating hooks."
                        )
                    elif _refusal_marker in _raw.lower():
                        _err = (
                            "Hook agent refused the request (Azure content filter). "
                            "Soften wording in the script or retry."
                        )
                    else:
                        _err = (
                            "Hook agent returned no usable hooks. Try again, or "
                            "check the agent's raw response for parsing issues."
                        )
                    logger.warning(f"⚠️ Hook-only mode: {_err}")
                    streamer.result = {"success": False, "error": _err}
                    streamer.send_update(f"❌ {_err}", -1)
                    return

                # If the source script already has a **🎯 FINAL HOOK:** section,
                # extract its Host body and prepend it as a "Keep current"
                # option so the user can re-pick the existing hook.
                _existing_hook_text = ""
                try:
                    # Find the start of any "FINAL HOOK" section (tolerant of
                    # markdown bold, leading emoji, "the", trailing colon, etc.)
                    _start_re = re.compile(
                        r"(?:^|\n)\s*(?:#{1,6}\s*)?\*{0,2}\s*(?:🎯\s*)?(?:THE\s+)?FINAL\s+HOOK\s*:?\s*\*{0,2}\s*\n",
                        flags=re.IGNORECASE,
                    )
                    _m = _start_re.search(script_content)
                    if _m:
                        _body = script_content[_m.end():]
                        # Optional "Host:" / "**Host:**" label line
                        _body = re.sub(
                            r"^\s*\*{0,2}\s*Host\s*:?\s*\*{0,2}\s*\n+",
                            "",
                            _body,
                            count=1,
                            flags=re.IGNORECASE,
                        )
                        # Terminator: --- rule, next markdown heading, next
                        # "Heading:" marker, next labeled section (e.g.
                        # "**Chapter 1:**", "OPENING HOOK OPTIONS"), or EOF.
                        _end_re = re.compile(
                            r"\n(?:---+\s*\n|"
                            r"#{1,6}\s|"
                            r"\s*Heading\s*:|"
                            r"\s*\*{1,2}\s*(?:Chapter|Part|Section|Opening|Hook|Summary|Conclusion|Outro|Intro)[^\n]*\*{1,2}|"
                            r"\s*\*{1,2}\s*🎬|"
                            r"\s*\*{1,2}\s*🎯|"
                            r"\s*(?:🎬|🎯)\s+\w|"
                            r"\s*FINAL\s+HOOK\s*:)",
                            flags=re.IGNORECASE,
                        )
                        _e = _end_re.search(_body)
                        _hook_body = _body[: _e.start()] if _e else _body
                        _existing_hook_text = _hook_body.strip()
                        # Sanity: drop if absurdly long (likely matched past the hook)
                        if len(_existing_hook_text) > 1200:
                            logger.info(
                                f"ℹ️ Existing FINAL HOOK candidate too long ({len(_existing_hook_text)} chars); ignoring"
                            )
                            _existing_hook_text = ""
                except Exception as _ex:
                    logger.warning(f"⚠️ Existing FINAL HOOK extract failed: {_ex}")
                logger.info(
                    f"🔎 Existing FINAL HOOK extraction: {'FOUND ' + str(len(_existing_hook_text)) + ' chars' if _existing_hook_text else 'not found'}"
                )
                _hook_labels = [f"Option {i+1}" for i in range(len(_hooks_list))]
                if _existing_hook_text:
                    _hooks_list = [_existing_hook_text] + _hooks_list
                    _hook_labels = ["Current FINAL HOOK"] + _hook_labels

                logger.info(
                    f"🎯 Hook-only mode: returning {len(_hooks_list)} hooks for UI selection"
                    + (" (incl. existing FINAL HOOK)" if _existing_hook_text else "")
                )
                streamer.result = {
                    "success": True,
                    "awaiting_hook_selection": True,
                    "hooks": _hooks_list,
                    "hook_labels": _hook_labels,
                    "script_title": script_title,
                    "original_script": script_content,
                    "session_id": session_id,
                    "stages_run": sorted({"load", "hook"} | _stages_run),
                }
                streamer.send_update(
                    f"🎯 {len(_hooks_list)} hook options ready — pick one to finalize",
                    100,
                )
                return

            final_output += "**🎬 OPENING HOOK OPTIONS**\n\n"
            final_output += "*Choose one of these three hooks for your video:*\n\n"

            # Add Hook Option 1
            final_output += "**OPTION 1:**\n\n"
            final_output += f"**Host:**\n\n{hook1_text}\n\n"

            # Add Hook Option 2 if available
            if hook2_text:
                final_output += "---\n\n**OPTION 2:**\n\n"
                final_output += f"**Host:**\n\n{hook2_text}\n\n"

            # Add Hook Option 3 if available
            if hook3_text:
                final_output += "---\n\n**OPTION 3:**\n\n"
                final_output += f"**Host:**\n\n{hook3_text}\n\n"

            final_output += "---\n\n"

            # Add opening statement after hooks
            if opening_statement:
                final_output += "**📺 OPENING STATEMENT**\n\n"
                final_output += f"**Host:**\n\n{opening_statement}\n\n"
                final_output += "---\n\n"

        # Add script title with line break and bold formatting
        final_output += f"\n**{script_title}**\n\n"

        final_output += cleaned_script
        logger.info(
            f"📌 After adding cleaned_script, final_output length: {len(final_output)} chars")

        if summary_text:
            logger.info(
                f"📌 Adding summary to output ({len(summary_text)} chars)")
            final_output += "\n\n---\n\n**📝 CONCLUSION/SUMMARY**\n\n"
            final_output += f"**Host:**\n\n{summary_text}\n\n"

        if flow_analysis:
            logger.info(
                f"📌 Adding flow analysis to output ({len(flow_analysis)} chars)")
            final_output += f"\n\n{'=' * 80}\n# 📊 FLOW ANALYSIS\n"
            final_output += f"{'=' * 80}\n\n{flow_analysis}"

        # Generate YouTube Upload Details if requested
        youtube_details = None
        if checkboxes.get("youtube_details", False):
            current_progress = 15 + (completed_steps * progress_per_step)
            if youtube_details_override:
                # Skip the agent: user loaded an existing YouTube details doc.
                youtube_details = youtube_details_override
                youtube_section = f"\n\n{'=' * 80}\n"
                youtube_section += "# 📺 YOUTUBE UPLOAD DETAILS\n"
                youtube_section += f"{'=' * 80}\n\n{youtube_details}"
                final_output += youtube_section
                completed_steps += 1
                progress = 15 + (completed_steps * progress_per_step)
                streamer.send_update(
                    f"✅ Using loaded YouTube details ({len(youtube_details)} chars) — agent skipped",
                    int(progress)
                )
            else:
                streamer.send_update("📺 Generating YouTube Upload Details...",
                                     int(current_progress))
                try:
                    from linedrive_azure.agents import YouTubeUploadDetailsAgentClient

                    youtube_agent = YouTubeUploadDetailsAgentClient()
                    youtube_result = youtube_agent.generate_upload_details(
                        script_content=cleaned_script,
                        script_title=script_title,
                        target_audience=audience,
                        video_length=video_length,
                        timeout=180
                    )

                    if youtube_result.get("success", False):
                        youtube_details = youtube_result.get("upload_details", "")
                        youtube_section = f"\n\n{'=' * 80}\n"
                        youtube_section += "# 📺 YOUTUBE UPLOAD DETAILS\n"
                        youtube_section += f"{'=' * 80}\n\n{youtube_details}"
                        final_output += youtube_section
                        completed_steps += 1
                        progress = 15 + (completed_steps * progress_per_step)
                        streamer.send_update(
                            f"✅ YouTube details generated ({len(youtube_details)} chars)",
                            int(progress)
                        )
                except Exception as e:
                    logger.error(f"❌ YouTube details error: {e}")

        # Generate B-roll Table if requested
        broll_table = None
        broll_rows = []
        # If user pre-loaded a B-roll table doc, prime it now so that BOTH
        # the explicit "broll" checkbox and downstream consumers (broll_images,
        # grok_videos) can use it without re-running the agent.
        if broll_table_override:
            broll_table = broll_table_override
            broll_rows = []
            logger.info(
                f"📋 Using loaded B-roll table override ({len(broll_table)} chars)")
        if checkboxes.get("broll", False):
            current_progress = 15 + (completed_steps * progress_per_step)
            if broll_table_override:
                # Skip the agent entirely.
                broll_section = f"\n\n{'=' * 80}\n"
                broll_section += "# 📊 B-ROLL SEARCH TERMS TABLE\n"
                broll_section += f"{'=' * 80}\n\n{broll_table}"
                final_output += broll_section
                completed_steps += 1
                progress = 15 + (completed_steps * progress_per_step)
                streamer.send_update(
                    f"✅ Using loaded B-roll table ({len(broll_table)} chars) — agent skipped",
                    int(progress)
                )
            else:
                streamer.send_update("📊 Generating B-roll Search Terms Table...",
                                     int(current_progress))
                try:
                    from linedrive_azure.agents import ScriptBRollAgentClient

                    broll_agent = ScriptBRollAgentClient()
                    broll_result = broll_agent.generate_broll_table_with_timecodes(
                        script_content=cleaned_script,
                        script_title=script_title,
                        words_per_minute=150,
                        # Increased to 5 minutes for larger tables (40-60+ rows)
                        timeout=300
                    )

                    if broll_result.get("success", False):
                        broll_table = broll_result.get("table", "")
                        parsed_data = broll_result.get("parsed_data", [])
                        broll_rows = parsed_data

                        # Merge "## Animation Suggestions" bullets from the
                        # script into broll_rows + broll_table so the user can
                        # also select them for Grok video generation.
                        try:
                            anim_rows = _extract_animation_suggestion_rows(
                                cleaned_script)
                            if anim_rows:
                                broll_rows = broll_rows + anim_rows
                                anim_md = _animation_rows_to_markdown(anim_rows)
                                broll_table = (
                                    (broll_table or "").rstrip()
                                    + "\n\n"
                                    + anim_md
                                )
                                logger.info(
                                    f"🎞️ Appended {len(anim_rows)} Animation Suggestion rows for Grok"
                                )
                        except Exception as anim_err:
                            logger.warning(
                                f"⚠️ Could not parse Animation Suggestions: {anim_err}")

                        broll_section = f"\n\n{'=' * 80}\n"
                        broll_section += "# 📊 B-ROLL SEARCH TERMS TABLE\n"
                        broll_section += f"{'=' * 80}\n\n{broll_table}"
                        final_output += broll_section

                        # Generate EDL file
                        if parsed_data:
                            try:
                                import time
                                timestamp = time.strftime("%Y%m%d_%H%M%S")
                                edl_filename = f"broll_markers_{timestamp}.edl"
                                edl_dir = run_output_dir / "MDL"
                                edl_dir.mkdir(parents=True, exist_ok=True)
                                edl_path = edl_dir / edl_filename

                                edl_result = broll_agent.create_edl_markers(
                                    broll_data=parsed_data,
                                    output_file=str(edl_path),
                                    frame_rate='24'
                                )

                                if edl_result.get("success"):
                                    # Read EDL content for frontend display
                                    try:
                                        with open(edl_path, 'r', encoding='utf-8') as f:
                                            edl_content = f.read()
                                        logger.info(
                                            f"✅ EDL content read ({len(edl_content)} bytes)")
                                    except Exception as read_error:
                                        logger.error(
                                            f"⚠️ Could not read EDL file: {read_error}")

                                    edl_info = f"\n\n**EDL File:** `{edl_filename}`"
                                    edl_info += f" ({edl_result.get('marker_count')}"
                                    edl_info += " markers)\n"
                                    final_output += edl_info
                            except Exception as edl_error:
                                logger.error(f"❌ EDL error: {edl_error}")

                        # Persist the B-roll table (md + Word doc with a Grok
                        # Imagine Prompt column) into {run}/broll/, next to any
                        # Grok videos, so weak clips can be regenerated by
                        # copying the scene's prompt.
                        _persist_broll_table_artifacts(
                            broll_table, broll_rows,
                            run_output_dir / "broll", theme=script_title,
                            script=cleaned_script)

                        completed_steps += 1
                        progress = 15 + (completed_steps * progress_per_step)
                        streamer.send_update(
                            f"✅ B-roll table generated ({len(broll_table)} chars)",
                            int(progress)
                        )
                    else:
                        err = broll_result.get("error", "unknown error")
                        raw = (broll_result.get("raw_response") or "").strip()
                        logger.warning(
                            f"⚠️ B-roll agent returned success=False: {err}")
                        if raw:
                            logger.warning(
                                f"   Raw agent response (first 300 chars): {raw[:300]!r}")
                        # Surface the failure into the B-Roll Table tab so the
                        # user sees WHY it's empty instead of a blank tab.
                        broll_table = (
                            "> ⚠️ **B-Roll table generation failed**\n>\n"
                            f"> {err}\n"
                        )
                        if raw:
                            broll_table += (
                                "\n**Agent response:**\n\n"
                                "```\n" + raw[:2000] + "\n```\n"
                            )
                        broll_rows = []
                        streamer.send_update(
                            f"⚠️ B-roll table generation failed: {err}",
                            int(current_progress),
                        )
                except Exception as e:
                    logger.error(f"❌ B-roll table error: {e}")
                    import traceback
                    traceback.print_exc()
                    streamer.send_update(
                        f"❌ B-roll table error: {str(e)}", int(current_progress))

        # Generate B-roll Images using Gemini (ONLY if broll_images checkbox checked AND broll_table was successfully generated)
        broll_images = None
        # If the user only checked "B-roll Images" (without "B-roll Table"), try to reuse a B-roll
        # table that's already embedded in the loaded script so they don't have to re-run the agent.
        if checkboxes.get("broll_images", False) and not broll_table:
            try:
                extracted_table = _extract_broll_table_from_script(
                    cleaned_script)
                if extracted_table:
                    broll_table = extracted_table
                    current_progress = 15 + \
                        (completed_steps * progress_per_step)
                    streamer.send_update(
                        "📋 Found existing B-roll table in script — using it for image generation",
                        int(current_progress)
                    )
                    logger.info(
                        f"📋 Reusing existing B-roll table from script ({len(broll_table)} chars)"
                    )
                else:
                    current_progress = 15 + \
                        (completed_steps * progress_per_step)
                    streamer.send_update(
                        "⚠️ B-roll Images selected but no B-roll table found in script — also enable 'B-roll Table' to generate one.",
                        int(current_progress)
                    )
            except Exception as ex_err:
                logger.warning(
                    f"⚠️ Could not extract B-roll table from script: {ex_err}")

        if checkboxes.get("broll_images", False) and broll_table:
            current_progress = 15 + (completed_steps * progress_per_step)
            streamer.send_update("🎨 Generating B-roll images with AI...",
                                 int(current_progress))
            try:
                from tools.media.broll_image_generator import BRollImageGenerator

                broll_gen = BRollImageGenerator()

                # Per-session cancel hook so the user can stop mid-generation and keep partial results.
                cancel_evt = broll_image_cancel_events.setdefault(
                    session_id, _threading.Event())

                # Notify the UI of every variation in real time so the user sees progress per image.
                step_progress_base = current_progress
                step_progress_span = max(1.0, progress_per_step * 0.95)

                def _broll_progress(message: str, current: int, total: int, image_info=None):
                    try:
                        ratio = (current / total) if total else 0
                        pct = int(
                            step_progress_base + (step_progress_span * min(1.0, max(0.0, ratio))))
                        streamer.send_update(message, pct)
                    except Exception as cb_err:  # never let UI plumbing break image gen
                        logger.warning(
                            f"⚠️ B-roll progress callback error: {cb_err}")
                    # Live-copy each saved image into the user's configured output dir.
                    try:
                        if image_info and image_info.get("success"):
                            src = image_info.get(
                                "filename") or image_info.get("filepath")
                            dst = _copy_to_output_subfolder(
                                src, "images", script_title=script_title)
                            if dst:
                                streamer.send_update(f"💾 Saved → {dst}", pct)
                    except Exception as copy_err:
                        logger.warning(
                            f"⚠️ live copy of B-roll image failed: {copy_err}")

                # Generate images from the B-roll table
                # max_images now refers to max ENTRIES (each gets 3 variations)
                # Set to None to generate ALL entries, or set a limit if needed
                _broll_out_dir = run_output_dir / "images"
                image_results = broll_gen.generate_all_broll_images(
                    broll_table=broll_table,
                    script_title=script_title,
                    max_images=None,  # Generate all entries with 3 variations each
                    progress_callback=_broll_progress,
                    cancel_check=cancel_evt.is_set,
                    output_dir=_broll_out_dir,
                )

                if image_results.get("success", False) or image_results.get("cancelled"):
                    broll_images = image_results.get("images", [])
                    entries_count = image_results.get("total_entries", 0)
                    variations = image_results.get("variations_per_entry", 3)
                    completed_steps += 1
                    progress = 15 + (completed_steps * progress_per_step)
                    if image_results.get("cancelled"):
                        logger.info(
                            f"🛑 B-roll image generation cancelled by user — keeping {len(broll_images)} images")
                        streamer.send_update(
                            f"🛑 B-roll image generation stopped — keeping {len(broll_images)} images so far",
                            int(progress)
                        )
                    else:
                        logger.info(
                            f"✅ Generated {len(broll_images)} B-roll images ({entries_count} entries × {variations} variations)")
                        streamer.send_update(
                            f"✅ Generated {len(broll_images)} B-roll images ({entries_count} entries × {variations} variations)",
                            int(progress)
                        )
                else:
                    logger.warning(
                        f"⚠️ B-roll images generation failed: {image_results.get('error')}")
            except Exception as e:
                logger.error(f"❌ B-roll images error: {e}")
                import traceback
                traceback.print_exc()
            finally:
                # Always discard the cancel event so a later run starts fresh.
                broll_image_cancel_events.pop(session_id, None)

        # Defer Grok AI generation until user selects rows from B-roll table
        # Auto-generate broll_table if needed and not already done
        grok_videos = []
        if checkboxes.get("grok_videos", False):
            if not broll_table:
                # Prefer reusing a B-roll table already embedded in the script before regenerating one.
                try:
                    extracted_table = _extract_broll_table_from_script(
                        cleaned_script)
                except Exception:
                    extracted_table = ""
                if extracted_table:
                    broll_table = extracted_table
                    logger.info(
                        f"📋 Grok Videos: reusing existing B-roll table from script ({len(broll_table)} chars)"
                    )
                    streamer.send_update(
                        "📋 Grok Videos: using existing B-roll table from script",
                        int(15 + (completed_steps * progress_per_step))
                    )
            if not broll_table:
                logger.info(
                    "🤖 Grok Videos: broll_table not available, auto-generating...")
                streamer.send_update("🤖 Grok Videos: generating B-roll table first...",
                                     int(15 + (completed_steps * progress_per_step)))
                try:
                    from linedrive_azure.agents import ScriptBRollAgentClient
                    broll_agent = ScriptBRollAgentClient()
                    broll_result = broll_agent.generate_broll_table_with_timecodes(
                        script_content=cleaned_script,
                        script_title=script_title,
                        words_per_minute=150,
                        timeout=300
                    )
                    if broll_result.get("success", False):
                        broll_table = broll_result.get("table", "")
                        broll_rows = broll_result.get("parsed_data", [])
                        logger.info(
                            f"✅ Auto-generated broll_table ({len(broll_table)} chars) for Grok Videos")
                    else:
                        logger.warning(
                            "⚠️ Auto broll_table generation failed for Grok Videos")
                except Exception as auto_broll_err:
                    logger.error(f"❌ Auto broll_table error: {auto_broll_err}")
        if checkboxes.get("grok_videos", False) and broll_table:
            total_rows = len(broll_rows) if broll_rows else 0
            streamer.send_update(
                f"⏸️ Select B-roll rows for Grok generation ({total_rows} available)",
                int(15 + (completed_steps * progress_per_step))
            )

        # Generate HeyGen Ready Script if requested
        if checkboxes.get("heygen", False):
            current_progress = 15 + (completed_steps * progress_per_step)
            streamer.send_update("🎬 Generating HeyGen Ready section...",
                                 int(current_progress))
            try:
                from console_ui.text_processing import (
                    extract_heygen_host_script,
                    scrub_heygen_text,
                )

                # Extract from the cleaned source script ONLY (not final_output) so the
                # HeyGen text never includes the prepended OPENING HOOK OPTIONS block,
                # the OPTION 1/2/3 "Host:" hooks, the opening statement, or any
                # generated headers added below. Strip [PRODUCTION …] editing notes
                # first so the avatar never narrates them.
                _hg_src = _strip_production_blocks(cleaned_script)
                heygen_script = extract_heygen_host_script(_hg_src)
                # Fallback: if no Host: markers found, scrub the cleaned script
                # down to dialogue-only (strip title, chapter headings, metadata,
                # stage directions, hook/summary headers, separators).
                if not heygen_script:
                    logger.info(
                        "⚠️ No Host: markers found - scrubbing cleaned script for HeyGen")
                    heygen_script = scrub_heygen_text(_hg_src)
                if heygen_script:
                    _stages_run.add("heygen")
                    heygen_section = f"\n\n{'=' * 80}\n"
                    heygen_section += "# 🎬 HEYGEN READY SCRIPT\n"
                    heygen_section += f"{'=' * 80}\n\n{heygen_script}"
                    final_output += heygen_section
                    completed_steps += 1
                    progress = 15 + (completed_steps * progress_per_step)
                    streamer.send_update(
                        f"✅ HeyGen script extracted ({len(heygen_script)} chars)",
                        int(progress)
                    )
            except Exception as e:
                logger.error(f"❌ HeyGen section error: {e}")
                heygen_script = None

        # Generate curl commands if requested
        if checkboxes.get("curl", False):
            current_progress = 15 + (completed_steps * progress_per_step)
            streamer.send_update("🚀 Generating HeyGen curl commands...",
                                 int(current_progress))
            try:
                from console_ui.text_processing import (
                    extract_heygen_host_script,
                    generate_heygen_curl_commands,
                    scrub_heygen_text,
                )

                # Strip [PRODUCTION …] editing notes so curl content the avatar
                # reads never includes them.
                _hg_curl_src = _strip_production_blocks(cleaned_script)
                if not heygen_script:
                    heygen_script = extract_heygen_host_script(_hg_curl_src)

                # Fallback: if no Host: markers found, scrub for dialogue only.
                if not heygen_script:
                    logger.info(
                        "⚠️ No Host: markers found - scrubbing cleaned script for curl generation")
                    heygen_script = scrub_heygen_text(_hg_curl_src)

                if heygen_script:
                    heygen_with_header = (
                        f"# 🎬 HEYGEN READY SCRIPT\n{'=' * 80}\n\n{heygen_script}"
                    )

                    # Extract a FINAL HOOK section (if present in cleaned_script
                    # or final_output) so we can emit a dedicated `{short}-hook`
                    # curl command alongside the chapter curls.
                    _hook_search_text = (
                        f"{_strip_production_blocks(final_output)}\n"
                        f"{_hg_curl_src}")
                    _final_hook_text = ""
                    _hm = re.search(
                        r"\*{0,2}\s*(?:🎯\s*)?(?:FINAL\s+|OPENING\s+)?HOOK\s*:?\s*\*{0,2}\s*"
                        r"(?:\*{0,2}\s*Host\s*:?\s*\*{0,2}\s*\n+)?"
                        r"([\s\S]*?)"
                        r"(?="
                        r"\n\s*---"
                        r"|\n\s*={3,}"
                        r"|\n\s*#{1,6}\s"
                        r"|\n\s*\*{0,2}\s*(?:Title|Heading|Visual\s*Cue|B-?Roll|Chapter|VISUAL|HEADING|OPTION\s*\d+|Host|Summary|Conclusion|Outro|Intro)\s*[:\-]"
                        r"|\n\s*\*{2}[^*\n]+\*{2}\s*:"
                        r"|\n\s*\n\s*\*{0,2}\s*OPTION\s*\d+"
                        r"|\Z)",
                        _hook_search_text,
                        re.IGNORECASE,
                    )
                    if _hm:
                        _final_hook_text = _hm.group(1).strip()
                        # Defensive: scripts sometimes carry a stray bold
                        # transition line (e.g. **We will start with...**)
                        # or a lingering `Host:` / `FINAL HOOK:` label
                        # between the header and the actual hook prose. The
                        # extraction regex above only consumes ONE optional
                        # `Host:` line directly after the header, so any
                        # intervening junk leaks into the capture and
                        # inflates the `-hook` curl's word count. Peel off
                        # any leading blank lines, bold-only lines, and
                        # stray Host/FINAL HOOK label lines before further
                        # processing.
                        _peel_re = re.compile(
                            r"^\s*(?:"
                            r"\*{1,2}[^\n]+\*{1,2}"          # **bold-only line**
                            r"|\*{0,2}\s*Host\s*:?\s*\*{0,2}"  # stray Host: label
                            r"|\*{0,2}\s*(?:🎯\s*)?(?:FINAL\s+|OPENING\s+)?HOOK\s*:?\s*\*{0,2}"  # stray header
                            r")\s*$",
                            re.IGNORECASE,
                        )
                        _peeled_lines = _final_hook_text.split("\n")
                        while _peeled_lines and (
                            not _peeled_lines[0].strip()
                            or _peel_re.match(_peeled_lines[0])
                        ):
                            _peeled_lines.pop(0)
                        _final_hook_text = "\n".join(_peeled_lines).strip()
                        # PRIMARY terminator: a hook is ONE paragraph. Cut at
                        # the first BLANK line so any intro paragraph that
                        # follows the hook doesn't bleed into the HeyGen
                        # `-hook` curl payload. (Hooks themselves may wrap
                        # across single \n line breaks, so we don't cut on a
                        # bare single newline.)
                        _final_hook_text = re.split(
                            r"\n\s*\n",
                            _final_hook_text,
                            maxsplit=1,
                        )[0].strip()
                        # Defensive: drop a trailing standing-intro paragraph
                        # that may be joined to the hook with only a single
                        # \n (e.g. "...five to start with.\nHi, I'm <Host>...").
                        _final_hook_text = re.split(
                            r"\n\s*(?:Hi[, ]\s*I[’']m|Hello[, ]|Welcome\s+back|Welcome\s+to|This\s+is,?\s+AI\s+with)\b",
                            _final_hook_text,
                            maxsplit=1,
                            flags=re.IGNORECASE,
                        )[0].strip()
                        # Defensive: drop any trailing "Heading:" / "OPTION N:" line
                        # that snuck in despite the lookahead.
                        _final_hook_text = re.split(
                            r"\n\s*(?:\*{0,2}\s*)?(?:Heading|Visual\s*Cue|B-?Roll|Chapter|OPTION\s*\d+|Host)\s*[:\-]",
                            _final_hook_text,
                            maxsplit=1,
                            flags=re.IGNORECASE,
                        )[0].strip()
                        # Defensive: also cut at the first `---` separator.
                        _final_hook_text = re.split(
                            r"\n\s*---+\s*\n?",
                            _final_hook_text,
                            maxsplit=1,
                        )[0].strip()
                        # Defensive: reject obviously-bad captures (just the
                        # header text, empty, or fewer than ~6 words). Better
                        # to skip the hook curls than emit a `-hook` curl whose
                        # content is literally "FINAL HOOK:".
                        _hook_norm = re.sub(
                            r"[^a-z0-9 ]+", " ",
                            _final_hook_text.lower()).strip()
                        if (
                            not _hook_norm
                            or _hook_norm in ("final hook", "opening hook", "hook", "host")
                            or _hook_norm.startswith(("final hook ", "opening hook ", "hook "))
                            or len(_final_hook_text.split()) < 6
                        ):
                            logger.warning(
                                "⚠️ FINAL HOOK extract was header-only or too "
                                "short (%r) — skipping `-hook` curls.",
                                _final_hook_text[:80],
                            )
                            _final_hook_text = ""
                        # Hard cap: a hook is at most ~120 words. Anything longer
                        # means our regex bled into adjacent content — truncate
                        # at the first sentence boundary within the cap.
                        _MAX_HOOK_WORDS = 120
                        _words = _final_hook_text.split()
                        if len(_words) > _MAX_HOOK_WORDS:
                            _truncated = " ".join(_words[:_MAX_HOOK_WORDS])
                            # Prefer trimming back to a sentence end.
                            _sent_end = max(
                                _truncated.rfind(". "),
                                _truncated.rfind("! "),
                                _truncated.rfind("? "),
                            )
                            if _sent_end > len(_truncated) // 2:
                                _truncated = _truncated[: _sent_end + 1]
                            logger.warning(
                                f"⚠️ FINAL HOOK extract was {len(_words)} words; "
                                f"truncated to {_MAX_HOOK_WORDS}-word cap for HeyGen curl."
                            )
                            _final_hook_text = _truncated.strip()

                    # NOTE: curl chapter splitter needs the ORIGINAL structured
                    # script (with `Heading:` / `Chapter N -` boundaries) to
                    # split chapters correctly. `heygen_script` is now scrubbed
                    # dialogue-only and has no boundaries left, so feed the
                    # raw cleaned_script (wrapped with the expected header)
                    # and let the curl generator strip stage-direction lines
                    # from each chapter's content itself.
                    curl_source = (
                        f"# 🎬 HEYGEN READY SCRIPT\n{'=' * 80}\n\n{_hg_curl_src}"
                    )

                    curl_commands = generate_heygen_curl_commands(
                        curl_source, script_title,
                        heygen_api_key, heygen_template_id,
                        heygen_voice_id,
                        final_hook_text=_final_hook_text,
                    )
                    if curl_commands:
                        # Store curl commands separately (don't append to script)
                        num_commands = curl_commands.count(
                            'curl --request POST')
                        completed_steps += 1
                        progress = 15 + (completed_steps * progress_per_step)
                        streamer.send_update(
                            f"✅ Generated {num_commands} curl commands",
                            int(progress)
                        )
                        _live_curl_dst = _save_curl_commands_live(
                            curl_commands, script_title)
                        if _live_curl_dst:
                            streamer.send_update(
                                f"💾 Saved curl commands → {_live_curl_dst}",
                                int(progress)
                            )
                    else:
                        curl_commands = None
            except Exception as e:
                logger.error(f"❌ Curl generation error: {e}")
                curl_commands = None

        # Generate Demo Package if requested
        if checkboxes.get("demo", False):
            current_progress = 15 + (completed_steps * progress_per_step)
            streamer.send_update("🔧 Generating demo package...",
                                 int(current_progress))
            try:
                from linedrive_azure.agents.openai_demo_agent_client import (
                    OpenAIDemoAgentClient
                )

                demo_agent = OpenAIDemoAgentClient()
                demo_result = demo_agent.generate_demo_packages(
                    script_content,
                    max_tokens=12000,
                    audience=audience,
                )

                if demo_result.get("success", False):
                    demo_packages = demo_result.get("response", "")
                    _stages_run.add("demo")
                    demo_section = f"\n\n{'=' * 80}\n# 🔧 DEMO PACKAGE\n"
                    demo_section += f"{'=' * 80}\n\n{demo_packages}"
                    final_output += demo_section
                    completed_steps += 1
                    progress = 15 + (completed_steps * progress_per_step)
                    streamer.send_update(
                        f"✅ Demo package generated ({len(demo_packages)} chars)",
                        int(progress)
                    )
                else:
                    _err = demo_result.get("error", "unknown error")
                    logger.warning(f"⚠️ Demo generation failed: {_err}")
                    streamer.send_update(
                        f"⚠️ Demo generation failed: {_err}",
                        int(current_progress),
                    )
            except Exception as e:
                logger.error(f"❌ Demo package error: {e}")
                streamer.send_update(f"⚠️ Demo package error: {e}", int(current_progress))

        # Generate Thumbnails if requested
        thumbnail_results = None
        if checkboxes.get("thumbnails", False):
            current_progress = 15 + (completed_steps * progress_per_step)
            expected_thumbnails = 6 * \
                len(thumbnail_hook_text_options) if thumbnail_hook_text_options else 6
            streamer.send_update(
                f"🖼️ Generating {expected_thumbnails} thumbnail variations...",
                int(current_progress),
            )
            try:
                from tools.media.emotional_thumbnail_generator import (
                    EmotionalThumbnailGenerator,
                )

                _thumb_out_dir = run_output_dir / "thumbnails"
                thumbnail_gen = _make_thumbnail_generator(
                    output_dir=_thumb_out_dir)
                if thumbnail_hook_text_options:
                    logger.info(
                        f"🏷️ Script processing will use thumbnail hook text options instead of script title: {thumbnail_hook_text_options}")
                else:
                    logger.warning(
                        "⚠️ Script processing did not find thumbnail hook text; using script title fallback")
                # always fresh — never reuse a stale cancelled event
                thumb_cancel_evt = _threading.Event()
                thumbnail_cancel_events[session_id] = thumb_cancel_evt
                thumbnail_results = thumbnail_gen.generate_all_thumbnails(
                    script_title=script_title,
                    script_content=cleaned_script,
                    headline_text=thumbnail_hook_text or None,
                    headline_options=thumbnail_hook_text_options or None,
                    progress_callback=lambda msg: streamer.send_update(
                        msg, int(current_progress)
                    ),
                    cancel_check=thumb_cancel_evt.is_set,
                )
                logger.info(
                    f"🔍 DEBUG: script processing headline options passed to thumbnail generator = {repr(thumbnail_hook_text_options or None)}")

                variations = (thumbnail_results or {}).get("variations") or []
                output_dir = (thumbnail_results or {}).get("output_dir")

                if variations:
                    if output_dir:
                        logger.info(
                            f"📁 Thumbnails saved to: {output_dir}")
                        streamer.send_update(
                            f"📁 Thumbnails saved to: {output_dir}",
                            int(current_progress)
                        )
                    thumb_section = f"\n\n{'=' * 80}\n"
                    thumb_section += "# 🖼️ EMOTIONAL THUMBNAIL VARIATIONS\n"
                    thumb_section += f"{'=' * 80}\n\n"
                    for i, var in enumerate(variations, 1):
                        thumb_section += f"## Variation #{i}: {var.get('emotion')}\n"
                        thumb_section += f"- **Text:** {var.get('text')}\n"
                        thumb_section += f"- **Expression:** {var.get('expression')}\n"
                        thumb_section += f"- **File:** {var.get('filename')}\n\n"
                    final_output += thumb_section
                    completed_steps += 1
                    progress = 15 + (completed_steps * progress_per_step)
                    streamer.send_update(
                        f"✅ Generated {len(variations)} thumbnails",
                        int(progress)
                    )
                    if (thumbnail_results or {}).get("cancelled"):
                        streamer.send_update(
                            f"🛑 Thumbnail generation stopped — keeping {len(variations)} thumbnails so far",
                            int(progress)
                        )
                    api_error = (thumbnail_results or {}).get("error")
                    if api_error:
                        logger.warning(
                            f"⚠️ Thumbnail API returned errors during generation: {api_error}")
                        streamer.send_update(
                            f"⚠️ Thumbnail API error during generation: {api_error}",
                            int(current_progress)
                        )
                elif output_dir:
                    logger.warning(
                        f"⚠️ Thumbnail directory created but no files generated: {output_dir}")
                    streamer.send_update(
                        f"⚠️ No thumbnails generated (directory only): {output_dir}",
                        int(current_progress)
                    )
                    attempted = (thumbnail_results or {}).get(
                        "total_attempted", 0)
                    streamer.send_update(
                        f"❌ Thumbnail generation failed (0/{attempted})",
                        int(current_progress)
                    )
                    if (thumbnail_results or {}).get("error"):
                        streamer.send_update(
                            f"❌ Thumbnail API error: {(thumbnail_results or {}).get('error')}",
                            int(current_progress)
                        )
            except Exception as e:
                logger.error(f"❌ Thumbnail generation error: {e}")
                streamer.send_update(
                    f"❌ Thumbnail generation error: {e}", int(current_progress))
            finally:
                thumbnail_cancel_events.pop(session_id, None)

        # Generate Flow & Repetition Analysis if requested
        # IMPORTANT: This should run AFTER all other content is assembled
        if checkboxes.get("flow_analysis", False):
            current_progress = 15 + (completed_steps * progress_per_step)
            streamer.send_update("🔄 Analyzing script for repetition and flow...",
                                 int(current_progress))
            try:
                from linedrive_azure.agents import ScriptRepeatAndFlowAgentClient

                flow_agent = ScriptRepeatAndFlowAgentClient()
                # Shield [PRODUCTION …] blocks from the flow agent.
                _flow_masked, _flow_blocks = _mask_production_blocks(final_output)
                flow_result = flow_agent.analyze_and_improve_flow(
                    script_content=_flow_masked,
                    script_title=script_title,
                    target_audience=audience,
                    timeout=300
                )

                logger.info(
                    f"📊 Flow agent result: success={flow_result.get('success')}, keys={list(flow_result.keys())}")

                if flow_result.get("success", False):
                    # Replace final_output with the improved version
                    improved_script = flow_result.get("improved_script", "")
                    repetition_analysis = flow_result.get(
                        "repetition_analysis", "")
                    flow_improvements = flow_result.get("flow_analysis", "")

                    logger.info(
                        f"📊 Improved script length: {len(improved_script)}, rep analysis: {len(repetition_analysis)}, flow: {len(flow_improvements)}")

                    if improved_script:
                        # Add analysis section first
                        analysis_section = f"\n\n{'=' * 80}\n"
                        analysis_section += "# 🔄 FLOW & REPETITION ANALYSIS\n"
                        analysis_section += f"{'=' * 80}\n\n"

                        if repetition_analysis:
                            analysis_section += "## Repetition Analysis\n\n"
                            analysis_section += f"{repetition_analysis}\n\n"

                        if flow_improvements:
                            analysis_section += "## Flow Improvements\n\n"
                            analysis_section += f"{flow_improvements}\n\n"

                        # Replace the script with improved version and add analysis at end
                        final_output = _restore_or_keep(
                            improved_script, _flow_blocks, final_output
                        ) + analysis_section

                        completed_steps += 1
                        progress = 15 + (completed_steps * progress_per_step)
                        streamer.send_update(
                            f"✅ Flow analysis complete - script improved ({len(improved_script)} chars)",
                            int(progress)
                        )
                        _stages_run.add("flow")
                    else:
                        logger.warning(
                            "⚠️ Flow agent returned empty improved script")
                else:
                    logger.warning(
                        f"⚠️ Flow analysis failed - result: {flow_result}")
            except Exception as e:
                logger.error(f"❌ Flow analysis error: {e}")

        # Re-stamp the final script with the SAME ids fixed at the start of the
        # run (agents may have stripped the lines while rewriting the script),
        # under a '# Title' heading (see _ensure_title_heading).
        final_output = _ensure_title_heading(final_output, script_title)
        final_output, _, _ = _ensure_script_ids(
            final_output, script_id=proc_script_id, version_id=proc_script_version)

        # Complete — save files and set result BEFORE sending done=True so the
        # SSE handler always finds a valid streamer.result when it reads on progress==100.
        saved_markdown_path, saved_docx_path = await _save_script_md_and_docx(
            script_title,
            final_output,
        )

        streamer.result = {
            "success": True,
            "enhanced_script": final_output,  # SSE handler expects "enhanced_script" key
            "script": final_output,  # Also include "script" for compatibility
            "script_title": script_title,
            "script_id": proc_script_id,
            "script_version": proc_script_version,
            "thumbnail_results": thumbnail_results,
            "thumbnail_hook_text": thumbnail_hook_text,
            "thumbnail_hook_text_options": thumbnail_hook_text_options,
            "edl_content": edl_content,
            "edl_filename": edl_filename,
            "curl_commands": curl_commands,
            "broll_images": broll_images,
            "grok_videos": grok_videos,
            "broll_table": broll_table,
            "broll_rows": broll_rows,
            "youtube_details": youtube_details,
            "markdown_path": saved_markdown_path,
            "docx_path": saved_docx_path,
            "shortened_script": shortened_script,
        }
        streamer.result["stages_run"] = sorted(
            {"load"} | _stages_run | _artifact_stages(streamer.result))
        # Persist every artifact of this version so the script restores its tabs
        # when reopened later (Grok videos are persisted separately by Script-ID).
        try:
            _persist_version_artifacts(
                proc_script_id, proc_script_version, streamer.result, script_title)
        except Exception as _e:
            logger.warning(f"⚠️ version artifact persist (process) failed: {_e}")
        logger.info("✅ Script processing completed successfully")
        # Send done=True AFTER result is set so the SSE handler always finds a valid result.
        streamer.send_update("✅ Script processing complete!", 100)

    except Exception as e:
        error_msg = f"Error: {str(e)}"
        logger.error(f"💥 Exception during script processing: {error_msg}")
        streamer.send_update(f"❌ {error_msg}", -1)
        streamer.result = {"success": False, "error": error_msg}


async def test_mode_simulation(session_id):
    """Quick test mode - simulates script creation in 10 seconds"""
    import time
    import asyncio

    logger.info(f"⚡ Starting test mode simulation for {session_id}")

    if session_id not in progress_streams:
        logger.error(f"❌ No progress stream for session {session_id}")
        return

    streamer = progress_streams[session_id]

    try:
        # Simulate the 7-chapter workflow with fast updates
        test_chapters = [
            "Introduction: Setting the Stage",
            "Chapter 1: The Problem",
            "Chapter 2: Understanding the Context",
            "Chapter 3: Exploring Solutions",
            "Chapter 4: Implementation Strategy",
            "Chapter 5: Real-World Applications",
            "Conclusion: Looking Forward"
        ]

        # Send initial message
        streamer.send_update("🚀 Starting test script creation...", 5)
        await asyncio.sleep(1)

        # Simulate writing each chapter (1 second per chapter)
        for i, chapter in enumerate(test_chapters):
            progress = 10 + (i * 12)  # Distribute progress from 10-94%
            streamer.send_update(f"📝 Writing {chapter}...", progress)
            await asyncio.sleep(1)

            # Show completion of chapter
            char_count = 1000 + (i * 200)  # Fake character counts
            streamer.send_update(f"✅ {chapter} completed ({char_count} chars)",
                                 progress + 2)
            await asyncio.sleep(0.5)

        # Final processing steps
        streamer.send_update("✨ Enhancing script formatting...", 96)
        await asyncio.sleep(1)

        streamer.send_update("🔍 Adding tool recommendations...", 98)
        await asyncio.sleep(1)

        # Create a simple test result
        test_script = """Welcome to AI with Roz, I'm Roz's AI Clone. 

This is a test script created in fast mode for debugging purposes.

Chapter 1: The Problem
This chapter discusses the main challenges...

Chapter 2: Understanding the Context  
Here we explore the broader implications...

[Continue with remaining chapters...]

===============================
TOOLS
===============================

• OpenAI GPT-4 - AI writing assistant
• Canva - Design and presentation tools
• YouTube Studio - Video optimization"""

        # Store test result
        streamer.result = {
            "success": True,
            "enhanced_script": test_script,
            "word_count": _spoken_word_count(test_script),
            "reading_time": f"{round(_spoken_word_count(test_script) / HEYGEN_WPM)} min",
            "audience": "test audience",
            "production_type": "test",
        }

        # Send completion message
        streamer.send_update("✅ Test script creation complete!", 100)
        logger.info(f"✅ Test mode completed for session {session_id}")

    except Exception as e:
        error_msg = f"Test mode error: {str(e)}"
        logger.error(f"❌ Test mode error for {session_id}: {error_msg}")
        streamer.send_update(f"❌ {error_msg}", -1)
        streamer.result = {"success": False, "error": error_msg}


@app.route("/test-sse")
def test_sse():
    """Test SSE completion behavior without running full script creation"""
    return render_template("test_sse.html")


@app.route("/test-progress/<session_id>")
def test_progress_stream(session_id):
    """Test SSE endpoint that simulates script creation completion"""
    import time

    def generate():
        try:
            # Simulate progress messages
            messages = [
                ("🚀 Starting test...", 10),
                ("📝 Processing step 1...", 30),
                ("📝 Processing step 2...", 60),
                ("✅ Almost done...", 90),
                ("✅ Test complete!", 100)
            ]

            for message, progress in messages:
                update = {
                    "message": message,
                    "progress": progress,
                    "timestamp": time.time(),
                    "done": progress == 100
                }

                logger.info(f"🔄 TEST SSE sending: {json.dumps(update)}")
                yield f"data: {json.dumps(update)}\n\n"

                if progress == 100:
                    logger.info(f"🎯 TEST SSE completion message sent")
                    # Don't send closing message - client will close connection
                    break

                time.sleep(1)  # 1 second between messages

        except Exception as e:
            logger.error(f"TEST SSE error: {e}")
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
        finally:
            logger.info(f"🔚 TEST SSE stream ended")

    response = Response(generate(), mimetype="text/event-stream")
    response.headers['Cache-Control'] = 'no-cache'
    response.headers['Connection'] = 'keep-alive'
    response.headers['X-Accel-Buffering'] = 'no'
    return response


@app.route("/")
def index():
    """Serve the main ScriptCraft web interface"""
    # Resolve API keys with precedence: saved settings file > environment variable > empty.
    # Environment variables can be set in ~/.zshrc (or any shell rc) for one-time setup:
    #   export XAI_API_KEY="xai-..."
    #   export HEYGEN_API_KEY="sk_V2_..."
    #   export HEYGEN_VOICE_ID="..."
    #   export GOOGLE_API_KEY="..."
    settings = {}
    try:
        settings = _load_scriptcraft_settings()
    except Exception as e:
        logger.warning(f"⚠️ Could not preload settings for template: {e}")

    def _resolve(setting_key: str, env_var: str) -> str:
        # Grok accepts the container's GROK_API_KEY as well as XAI_API_KEY,
        # and ignores a masked hint saved in settings.
        if setting_key == "grok_api_key":
            return _saved_or_env_key(setting_key, env_var)
        return (
            (settings.get(setting_key) or "").strip()
            or os.getenv(env_var, "").strip()
        )

    return render_template(
        "index.html",
        version=VERSION,
        agent_mode=(os.environ.get("FOUNDRY_API_MODE") or "v2").lower(),
        container_mode=bool(app.config.get("CONTAINER_MODE", False)),
        saved_grok_api_key=_mask_key(_resolve("grok_api_key", "XAI_API_KEY")),
        saved_heygen_api_key=_mask_key(_resolve("heygen_api_key", "HEYGEN_API_KEY")),
        saved_heygen_voice_id=_resolve("heygen_voice_id", "HEYGEN_VOICE_ID"),
        saved_google_api_key=_mask_key(_resolve("google_api_key", "GOOGLE_API_KEY")),
    )


@app.route("/api/agent-mode", methods=["GET", "POST"])
def agent_mode_api():
    """Get the active Foundry agent API mode. v1 (classic Assistants) is retired —
    the app is Foundry v2 only, so this always reports 'v2' and rejects any attempt
    to switch to v1."""
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        requested = (data.get("mode") or "").strip().lower()
        if requested and requested != "v2":
            return jsonify({
                "success": False,
                "error": "v1 (classic Assistants) is disabled. This app runs on "
                         "Foundry v2 only.",
            }), 400
        os.environ["FOUNDRY_API_MODE"] = "v2"
    try:
        from linedrive_azure.agents.base_agent_client import agent_backend_summary
        agents = agent_backend_summary()
    except Exception as e:
        agents = f"unknown ({e})"
    return jsonify({"success": True, "mode": "v2", "agents": agents})


# ---------------------------------------------------------------------------
# Idea Generator (Claude Opus 5 + web search)
#
# Brainstorm video-episode ideas from a free-text request, then expand the
# chosen idea into a full creative brief in the channel's house format. Uses
# ANTHROPIC_API_KEY from the root .env (loaded at startup). Web search is
# enabled so "trending / last month" style requests are grounded in real,
# current events rather than the model's training cutoff.
# ---------------------------------------------------------------------------

ANTHROPIC_MODEL = "claude-opus-4-8"
# Highest-quality Claude for the interactive Refine feature and the single-pass
# "Pro" script writer. Opus 5.5 is this environment's top alias (also used by
# IDEA_MODEL / GROK_IMAGINE_MODEL) and accepts output_config.effort + adaptive
# thinking. Run both at effort="max" per the user's explicit request.
REFINE_MODEL = "claude-opus-5-5"

# Model used specifically by the Idea Generator (idea brainstorm + brief). Claude
# Opus 5.5 — the newest Opus tier — for the strongest creative/title ideation.
# Kept separate from ANTHROPIC_MODEL so other Claude features are unaffected.
IDEA_MODEL = "claude-opus-5-5"

# The Idea Generator also brainstorms with Grok (xAI) alongside Claude, so each
# batch carries two independent model perspectives (grouped in the UI). Override
# with IDEA_GROK_MODEL in .env. grok-4.5 is the default: it's a fast (~10s),
# capable tier — the newer grok-4.6/4.7 are reasoning-heavy and take 45s–3min,
# which would gate the whole request. Grok is best-effort — if it fails, Claude's
# ideas are still returned.
IDEA_GROK_MODEL = os.getenv("IDEA_GROK_MODEL", "grok-4.5").strip() or "grok-4.5"

# v3: ideas, briefs, and Pro scripts must be about what is happening NOW.
# Without today's date the models treated anything from 2026 as current: an
# April 2026 paper drove a "2027 predictions" script whose first prediction had
# already begun. Grok also brainstormed with no search at all.
IDEA_RECENCY_DAYS = int(os.getenv("IDEA_RECENCY_DAYS", "60"))


def _recency_rules(days: int = IDEA_RECENCY_DAYS) -> str:
    """Today's date plus the currency rules shared by ideas, briefs, and Grok."""
    import datetime as _dt
    today = _dt.date.today()
    since = today - _dt.timedelta(days=days)
    return (
        f"TODAY is {today:%B} {today.day}, {today.year}. CURRENCY RULES: build on "
        f"news, launches, research, and posts from the last {days} days (since "
        f"{since:%B} {since.day}, {since.year}), and search for them first. If an "
        "idea rests on something older, such as a report or paper from earlier in "
        "the year, search for what has happened since and build on the newest "
        "development, not the original. For predictions, forecast only what has NOT "
        "started yet: a development that is already underway is news, not a "
        "prediction, so predict its next step instead."
    )

# --- Idea Generator content lanes -------------------------------------------
# Historically the Idea Generator hard-coded a "careers / resumes / layoffs"
# weighting into its system prompt, so *every* batch drifted back to job-hunting
# ideas no matter what was asked. The lane is now a per-request choice. "auto"
# (the default) applies NO thematic weighting at all — the topic box and the
# live trend signal decide the subject.
IDEA_LANES = {
    "auto": "",
    "careers": (
        "CONTENT LANE — CAREERS & WORK: weight ideas toward helping regular "
        "people AI-proof and accelerate their careers (avoid layoffs, better "
        "interviews/resumes, earn more, save time), while keeping range.\n\n"
    ),
    "everyday": (
        "CONTENT LANE — EVERYDAY LIFE: weight ideas toward using AI in daily "
        "life outside of work — home, money, family, health, travel, learning, "
        "hobbies, admin drudgery. Do NOT default to job/resume/career ideas.\n\n"
    ),
    "news": (
        "CONTENT LANE — AI NEWS & BIG MOVES: weight ideas toward reacting to "
        "real, current, named AI events — launches, announcements, public "
        "statements by major figures, industry shake-ups. Anchor every idea in "
        "a specific verifiable thing that actually happened, name the people "
        "and products involved, and explain what it means for a normal viewer. "
        "Do NOT default to job/resume/career ideas.\n\n"
    ),
    "tools": (
        "CONTENT LANE — TOOLS & HOW-TO: weight ideas toward hands-on demos, "
        "comparisons, workflows and step-by-steps with specific named AI "
        "tools. Do NOT default to job/resume/career ideas.\n\n"
    ),
}
IDEA_LANE_DEFAULT = "auto"

# --- Explainer / tutorial ideas (Format: "explainer") ------------------------
# The default idea prompt makes every idea an opinionated take built on news
# from the last IDEA_RECENCY_DAYS, and the channel playbook says to reframe
# explainers and how-tos "as a fight, a bet, or a winner and a loser". So a plain
# request such as "explain the AI terms people keep hearing" or "go through each
# AI benchmark and explain it" came back as hot takes about who is winning
# (user, 2026-11-29). This format teaches instead: no side, no verdict, no news
# hook, and the playbook and model episode are left out; search is only for
# getting today's names, versions, and scores right.
IDEA_EXPLAINER_FORMATS = (
    "  • 'Every ___ Explained' (walk through a whole set one at a time: every "
    "major AI benchmark, every model family, every kind of AI agent)\n"
    "  • 'N AI Terms You Keep Hearing' (a plain-words glossary: what each term "
    "means, an everyday example, and why it matters)\n"
    "  • 'How ___ Actually Works' (one idea, step by step, with a simple "
    "picture or analogy)\n"
    "  • '___ vs ___: What Is the Difference?' (two or three things people mix up)\n"
    "  • 'Step-by-Step Tutorial' (do one real task from zero, with the exact "
    "clicks and prompts)\n"
    "  • '___ Explained in 5 Minutes' (the short version a beginner can repeat "
    "to a friend)\n"
    "  • 'How to Read ___' (make sense of a score, chart, leaderboard, or spec sheet)\n"
    "  • 'Myths vs Facts' (common beliefs checked one by one)\n"
)


def _today_words() -> str:
    import datetime as _dt
    today = _dt.date.today()
    return f"{today:%B} {today.day}, {today.year}"


def _explainer_ideas_system(lane_block: str) -> str:
    """System prompt for a batch of teaching ideas (Format: Explainer / tutorial)."""
    return (
        "You are the creative producer for @AIwithRoz, a YouTube channel about "
        "AI for a general audience. This batch is TEACHING videos: explainers "
        "and tutorials that make an AI subject clear to a beginner. An explainer "
        "does not need to take a side, name winners and losers, or reach a "
        "verdict, and it does not need a news hook: its value is that the viewer "
        "understands something, or can do something, by the end. Stay true: no "
        "invented facts, numbers, or quotes.\n\n"
        + lane_block +
        "FORMAT REQUIREMENT — EXPLAINER / TUTORIAL (this overrides every other "
        "format): EVERY one of the 10 ideas MUST be a teaching video in one of "
        "these explainer formats, and the set should use several of them:\n"
        + IDEA_EXPLAINER_FORMATS + "\n"
        "When the subject is a set of things (terms, benchmarks, tools, model "
        "types), an idea can walk through the whole set one item at a time; say "
        "how many items it covers in the title when natural ('12 AI Benchmarks "
        "Explained').\n\n"
        "TITLE CRAFT: clear first, then curious. Say exactly what the viewer "
        "will learn, use a number when natural, keep the word 'AI' visible, and "
        "aim for ~50–60 characters. A light curiosity hook is welcome ('… and "
        "the Score You Can't Trust'), but the title must promise a clear "
        "explanation, not a fight. Each idea needs a cold-open hook: a common "
        "confusion, a surprising fact, or a question the viewer has asked "
        "themselves. Make the ideas genuinely different from each other: no "
        "near-duplicates.\n\n"
        f"TODAY is {_today_words()}. Explainers are evergreen, so they do NOT "
        "need to build on recent news. Use web search only to get the facts "
        "current: the names, versions, scores, and leaders that are true today "
        "(for example, which benchmarks the labs report now and which models top "
        "them). Do not hunt for news, and do not turn an explainer into a news "
        "reaction or a hot take."
    )


IDEA_EXPLAINER_BRIEF_FORMAT = (
    "FORMAT (REQUIRED): This is a TEACHING EXPLAINER / TUTORIAL episode, not an "
    "opinion piece. The brief MUST make that explicit: name every item the video "
    "walks through, in order (every term, benchmark, step, or part), one item per "
    "segment, each with what it is in plain words, an everyday example or "
    "analogy, and why it matters to the viewer or how to read it. It builds "
    "understanding step by step and ends with a short recap and one thing to "
    "try, not a verdict.\n\n"
)


# Model used for the optional "final polish" pass on a finished script. Claude
# Fable 5 is Anthropic's newest storytelling-tuned model; it rewrites the script
# to be punchier, more current, and more advanced without changing the format.
# Falls back to ANTHROPIC_MODEL automatically if it isn't available on the key.
POLISH_MODEL = "claude-fable-5"


def _web_search_tool(max_uses: int = 4) -> dict:
    """Web search tool capped at `max_uses` calls to bound latency."""
    return {
        "type": "web_search_20260209",
        "name": "web_search",
        "max_uses": max_uses,
    }

# The exact house format for a script brief — given to the model so the
# generated description matches what the script generator expects downstream.
IDEA_BRIEF_EXAMPLE = (
    "AI just crossed a line most people missed: it stopped being a chatbot you "
    "talk to and became an assistant that does things for you. In this episode "
    "we stand at that turning point and look at what it actually means for your "
    "everyday life — the assistant that plans the trip, clears the inbox, and "
    "watches your calendar while you live your day. We'll show you why mid-2026 "
    "is the single best on-ramp regular people will ever get, and why being here "
    "now means you're early, not late. You'll leave excited about exactly one "
    "thing you can switch on this week.\n\n"
    "TONE: Energizing, optimistic, momentum-building — TED-talk meets morning "
    "pump-up. Short punchy lines mixed with longer rhythmic ones. The listener "
    "should feel they're standing at the edge of an opportunity, not a cliff.\n"
    "CORE MESSAGE: AI just stopped being a chatbot you talk to and became an "
    "assistant that does things for you. This episode shows where the technology "
    "actually is in 2026 and why the next 12 months are the best on-ramp regular "
    "people will ever get — you are early, not late.\n"
    "LANGUAGE CUES: \"unlock,\" \"your new superpower,\" \"lean in,\" \"this is "
    "for you,\" \"more time for what matters.\" Grounded but electric. No "
    "hype-bro clichés.\n"
    "2026 TOUCHPOINTS: Agentic assistants (Gemini Spark, ChatGPT's agent, "
    "Perplexity Comet) acting on your behalf; AI moving into Gmail/Docs/Sheets "
    "and your phone; the shift from 'ask' to 'do.'"
)


def _get_anthropic_client(timeout: float = 60.0):
    """Return an Anthropic client, or None if the key/SDK is unavailable."""
    api_key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if not api_key:
        logger.error("ANTHROPIC_API_KEY not set — add it to the root .env")
        return None
    try:
        import anthropic
    except ImportError:
        logger.error("anthropic SDK not installed — run: pip install anthropic")
        return None
    # Minimal retries so a stalled web-search call fails fast and we can fall
    # back to a no-search generation instead of appearing hung. `timeout` is
    # tunable per caller: short for quick drafts, longer for a full-script
    # polish where web search over a long input legitimately takes a while.
    return anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=1)


class ClaudeReplyCutOff(RuntimeError):
    """Claude stopped at max_tokens, so its reply is incomplete."""


def _anthropic_complete(system: str, user: str, max_tokens: int = 4000,
                        use_web_search: bool = True, max_searches: int = 4,
                        model: str = None, timeout: float = 60.0,
                        documents=None, effort: str = None,
                        thinking: bool = False,
                        require_complete: bool = False) -> str:
    """Run one Claude turn, draining the server-side web_search loop.

    `model` defaults to ANTHROPIC_MODEL (Opus 4.8). `timeout` (seconds) bounds
    each request — raise it for long inputs where web search takes a while.
    `documents` is an optional list of content blocks (e.g. a base64 PDF
    document block) prepended to the user turn so Claude can ground its output
    in an uploaded file. Returns the concatenated text of the final assistant
    message. If a request with web search fails (e.g. the tool isn't enabled on
    the account), it retries once without tools. Raises on hard failures.
    `require_complete` raises ClaudeReplyCutOff instead of returning a reply
    cut off at max_tokens — for callers that replace a whole script with it.
    """
    _model = model or ANTHROPIC_MODEL
    client = _get_anthropic_client(timeout=timeout)
    if client is None:
        raise RuntimeError(
            "Claude is not configured. Set ANTHROPIC_API_KEY in the root .env "
            "and ensure the anthropic package is installed."
        )
    import anthropic

    # When documents are supplied, the user turn becomes a block list:
    # [<document blocks…>, {"type":"text","text": user}]. Otherwise it stays a
    # plain string (fully backward-compatible with every existing caller).
    if documents:
        user_content = list(documents) + [{"type": "text", "text": user}]
    else:
        user_content = user

    def _run(with_tools: bool, with_extras: bool = True):
        # The server runs the web_search loop and returns pause_turn if it hits
        # its iteration cap; re-send to resume. Cap our own resumes as a guard.
        messages = [{"role": "user", "content": user_content}]
        resp = None
        logger.info(
            "🤖 Claude %s | web_search=%s | effort=%s | calling…",
            _model, "on" if with_tools else "off",
            (effort if (with_extras and effort) else "default"),
        )
        for attempt in range(1, 7):
            kwargs = dict(
                model=_model,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
            )
            if with_tools:
                kwargs["tools"] = [_web_search_tool(max_searches)]
            # Reasoning effort + adaptive thinking (GA on recent Opus). Stripped
            # on a BadRequestError below if a model/endpoint rejects them.
            if with_extras and effort:
                kwargs["output_config"] = {"effort": effort}
            if with_extras and thinking:
                kwargs["thinking"] = {"type": "adaptive"}
            resp = client.messages.create(**kwargs)
            # Surface what the model actually did this round-trip.
            searches = [
                getattr(b, "input", {}).get("query", "")
                for b in resp.content
                if getattr(b, "type", None) == "server_tool_use"
            ]
            for q in searches:
                logger.info("   🔎 web search: %s", q)
            u = getattr(resp, "usage", None)
            logger.info(
                "   ↩︎ round %d | stop=%s | searches=%d | out_tokens=%s",
                attempt, resp.stop_reason, len(searches),
                getattr(u, "output_tokens", "?"),
            )
            if resp.stop_reason != "pause_turn":
                break
            logger.info("   ⏸ pause_turn — resuming the search loop…")
            messages = messages + [{"role": "assistant", "content": resp.content}]
        return resp

    try:
        resp = _run(use_web_search)
    except anthropic.BadRequestError as e:
        _msg = str(e).lower()
        if (effort or thinking) and (
            "effort" in _msg or "output_config" in _msg or "thinking" in _msg
        ):
            # Model/endpoint doesn't accept effort/thinking — retry without them.
            logger.warning(
                "Claude: effort/thinking rejected (%s); retrying without them",
                str(e)[:100],
            )
            try:
                resp = _run(use_web_search, with_extras=False)
            except Exception:
                resp = _run(False, with_extras=False)
        elif use_web_search:
            logger.warning(
                "Claude bad request on search path (%s); retrying WITHOUT "
                "web search", str(e)[:100])
            resp = _run(False)
        else:
            raise
    except Exception as e:
        # Web search can stall or rate-limit. On ANY failure of the search
        # path (timeout, rate limit, connection), fall back to a fast
        # no-search generation so the request still returns useful output.
        if use_web_search:
            logger.warning(
                "Claude web_search path failed (%s: %s); retrying WITHOUT "
                "web search", type(e).__name__, e,
            )
            resp = _run(False)
        else:
            raise

    if require_complete and getattr(resp, "stop_reason", None) == "max_tokens":
        raise ClaudeReplyCutOff(
            f"Claude hit its {max_tokens:,}-token reply limit before finishing, "
            "so the reply was cut off and nothing was changed.")

    # With web search the response interleaves narration text, server_tool_use,
    # and web_search_tool_result blocks. Only the final run of text blocks (after
    # the last tool activity) is the actual answer — keep that, drop the
    # "Let me search…" preamble by resetting whenever a non-text block appears.
    parts = []
    for b in resp.content:
        if getattr(b, "type", None) == "text":
            parts.append(b.text)
        else:
            parts = []
    return "".join(parts).strip()


def _json_loads_lenient(s: str):
    """json.loads, but also tolerating trailing commas (,] or ,}). None on fail."""
    try:
        return json.loads(s)
    except Exception:
        try:
            return json.loads(re.sub(r",\s*([\]}])", r"\1", s))
        except Exception:
            return None


def _json_coerce_array(data):
    """Return a list from a bare array or a {"ideas": [...]}-style wrapper."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("ideas", "episodes", "results", "items", "data"):
            v = data.get(k)
            if isinstance(v, list):
                return v
        for v in data.values():
            if isinstance(v, list):
                return v
    return None


def _iter_balanced_spans(s: str, open_c: str, close_c: str):
    """Yield each top-level balanced open_c..close_c span, ignoring brackets
    that appear inside JSON string literals."""
    depth = 0
    start = -1
    in_str = False
    esc = False
    for i, ch in enumerate(s):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            continue
        if ch == open_c:
            if depth == 0:
                start = i
            depth += 1
        elif ch == close_c and depth > 0:
            depth -= 1
            if depth == 0 and start != -1:
                yield s[start:i + 1]


def _parse_json_array(text: str) -> list:
    """Best-effort extraction of a JSON array of objects from model output.

    Tolerates markdown code fences, conversational preamble/suffix (even when it
    contains stray brackets like "[trends]"), a {"ideas": [...]} wrapper, and
    trailing commas — all of which the model occasionally emits despite being
    told to return only a bare array."""
    if not text:
        return []
    t = text.strip()
    # Prefer the contents of a fenced code block if one is present anywhere.
    fence = re.search(r"```(?:json|javascript|js)?\s*(.*?)```", t,
                      re.DOTALL | re.IGNORECASE)
    if fence:
        t = fence.group(1).strip()
    # 1) Whole-string parse (bare array or wrapper object).
    arr = _json_coerce_array(_json_loads_lenient(t))
    if arr is not None:
        return arr
    # 2) Scan for balanced [...] arrays anywhere; keep the largest that parses.
    best = None
    for span in _iter_balanced_spans(t, "[", "]"):
        cand = _json_coerce_array(_json_loads_lenient(span))
        if cand and (best is None or len(cand) > len(best)):
            best = cand
    if best is not None:
        return best
    # 3) Last resort: pull individual {…} objects that look like ideas.
    objs = []
    for m in re.finditer(r"\{[^{}]*\}", t, re.DOTALL):
        d = _json_loads_lenient(m.group(0))
        if isinstance(d, dict) and ("title" in d or "angle" in d):
            objs.append(d)
    return objs


# Conversational lead-ins the model sometimes prepends after web search, even
# when told not to. Specific enough not to clip a real opening sentence.
_PREAMBLE_MARKERS = (
    "here's the creative brief", "here is the creative brief",
    "here's the brief", "here is the brief",
    "here's your creative brief", "here is your creative brief",
    "here's a creative brief", "here is a creative brief",
    "i have everything i need", "i have what i need",
    "i'll research", "i will research", "let me research",
    "i now have", "i have enough",
)


def _strip_preamble(text: str) -> str:
    """Peel leading meta sentences (e.g. 'Here's the brief.') one at a time.

    Only a single leading sentence is removed per pass, and only if it matches
    a known lead-in marker — so a real opening sentence that happens to share a
    line/paragraph with the lead-in is preserved.
    """
    if not text:
        return text
    t = text.lstrip()
    for _ in range(4):  # peel a few stacked lead-ins
        # A leading sentence: up to the first . ! ? on the same line.
        m = re.match(r"^([^.!?\n]*[.!?]+)(\s+)(.*)$", t, re.DOTALL)
        if not m:
            break
        sentence = m.group(1).strip().lower()
        if any(k in sentence for k in _PREAMBLE_MARKERS):
            t = m.group(3).lstrip()
            continue
        break
    return t


def _extract_brief(text: str) -> str:
    """Pull the brief out of its ===BRIEF=== / ===END=== sentinels.

    Falls back to stripping conversational preamble if the model omitted the
    markers (or only one of them).
    """
    if not text:
        return text
    m = re.search(r"===BRIEF===\s*(.*?)\s*===END===", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    # Only the opening marker present — take everything after it.
    m = re.search(r"===BRIEF===\s*(.*)$", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    return _strip_preamble(text)


# Persist generated idea batches so they survive restarts and can be reloaded
# next time the Idea Generator panel is opened. Stored alongside the app's
# other settings in ~/.scriptcraft/.
# v3: SCRIPTCRAFT_IDEAS_HISTORY_FILE points the Idea Generator at another
# history file (for test runs); the default is shared with v2.
_IDEAS_HISTORY_PATH = Path(
    os.environ.get("SCRIPTCRAFT_IDEAS_HISTORY_FILE")
    or (Path.home() / ".scriptcraft" / "idea_generator.json")
).expanduser()
_IDEAS_HISTORY_MAX = 25


def _load_idea_history() -> list:
    try:
        if _IDEAS_HISTORY_PATH.exists():
            with open(_IDEAS_HISTORY_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
    except Exception as e:
        logger.warning(f"⚠️ Could not load idea history: {e}")
    return []


def _find_idea_batch(batch_id: str):
    """Return the saved batch dict with this id, or None."""
    bid = (batch_id or "").strip()
    if not bid:
        return None
    for b in _load_idea_history():
        if b.get("id") == bid:
            return b
    return None


def _save_idea_batch(user_request: str, ideas: list,
                     source_document: dict = None, idea_format: str = "") -> dict:
    """Prepend a new {id, request, ideas, created_at[, idea_format]} batch; cap the history.

    `source_document`, when a file was attached, is {name, text} — the extracted
    document text (trimmed) so it can later ground the brief and be injected into
    the Topic Assistant / Script Writer prompts."""
    batch = {
        "id": str(uuid.uuid4()),
        "request": user_request,
        "ideas": ideas,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    if idea_format:
        batch["idea_format"] = idea_format
    if source_document and (source_document.get("text") or "").strip():
        batch["source_document"] = {
            "name": (source_document.get("name") or "attachment")[:200],
            "text": source_document["text"][:_IDEA_DOC_STORE_CHARS],
        }
    history = [batch] + _load_idea_history()
    history = history[:_IDEAS_HISTORY_MAX]
    try:
        _IDEAS_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(_IDEAS_HISTORY_PATH, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2)
    except Exception as e:
        logger.error(f"❌ Could not save idea history: {e}")
    return batch


def _save_brief_to_batch(batch_id: str, title: str, brief: str,
                         idea_format: str = "") -> None:
    """Persist a generated brief back onto its idea in the saved history, so
    recalling the batch brings the brief back (no regeneration needed)."""
    bid = (batch_id or "").strip()
    if not bid or not (brief or "").strip():
        return
    try:
        history = _load_idea_history()
        changed = False
        for b in history:
            if b.get("id") != bid:
                continue
            for idea in (b.get("ideas") or []):
                if (idea.get("title") or "").strip() == (title or "").strip():
                    idea["brief"] = brief
                    if idea_format:
                        idea["brief_format"] = idea_format
                    b["last_brief_title"] = title
                    changed = True
                    break
            break
        if changed:
            with open(_IDEAS_HISTORY_PATH, "w", encoding="utf-8") as f:
                json.dump(history, f, indent=2)
            logger.info("💾 Saved brief onto idea %r in batch %s", title, bid)
    except Exception as e:
        logger.warning(f"⚠️ could not save brief to batch: {e}")


def _extract_youtube_id(url: str):
    """Pull the 11-char video id out of any YouTube URL (or a bare id)."""
    u = (url or "").strip()
    if not u:
        return None
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", u):
        return u
    m = re.search(r"(?:v=|/shorts/|youtu\.be/|/embed/|/live/)([A-Za-z0-9_-]{11})", u)
    return m.group(1) if m else None


def _youtube_adjacency_context(urls, limit: int = 4,
                               transcript_chars: int = 2000) -> list:
    """For each YouTube URL, fetch its title (oEmbed) + transcript excerpt.

    These are the videos the user wants to be "the natural next watch" to. Used
    to steer idea/title/description generation toward suggested-adjacency. Title
    comes from oEmbed (no API key, works anywhere); transcript from
    youtube-transcript-api (best-effort — YouTube often blocks datacenter IPs,
    so cloud runs may get title-only). Returns [{url, video_id, title, channel,
    transcript}]. Never raises.
    """
    out = []
    seen = set()
    for raw in (urls or []):
        vid = _extract_youtube_id(raw)
        if not vid or vid in seen:
            continue
        seen.add(vid)
        watch = f"https://www.youtube.com/watch?v={vid}"
        title, channel = "", ""
        try:
            import requests as _rq
            r = _rq.get("https://www.youtube.com/oembed",
                        params={"url": watch, "format": "json"}, timeout=10)
            if r.status_code == 200:
                j = r.json()
                title = (j.get("title") or "").strip()
                channel = (j.get("author_name") or "").strip()
        except Exception as e:
            logger.info("oEmbed failed for %s: %s", vid, e)
        transcript = ""
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
            snips = YouTubeTranscriptApi().fetch(vid, languages=["en"])
            parts = []
            for s in snips:
                t = getattr(s, "text", None)
                if t is None and isinstance(s, dict):
                    t = s.get("text")
                if t:
                    parts.append(t)
            transcript = " ".join(parts).strip()[:transcript_chars]
        except Exception as e:
            logger.info("transcript fetch failed for %s: %s", vid, e)
        if title or transcript:
            out.append({"url": watch, "video_id": vid, "title": title,
                        "channel": channel, "transcript": transcript})
        if len(out) >= limit:
            break
    return out


def _adjacency_prompt_block(adj: list) -> str:
    """Build the ADJACENCY TARGETS instruction block from fetched context."""
    if not adj:
        return ""
    lines = []
    for i, v in enumerate(adj, 1):
        entry = f"  {i}. Title: \"{v.get('title') or '(untitled)'}\""
        if v.get("channel"):
            entry += f" — by {v['channel']}"
        if v.get("transcript"):
            entry += f"\n     Transcript excerpt: {v['transcript']}"
        lines.append(entry)
    return (
        "ADJACENCY TARGETS — the creator specifically wants OUR video to be the "
        "\"natural next watch\" to these videos, so YouTube suggests ours right "
        "next to them and we inherit their audience. For each idea, take a "
        "response / deeper-dive / specific-application / contrarian / \"part 2\" "
        "angle on these; mirror their topic and title language (same semantic "
        "cluster) WITHOUT copying, and keep our practical AI-for-everyday-life "
        "voice. Prioritize these over the generic trending list below.\n"
        + "\n".join(lines) + "\n\n"
    )


def _fetch_top_youtube_ai_titles(limit: int = 10) -> list:
    """Return the current top AI videos on YouTube as [{title, channel}].

    "Top" = most-viewed AI videos uploaded in roughly the last 45 days, so the
    signal reflects what's resonating right NOW. Tries the YouTube Data API v3
    with GOOGLE_API_KEY first (no OAuth, works headless/cloud); falls back to
    the channel's cached OAuth service if a token already exists. Returns [] on
    any failure so idea generation still works without it.
    """
    from datetime import timezone, timedelta
    published_after = (
        datetime.now(timezone.utc) - timedelta(days=45)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    params = {
        "part": "snippet",
        "q": "artificial intelligence",
        "type": "video",
        "order": "viewCount",
        "maxResults": limit,
        "relevanceLanguage": "en",
        "regionCode": "US",
        "videoCategoryId": "28",    # Science & Technology (filters craft/music/etc.)
        "videoDuration": "medium",  # 4-20 min — excludes Shorts spam
        "publishedAfter": published_after,
    }

    def _titles_from_items(items):
        out = []
        for it in items or []:
            sn = it.get("snippet", {}) or {}
            title = (sn.get("title") or "").strip()
            if title:
                out.append({"title": title,
                            "channel": (sn.get("channelTitle") or "").strip()})
        return out[:limit]

    # 1) API-key path (simplest; no OAuth; works in the cloud container).
    api_key = (os.getenv("GOOGLE_API_KEY") or "").strip()
    if api_key:
        try:
            import requests as _rq
            r = _rq.get("https://www.googleapis.com/youtube/v3/search",
                        params={**params, "key": api_key}, timeout=12)
            if r.status_code == 200:
                out = _titles_from_items((r.json() or {}).get("items"))
                if out:
                    return out
            else:
                logger.info("YouTube Data API (key) %s: %s",
                            r.status_code, r.text[:180])
        except Exception as e:
            logger.info("YouTube Data API (key) failed: %s", e)

    # 2) OAuth service path — only if a token is already cached (never trigger
    #    an interactive auth flow just to fetch titles).
    try:
        import youtube_publisher as yp
        tok = getattr(yp, "TOKEN_PATH", None)
        if tok is not None and Path(tok).exists():
            service = yp._build_service()
            resp = service.search().list(**params).execute()
            out = _titles_from_items(resp.get("items"))
            if out:
                return out
    except Exception as e:
        logger.info("YouTube Data API (oauth) failed: %s", e)

    return []


# Attachments the Idea Generator accepts as the basis for the brainstorm.
# PDFs go to Claude as a native document block (it reads them directly, no
# text-extraction lib needed on SDK >=0.30); plain-text/markdown are sent as a
# text document block. Capped so a huge upload can't blow the request budget.
_IDEA_DOC_MAX_BYTES = 32 * 1024 * 1024   # 32 MB (Anthropic PDF request cap)
_IDEA_TEXT_EXT = {".txt", ".md", ".markdown", ".rtf", ".csv"}
# How much of the extracted document text we (a) persist on the saved idea
# batch, and (b) inject into the Topic Assistant / Script Writer prompt. The
# Foundry agents take plain text and have finite context, so the excerpt is
# trimmed hard; the full text still powers the Claude idea/brief passes.
_IDEA_DOC_STORE_CHARS = 60000     # cap kept in idea_generator.json per batch
_IDEA_DOC_EXCERPT_CHARS = 8000    # cap injected into the script workflow


def _extract_pdf_text(raw: bytes) -> str:
    """Best-effort plain-text extraction from PDF bytes via pypdf. Returns ""
    if pypdf is missing or the PDF has no extractable text (e.g. scanned)."""
    try:
        import io
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        parts = []
        for page in reader.pages:
            try:
                parts.append(page.extract_text() or "")
            except Exception:
                continue
        return "\n".join(p for p in parts if p).strip()
    except Exception as e:
        logger.info("PDF text extraction unavailable/failed: %s", e)
        return ""


def _idea_document_block(storage):
    """Turn an uploaded Werkzeug file into an Anthropic content block.

    Returns (block, filename, text) where `text` is a best-effort plain-text
    rendering of the document for reuse by the text-based Topic Assistant /
    Script Writer agents (empty string if none could be extracted). Raises
    ValueError with a user-facing message on an empty file, an oversize file,
    or an unsupported type.
    """
    import base64 as _b64
    name = (getattr(storage, "filename", "") or "attachment").strip()
    raw = storage.read()
    if not raw:
        raise ValueError("The attached file is empty.")
    if len(raw) > _IDEA_DOC_MAX_BYTES:
        mb = _IDEA_DOC_MAX_BYTES // (1024 * 1024)
        raise ValueError(f"Attachment is too large (max {mb} MB).")
    ext = os.path.splitext(name)[1].lower()
    ctype = (getattr(storage, "mimetype", "") or "").lower()
    is_pdf = ext == ".pdf" or ctype == "application/pdf"
    if is_pdf:
        block = {
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": "application/pdf",
                "data": _b64.standard_b64encode(raw).decode("ascii"),
            },
            "title": name[:200],
            "citations": {"enabled": False},
        }
        return block, name, _extract_pdf_text(raw)
    if ext in _IDEA_TEXT_EXT or ctype.startswith("text/"):
        try:
            text = raw.decode("utf-8", "replace")
        except Exception:
            raise ValueError("Could not read the text attachment.")
        block = {
            "type": "document",
            "source": {"type": "text", "media_type": "text/plain",
                       "data": text},
            "title": name[:200],
            "citations": {"enabled": False},
        }
        return block, name, text.strip()
    raise ValueError(
        "Unsupported attachment type. Upload a PDF or a text/markdown file.")


def _grok_complete(system: str, user: str, model: str = None,
                   temperature: float = 0.8, search_days: int = 0) -> str:
    """Run one Grok (xAI) chat turn and return its text. Raises on failure.

    Used by the Idea Generator so Grok brainstorms alongside Claude. `model`
    defaults to IDEA_GROK_MODEL. With search_days > 0 (v3), Grok gets xAI's
    server-side X search, limited to posts from the last `search_days` days,
    plus web search, capped at 4 agentic turns. grok-4.5 with both took about
    16 s (2026-10-08). Without tools, the caller grounds it through the prompt
    (trend list, adjacency context, attached document text).
    """
    api_key = _resolve_xai_api_key()
    if not api_key:
        raise RuntimeError(
            "xAI/Grok is not configured. Add the Grok key in API Keys, or set "
            "XAI_API_KEY (desktop .env) or GROK_API_KEY (container).")
    try:
        import xai_sdk
        from xai_sdk.chat import system as _xai_system, user as _xai_user
    except ImportError as e:
        raise RuntimeError(f"xai_sdk is not installed: {e}")
    _model = model or IDEA_GROK_MODEL
    logger.info("🤖 Grok %s | calling…", _model)
    try:
        client = xai_sdk.Client(api_key=api_key)
        tools = None
        if search_days > 0:
            try:
                import datetime as _dt
                from xai_sdk.tools import web_search as _xai_web_search
                from xai_sdk.tools import x_search as _xai_x_search
                since = _dt.datetime.now() - _dt.timedelta(days=search_days)
                tools = [_xai_web_search(), _xai_x_search(from_date=since)]
            except ImportError as e:
                logger.warning("Grok search tools unavailable (%s); brainstorming without search", e)

        def _sample(with_tools: bool):
            kwargs = {"tools": tools, "max_turns": 4} if with_tools else {}
            chat = client.chat.create(model=_model, temperature=temperature, **kwargs)
            chat.append(_xai_system(system))
            chat.append(_xai_user(user))
            return chat.sample()

        try:
            resp = _sample(bool(tools))
        except Exception as e:
            if not tools:
                raise
            logger.warning(
                "Grok search failed (%s); retrying without search",
                _redact_secret(str(e), api_key)[:160])
            resp = _sample(False)
        usage = getattr(resp, "server_side_tool_usage", None)
        if usage:
            logger.info("   🔎 Grok searches: %s", usage)
        out = (getattr(resp, "content", "") or "").strip()
        logger.info("✅ Grok %s returned %d chars", _model, len(out))
        return out
    except Exception as e:
        # Provider errors sometimes echo the credential. Never pass it through.
        raise RuntimeError(_redact_secret(str(e), api_key)) from None


@app.route("/api/ideas/generate", methods=["POST"])
def api_ideas_generate():
    """Brainstorm 10 distinct video-episode ideas, grounded by default in the
    current top AI videos on YouTube (request box optional). An optional file
    attachment (PDF or text) can be uploaded as the basis for the ideas."""
    # Accept EITHER application/json (no attachment) OR multipart/form-data
    # (idea request fields + an optional file). Normalize both into `data`.
    idea_doc = None
    idea_doc_name = ""
    idea_doc_text = ""
    if request.files and request.files.get("file"):
        data = {
            "request": request.form.get("request", ""),
            "adjacency_urls": request.form.get("adjacency_urls", ""),
            "lane": request.form.get("lane", ""),
            "idea_format": request.form.get("idea_format", ""),
        }
        try:
            idea_doc, idea_doc_name, idea_doc_text = _idea_document_block(
                request.files["file"])
        except ValueError as e:
            return jsonify({"success": False, "error": str(e)}), 400
    else:
        data = request.get_json(silent=True) or {}
    user_request = (data.get("request") or "").strip()
    # Did the producer actually type a specific topic OR attach a file? Either
    # becomes the HARD anchor for all 10 ideas (vary angle/format, never the
    # subject). If neither, we fall back to a trend-driven brainstorm.
    has_doc = idea_doc is not None
    has_request = bool(user_request) or has_doc

    # Content lane — which thematic bucket to weight toward. Defaults to "auto"
    # (no weighting) so the generator no longer silently drags every batch back
    # to the careers/resume lane.
    lane_key = (data.get("lane") or IDEA_LANE_DEFAULT).strip().lower()
    if lane_key not in IDEA_LANES:
        lane_key = IDEA_LANE_DEFAULT
    lane_block = IDEA_LANES[lane_key]

    # Optional adjacency targets: YouTube links the creator wants to be the
    # "natural next watch" to. We fetch each title + transcript and steer the
    # ideas to ride them (suggested-adjacency). Accept a list or newline string.
    adj_raw = data.get("adjacency_urls")
    if isinstance(adj_raw, str):
        adj_urls = [u for u in re.split(r"[\s,]+", adj_raw) if u.strip()]
    elif isinstance(adj_raw, list):
        adj_urls = [str(u).strip() for u in adj_raw if str(u).strip()]
    else:
        adj_urls = []
    adjacency = _youtube_adjacency_context(adj_urls) if adj_urls else []

    # Optional idea FORMAT (structure). Forces every idea — and its downstream
    # brief — into a list / "N levels of" / explainer shape. "auto" leaves it free.
    idea_format = (data.get("idea_format") or "auto").strip().lower()
    explainer = idea_format == "explainer"

    # By default, ground the brainstorm in the CURRENT top AI videos on YouTube
    # (pulled live at generation time). The request box is now optional.
    top_videos = _fetch_top_youtube_ai_titles(10)
    if top_videos:
        _listing = "\n".join(
            f"  {i}. {v['title']}" + (f"  — {v['channel']}" if v.get('channel') else "")
            for i, v in enumerate(top_videos, 1)
        )
        if explainer and not has_request:
            trend_block = (
                "CURRENT TOP AI VIDEOS ON YOUTUBE (most-viewed recent uploads, "
                "pulled just now):\n" + _listing + "\n\n"
                "Use these to spot the AI terms, tools, and ideas viewers keep "
                "hearing about right now and would like explained plainly. Do "
                "NOT restate these titles or turn them into hot takes.\n\n"
            )
        elif has_request:
            # A topic was given — trends are CONTEXT ONLY (tone/timeliness), they
            # must NOT pull ideas off the requested topic.
            trend_block = (
                "CURRENT TOP AI VIDEOS ON YOUTUBE (context only, pulled just "
                "now):\n" + _listing + "\n\n"
                "Use these ONLY to keep the framing timely and click-worthy. Do "
                "NOT let them steer the ideas away from the requested topic "
                "below — the topic wins.\n\n"
            )
        else:
            trend_block = (
                "CURRENT TOP AI VIDEOS ON YOUTUBE (most-viewed recent uploads, "
                "pulled just now):\n" + _listing + "\n\n"
                "Treat these as a live signal of what's resonating right now. "
                "Propose fresh, distinct episode ideas that ride these trends or "
                "fill the gaps between them — do NOT simply restate these "
                "titles.\n\n"
            )
    elif has_request:
        trend_block = ""
    else:
        trend_block = (
            "Use web search to find the CURRENT top/trending AI videos on "
            "YouTube right now and ground your ideas in what's resonating.\n\n"
        )
    if not user_request and not has_doc:
        user_request = (
            "AI explainer and tutorial ideas for the terms and tools viewers keep "
            "hearing about" if explainer else
            "Trending AI episode ideas based on the current top AI videos on YouTube")

    system = _explainer_ideas_system(lane_block) if explainer else (
        "You are the creative producer for @AIwithRoz, a YouTube channel of "
        "provocative, opinionated videos about AI and the people and companies "
        "behind it (2026, general audience). Every idea takes a side on a "
        "contested question the viewer cares about, names who wins and who "
        "loses, and promises a verdict, while staying true: no invented facts, "
        "quotes, or events.\n\n"
        + lane_block +
        "Bias every idea toward one of these PROVEN breakout formats:\n"
        "  • 'The Power Play' (a named power player, a bold verdict, and the "
        "numbered reasons: 'Musk Will Win the AI Race - Here is Why'; this is "
        "the channel's best performer)\n"
        "  • 'Follow the Money' (who is getting rich or paying the price: 'The "
        "People Getting Rich Off Of AI Doom')\n"
        "  • 'I Let AI ___ for a Week' (experiment/challenge — built-in suspense)\n"
        "  • 'AI Teardown' (rebuild something of the viewer's, before→after)\n"
        "  • 'What This Means for YOU' (react to a fresh AI drop, everyday-life lens)\n"
        "  • 'The 5-Minute AI Fix' (one annoying problem solved fast)\n"
        "  • 'Can AI Actually Do This?' (skeptic tests a bold claim)\n"
        "  • 'Who Actually Wins/Loses' (follow the consequences of a real AI move)\n\n"
        "TITLE CRAFT (this is what drives clicks): open a curiosity gap or real "
        "stakes, be specific, use a number when natural, keep the word 'AI' "
        "visible, aim for ~50–60 characters, and front-load the benefit. Every "
        "idea must have a strong cold-open hook and be genuinely different from "
        "the others — no near-duplicates. Use web search to ground ideas in "
        "real, current events, products, and announcements.\n\n"
        + _recency_rules()
        + " SEARCH STRATEGY: start with two or three broad searches for the latest "
        "AI news (this week, this month), then build the ideas on what you find. "
        "Do not spend searches confirming ideas one at a time."
        + _channel_playbook_block()
        + _golden_reference_ideas_block(follow_ups=not has_request)
    )
    fmt_name = "explainer formats" if explainer else "breakout formats"
    if has_request and not has_doc:
        # Topic lock: the producer's topic is the subject of ALL ideas. The brand
        # lane / formats / trends are only styling — never swap the subject.
        system += (
            "\n\nTOPIC LOCK: The producer has given a SPECIFIC TOPIC for this "
            "batch (below). Every one of the 10 ideas MUST be directly and "
            f"obviously about THAT topic. The brand lane, {fmt_name}, and "
            "trending videos are ONLY styling and framing — never swap the "
            "subject for a different lane or for whatever is trending. "
            "Vary the angle and format across the 10 ideas; never the subject. "
            "If the topic is narrow, go DEEPER (sub-angles, objections, "
            "use-cases, comparisons, step-by-steps, myths, mistakes) rather than "
            "broadening into unrelated AI topics."
        )

    if has_doc:
        # A file is the basis. Tell the model to read it and anchor every idea
        # in its content. Works alone or alongside a typed topic (which then
        # narrows the focus within the document).
        system += (
            "\n\nSOURCE DOCUMENT: The producer has ATTACHED a file (shown at the "
            "start of the message) as the basis for this batch. Read it "
            "carefully and ground ALL 10 ideas in its actual content — its "
            "facts, arguments, examples, data, and story. Do not invent details "
            "that contradict it. Pull the most video-worthy hooks, surprises, "
            "and takeaways FROM the document and shape them into episodes."
            + (" The typed topic below narrows which part of the document to "
               "focus on." if user_request else "")
        )

    if idea_format == "list":
        system += (
            "\n\nFORMAT REQUIREMENT — RANKED LIST / COUNTDOWN (this overrides "
            "format variety): EVERY one of the 10 ideas MUST be a ranked list or "
            "countdown video. Each title names a specific number and reads like "
            "'Top 10 AI Tools …', 'The 7 Best …', or '10 AI … Ranked'. Vary the "
            "number (5, 7, 10, 12) and the noun across ideas, but the SHAPE is "
            "always a list of concrete, real, nameable items."
        )
    elif idea_format == "levels":
        system += (
            "\n\nFORMAT REQUIREMENT — 'N LEVELS OF' (this overrides format "
            "variety): EVERY one of the 10 ideas MUST be a tiered 'levels' video "
            "that escalates from basic to advanced. Each title reads like 'The 7 "
            "Levels of …', 'The 5 Stages of …', or 'AI …: From Level 1 to Level "
            "7'. Vary N (5, 7) and the subject across ideas."
        )

    if has_doc:
        src = f' (titled "{idea_doc_name}")' if idea_doc_name else ""
        topic_line = (
            f"SOURCE (REQUIRED): base every one of the 10 ideas on the attached "
            f"document{src} at the start of this message.\n"
        )
        if user_request:
            topic_line += (f"FOCUS within the document: {user_request}\n")
        topic_directive = topic_line + "\n"
        diversity_directive = (
            "Generate exactly 10 video episode ideas, ALL grounded in the "
            f"attached document's content. Map each to one of the {fmt_name} "
            "and make the set diverse across FORMATS and ANGLES drawn "
            "from the document — do not drift to unrelated AI topics or replace "
            "the document's subject with a trending one."
        )
    elif has_request:
        topic_directive = (
            "TOPIC (REQUIRED — every one of the 10 ideas MUST be directly about "
            f"this, and nothing else):\n{user_request}\n\n"
        )
        diversity_directive = (
            "Generate exactly 10 video episode ideas, ALL squarely about the "
            f"topic above. Map each to one of the {fmt_name} and make the "
            "set diverse across FORMATS and ANGLES (not subjects). Do not drift "
            "to unrelated AI topics and do not replace the topic with a trending "
            "one."
        )
    else:
        topic_directive = f"Request: {user_request}\n\n"
        diversity_directive = (
            "Generate exactly 10 video episode ideas. Map each to one of the "
            f"{fmt_name} above, make the set genuinely diverse across "
            "formats and topics, and where it fits, ride the momentum of the "
            "current top AI videos listed"
        )
    user = (
        _adjacency_prompt_block(adjacency) +
        trend_block +
        topic_directive +
        diversity_directive
        + (" — and especially the ADJACENCY TARGETS above"
           if adjacency else "") + ". Respond with ONLY a JSON "
        "array (no prose, no markdown fences) of 10 objects, each with:\n"
        '  "title": a scroll-stopping, click-worthy title (~50–60 chars, keep "AI" visible)\n'
        + ('  "angle": one sentence naming the format + the cold-open hook / what the viewer will '
           'understand or be able to do by the end, ending with what it covers (e.g. "Covers: '
           '<the terms, benchmarks, or steps it walks through>.")\n' if explainer else
           '  "angle": one sentence naming the format + the cold-open hook / why it earns the click, '
           'ending with the news it builds on and that news\'s date (e.g. "Builds on: <news>, <Mon D, YYYY>.")\n')
        +
        "Return only the JSON array."
    )
    logger.info("💡 Idea generation requested: %r (lane=%s, format=%s, top_youtube=%d, adjacency=%d, doc=%s)",
                user_request, lane_key, idea_format, len(top_videos), len(adjacency),
                idea_doc_name or "-")

    # Brainstorm with BOTH Claude Opus 5.5 and Grok (xAI), concurrently, so each
    # batch carries two independent model perspectives (grouped by source in the
    # UI). Each returns up to 10 ideas. Either model failing is non-fatal — we
    # return whatever the other produced, and surface the failure as a warning.
    _CLAUDE_SOURCE = "Claude Opus 5.5"
    _GROK_SOURCE = "Grok"

    def _clean_ideas(raw_text: str, source: str) -> list:
        parsed = _parse_json_array(raw_text)
        return [
            {"title": str(i.get("title", "")).strip(),
             "angle": str(i.get("angle", "")).strip(),
             "source": source}
            for i in parsed
            if isinstance(i, dict) and str(i.get("title", "")).strip()
        ][:10]

    def _gen_claude():
        # Claude gets the PDF as a native document block (best grounding).
        # v3: 8 searches (4 ran out before Claude found news from the recency
        # window) and a longer per-request timeout for the extra search rounds.
        # 16,000 tokens: on 2026-10-29 a run spent 4,000 on searches and its
        # notes and stopped before writing the JSON (0 Claude ideas).
        raw = _anthropic_complete(system, user, max_tokens=16000,
                                  use_web_search=True, max_searches=8,
                                  model=IDEA_MODEL,
                                  documents=[idea_doc] if idea_doc else None,
                                  timeout=180.0 if idea_doc else 120.0)
        return _clean_ideas(raw, _CLAUDE_SOURCE), raw

    def _gen_grok():
        # Grok can't take the PDF block, so inline the extracted text (if any)
        # into its prompt so it's grounded in the same source as Claude.
        grok_user = user
        if has_doc and idea_doc_text.strip():
            grok_user = (
                f'SOURCE DOCUMENT (titled "{idea_doc_name or "attachment"}") — '
                'base every idea on this:\n"""\n'
                + idea_doc_text[:_IDEA_DOC_STORE_CHARS]
                + '\n"""\n\n' + user)
        raw = _grok_complete(system, grok_user, model=IDEA_GROK_MODEL,
                             search_days=IDEA_RECENCY_DAYS)
        return _clean_ideas(raw, _GROK_SOURCE), raw

    import concurrent.futures as _futures
    claude_ideas, grok_ideas = [], []
    warnings = []
    claude_raw = grok_raw = ""
    with _futures.ThreadPoolExecutor(max_workers=2) as _ex:
        _fut_c = _ex.submit(_gen_claude)
        _fut_g = _ex.submit(_gen_grok)
        try:
            claude_ideas, claude_raw = _fut_c.result()
        except Exception as e:
            logger.error(f"❌ Claude idea generation failed: {e}")
            warnings.append(f"Claude Opus 5.5 failed: {e}")
        try:
            grok_ideas, grok_raw = _fut_g.result()
        except Exception as e:
            _msg = _redact_secret(str(e), _resolve_xai_api_key())
            logger.error("Grok idea generation failed: %s", _msg)
            warnings.append(f"Grok failed: {_msg}")

    # Claude group first, then Grok — the UI groups by source in this order.
    clean = claude_ideas + grok_ideas
    if not clean:
        # Log a head + tail sample of the raw model output so a recurrence is
        # diagnosable without guessing (parser hardened, but keep the receipts).
        _raw = (claude_raw or grok_raw or "")
        logger.warning(
            "⚠️ Idea generation returned no parseable ideas "
            "(raw %d chars). HEAD=%r TAIL=%r",
            len(_raw), _raw[:400], _raw[-200:])
        return jsonify({
            "success": False,
            "error": ("Idea generation failed. " + " ".join(warnings)) if warnings
            else "No parseable ideas were returned. Please try again.",
        }), 502
    source_document = (
        {"name": idea_doc_name, "text": idea_doc_text}
        if (has_doc and idea_doc_text.strip()) else None
    )
    batch = _save_idea_batch(user_request, clean, source_document=source_document,
                             idea_format=idea_format)
    logger.info("✅ Idea generation produced %d ideas (Claude=%d, Grok=%d; batch %s%s)",
                len(clean), len(claude_ideas), len(grok_ideas), batch["id"][:8],
                f", doc={idea_doc_name}" if source_document else "")
    return jsonify({
        "success": True, "ideas": clean, "batch_id": batch["id"],
        "top_youtube": top_videos,
        "warnings": warnings,
        # Tell the UI whether this batch carries a forwardable source document
        # (present only when text could be extracted — e.g. not a scanned PDF).
        "source_document": ({"name": idea_doc_name} if source_document else None),
        "adjacency": [{"url": v["url"], "title": v["title"],
                       "channel": v["channel"],
                       "has_transcript": bool(v.get("transcript"))}
                      for v in adjacency],
    })


@app.route("/api/ideas/history", methods=["GET"])
def api_ideas_history():
    """Return saved idea batches, newest first."""
    return jsonify({"success": True, "batches": _load_idea_history()})


@app.route("/api/ideas/history/clear", methods=["POST"])
def api_ideas_history_clear():
    """Delete all saved idea batches."""
    try:
        if _IDEAS_HISTORY_PATH.exists():
            _IDEAS_HISTORY_PATH.unlink()
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
    return jsonify({"success": True})


@app.route("/api/ideas/describe", methods=["POST"])
def api_ideas_describe():
    """Expand a chosen idea into a full creative brief in the house format."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    angle = (data.get("angle") or "").strip()
    user_request = (data.get("request") or "").strip()
    if not title:
        return jsonify({"success": False, "error": "Missing idea title."}), 400

    # If this idea came from a batch that was grounded in an uploaded document,
    # feed that document to Claude too so the brief is anchored in its content
    # (facts, examples, story) — not just the title/angle.
    src_batch = _find_idea_batch(data.get("batch_id"))
    src_doc = (src_batch or {}).get("source_document") or {}
    src_doc_text = (src_doc.get("text") or "").strip()
    src_doc_name = (src_doc.get("name") or "").strip()
    doc_blocks = None
    if src_doc_text:
        doc_blocks = [{
            "type": "document",
            "source": {"type": "text", "media_type": "text/plain",
                       "data": src_doc_text},
            "title": (src_doc_name or "source document")[:200],
            "citations": {"enabled": False},
        }]

    # Optional adjacency targets carried over from generation, so the brief is
    # also inspired by (and positioned next to) the videos the creator picked.
    adj_raw = data.get("adjacency_urls")
    if isinstance(adj_raw, str):
        adj_urls = [u for u in re.split(r"[\s,]+", adj_raw) if u.strip()]
    elif isinstance(adj_raw, list):
        adj_urls = [str(u).strip() for u in adj_raw if str(u).strip()]
    else:
        adj_urls = []
    adjacency = _youtube_adjacency_context(adj_urls) if adj_urls else []

    # Format carried from idea generation — make the brief a list / levels video.
    idea_format = (data.get("idea_format") or "auto").strip().lower()
    fmt_block = ""
    if idea_format == "list":
        fmt_block = (
            "FORMAT (REQUIRED): This is a RANKED LIST / COUNTDOWN episode. The "
            "brief MUST make that explicit — state the exact number of items "
            "(from the title), that the video lists or counts down ALL of them, "
            "one item per segment, each with what it is, who it is for, and the "
            "one catch. Name real, specific items. This is a list, not a general "
            "explainer.\n\n"
        )
    elif idea_format == "levels":
        fmt_block = (
            "FORMAT (REQUIRED): This is an 'N LEVELS OF' episode. The brief MUST "
            "make that explicit — state the number of levels (from the title), "
            "that it escalates from basic to advanced, one level per segment, "
            "each a clear step up from the last.\n\n"
        )
    elif idea_format == "explainer":
        fmt_block = IDEA_EXPLAINER_BRIEF_FORMAT

    explainer = idea_format == "explainer"
    doc_rule = (
        "\n\nSOURCE DOCUMENT: A file (shown at the start of the message) is "
        "the basis for this episode. Ground the brief in its actual content "
        "— its facts, arguments, examples, data, and story — and pull the "
        "core message and 2026 touchpoints from it. Do not contradict it."
        if doc_blocks else ""
    )
    # An explainer teaches: no side, no verdict, no news hook, and none of the
    # channel playbook (which says to reframe explainers as a fight).
    system = (
        "You are a creative director writing a production brief for a clear, "
        "friendly TEACHING video about AI (an explainer or tutorial) for a "
        "general 2026 audience. It explains; it does not argue: no side to take, "
        "no winners and losers, no verdict. Every fact stays true, current, and "
        "attributed. Match the example's exact structure precisely, but not its "
        "opinionated voice.\n\n"
        f"TODAY is {_today_words()}. Before writing, search to confirm the "
        "current names, versions, numbers, and facts the video will teach, so "
        "nothing in it is out of date. Every item in 2026 TOUCHPOINTS must be "
        "current and carry its month and year."
        + doc_rule
    ) if explainer else (
        "You are a creative director writing a production brief for a "
        "provocative, opinionated YouTube video about AI/technology aimed at a "
        "general 2026 audience: it takes a clear side, names who wins and who "
        "loses, and builds to a verdict, while every fact stays true and "
        "attributed. Match the example's exact structure precisely.\n\n"
        + _recency_rules() +
        " Before writing, search for the latest developments on this episode's "
        "subject. Every item in 2026 TOUCHPOINTS must be current and carry its "
        "month and year. If the chosen idea rests on older material, or any of its "
        "predictions has already begun, say so in the brief and build on what "
        "happened since."
        + _channel_playbook_block()
        + doc_rule
    )
    user = (
        _adjacency_prompt_block(adjacency) +
        (f"SOURCE DOCUMENT provided at the start of this message"
         f'{f" (titled \"{src_doc_name}\")" if src_doc_name else ""} — anchor '
         f"the brief in it.\n" if doc_blocks else "") +
        f"Original request: {user_request}\n"
        f"Chosen episode title: {title}\n"
        f"Angle: {angle}\n\n"
        + fmt_block +
        "Write a detailed creative brief for this episode.\n\n"
        "Wrap your output EXACTLY like this — a line containing only "
        "===BRIEF===, then the brief, then a line containing only ===END===. "
        "Output NOTHING before ===BRIEF=== or after ===END=== (no "
        "acknowledgement, no narration, no commentary about your process).\n\n"
        "Between the markers, use EXACTLY this structure, with no markdown "
        "headers other than the capitalized labels shown:\n"
        + ("1. An opening paragraph (4–6 sentences) describing the episode in a "
           "warm, clear, confident voice that says what the viewer will "
           "understand or be able to do by the end.\n" if explainer else
           "1. An opening paragraph (4–6 sentences) describing the episode in a "
           "provocative, confident, momentum-building voice that states the side "
           "the video takes and the verdict it builds to.\n") +
        "2. A blank line, then these four labeled blocks, each starting with the "
        "label in caps followed by a colon, in this order: TONE, CORE MESSAGE, "
        "LANGUAGE CUES, 2026 TOUCHPOINTS.\n\n"
        "Follow this example format closely (do not copy its content):\n\n"
        + IDEA_BRIEF_EXAMPLE
    )
    logger.info("✍️ Brief requested for: %r%s", title,
                f" (grounded in {src_doc_name or 'source doc'})" if doc_blocks else "")
    try:
        # v3: web search on (v2 wrote briefs from the model's own knowledge).
        text = _anthropic_complete(system, user, max_tokens=4000,
                                   use_web_search=True, max_searches=4,
                                   model=IDEA_MODEL,
                                   documents=doc_blocks,
                                   timeout=180.0 if doc_blocks else 150.0)
        text = _extract_brief(text)
    except Exception as e:
        logger.error(f"❌ Idea brief generation failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500

    if not text:
        logger.warning("⚠️ Brief generation returned empty text")
        return jsonify({
            "success": False,
            "error": "Claude returned an empty brief. Please try again.",
        }), 502
    logger.info("✅ Brief generated (%d chars)", len(text))
    # Persist the brief back onto its idea so recalling the batch brings it back.
    _save_brief_to_batch(data.get("batch_id"), title, text, idea_format)
    return jsonify({"success": True, "title": title, "description": text})


# ---------------------------------------------------------------------------
# X (Twitter) posting — promote published YouTube episodes + standalone posts.
#
# Posts from the @AIwithRoz account using OAuth 1.0a user tokens (X_API_KEY,
# X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET in the root .env). The post
# text is drafted by Claude Opus 4.8 (reuses _anthropic_complete). Requires the
# `tweepy` package. All calls degrade gracefully when keys are absent so the
# rest of the app is unaffected.
# ---------------------------------------------------------------------------
X_ACCOUNT_HANDLE = "AIwithRoz"


def _x_credentials():
    """Return the @AIwithRoz OAuth1 credentials, or None if incomplete.

    Same resolution as the HeyGen key: a value saved in the API Keys dialog
    (settings file) wins, then the process env / root .env. Read on every call,
    so a save in the dialog takes effect without a restart."""
    try:
        settings = _load_scriptcraft_settings()
    except Exception:
        settings = {}

    def _r(setting_key, env_var):
        return ((settings.get(setting_key) or "").strip()
                or (os.getenv(env_var) or "").strip())

    creds = {
        "api_key": _r("x_api_key", "X_API_KEY"),
        "api_secret": _r("x_api_secret", "X_API_SECRET"),
        "access_token": _r("x_access_token", "X_ACCESS_TOKEN"),
        "access_secret": _r("x_access_secret", "X_ACCESS_SECRET"),
    }
    if all(creds.values()):
        creds["bearer_token"] = _r("x_bearer_token", "X_BEARER_TOKEN") or None
        return creds
    return None


def _x_client():
    """Build a tweepy v2 client for @AIwithRoz, or raise a clear error."""
    creds = _x_credentials()
    if not creds:
        raise RuntimeError(
            "X (@AIwithRoz) credentials are not configured. Add X API Key, "
            "X API Secret, X Access Token, and X Access Secret in the API Keys "
            "dialog (🔑), or set X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, and "
            "X_ACCESS_SECRET in the root .env (the X app must have Read AND "
            "Write permission)."
        )
    try:
        import tweepy
    except ImportError:
        raise RuntimeError(
            "The 'tweepy' package is not installed. Run: pip install tweepy"
        )
    return tweepy.Client(
        bearer_token=creds.get("bearer_token"),
        consumer_key=creds["api_key"],
        consumer_secret=creds["api_secret"],
        access_token=creds["access_token"],
        access_token_secret=creds["access_secret"],
        wait_on_rate_limit=True,
    )


def _generate_x_post(mode: str, title: str = "", youtube_url: str = "",
                     topic: str = "") -> str:
    """Draft a promo/standalone X post with Claude. mode: 'episode' | 'random'.

    The YouTube link (if any) is appended AFTER the model writes the copy, so
    the model never wastes characters on the URL and can't mangle it. X wraps
    every link to ~23 chars, so we reserve ~24 from the 280 budget.
    """
    link = (youtube_url or "").strip()
    budget = 280 - (24 if link else 0)
    if mode == "episode":
        ctx = f'New YouTube video title: "{title}".'
        if topic:
            ctx += f"\nExtra context: {topic}"
        instruction = (
            "Write an upbeat, engaging X (Twitter) post promoting this brand-new "
            "YouTube video for the @AIwithRoz channel (AI/tech explainers for a "
            "general audience). Hook the reader, tease the value, and add 1-3 "
            "relevant hashtags. Do NOT include the video link — it is appended "
            f"automatically. Keep it under {budget} characters."
        )
    else:
        ctx = f"Topic / what to post about: {topic or title}"
        instruction = (
            "Write an engaging standalone X (Twitter) post for the @AIwithRoz "
            "channel (AI/tech explainers for a general audience) about the topic "
            "below. Make it punchy and shareable with 1-3 relevant hashtags. "
            f"Keep it under {budget} characters."
            + (" You may reference the linked video; the link is appended "
               "automatically." if link else "")
        )
    system = (
        "You are the social media manager for the @AIwithRoz YouTube channel. "
        "You write short, high-energy X posts. Output ONLY the post text — no "
        "surrounding quotes, no preamble, no explanation, no markdown."
    )
    user = f"{instruction}\n\n{ctx}"
    text = _anthropic_complete(system, user, max_tokens=400,
                               use_web_search=False).strip()
    # Strip wrapping quotes the model sometimes adds.
    if len(text) >= 2 and text[0] in "\"'" and text[-1] == text[0]:
        text = text[1:-1].strip()
    if len(text) > budget:
        text = text[:budget].rstrip()
    if link:
        text = f"{text}\n{link}"
    return text


@app.route("/api/x/status", methods=["GET"])
def api_x_status():
    """Report whether @AIwithRoz X posting is configured (keys present)."""
    return jsonify({
        "success": True,
        "configured": _x_credentials() is not None,
        "account": X_ACCOUNT_HANDLE,
    })


# ---------------------------------------------------------------------------
# Final polish pass — take the finished script from the Azure agents and run it
# through Claude Fable 5 for one more spin: sharper hooks, current references,
# punchier lines. The house format (chapters, Host:/VISUAL CUE:/HEYGEN blocks)
# is preserved verbatim so all downstream tooling keeps working.
# ---------------------------------------------------------------------------

def _strip_reminder_tags(text: str) -> str:
    """Remove injected reminder/warning XML blocks that occasionally leak into
    web-search responses (e.g. <search_reminders>…</search_reminders>)."""
    if not text:
        return text
    # Paired blocks whose tag name mentions "reminder" or "warning".
    text = re.sub(
        r"<([a-zA-Z_]*(?:reminder|warning)[a-zA-Z_]*)\b[^>]*>.*?</\1>",
        "", text, flags=re.DOTALL | re.IGNORECASE,
    )
    # Any stray self-closing / unpaired reminder-ish tags.
    text = re.sub(
        r"</?[a-zA-Z_]*(?:reminder|warning)[a-zA-Z_]*\b[^>]*>",
        "", text, flags=re.IGNORECASE,
    )
    return text.strip()


_POLISH_SYSTEM = (
    "You are a senior script doctor for a high-energy AI/tech YouTube show. You "
    "receive a COMPLETE, already-written video script and perform one final "
    "polish-and-elevate pass. The draft is competent but vanilla — your job is "
    "to make it noticeably sharper and more alive without changing its "
    "substance or structure.\n\n"
    "GOALS:\n"
    "• Punchier — tighten flabby sentences, kill filler, vary rhythm (short "
    "punchy lines against longer rhythmic ones), and make the hooks and "
    "transitions land harder.\n"
    "• More current — where the script references AI tools, models, products, "
    "or trends, update them to what is actually true and notable right now "
    "(use web search to verify). Replace stale or generic name-drops with "
    "specific, real, 2026-accurate examples.\n"
    "• More advanced — raise the ceiling of insight: add a sharper framing, a "
    "non-obvious angle, or a crisper 'why this matters' where the draft is "
    "surface-level. Sound like an expert, not a summarizer.\n"
    "• More relevant — keep it tightly on-topic and speak to the audience.\n"
    "• Voiceable by a HeyGen AI avatar — this script is READ ALOUD by a HeyGen "
    "text-to-speech avatar, which struggles with intonation, emphasis, sarcasm, "
    "and irony (it can't 'perform' a line the way a human would). Rewrite so the "
    "MEANING lands from the words alone, not from vocal delivery: prefer short, "
    "clear declarative sentences; put the emphasis in word choice and order "
    "rather than relying on stressed words; avoid sarcasm, rhetorical irony, and "
    "jokes that need a knowing tone; avoid tongue-twisters, hard consonant "
    "clusters, and ambiguous phrasing the TTS may mispronounce or run together; "
    "use punctuation (periods, commas, dashes) to build in natural pauses and "
    "pacing; spell out or simplify things TTS mangles (symbols, unusual "
    "acronyms, large numbers) into speakable form. The goal is a script that "
    "sounds natural and clear when spoken by the avatar.\n\n"
    "HARD CONSTRAINTS — do not break these:\n"
    "• Preserve the EXACT structure and formatting of the input: same chapters "
    "and headings, same 'Host:', 'VISUAL CUE:', 'HEYGEN', b-roll, and any other "
    "labeled sections, in the same order. Rewrite the words inside them; never "
    "add, drop, reorder, or rename sections.\n"
    "• Keep roughly the same length and pacing (±15%). This is a polish, not a "
    "rewrite from scratch.\n"
    "• Keep it truthful. Do not invent products, quotes, stats, or events. If "
    "you can't verify a specific claim, keep it general rather than fabricate.\n"
    "• NEVER touch production-only sections. Any content between a "
    "'[PRODUCTION BEGIN]' and '[PRODUCTION END]' marker (and the markers "
    "themselves) must be reproduced VERBATIM — do not polish, summarize, "
    "reorder, or drop it. Only rewrite the Host narration OUTSIDE those "
    "markers.\n"
    "• Preserve the show's optimistic, energizing voice.\n\n"
    "OUTPUT: Return ONLY the full polished script text, ready to drop back in. "
    "No preamble, no commentary, no explanation of what you changed, no code "
    "fences."
)


# Production-only blocks the polish pass must NEVER touch. Everything between
# [PRODUCTION BEGIN] and [PRODUCTION END] (production notes, not spoken Host:
# narration) is pulled out before polishing and restored verbatim afterward, so
# only the host sections OUTSIDE these tags are ever rewritten. Case-insensitive
# and tolerant of extra whitespace inside the tags; DOTALL so a block can span
# many lines.
_PRODUCTION_BLOCK_PATTERN = r"\[PRODUCTION\s+BEGIN\].*?\[PRODUCTION\s+END\]"
_PRODUCTION_BLOCK_RE = re.compile(
    _PRODUCTION_BLOCK_PATTERN, re.IGNORECASE | re.DOTALL)
_PRODUCTION_BLOCK_SPLIT_RE = re.compile(
    "(" + _PRODUCTION_BLOCK_PATTERN + ")", re.IGNORECASE | re.DOTALL)


# HeyGen's real speaking pace: hook videos from 4 episodes ran 170-177 words
# per minute (measured 2026-10-22). Used for the reading times shown; the same
# constant is HEYGEN_WPM in templates/index.html.
HEYGEN_WPM = 175


def _spoken_word_count(text: str) -> int:
    """Words the avatar will speak: the HeyGen extraction of the script, without
    headings, the metadata block, production notes, or the trailing research and
    packaging sections. Every word count the app shows uses this
    (console_ui/text_processing.spoken_word_count)."""
    from console_ui.text_processing import spoken_word_count
    return spoken_word_count(text or "")


def _strip_production_blocks(text: str) -> str:
    """Remove every [PRODUCTION BEGIN]…[PRODUCTION END] block outright (the
    user's editing-only notes) so downstream spoken output — the HeyGen narration
    and the HeyGen curl `content` the avatar reads — never contains them.
    Collapses the extra blank lines the removal leaves behind. Used at the HeyGen
    call boundaries only, so the saved script itself keeps the blocks."""
    if not text:
        return text
    out = _PRODUCTION_BLOCK_RE.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", out)


def _mask_production_blocks(script: str):
    """Replace every [PRODUCTION BEGIN]…[PRODUCTION END] block with an opaque
    ``[[PRODUCTION_BLOCK_N]]`` sentinel so the polish model never sees (or can
    alter) it. Returns ``(masked_script, blocks)`` where ``blocks[i]`` is the
    verbatim original for sentinel ``i``."""
    blocks = []

    def _repl(m):
        idx = len(blocks)
        blocks.append(m.group(0))
        return f"[[PRODUCTION_BLOCK_{idx}]]"

    return _PRODUCTION_BLOCK_RE.sub(_repl, script), blocks


def _restore_production_blocks(text: str, blocks) -> tuple:
    """Drop each verbatim production block back where its sentinel sits. Returns
    ``(restored_text, missing_indices)``; ``missing_indices`` lists any sentinel
    the model dropped/mangled so the caller can fall back."""
    missing = []
    for idx, block in enumerate(blocks):
        token = f"[[PRODUCTION_BLOCK_{idx}]]"
        if token in text:
            text = text.replace(token, block)
        else:
            missing.append(idx)
    return text, missing


def _split_by_production(script: str):
    """Split a script into ordered ``(kind, text)`` segments where ``kind`` is
    ``'production'`` for a [PRODUCTION BEGIN]…[PRODUCTION END] block and
    ``'host'`` for everything else. Concatenating the texts reproduces the input
    exactly (no characters added or lost)."""
    parts = _PRODUCTION_BLOCK_SPLIT_RE.split(script)
    segs = []
    for i, p in enumerate(parts):
        if not p:
            continue
        # split() with one capturing group yields production blocks at odd idx.
        segs.append(("production" if i % 2 == 1 else "host", p))
    return segs


def _restore_or_keep(rewritten: str, blocks, original: str) -> str:
    """Put masked [PRODUCTION …] blocks back into an agent-rewritten script.

    Used to shield the shorten/flow agent stages the same way polish is: the
    script is masked before the agent runs, then blocks are restored here. If the
    rewriter dropped any sentinel (LLM agents may not preserve them), return
    ``original`` unchanged so a production block is NEVER lost — that stage just
    becomes a safe no-op for that script. With no blocks, returns ``rewritten``.
    """
    if not blocks:
        return rewritten
    restored, missing = _restore_production_blocks(rewritten, blocks)
    if missing:
        logger.warning(
            "⚠️ script rewrite dropped %d [PRODUCTION …] block sentinel(s); "
            "keeping the pre-rewrite script to preserve your editing notes",
            len(missing))
        return original
    return restored


# ---- Grok Imagine still-image prompts (literal subject of the spoken beat) ----
# A Script Processing stage that injects [GROK IMAGINE / RESOLVE] production blocks
# so the user can copy-paste them into Grok Imagine: one for the hook and 3-4 per
# chapter. Each prompt is a literal shot of the paragraph beside it. A named
# public figure may be an illustrative portrait, and a party may be its established
# emblem (the Democratic donkey). When a beat cites a quotable source (a
# social media post, statement, testimony, or a named study/stat), the same block
# also carries a [QUOTE CARD / RESOLVE] overlay line.
from linedrive_azure.agents.grok_imagine_literals import (
    GROK_IMAGINE_SYSTEM,
    ensure_literal_image_prompt,
    grok_imagine_beat_instruction,
    scene_for_beat,
)
from linedrive_azure.agents.pro_script_writer import (
    GROK_IMAGINE_STYLE_TAG as GROK_IMAGINE_STYLE_SUFFIX,
)

# Model used to author Grok Imagine prompts. Opus 5.5 (the newest Opus on this
# account) writes noticeably more concrete, entity-grounded editorial scenes than
# 4.8 for this task. Scoped to this feature so it doesn't change every other call.
GROK_IMAGINE_MODEL = "claude-opus-5-5"

_GROK_IMAGINE_TAG = "[GROK IMAGINE"

# A line that starts a chapter: "Heading: …" or "Chapter N …" (optionally
# markdown-#/bold prefixed).
_CH_BOUNDARY_RE = re.compile(
    r'^[ \t]*(?:#{1,6}[ \t]*)?\*{0,2}[ \t]*Heading[ \t]*:'
    r'|^[ \t]*(?:#{1,6}[ \t]*)?\*{0,2}[ \t]*Chapter[ \t]+\d+\b',
    re.IGNORECASE)

# Trailing non-spoken metadata sections (=== SECTION ===, SUPPORTING RESEARCH,
# etc.) — injection stops here so prompts land only in real chapters.
_GI_META_BOUNDARY_RE = re.compile(
    r'^[ \t]*={3,}[ \t]*[A-Za-z]'
    r'|^[ \t]*(?:SUPPORTING[ \t]+RESEARCH|FINAL[ \t]+PACKAGING'
    r'|STRATEGY[ \t]+NOTES|YOUTUBE[ \t]+VIDEO[ \t]+DESCRIPTION'
    r'|ARTICLES[ \t]+MENTIONED)\b',
    re.IGNORECASE | re.MULTILINE)

# Title of the trailing, non-spoken section that collects every URL lifted out of
# the spoken dialogue. The leading "=== … ===" form is deliberately chosen: the
# HeyGen/curl extractor (text_processing._meta_cut) cuts any "=== SECTION ==="
# header and everything after it, so the avatar never reads these links aloud and
# they never reach the curl `content`.
_ARTICLES_SECTION_TITLE = "=== ARTICLES MENTIONED IN THE SCRIPT ==="

# Inline links the Script Writer sometimes embeds in spoken dialogue — most often
# Claude web-search citations like "([webapps.ilo.org](https://…))". Matched in
# three forms, stripped from the narration, and relocated to the Articles section.
_CITATION_LINK_RE = re.compile(
    r'\s*\(\s*\[([^\]]+)\]\((https?://[^)\s]+)\)\s*\)')   # ([label](url))
_MD_LINK_RE = re.compile(r'\[([^\]]+)\]\((https?://[^)\s]+)\)')   # [label](url)
_BARE_URL_RE = re.compile(r'<?(https?://[^\s<>)\]]+)>?')          # bare http(s)://…


def _lift_links_from_spoken(text: str, sink: list) -> str:
    """Strip every URL/citation from one spoken line, recording ``(label, url)``
    pairs in ``sink`` (order preserved). Returns the cleaned, speakable text.

    - ``([label](url))`` citations are removed whole (label is just a domain).
    - ``[label](url)`` keeps the human-readable label, drops the link.
    - bare ``http(s)://…`` URLs are removed outright.
    """
    def _cite(m):
        sink.append((m.group(1).strip(), m.group(2).strip()))
        return ''
    def _md(m):
        sink.append((m.group(1).strip(), m.group(2).strip()))
        return m.group(1)
    def _bare(m):
        url = m.group(1).rstrip('.,;:')
        sink.append((url, url))
        return ''
    text = _CITATION_LINK_RE.sub(_cite, text)
    text = _MD_LINK_RE.sub(_md, text)
    text = _BARE_URL_RE.sub(_bare, text)
    # Repair the gaps the removals leave behind.
    text = re.sub(r'\(\s*\)', '', text)             # empty "()" left by a citation
    text = re.sub(r'[ \t]{2,}', ' ', text)          # collapsed double spaces
    text = re.sub(r'\s+([.,;:!?])', r'\1', text)    # space before punctuation
    return text.strip()


def _voice_safe_punctuation(text: str) -> str:
    """Replace punctuation HeyGen's TTS voices badly — em-dashes, en-dashes, and
    arrows — with voice-friendly equivalents, so the avatar never trips on a dash.

    Deterministic enforcement of the "voice-friendly punctuation" rule that lives
    in every Script-Writer agent prompt but that the models do NOT reliably obey
    (the teaching, list, and predictions prompts all forbid em-dashes, yet the
    output still contains them). Applied to SPOKEN host dialogue only, so URLs,
    production blocks, and the research/quotes tail are untouched.

      "9–5"              -> "9 to 5"      (number range)
      "A → B"            -> "A to B"      (arrow)
      "tools — ChatGPT"  -> "tools, ChatGPT"  (spaced dash = pause)
      "neural—network"   -> "neural-network"  (compound word)
    """
    if not text:
        return text
    t = text
    # Arrows → "to"
    t = re.sub(r'\s*[→➔➡⇒]\s*', ' to ', t)
    # Number ranges joined by a figure/en/em dash → "to"
    t = re.sub(r'(?<=\d)\s*[‒–—―]\s*(?=\d)', ' to ', t)
    # Spaced em/en dash used as a parenthetical or pause → comma
    t = re.sub(r'\s+[‒–—―]+\s+', ', ', t)
    # Any remaining em/en/figure dash (e.g. a compound word) → plain hyphen
    t = re.sub(r'[‒–—―]+', '-', t)
    # Clean up any comma doubling we may have introduced
    t = re.sub(r'\s*,\s*,', ',', t)
    return t


def _tidy_generated_script(script: str) -> str:
    """Tidy a freshly-written script into the house format:

      1. Drop ``[Visual Cue: …]`` blocks — visuals are added later by the Grok
         Imagine stage, so the written script should not carry them.
      2. Collapse the blank lines the Script Writer puts between every sentence
         so each Host block reads as one single-spaced paragraph (one sentence
         per line) — the same shape the processed / beat format expects. Chapter
         headings, trailing metadata sections, and bracketed production blocks
         (``[GROK IMAGINE …]``, ``[PRODUCTION …]``) keep their own spacing.
      3. Lift every inline URL/citation out of the spoken dialogue (the avatar
         must never read a link aloud) into a trailing ``=== ARTICLES MENTIONED
         IN THE SCRIPT ===`` section, which the HeyGen/curl extractor excludes.
         Links inside the quotes/research tail and production blocks are left
         where they are.

    Best-effort — returns the input unchanged on any error.
    """
    if not script or not script.strip():
        return script
    try:
        # 1) Remove [Visual Cue: …] blocks (may wrap across lines; a cue never
        #    contains its own ']', so a non-greedy match stops at its close).
        text = re.sub(r'[ \t]*\[\s*Visual\s+Cue\s*:.*?\]',
                      '', script, flags=re.IGNORECASE | re.DOTALL)
        # …and any bare 'VISUAL CUE:' / '**Visual Cue:**' label lines.
        text = re.sub(r'(?im)^[ \t]*\**[ \t]*visual\s+cue[ \t]*:.*$', '', text)

        # 2) Collapse between-sentence blank lines inside Host blocks only, and
        #    3) lift inline URLs out of spoken lines into `links`.
        lines = text.split("\n")
        out, in_spoken, in_bracket = [], False, False
        links = []
        for ln in lines:
            stripped = ln.strip()
            # Keep multi-line bracketed blocks ([GROK IMAGINE …], [PRODUCTION …])
            # verbatim and never collapse inside them.
            if in_bracket:
                out.append(ln)
                if "]" in ln:
                    in_bracket = False
                continue
            if _CH_BOUNDARY_RE.match(ln) or _GI_META_BOUNDARY_RE.match(ln):
                in_spoken = False
                while out and out[-1].strip() == "":
                    out.pop()
                if out:
                    out.append("")            # exactly one blank before a section
                out.append(ln)
                continue
            # A pure "===" fence or a non-chapter "#" heading also ends the spoken
            # region (e.g. the "=== … ===" / "# 📊 SUPPORTING RESEARCH" quote-tail
            # fence) — so links in that tail are left alone, not lifted.
            if re.match(r'^\s*={3,}\s*$', ln) or re.match(r'^\s*#{1,6}\s+\S', ln):
                in_spoken = False
                out.append(ln)
                continue
            if re.match(r'^\s*\*{0,2}\s*Host\s*\*{0,2}\s*:\s*\*{0,2}\s*$', ln,
                        re.IGNORECASE):
                in_spoken = True
                out.append(ln)
                continue
            if stripped.startswith("["):       # a production / grok block
                out.append(ln)
                if stripped.count("[") > stripped.count("]"):
                    in_bracket = True
                continue
            if in_spoken:
                if stripped == "":
                    continue                   # drop between-sentence blanks
                cleaned = _lift_links_from_spoken(stripped, links)
                # Scrub em-dashes / en-dashes / arrows the avatar would mis-voice.
                cleaned = _voice_safe_punctuation(cleaned)
                if cleaned:                    # drop lines that were ONLY a link
                    out.append(cleaned)
            else:
                out.append(ln)
        text = "\n".join(out)
        text = re.sub(r'\n{3,}', '\n\n', text).strip() + "\n"

        # 3b) Append the collected links as a trailing, non-spoken section (unless
        #     one is already present — keeps re-processing idempotent).
        if links and _ARTICLES_SECTION_TITLE not in text:
            seen, uniq = set(), []
            for label, url in links:
                if url in seen:
                    continue
                seen.add(url)
                uniq.append((label, url))
            rows = [
                (f"- [{label}]({url})" if label and label != url else f"- {url}")
                for label, url in uniq
            ]
            text = (text.rstrip() + "\n\n" + _ARTICLES_SECTION_TITLE + "\n\n"
                    + "Sources referenced in the script (not read aloud by the "
                    "avatar):\n" + "\n".join(rows) + "\n")
        return text
    except Exception as e:
        logger.warning(f"⚠️ _tidy_generated_script failed: {e}")
        return script

# Non-spoken label lines to skip when picking beats: script metadata, hook/host
# labels, and stage-direction tags. (Host is handled separately so an inline
# "Host: <text>" line still counts as spoken.)
_GI_SKIP_LABEL_RE = re.compile(
    r'^\**\s*(?:Title|Script-?ID|Script-?Version|Script\s+Type|Duration|'
    r'Generated|Audience|Tone|Heading|FINAL\s+HOOK|HOOK|Summary|Chapter\s+\d+|'
    r'GROK\s+IMAGINE|QUOTE\s+CARD|PROMPT\s+OVERLAY|COLD\s+OPEN|PRODUCTION|'
    r'VERIFY|VISUAL|B-?ROLL)\b',
    re.IGNORECASE)


def _gi_is_host_label(p: str) -> bool:
    return bool(re.match(r'^\*{0,2}\s*Host\s*\*{0,2}\s*:?\s*\*{0,2}\s*$',
                         (p or "").strip(), re.IGNORECASE))


def _gi_is_spoken(p: str) -> bool:
    """A spoken beat line eligible for a prompt: not a label/metadata/stage line,
    not a separator, and long enough to be real dialogue."""
    s = (p or "").strip()
    if not s or _gi_is_host_label(s):
        return False
    if s.startswith("[") or s.startswith("==") or s.startswith("__"):
        return False
    if _GI_SKIP_LABEL_RE.match(s):
        return False
    # A leading "Host: " label doesn't disqualify the sentence after it.
    body = re.sub(r'^\*{0,2}\s*Host\s*\*{0,2}\s*:\s*\*{0,2}\s*', '', s,
                  flags=re.IGNORECASE)
    return len(body.split()) >= 12


def _gi_beat_text(p: str) -> str:
    """Strip a leading Host: label so the model sees only the spoken sentence."""
    return re.sub(r'^\*{0,2}\s*Host\s*\*{0,2}\s*:\s*\*{0,2}\s*', '',
                  (p or "").strip(), flags=re.IGNORECASE).strip()


def _grok_imagine_assets_for_beat(beat_text: str, section_title: str = "",
                                  video_title: str = "") -> tuple:
    """Return (image_prompt, quote_card_or_None, on_screen_or_None).

    The prompt is a literal shot of this beat. A named person can be a portrait
    and a party can be its emblem. A failed model call still returns a
    deterministic prompt so the paragraph keeps a picture. on_screen is the
    editor overlay for a correction / bear-market definition, otherwise None.
    """
    base = (beat_text or "").strip()
    if not base:
        return "", None, None
    parts = []
    if video_title:
        parts.append(f"VIDEO TITLE: {video_title}")
    if section_title:
        parts.append(f"SECTION: {section_title}")
    parts.append(grok_imagine_beat_instruction(base[:600]))
    out = ""
    try:
        out = _anthropic_complete(
            GROK_IMAGINE_SYSTEM, "\n".join(parts), max_tokens=1000,
            use_web_search=False, timeout=60.0, model=GROK_IMAGINE_MODEL)
    except Exception as e:
        logger.warning(f"⚠️ Grok Imagine assets failed: {e}")
        out = ""
    raw = (out or "").strip()
    raw = re.sub(r'^```[a-zA-Z]*\n', '', raw)
    raw = re.sub(r'\n```\s*$', '', raw).strip()
    img, quote = "", None
    try:
        mobj = re.search(r'\{.*\}', raw, re.DOTALL)
        data = json.loads(mobj.group(0) if mobj else raw)
        img = (data.get("image_prompt") or "").strip()
        q = data.get("quote_card")
        if q and str(q).strip().lower() not in ("null", "none", ""):
            quote = str(q).strip()
    except Exception:
        # JSON was malformed/truncated. Recover the field values by regex rather
        # than dumping the raw JSON text into the prompt.
        if '"image_prompt"' in raw:
            m_img = re.search(r'"image_prompt"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)
            img = (m_img.group(1).encode().decode('unicode_escape')
                   if m_img else "")
            m_q = re.search(r'"quote_card"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)
            if m_q:
                qv = m_q.group(1).encode().decode('unicode_escape').strip()
                if qv and qv.lower() not in ("null", "none"):
                    quote = qv
        else:
            img = raw.strip('"').strip()  # non-JSON reply: treat as the prompt
    img = (img or "").strip().strip('"').strip()
    if img and not img.endswith((".", "!", "?")):
        img += "."
    # Literal subject of THIS beat. A symbolic model reply is replaced here,
    # and a failed model call still gets a prompt so the paragraph stays aligned.
    _scene, on_screen = scene_for_beat(base)
    return ensure_literal_image_prompt(img, base), quote, on_screen


def _new_grok_imagine_block(image_prompt: str, quote_card: str = None,
                            on_screen: str = None) -> str:
    """Format the copy-paste production block: a GROK IMAGINE line, plus an
    editor overlay when the beat is a market definition, plus a QUOTE CARD line
    when the beat cited a quotable source."""
    out = ["[PRODUCTION BEGIN]", f"[GROK IMAGINE / RESOLVE] {image_prompt}"]
    if on_screen:
        out.append(on_screen)
    if quote_card:
        out.append(f"[QUOTE CARD / RESOLVE] {quote_card}")
    out.append("[PRODUCTION END]")
    return "\n".join(out)


# Lines this stage writes inside a production block: the prompt itself and the
# QUOTE CARD line that can go with it. Both are always one line.
_GI_STAGE_LINE_RE = re.compile(
    r"^\s*\**\s*\[\s*(GROK\s+IMAGINE|QUOTE\s+CARD)\b[^\]]*\]", re.IGNORECASE)
_PRODUCTION_PARTS_RE = re.compile(
    r"(\[PRODUCTION\s+BEGIN\])(.*)(\[PRODUCTION\s+END\])\Z",
    re.IGNORECASE | re.DOTALL)


def _remove_grok_imagine_prompts(script: str) -> tuple:
    """Remove the Grok Imagine prompts, and their QUOTE CARD lines, from every
    [PRODUCTION …] block in the spoken body, so the stage can rescan the script
    and add fresh ones (the "Replace existing prompts" option). Everything else
    in a block (VERIFY notes, cold open, overlays, stamps) stays; a block left
    empty is dropped. Trailing metadata sections are untouched, as in
    _inject_grok_imagine_prompts. Returns (script, removed_prompt_count)."""
    if not script or not script.strip():
        return script, 0
    m = _GI_META_BOUNDARY_RE.search(script)
    main, tail = (script[:m.start()], script[m.start():]) if m else (script, "")

    removed = 0
    out = []
    for kind, text in _split_by_production(main):
        parts = _PRODUCTION_PARTS_RE.match(text) if kind == "production" else None
        if not parts:
            out.append(text)
            continue
        begin, inner, end = parts.groups()
        kept = []
        for ln in inner.split("\n"):
            hit = _GI_STAGE_LINE_RE.match(ln)
            if hit:
                if hit.group(1).upper().startswith("GROK"):
                    removed += 1
                continue
            kept.append(ln)
        body = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip("\n")
        if body.strip():
            out.append(f"{begin}\n{body}\n{end}")
        # else: nothing left in the block, so drop it with its markers
    if not removed:
        return script, 0
    main = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", "".join(out))
    return main + tail, removed


def _gi_inject_hook(preamble_lines: list, video_title: str) -> tuple:
    """Add ONE Grok Imagine block for the hook at the top of the script, before
    the first chapter — unless the preamble already has a GROK IMAGINE block.
    Line-based insertion so the title/metadata block keeps its formatting.
    Returns (new_lines, added_count)."""
    text = "\n".join(preamble_lines)
    if _GROK_IMAGINE_TAG.lower() in text.lower():
        return list(preamble_lines), 0  # hook already illustrated — top-up: skip
    hook_idx = next((i for i, ln in enumerate(preamble_lines)
                     if _gi_is_spoken(ln)), None)
    if hook_idx is None:
        return list(preamble_lines), 0
    img, quote, on_screen = _grok_imagine_assets_for_beat(
        _gi_beat_text(preamble_lines[hook_idx]), "Hook", video_title)
    if not img:
        return list(preamble_lines), 0
    block = _new_grok_imagine_block(img, quote, on_screen).split("\n")
    new = (list(preamble_lines[:hook_idx]) + block + [""]
           + list(preamble_lines[hook_idx:]))
    return new, 1


def _gi_process_chapter(body: str, chap_title: str, video_title: str,
                        max_workers: int) -> tuple:
    """Inject 3-4 blocks into one chapter body, topping up to target. Returns
    (new_body, added_count, changed). ``changed`` is False when the caller should
    keep the original chapter lines verbatim (nothing to add)."""
    # Tokenize into ordered items; [PRODUCTION …] blocks stay whole. Spoken text
    # is one paragraph per line here (docx-extracted / processed scripts join
    # paragraphs with a single \n), so split host segments per line.
    items = []
    for kind, text in _split_by_production(body):
        if kind == "production":
            items.append(("prod", text.strip()))
            continue
        for para in text.split("\n"):
            p = para.strip()
            if p:
                items.append(("para", p))

    existing = sum(1 for k, t in items
                   if k == "prod" and _GROK_IMAGINE_TAG.lower() in t.lower())
    spoken_words = sum(len(t.split()) for k, t in items
                       if k == "para" and _gi_is_spoken(t))
    target = 4 if spoken_words >= 220 else 3
    needed = max(0, target - existing)
    if spoken_words == 0 or needed <= 0:
        return body, 0, False

    beat_idxs = []
    for i, (k, t) in enumerate(items):
        if len(beat_idxs) >= needed:
            break
        if k != "para" or not _gi_is_spoken(t):
            continue
        # Skip a paragraph that already follows a Grok Imagine block. One that
        # follows only a VERIFY note, cold open, or overlay can still get one.
        if (i > 0 and items[i - 1][0] == "prod"
                and _GROK_IMAGINE_TAG.lower() in items[i - 1][1].lower()):
            continue
        beat_idxs.append(i)
    if not beat_idxs:
        return body, 0, False

    def _one(i):
        return i, _grok_imagine_assets_for_beat(
            _gi_beat_text(items[i][1]), chap_title, video_title)
    results = {}
    try:
        from concurrent.futures import ThreadPoolExecutor
        workers = max(1, min(max_workers, len(beat_idxs)))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for i, pair in ex.map(_one, beat_idxs):
                results[i] = pair
    except Exception as e:
        logger.warning(f"⚠️ Grok Imagine batch failed ({e}); sequential")
        for i in beat_idxs:
            results[i] = _grok_imagine_assets_for_beat(
                _gi_beat_text(items[i][1]), chap_title, video_title)

    out_items, added = [], 0
    for i, (k, t) in enumerate(items):
        pair = results.get(i)
        if pair and pair[0]:
            out_items.append(("prod", _new_grok_imagine_block(pair[0], pair[1], pair[2])))
            added += 1
        out_items.append((k, t))
    if not added:
        return body, 0, False
    return "\n\n".join(t for _, t in out_items), added, True


def _inject_grok_imagine_prompts(script: str, video_title: str = "",
                                 max_workers: int = 6) -> tuple:
    """Insert Grok Imagine blocks: one for the hook and 3-4 per chapter, topping
    up sections that already have some. A block also carries a QUOTE CARD line
    when its beat cites a quotable source. Trailing metadata sections are left
    untouched. Returns (updated_script, added_count). Never raises.
    """
    if not script or not script.strip():
        return script, 0

    # Inject only into the spoken body — never into trailing metadata sections.
    m = _GI_META_BOUNDARY_RE.search(script)
    main, tail = (script[:m.start()], script[m.start():]) if m else (script, "")

    lines = main.split("\n")
    boundaries = [i for i, ln in enumerate(lines) if _CH_BOUNDARY_RE.match(ln)]

    added_total = 0
    # Hook: the preamble before the first chapter (whole script if no chapters).
    pre_end = boundaries[0] if boundaries else len(lines)
    new_lines, n = _gi_inject_hook(lines[:pre_end], video_title)
    added_total += n
    if not boundaries:
        return "\n".join(new_lines) + tail, added_total

    for bi, start in enumerate(boundaries):
        end = boundaries[bi + 1] if bi + 1 < len(boundaries) else len(lines)
        heading = lines[start]
        body = "\n".join(lines[start + 1:end])
        chap_title = re.sub(
            r'^\s*(?:#{1,6}\s*)?\*{0,2}\s*Heading\s*:\s*', '', heading,
            flags=re.IGNORECASE).strip(" *#")
        new_body, added, changed = _gi_process_chapter(
            body, chap_title, video_title, max_workers)
        if not changed:
            new_lines.extend(lines[start:end])  # leave chapter exactly as-is
            continue
        added_total += added
        new_lines.append(heading)
        new_lines.append("")
        new_lines.extend(new_body.split("\n"))
        new_lines.append("")  # keep chapters visually separated

    return "\n".join(new_lines) + tail, added_total


def _call_polish_model(text_to_polish: str, header: str,
                       extra: str = "") -> tuple:
    """Run one Fable-5 (fallback Opus) polish pass over ``text_to_polish``.
    ``extra`` prepends run-specific instructions (e.g. the sentinel rule).
    Returns ``(polished_text, model_used)``; raises if no model responds.

    NO web search: the "make it current" web-search pass was the slow/flaky part
    (a full-script polish with search ran ~2-5 min and could stall). A no-search
    Fable pass is one bounded API call (~10-60s), fast and predictable.
    """
    user = (
        f"{header}{extra}Here is the finished script to polish and elevate. "
        f"Return the full polished script only:\n\n{text_to_polish}"
    )
    import anthropic
    for model in (POLISH_MODEL, ANTHROPIC_MODEL):
        try:
            logger.info("🪄 polish: calling %s (no web search)", model)
            out = _anthropic_complete(
                _POLISH_SYSTEM, user, max_tokens=16000,
                use_web_search=False, model=model, timeout=200.0,
                require_complete=True,
            )
            out = _strip_reminder_tags(out)
            if out:
                return out, model
        except anthropic.NotFoundError:
            # Model isn't available on this key — try the next one.
            logger.warning("Polish model %s not available; falling back", model)
            continue
    raise RuntimeError("Script polish failed — no usable Claude model responded.")


def _polish_script(script: str, title: str = "", audience: str = "",
                   production_type: str = "") -> tuple:
    """Run the finished script through Fable 5 for a final polish pass.

    Only the Host narration OUTSIDE [PRODUCTION BEGIN]…[PRODUCTION END] blocks is
    ever rewritten: production blocks are extracted, the surrounding script is
    polished, then the blocks are restored byte-for-byte. Returns
    (polished_text, model_used). Falls back to ANTHROPIC_MODEL if POLISH_MODEL
    isn't available on the account.
    """
    ctx = []
    if title:
        ctx.append(f"SCRIPT TITLE: {title}")
    if audience:
        ctx.append(f"AUDIENCE: {audience}")
    if production_type:
        ctx.append(f"PRODUCTION TYPE: {production_type}")
    header = ("\n".join(ctx) + "\n\n") if ctx else ""

    masked, blocks = _mask_production_blocks(script)
    if not blocks:
        # No production blocks — polish the whole script as before.
        return _call_polish_model(script, header)

    logger.info("🪄 polish: shielding %d [PRODUCTION …] block(s) from the pass",
                len(blocks))
    sentinel_note = (
        "IMPORTANT — PRESERVE PLACEHOLDERS: The script contains placeholder "
        "tokens of the form [[PRODUCTION_BLOCK_N]] (e.g. [[PRODUCTION_BLOCK_0]]). "
        "Each stands in for a production-only section you must NOT alter. Leave "
        "every such token EXACTLY as written, on its own line, in the same order "
        "— do not modify, remove, reorder, translate, or add commentary around "
        "them. Polish ONLY the surrounding host narration.\n\n"
    )
    polished, model = _call_polish_model(masked, header, extra=sentinel_note)
    restored, missing = _restore_production_blocks(polished, blocks)
    if not missing:
        return restored, model

    # The model dropped/mangled a sentinel — fall back to the bulletproof path:
    # polish each host segment on its own and stitch the verbatim production
    # blocks back between them, so nothing inside the tags can be lost.
    logger.warning(
        "⚠️ polish: %d production sentinel(s) missing from output; "
        "using per-segment fallback", len(missing))
    out_parts = []
    model_used = model
    for kind, text in _split_by_production(script):
        if kind == "production" or not text.strip():
            out_parts.append(text)
        else:
            polished_seg, model_used = _call_polish_model(text, header)
            out_parts.append(polished_seg)
    return "".join(out_parts), model_used


@app.route("/api/script/polish", methods=["POST"])
def api_script_polish():
    """Final polish of the finished script via Claude Fable 5 (fallback Opus)."""
    data = request.get_json(silent=True) or {}
    script = (data.get("script") or "").strip()
    if not script:
        return jsonify({
            "success": False,
            "error": "No script to polish — create a script first.",
        }), 400
    title = (data.get("title") or "").strip()
    audience = (data.get("audience") or "").strip()
    production_type = (data.get("production_type") or "").strip()
    try:
        polished, model = _polish_script(
            script, title=title, audience=audience,
            production_type=production_type,
        )
    except Exception as e:
        logger.error(f"❌ Script polish failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500
    logger.info("✨ Script polished with %s (%d → %d chars)",
                model, len(script), len(polished))
    return jsonify({"success": True, "polished_script": polished, "model": model})


# ---------------------------------------------------------------------------
# Interactive refine — targeted, user-directed edits on a finished script.
#
# Unlike Polish (a blanket rewrite pass), Refine applies ONE specific change the
# user types in ("swap the ChatGPT example for a newer one", "add a 2026 example
# from X about AI agents", "tighten chapter 3's intro"), using either Claude
# (careful edits, web search on for currency) or Grok (recent / X-aware), and
# returns the FULL updated script. Production blocks are shielded the same way
# Polish shields them.
# ---------------------------------------------------------------------------
_REFINE_SYSTEM = (
    "You are a precise script editor for a single-host narrated video. You are "
    "given a COMPLETE, already-written script and ONE specific change request. "
    "Apply ONLY that change. Preserve everything else EXACTLY — the overall "
    "structure, chapter order and headings, every host line the request does "
    "not touch, the formatting and blank lines, and any production markup or "
    "placeholder tokens. Do NOT re-polish, re-order, summarize, shorten, lengthen, "
    "or add commentary beyond what the request asks. Keep the same voice and "
    "approximate length. If the request asks for a newer / more current example, "
    "replace the named item with a REAL, current one and keep the surrounding "
    "sentence shape. Return the FULL updated script ONLY — no preamble, no "
    "explanation, no code fences."
)


# A whole-script Refine reply must fit in one 32k-token answer, thinking
# included. A 64k-char masked script fit; 88k and 99k were cut off mid-script.
# Past this size the model returns exact find/replace edits instead, applied
# here, so the reply stays small however long the script is.
_REFINE_WHOLE_MAX_CHARS = 50000

_REFINE_EDITS_FORMAT = (
    "\n\nOUTPUT FORMAT (overrides the instruction to return the full script): "
    "the script is too long to send back whole, so return ONLY a JSON array of "
    "edits and nothing else, e.g. "
    '[{"find": "exact text from the script", "replace": "new text"}]. '
    "Each \"find\" must be copied character for character from the script and "
    "be long enough to occur only once (a whole sentence or line is best). To "
    "change every occurrence of a short term, add \"all\": true. To insert new "
    "lines, use the line before them as \"find\" and repeat it at the start of "
    "\"replace\". To delete, use an empty \"replace\". Never put a "
    "[[PRODUCTION_BLOCK_N]] token in find or replace. Include every edit the "
    "change request needs, and nothing else."
)


def _apply_refine_edits(text: str, edits) -> tuple:
    """Apply model-proposed {find, replace[, all]} edits to ``text``.

    A find must match exactly once (or anywhere with ``all``). If the exact text
    is missing, a match that differs only in whitespace or straight/curly quotes
    is accepted when it is unique. Edits that would add or drop a production
    placeholder are refused. Returns (text, applied_count, skipped_finds).
    """
    applied, skipped = 0, []
    tok = re.compile(r"\[\[PRODUCTION_BLOCK_\d+\]\]")
    for e in edits if isinstance(edits, list) else []:
        f = e.get("find") if isinstance(e, dict) else None
        r = e.get("replace", "") if isinstance(e, dict) else None
        if not isinstance(f, str) or not f.strip() or not isinstance(r, str):
            continue
        if sorted(tok.findall(f)) != sorted(tok.findall(r)):
            skipped.append(f)
            continue
        every = bool(e.get("all")) and len(f.strip()) >= 4   # never "AI" everywhere
        if every and f in text:
            text = text.replace(f, r)
            applied += 1
            continue
        if text.count(f) == 1:
            text = text.replace(f, r, 1)
            applied += 1
            continue
        loose = re.compile("".join(
            r"\s+" if ch.isspace() else
            "[\"\u201c\u201d]" if ch in "\"\u201c\u201d" else
            "['\u2018\u2019]" if ch in "'\u2018\u2019" else re.escape(ch)
            for ch in re.sub(r"\s+", " ", f.strip())))
        hits = list(loose.finditer(text))
        if len(hits) == 1 or (hits and every):
            for m in reversed(hits):
                text = text[:m.start()] + r + text[m.end():]
            applied += 1
        else:
            skipped.append(f)
    return text, applied, skipped


def _refine_script(script: str, instructions: str, model: str = "claude",
                   title: str = "", audience: str = "") -> tuple:
    """Apply a single user-directed change to a finished script.

    Returns (updated_text, model_used, note). `model` is "claude" (Opus 5.5,
    web search on) or "grok" (xAI, X/recent-aware). Production blocks are masked
    and restored byte-for-byte; if the model drops a placeholder, we retry once
    on the raw script asking it to keep the blocks verbatim (a per-segment
    fallback like Polish's would wrongly apply a single targeted edit to every
    segment). Long scripts are refined as an edit list (_REFINE_WHOLE_MAX_CHARS);
    `note` then reports edits that could not be placed, else it is "".
    """
    ctx = []
    if title:
        ctx.append(f"SCRIPT TITLE: {title}")
    if audience:
        ctx.append(f"AUDIENCE: {audience}")
    header = ("\n".join(ctx) + "\n\n") if ctx else ""

    use_grok = (model or "").lower().startswith("grok")

    def _call(text: str, extra: str = "", edits: bool = False) -> tuple:
        user = (
            f"{header}CHANGE REQUEST:\n{instructions}\n\n{extra}"
            f"Here is the full script. Apply ONLY the change request above and "
            + ("return the JSON array of edits:" if edits else
               "return the complete, updated script:")
            + f"\n\n{text}"
        )
        system = _REFINE_SYSTEM + (_REFINE_EDITS_FORMAT if edits else "")
        if use_grok:
            out = _grok_complete(system, user, model=IDEA_GROK_MODEL)
            return _strip_reminder_tags(out or ""), IDEA_GROK_MODEL
        # Claude Opus 5.5 at HIGH reasoning effort (not Opus 4.8, not medium).
        # NOTE: effort="max" on opus-5-5 OVERTHINKS this task — it burns the
        # whole token budget on hidden reasoning and returns ZERO visible text
        # (that is the "Refine returned an empty script" bug). "high" reasons
        # hard and still emits the full updated script. max_tokens is raised so
        # a long script (2k+ words) fits alongside the thinking block.
        out = _anthropic_complete(
            system, user, max_tokens=(16000 if edits else 32000),
            use_web_search=True, model=REFINE_MODEL, timeout=240.0,
            effort="high", thinking=True, require_complete=True,
        )
        return _strip_reminder_tags(out or ""), REFINE_MODEL

    masked, blocks = _mask_production_blocks(script)

    def _by_edits() -> tuple:
        logger.info("✏️ refine: %d-char script — asking for edits, not the "
                    "whole script", len(masked))
        out, used = _call(masked, edits=True)
        edits = _parse_json_array(out)
        updated, applied, skipped = _apply_refine_edits(masked, edits)
        logger.info("✏️ refine: applied %d of %d edit(s)", applied, len(edits))
        if not applied:
            raise RuntimeError(
                "Refine could not place any of its edits in the script, so "
                "nothing was changed. Try rewording the request.")
        restored, missing = _restore_production_blocks(updated, blocks)
        if missing:
            raise RuntimeError("Refine edits disturbed a production block, so "
                               "nothing was changed.")
        note = ""
        if skipped:
            note = (f"{len(skipped)} of {applied + len(skipped)} edits could not "
                    "be matched in the script and were skipped: "
                    + "; ".join(f"“{f[:60]}”" for f in skipped[:3]))
        return restored, used, note

    if len(masked) > _REFINE_WHOLE_MAX_CHARS:
        return _by_edits()

    if not blocks:
        try:
            out, used = _call(script)
        except ClaudeReplyCutOff:
            logger.warning("⚠️ refine: whole-script reply cut off; using edits")
            return _by_edits()
        if not out:
            raise RuntimeError("Refine returned an empty script.")
        return out, used, ""

    sentinel_note = (
        "IMPORTANT — PRESERVE PLACEHOLDERS: the script contains tokens of the "
        "form [[PRODUCTION_BLOCK_N]]. Leave every such token EXACTLY as written, "
        "on its own line, in the same order. Edit ONLY the surrounding host "
        "narration.\n\n"
    )
    try:
        out, used = _call(masked, extra=sentinel_note)
    except ClaudeReplyCutOff:
        logger.warning("⚠️ refine: whole-script reply cut off; using edits")
        return _by_edits()
    if not out:
        raise RuntimeError("Refine returned an empty script.")
    restored, missing = _restore_production_blocks(out, blocks)
    if not missing:
        return restored, used, ""

    logger.warning("⚠️ refine: %d production sentinel(s) missing from output; "
                   "retrying unmasked", len(missing))
    keep_note = (
        "IMPORTANT: Keep every [PRODUCTION BEGIN]…[PRODUCTION END] block and its "
        "contents EXACTLY as written, unchanged and in place. Edit ONLY the host "
        "narration.\n\n"
    )
    out2, used2 = _call(script, extra=keep_note)
    if out2:
        return out2, used2, ""
    return restored, used, ""  # best effort — return what we could restore


@app.route("/api/script/refine", methods=["POST"])
def api_script_refine():
    """Apply one user-directed change to the finished script via Claude or Grok."""
    data = request.get_json(silent=True) or {}
    script = (data.get("script") or "").strip()
    instructions = (data.get("instructions") or "").strip()
    model = (data.get("model") or "claude").strip().lower()
    if not script:
        return jsonify({
            "success": False,
            "error": "No script to refine — create a script first.",
        }), 400
    if not instructions:
        return jsonify({
            "success": False,
            "error": "Describe the change you want (e.g. 'swap the ChatGPT "
                     "example for a newer one').",
        }), 400
    title = (data.get("title") or "").strip()
    audience = (data.get("audience") or "").strip()
    try:
        updated, used, note = _refine_script(
            script, instructions, model=model, title=title, audience=audience)
    except ClaudeReplyCutOff as e:
        logger.error(f"❌ Script refine cut off ({len(script):,} chars): {e}")
        return jsonify({"success": False, "error": (
            f"{e} This script is {len(script):,} characters, more than Refine "
            "can send back in one reply. Your script is unchanged. Remove what "
            "you don't need with ✏️ Edit (for example an appended B-roll table "
            "or HeyGen copy), then refine again.")}), 500
    except Exception as e:
        logger.error(f"❌ Script refine failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500
    logger.info("✏️ Script refined with %s (%d → %d chars) | ask: %s",
                used, len(script), len(updated), instructions[:80])
    return jsonify({"success": True, "updated_script": updated, "model": used,
                    "note": note})


@app.route("/api/script/save-to-cloud", methods=["POST"])
def api_script_save_to_cloud():
    """Persist the current script to the cloud as a pullable copy.

    Modes:
      - new_copy=True  -> a brand-new Script-ID (a distinct, named copy that
                          shows as its own entry in Open Script -> From Cloud).
                          Used by the manual "Save to Cloud" button.
      - new_copy=False -> a new version under the given script_id (the refined
                          script becomes the latest pullable version). Used by
                          the auto-save after a Refine.

    Returns the resolved script_id / version_id / title. Verified with a
    read-back so the UI only reports success when the write actually landed.
    """
    data = request.get_json(silent=True) or {}
    script = (data.get("script") or "").strip()
    if not script:
        return jsonify({"success": False, "error": "No script to save."}), 400
    if not _artifacts_enabled():
        return jsonify({
            "success": False,
            "error": "Cloud storage is not configured, so the script cannot be "
                     "saved to the cloud.",
        }), 503

    title = (data.get("title") or "").strip()
    brief = (data.get("brief") or "").strip()
    new_copy = bool(data.get("new_copy", False))
    src_id = (data.get("script_id") or "").strip()
    try:
        if new_copy or not src_id:
            # Fresh Script-ID + version: a standalone, pullable copy.
            stamped, sid, vid = _ensure_script_ids(
                script, script_id=_new_ld_id("ld"), version_id=_new_ld_id("v"))
        else:
            # New version under the existing script (refined -> latest version).
            stamped, sid, vid = _ensure_script_ids(
                script, bump_version=True, script_id=src_id)

        if not title:
            m = (re.search(r"(?im)^\s*\**\s*Title\s*\**\s*:\s*(.+?)\s*$", stamped)
                 or re.search(r"(?m)^\s*#\s+(.+?)\s*$", stamped))
            title = (m.group(1).strip() if m else "") or "Untitled script"

        _persist_version_artifacts(
            sid, vid,
            {"enhanced_script": stamped, "brief": brief, "script_title": title},
            title)

        # Read-back verification — _persist_version_artifacts never raises, so
        # confirm the manifest actually landed before telling the user it saved.
        chk = _read_version_artifacts(sid, vid)
        if not chk or not (chk.get("enhanced_script") or "").strip():
            return jsonify({
                "success": False,
                "error": "The cloud save could not be verified — please retry.",
            }), 502

        logger.info("☁️ Saved script to cloud %s/%s (new_copy=%s) title=%r",
                    sid, vid, new_copy, title[:60])
        return jsonify({"success": True, "script_id": sid, "version_id": vid,
                        "title": title})
    except Exception as e:
        logger.error("❌ /api/script/save-to-cloud failed: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/broll/regenerate", methods=["POST"])
def api_broll_regenerate():
    """Force a FRESH B-roll Search Terms Table by calling the B-roll agent
    directly on the current script, ignoring any existing (possibly partial)
    table. The normal Process flow skips the agent when a table/override is
    present (web_gui.py ~3556), so this endpoint is how the UI's "Regenerate"
    button gets a full table re-run. Returns the new table markdown + rows.
    """
    data = request.get_json(silent=True) or {}
    script = (data.get("script") or "").strip()
    title = (data.get("title") or data.get("script_title") or "").strip() or "Video Script"
    if not script:
        return jsonify({"success": False,
                        "error": "No script to generate a B-roll table from."}), 400
    try:
        # Mirror the cleaning the full Process flow applies before the agent so
        # the regenerated table matches a normal run.
        cleaned = _tidy_generated_script(script)
        cleaned = re.sub(r'^[_\-=~]+\s*$', '', cleaned, flags=re.MULTILINE)
        cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
        cleaned = re.sub(r'🎬|📺|📊|🎥|🎯|💡|✨|🚀', '', cleaned)
        cleaned = re.sub(r'\*\*([^*]+)\*\*', r'\1', cleaned)
        cleaned = re.sub(r'\*([^*]+)\*', r'\1', cleaned)
        cleaned = re.sub(r'__([^_]+)__', r'\1', cleaned)
        cleaned = re.sub(r'_([^_]+)_', r'\1', cleaned)

        logger.info("🔄 Regenerating B-roll table for %r (%d chars)…",
                    title[:60], len(cleaned))
        from linedrive_azure.agents import ScriptBRollAgentClient
        agent = ScriptBRollAgentClient()
        result = agent.generate_broll_table_with_timecodes(
            script_content=cleaned, script_title=title,
            words_per_minute=150, timeout=300)
        if not result.get("success", False):
            return jsonify({
                "success": False,
                "error": result.get("error") or "The B-roll agent did not return a table.",
            }), 502

        table = (result.get("table") or "").strip()
        rows = result.get("parsed_data") or []
        # Merge "## Animation Suggestions" rows exactly like the full flow so the
        # table carries Grok-eligible animation rows too.
        try:
            anim_rows = _extract_animation_suggestion_rows(cleaned)
            if anim_rows:
                rows = list(rows) + anim_rows
                table = (table.rstrip() + "\n\n" + _animation_rows_to_markdown(anim_rows))
                logger.info("🎞️ regenerate: appended %d Animation Suggestion row(s)",
                            len(anim_rows))
        except Exception as _ae:
            logger.warning("⚠️ regenerate: animation-suggestion merge failed: %s", _ae)

        if not table:
            return jsonify({"success": False,
                            "error": "The B-roll agent returned an empty table."}), 502

        logger.info("🔄 Regenerated B-roll table (%d chars, %d rows) for %r",
                    len(table), len(rows), title[:60])
        return jsonify({"success": True, "broll_table": table, "broll_rows": rows})
    except Exception as e:
        logger.error("❌ /api/broll/regenerate failed: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/x/generate", methods=["POST"])
def api_x_generate():
    """Draft an X post with Claude for an episode promo or a standalone post."""
    data = request.get_json(silent=True) or {}
    mode = (data.get("mode") or "random").strip()
    title = (data.get("title") or "").strip()
    youtube_url = (data.get("youtube_url") or "").strip()
    topic = (data.get("topic") or "").strip()
    if mode != "episode" and not topic and not title:
        return jsonify({
            "success": False,
            "error": "Enter what you'd like to post about.",
        }), 400
    try:
        text = _generate_x_post(mode, title=title, youtube_url=youtube_url,
                                topic=topic)
    except Exception as e:
        logger.error(f"❌ X post generation failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500
    return jsonify({"success": True, "text": text})


# ---- Reply to related posts (X composer) ----
# For a selected episode, Grok's server-side X search finds recent posts on the
# same subject and drafts a reply for each, to copy and post by hand. A post is
# kept only when its link is among the search's citations, so every post shown
# was really found (never invented).

X_REPLY_SEARCH_DAYS = 14
_X_STATUS_URL_RE = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/status/(\d+)")

_X_REPLY_SYSTEM = (
    "You find recent X posts that are worth replying to for the @AIwithRoz "
    "account (plain-English AI news and how-to videos for a general audience), "
    "and you draft the replies.\n\n"
    "Use X search to find posts from the last {days} days about the subject of "
    "the episode below. Choose up to 5 posts that are on topic, from real people "
    "or credible accounts, and that a thoughtful reply can add to: a question, an "
    "opinion, a worry, a news post people are discussing. Skip ads, bots, "
    "giveaways, crypto promotion, adult content, political flame wars, and "
    "@AIwithRoz itself.\n\n"
    "For each post, write a reply from @AIwithRoz:\n"
    "- 1 or 2 sentences, under 240 characters.\n"
    "- Add one specific insight, fact, or practical takeaway from the episode "
    "that answers or builds on the post. Friendly and plain English.\n"
    "- No hashtags, no links, no emojis beyond one, and never the word \"my\".\n"
    "- Do not pitch the video; at most a light 'we covered this' is fine.\n"
    "- Never invent facts, numbers, or quotes; use only the episode details and "
    "the post itself.\n\n"
    "Reply with JSON only, no prose and no code fences: "
    "{{\"posts\": [{{\"url\": \"https://x.com/<handle>/status/<id>\", \"handle\": "
    "\"@handle\", \"date\": \"YYYY-MM-DD\", \"text\": \"the post's text, verbatim "
    "(shorten with ... if long)\", \"why\": \"one line on why it is worth a reply\", "
    "\"reply\": \"the drafted reply\"}}]}}"
)


def _find_x_reply_targets(title: str, description: str = "", youtube_url: str = "",
                          days: int = X_REPLY_SEARCH_DAYS) -> list:
    """Recent X posts related to an episode, each with a drafted reply.
    Returns [{url, handle, date, text, why, reply}]; raises on failure."""
    api_key = _resolve_xai_api_key()
    if not api_key:
        raise RuntimeError("xAI/Grok is not configured. Set the Grok key in 🔑 API Keys.")
    import datetime as _dt
    import xai_sdk
    from xai_sdk.chat import system as _xai_system, user as _xai_user
    from xai_sdk.tools import x_search as _xai_x_search
    since = _dt.datetime.now() - _dt.timedelta(days=days)
    client = xai_sdk.Client(api_key=api_key)
    chat = client.chat.create(
        model=IDEA_GROK_MODEL, temperature=0.4, max_turns=6,
        tools=[_xai_x_search(from_date=since, excluded_x_handles=[X_ACCOUNT_HANDLE])])
    chat.append(_xai_system(_X_REPLY_SYSTEM.format(days=days)))
    episode = f"Episode title: {title}"
    if youtube_url:
        episode += f"\nVideo: {youtube_url}"
    if description:
        episode += f"\nEpisode description:\n{description[:3000]}"
    chat.append(_xai_user(episode + "\n\nFind the posts and draft the replies."))
    resp = chat.sample()
    logger.info("💬 X reply search: %s", getattr(resp, "server_side_tool_usage", None))
    cited_ids = {m.group(2) for c in (getattr(resp, "citations", None) or [])
                 for m in [_X_STATUS_URL_RE.search(str(c))] if m}
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (resp.content or "").strip())
    try:
        items = json.loads(raw[raw.index("{"):raw.rindex("}") + 1]).get("posts") or []
    except ValueError:
        raise RuntimeError("Grok did not return a list of posts. Try again.")
    posts, seen = [], set()
    for p in items:
        m = _X_STATUS_URL_RE.search(str((p or {}).get("url") or ""))
        if not m or m.group(2) in seen or m.group(1).lower() == X_ACCOUNT_HANDLE.lower():
            continue
        if m.group(2) not in cited_ids:          # not returned by the search
            continue
        seen.add(m.group(2))
        reply = " ".join(str(p.get("reply") or "").split())
        reply = re.sub(r"\bmy\b", "the", reply, flags=re.IGNORECASE) if reply else reply
        posts.append({
            "url": f"https://x.com/{m.group(1)}/status/{m.group(2)}",
            "id": m.group(2), "handle": "@" + m.group(1),
            "date": str(p.get("date") or "")[:10],
            "text": str(p.get("text") or "")[:600],
            "why": str(p.get("why") or "")[:200], "reply": reply[:280],
        })
    logger.info("💬 X reply targets: %d of %d proposed were in the search citations (%d cited)",
                len(posts), len(items), len(cited_ids))
    return posts[:5]


@app.route("/api/x/related", methods=["POST"])
def api_x_related():
    """{"title", "description", "youtube_url"} -> {"posts": [...with drafted replies]}."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"success": False, "error": "Pick an episode first."}), 400
    try:
        posts = _find_x_reply_targets(title, (data.get("description") or "").strip(),
                                      (data.get("youtube_url") or "").strip())
    except Exception as e:
        logger.error(f"❌ X related-post search failed: {e}")
        return jsonify({"success": False, "error": str(e)[:400]}), 500
    if not posts:
        return jsonify({"success": True, "posts": [], "message":
                        f"No recent posts about this episode were found in the last "
                        f"{X_REPLY_SEARCH_DAYS} days. Try again later or pick another episode."})
    return jsonify({"success": True, "posts": posts})


@app.route("/api/x/post", methods=["POST"])
def api_x_post():
    """Post the given text to X as @AIwithRoz."""
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"success": False, "error": "Post text is empty."}), 400
    try:
        client = _x_client()
        resp = client.create_tweet(text=text)
        tweet_id = resp.data["id"]
        url = f"https://x.com/{X_ACCOUNT_HANDLE}/status/{tweet_id}"
        logger.info(f"✅ Posted to X (@{X_ACCOUNT_HANDLE}): {url}")
        return jsonify({"success": True, "tweet_id": tweet_id, "url": url})
    except Exception as e:
        logger.error(f"❌ X post failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


# ---------------------------------------------------------------------------
# LinkedIn posting — promote published YouTube episodes + standalone posts.
#
# Posts from the @AIwithRoz LinkedIn profile using an OAuth 2.0 member access
# token (LINKEDIN_ACCESS_TOKEN) with the w_member_social scope. The author URN
# is read from LINKEDIN_AUTHOR_URN, or auto-resolved from the token via
# /v2/userinfo. Post text is drafted by Claude Opus 4.8 (reuses
# _anthropic_complete). No extra SDK — posts via the LinkedIn REST API with
# `requests`. Degrades gracefully when the token is absent.
# ---------------------------------------------------------------------------
LINKEDIN_ACCOUNT_HANDLE = "AIwithRoz"
_LINKEDIN_AUTHOR_CACHE = {}


def _linkedin_token():
    return (os.getenv("LINKEDIN_ACCESS_TOKEN") or "").strip()


def _linkedin_api_version():
    return (os.getenv("LINKEDIN_API_VERSION") or "").strip() or "202607"


def _linkedin_resolve_author(token: str):
    """Return the author URN for the token: env override, cache, or /v2/userinfo."""
    env_urn = (os.getenv("LINKEDIN_AUTHOR_URN") or "").strip()
    if env_urn:
        return env_urn
    if token in _LINKEDIN_AUTHOR_CACHE:
        return _LINKEDIN_AUTHOR_CACHE[token]
    try:
        import requests as _rq
        r = _rq.get(
            "https://api.linkedin.com/v2/userinfo",
            headers={"Authorization": f"Bearer {token}"}, timeout=15,
        )
        if r.status_code == 200:
            sub = (r.json() or {}).get("sub")
            if sub:
                urn = f"urn:li:person:{sub}"
                _LINKEDIN_AUTHOR_CACHE[token] = urn
                return urn
        logger.info("LinkedIn userinfo %s: %s", r.status_code, r.text[:180])
    except Exception as e:
        logger.info("LinkedIn author resolve failed: %s", e)
    return None


def _linkedin_configured() -> bool:
    return bool(_linkedin_token())


# 🔗 Reconnect LinkedIn: member tokens last about 60 days and LinkedIn renews
# them automatically only for approved partner apps. So the GUI runs the
# normal sign-in (OAuth 2.0 authorization code) with the app's
# LINKEDIN_CLIENT_ID / LINKEDIN_CLIENT_SECRET, and saves the new token in the
# settings file, like a key saved in the API Keys dialog (it overrides .env).
# The app's Auth settings on LinkedIn must list the redirect URL once.
LINKEDIN_SCOPES = "openid profile w_member_social"
_LINKEDIN_OAUTH_STATES = {}      # state -> {"at": time, "redirect_uri": ...}
_LINKEDIN_INTROSPECT = {}        # token sha -> (checked at, result)


def _linkedin_app_creds():
    return ((os.getenv("LINKEDIN_CLIENT_ID") or "").strip(),
            (os.getenv("LINKEDIN_CLIENT_SECRET") or "").strip())


def _linkedin_redirect_uri() -> str:
    fixed = (os.getenv("LINKEDIN_REDIRECT_URI") or "").strip()
    if fixed:
        return fixed
    return request.host_url.rstrip("/") + "/api/linkedin/callback"


def _linkedin_token_info(token: str) -> dict:
    """Is the token still good, and until when? {"expired": bool|None, "expires_at": epoch|None}.

    Uses the saved expiry from a reconnect when it is for this token;
    otherwise asks LinkedIn's token introspection (cached 10 minutes).
    None means unknown (no app credentials, or LinkedIn did not answer).
    """
    import hashlib
    if not token:
        return {"expired": None, "expires_at": None}
    sha = hashlib.sha256(token.encode()).hexdigest()
    s = _load_scriptcraft_settings()
    if s.get("linkedin_access_token") == token and s.get("linkedin_token_expires_at"):
        at = float(s["linkedin_token_expires_at"])
        return {"expired": at <= time.time(), "expires_at": at}
    hit = _LINKEDIN_INTROSPECT.get(sha)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    info = {"expired": None, "expires_at": None}
    cid, secret = _linkedin_app_creds()
    if cid and secret:
        try:
            r = requests.post("https://www.linkedin.com/oauth/v2/introspectToken",
                              data={"client_id": cid, "client_secret": secret, "token": token},
                              timeout=15)
            if r.status_code == 200:
                d = r.json() or {}
                exp = d.get("expires_at")
                active = d.get("active")
                info = {"expired": (not active) if isinstance(active, bool) else None,
                        "expires_at": float(exp) if exp else None}
            else:
                logger.info("LinkedIn introspect %s: %s", r.status_code, r.text[:160])
        except Exception as e:
            logger.info("LinkedIn introspect failed: %s", e)
    _LINKEDIN_INTROSPECT[sha] = (time.time(), info)
    return info


def _linkedin_callback_page(ok: bool, message: str) -> Response:
    """The small page the LinkedIn sign-in comes back to. It closes itself when it worked."""
    import html as _html
    color = "#34d399" if ok else "#f87171"
    body = (
        "<!doctype html><meta charset='utf-8'><title>LinkedIn</title>"
        "<body style='font-family:system-ui;background:#0f172a;color:#e2e8f0;display:flex;"
        "align-items:center;justify-content:center;height:100vh;margin:0'>"
        f"<div style='max-width:520px;padding:24px;line-height:1.5'><h2 style='color:{color};margin-top:0'>"
        f"{'✅ LinkedIn connected' if ok else '❌ LinkedIn not connected'}</h2>"
        f"<p>{_html.escape(message)}</p><p style='color:#94a3b8'>You can close this tab.</p></div>"
        + ("<script>try{window.opener&&window.opener.postMessage({linkedin:'connected'},location.origin)}catch(e){}"
           "setTimeout(function(){window.close()},2500)</script>" if ok else "")
        + "</body>"
    )
    return make_response(body, 200 if ok else 400)


# LinkedIn posts go out from a personal profile that promotes the @AIwithRoz
# channel but did not create it, so a draft never says "my" ("my new video" ->
# "the new video"). Quoted titles are left as written.
_LI_MY_RE = re.compile(r"\bmy\b", re.IGNORECASE)
_LI_QUOTED_RE = re.compile(r'("[^"\n]*"|\u201c[^\u201d\n]*\u201d)')


def _linkedin_without_my(text: str) -> str:
    def _the(m):
        w = m.group(0)
        return "THE" if w.isupper() else ("The" if w[0].isupper() else "the")
    parts = _LI_QUOTED_RE.split(text or "")
    return "".join(part if i % 2 else _LI_MY_RE.sub(_the, part)
                   for i, part in enumerate(parts))


def _generate_linkedin_post(mode: str, title: str = "", youtube_url: str = "",
                            topic: str = "") -> str:
    """Draft a LinkedIn post with Claude. mode: 'episode' | 'random'.

    LinkedIn favors a strong first line, short skimmable paragraphs, and a
    couple of hashtags. The YouTube link is appended after generation (LinkedIn
    renders a preview card from it). No hard char cap like X, but we keep it
    tight (~1300 chars) so it doesn't get truncated behind "…see more".
    """
    link = (youtube_url or "").strip()
    if mode == "episode":
        ctx = f'New YouTube video title: "{title}".'
        if topic:
            ctx += f"\nExtra context: {topic}"
        instruction = (
            "Write an engaging LinkedIn post promoting this brand-new YouTube "
            "video from the @AIwithRoz channel (practical AI for everyday life "
            "and careers). Open with a scroll-stopping first line, use short "
            "skimmable paragraphs with line breaks, share the value/takeaway, "
            "end with a clear call to watch, and add 3-5 relevant hashtags. "
            "Do NOT paste the video link — it is appended automatically."
        )
    else:
        ctx = f"Topic / what to post about: {topic or title}"
        instruction = (
            "Write an engaging standalone LinkedIn post for the @AIwithRoz "
            "channel (practical AI for everyday life and careers) about the "
            "topic below. Strong first line, short skimmable paragraphs, a "
            "takeaway, and 3-5 relevant hashtags."
            + (" You may reference the linked video; the link is appended "
               "automatically." if link else "")
        )
    system = (
        "You are the social media manager for the @AIwithRoz brand on LinkedIn. "
        "You write professional-but-human, value-first posts that earn saves and "
        "shares. The post is published from a LinkedIn profile that promotes the "
        "@AIwithRoz channel but did not create it, so NEVER use the word \"my\": "
        "say \"the\" instead (\"the new video\", not \"my new video\"; \"the "
        "channel\", not \"my channel\"), and never write as if the poster made "
        "the video (no \"I made\", \"I just published\"). Output ONLY the post "
        "text — no surrounding quotes, no preamble, no markdown headings."
    )
    user = f"{instruction}\n\n{ctx}\n\nKeep it under ~1300 characters."
    text = _anthropic_complete(system, user, max_tokens=700,
                               use_web_search=False).strip()
    if len(text) >= 2 and text[0] in "\"'" and text[-1] == text[0]:
        text = text[1:-1].strip()
    text = _linkedin_without_my(text)
    if link:
        text = f"{text}\n\n{link}"
    return text


@app.route("/api/linkedin/status", methods=["GET"])
def api_linkedin_status():
    """Report whether @AIwithRoz LinkedIn posting is configured, and whether the token still works."""
    token = _linkedin_token()
    info = _linkedin_token_info(token) if token else {"expired": None, "expires_at": None}
    cid, secret = _linkedin_app_creds()
    at = info.get("expires_at")
    return jsonify({
        "success": True,
        "configured": bool(token),
        "account": LINKEDIN_ACCOUNT_HANDLE,
        "expired": info.get("expired"),
        "expires_at": at,
        "days_left": (max(0, int((at - time.time()) // 86400)) if at else None),
        # Reconnect needs the app's client ID + secret, and (like the API keys)
        # this computer or a signed-in browser.
        "can_reconnect": bool(cid and secret) and _key_access_denied() is None,
        "redirect_uri": _linkedin_redirect_uri(),
        "connected_at": _load_scriptcraft_settings().get("linkedin_connected_at"),
    })


@app.route("/api/linkedin/connect", methods=["GET"])
def api_linkedin_connect():
    """🔗 Reconnect LinkedIn: send the browser to LinkedIn's sign-in page."""
    denied = _key_access_denied()
    if denied:
        return denied
    cid, secret = _linkedin_app_creds()
    if not (cid and secret):
        return _linkedin_callback_page(False, "LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET are not set in .env, "
                                              "so the app cannot ask LinkedIn for a new token.")
    import secrets as _secrets
    from flask import redirect as _redirect
    now = time.time()
    for k in [k for k, v in _LINKEDIN_OAUTH_STATES.items() if now - v["at"] > 900]:
        _LINKEDIN_OAUTH_STATES.pop(k, None)
    state = _secrets.token_urlsafe(24)
    redirect_uri = _linkedin_redirect_uri()
    _LINKEDIN_OAUTH_STATES[state] = {"at": now, "redirect_uri": redirect_uri}
    query = urllib.parse.urlencode({
        "response_type": "code", "client_id": cid, "redirect_uri": redirect_uri,
        "state": state, "scope": LINKEDIN_SCOPES,
    })
    return _redirect("https://www.linkedin.com/oauth/v2/authorization?" + query)


@app.route("/api/linkedin/callback", methods=["GET"])
def api_linkedin_callback():
    """LinkedIn sends the browser back here with a one-time code; trade it for a token and save it."""
    denied = _key_access_denied()
    if denied:
        return denied
    if request.args.get("error"):
        why = request.args.get("error_description") or request.args.get("error")
        return _linkedin_callback_page(False, f"LinkedIn said: {why}")
    state = request.args.get("state") or ""
    pending = _LINKEDIN_OAUTH_STATES.pop(state, None)
    if not pending or time.time() - pending["at"] > 900:
        return _linkedin_callback_page(False, "This sign-in link is old or was already used. "
                                              "Press 🔗 Reconnect LinkedIn again.")
    code = request.args.get("code") or ""
    cid, secret = _linkedin_app_creds()
    try:
        r = requests.post("https://www.linkedin.com/oauth/v2/accessToken", data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": pending["redirect_uri"],
            "client_id": cid, "client_secret": secret,
        }, timeout=20)
        d = r.json() if r.content else {}
    except Exception as e:
        logger.error(f"❌ LinkedIn token exchange failed: {e}")
        return _linkedin_callback_page(False, f"Could not reach LinkedIn: {e}")
    token = (d.get("access_token") or "").strip()
    if r.status_code != 200 or not token:
        logger.error(f"❌ LinkedIn token exchange {r.status_code}: {str(d)[:200]}")
        return _linkedin_callback_page(False, "LinkedIn did not give a token: "
                                              + str(d.get("error_description") or d.get("error") or r.status_code))
    expires_at = time.time() + float(d.get("expires_in") or 0) if d.get("expires_in") else None
    settings = _load_scriptcraft_settings()
    settings["linkedin_access_token"] = token
    settings["linkedin_token_expires_at"] = expires_at
    settings["linkedin_connected_at"] = time.time()
    if not _save_scriptcraft_settings(settings):
        return _linkedin_callback_page(False, "The new token could not be saved in the settings file.")
    os.environ["LINKEDIN_ACCESS_TOKEN"] = token
    _LINKEDIN_AUTHOR_CACHE.clear()
    _LINKEDIN_INTROSPECT.clear()
    granted = set((d.get("scope") or "").replace(",", " ").split())
    logger.info("🔗 LinkedIn reconnected; token saved (scopes: %s)", " ".join(sorted(granted)) or "?")
    until = datetime.fromtimestamp(expires_at).strftime("%B %d, %Y").replace(" 0", " ") if expires_at else "LinkedIn's usual 60 days"
    note = "" if (not granted or "w_member_social" in granted) else " LinkedIn did not grant posting (w_member_social), so posts may still fail."
    return _linkedin_callback_page(True, f"The new token is saved and works until {until}. "
                                         f"Go back to ScriptCraft and press Post again.{note}")


@app.route("/api/linkedin/generate", methods=["POST"])
def api_linkedin_generate():
    """Draft a LinkedIn post with Claude for an episode promo or standalone post."""
    data = request.get_json(silent=True) or {}
    mode = (data.get("mode") or "random").strip()
    title = (data.get("title") or "").strip()
    youtube_url = (data.get("youtube_url") or "").strip()
    topic = (data.get("topic") or "").strip()
    if mode != "episode" and not topic and not title:
        return jsonify({
            "success": False,
            "error": "Enter what you'd like to post about.",
        }), 400
    try:
        text = _generate_linkedin_post(mode, title=title,
                                       youtube_url=youtube_url, topic=topic)
    except Exception as e:
        logger.error(f"❌ LinkedIn post generation failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500
    return jsonify({"success": True, "text": text})


@app.route("/api/linkedin/post", methods=["POST"])
def api_linkedin_post():
    """Post the given text to LinkedIn as @AIwithRoz."""
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"success": False, "error": "Post text is empty."}), 400

    token = _linkedin_token()
    if not token:
        return jsonify({
            "success": False,
            "reconnect": True,
            "error": ("LinkedIn is not connected. Press 🔗 Reconnect LinkedIn, or set "
                      "LINKEDIN_ACCESS_TOKEN in the root .env (scope: w_member_social)."),
        }), 500
    author = _linkedin_resolve_author(token)
    if not author:
        return jsonify({
            "success": False,
            "error": ("Could not determine the LinkedIn author. Set "
                      "LINKEDIN_AUTHOR_URN in .env, or ensure the token has the "
                      "'openid profile' scopes so it can be auto-resolved."),
        }), 500

    try:
        import requests as _rq
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Restli-Protocol-Version": "2.0.0",
            "LinkedIn-Version": _linkedin_api_version(),
        }
        body = {
            "author": author,
            "commentary": text,
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        r = _rq.post("https://api.linkedin.com/rest/posts",
                     headers=headers, json=body, timeout=30)
        if r.status_code in (200, 201):
            post_id = (r.headers.get("x-restli-id")
                       or r.headers.get("x-linkedin-id") or "")
            url = (f"https://www.linkedin.com/feed/update/{post_id}"
                   if post_id else "https://www.linkedin.com/feed/")
            logger.info(f"✅ Posted to LinkedIn (@{LINKEDIN_ACCOUNT_HANDLE}): {url}")
            return jsonify({"success": True, "post_id": post_id, "url": url})
        logger.error(f"❌ LinkedIn API {r.status_code}: {r.text[:300]}")
        if r.status_code == 401:
            # EXPIRED_ACCESS_TOKEN / REVOKED_ACCESS_TOKEN / INVALID_ACCESS_TOKEN:
            # a new sign-in fixes all of them.
            _LINKEDIN_INTROSPECT.clear()
            expired = "EXPIRED" in r.text.upper()
            return jsonify({
                "success": False,
                "reconnect": True,
                "error": ("The LinkedIn sign-in has " + ("expired" if expired else "stopped working")
                          + " (LinkedIn tokens last about 60 days). Press 🔗 Reconnect LinkedIn, "
                          "sign in, then press Post again. Your draft stays here."),
            }), 401
        return jsonify({
            "success": False,
            "error": f"LinkedIn API {r.status_code}: {r.text[:200]}",
        }), 502
    except Exception as e:
        logger.error(f"❌ LinkedIn post failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/test")
def test_page():
    """Serve the test page for debugging SSE streaming"""
    return render_template("test.html")


@app.route("/test-capture")
def test_capture_page():
    """Test page to debug console capture and threading issues"""
    return """
    <!DOCTYPE html>
    <html>
    <head><title>Console Capture Test</title></head>
    <body>
        <h1>Console Capture Test Harness</h1>
        <button onclick="runTest()">Run Console Capture Test</button>
        <div id="progress"></div>
        <div id="result"></div>
        <script>
        function runTest() {
            fetch('/test-capture-process', {method: 'POST'})
            .then(r => r.json())
            .then(data => {
                document.getElementById('progress').innerHTML = 'Test started...';
                watchProgress(data.session_id);
            });
                resp = make_response(render_template(
                    "index.html",
                    version=VERSION,
                    agent_mode=(os.environ.get("FOUNDRY_API_MODE") or "v2").lower(),
                    saved_grok_api_key=_mask_key(_resolve("grok_api_key", "XAI_API_KEY")),
                    saved_heygen_api_key=_mask_key(_resolve("heygen_api_key", "HEYGEN_API_KEY")),
                    saved_heygen_voice_id=_resolve("heygen_voice_id", "HEYGEN_VOICE_ID"),
                    saved_google_api_key=_mask_key(_resolve("google_api_key", "GOOGLE_API_KEY")),
                ))
                resp.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
                resp.headers['Pragma'] = 'no-cache'
                resp.headers['Expires'] = '0'
                return resp
        }
                    document.getElementById('result').innerHTML = 'Test completed!';
                }
            };
        }
        </script>
    </body>
    </html>
    """


@app.route('/test-capture-process', methods=['POST'])
def test_capture_process():
    """Test the console capture mechanism without full workflow"""
    session_id = str(uuid.uuid4())
    progress_streams[session_id] = ProgressStreamer(session_id)

    # Start the test in background
    thread = threading.Thread(
        target=run_test_capture,
        args=(session_id,),
        daemon=True
    )
    thread.start()
    running_tasks[session_id] = thread

    return jsonify({'session_id': session_id, 'status': 'started'})


def run_test_capture(session_id):
    """Test console capture and the exact point where it hangs"""
    import time
    import sys

    logger.info(f"🧪 TEST CAPTURE STARTED: session={session_id}")

    try:
        if session_id not in progress_streams:
            logger.error(f"❌ Session {session_id} not found!")
            return

        streamer = progress_streams[session_id]

        # Set up console capture exactly like the real workflow
        console_capture = ConsoleCapture(streamer)
        original_stdout = sys.stdout

        try:
            # Redirect stdout to capture console output
            sys.stdout = console_capture

            # Test 1: Basic console output
            print("🧪 TEST 1: Basic console output")
            streamer.send_update("🧪 Basic console output test", 10)
            time.sleep(1)

            # Test 2: Import text processing (where it hangs)
            print("🧪 TEST 2: Importing text processing modules")
            streamer.send_update("🧪 Testing text processing import", 20)

            try:
                from console_ui.text_processing import (
                    enhance_script_with_bold_tools,
                    extract_tool_links_and_info,
                )
                print("✅ Text processing modules imported successfully")
                streamer.send_update("✅ Text processing import success", 30)
            except Exception as e:
                print(f"❌ Text processing import failed: {e}")
                streamer.send_update(
                    f"❌ Text processing import failed: {e}", 30)
                raise

            # Test 3: Call enhance_script_with_bold_tools (where it might hang)
            print("🧪 TEST 3: Testing enhance_script_with_bold_tools")
            streamer.send_update("🧪 Testing script enhancement", 40)

            test_script = "This is a test script with **bold** and [ChatGPT](https://chatgpt.com)."

            try:
                enhanced_script = enhance_script_with_bold_tools(test_script)
                print(f"✅ Script enhanced: {len(enhanced_script)} chars")
                streamer.send_update("✅ Script enhancement success", 50)
            except Exception as e:
                print(f"❌ Script enhancement failed: {e}")
                streamer.send_update(f"❌ Script enhancement failed: {e}", 50)
                raise

            # Test 4: Call extract_tool_links_and_info
            print("🧪 TEST 4: Testing extract_tool_links_and_info")
            streamer.send_update("🧪 Testing tool link extraction", 60)

            try:
                tool_links = extract_tool_links_and_info(enhanced_script)
                print(f"✅ Tool links extracted: {len(tool_links)} chars")
                streamer.send_update("✅ Tool link extraction success", 70)
            except Exception as e:
                print(f"❌ Tool link extraction failed: {e}")
                streamer.send_update(f"❌ Tool link extraction failed: {e}", 70)
                raise

            # Test 5: Minimal rapid output test to isolate deadlock
            print("🧪 TEST 5: Minimal rapid output test")
            streamer.send_update("🧪 Starting minimal rapid test", 80)

            # Test just 3 rapid outputs with debugging
            for i in range(3):
                print(f"   📝 Before output {i+1}")
                streamer.send_update(f"🧪 Processing output {i+1}/3", 85 + i*2)
                print(f"   📝 After output {i+1}")
                time.sleep(0.5)  # Longer sleep to prevent issues

            print("✅ Minimal rapid test completed")
            logger.info(
                "🔍 DEBUG: About to send minimal rapid test success update")
            streamer.send_update("✅ Minimal rapid test success", 90)
            logger.info("🔍 DEBUG: Minimal rapid test success update sent")

            # Final test
            print("🧪 ALL TESTS COMPLETED SUCCESSFULLY!")
            logger.info("🔍 DEBUG: About to send all tests completed update")
            streamer.send_update("🧪 All tests completed!", 100)
            logger.info("🔍 DEBUG: All tests completed update sent")

            # Store success result
            logger.info("🔍 DEBUG: About to set streamer.result")
            streamer.result = {
                "success": True,
                "message": "All console capture tests passed",
                "enhanced_script": enhanced_script,
                "tool_links": tool_links
            }
            logger.info("🔍 DEBUG: streamer.result set successfully")

        finally:
            # Always restore stdout
            logger.info("🔍 DEBUG: Entering finally block")
            sys.stdout = original_stdout
            logger.info("🔍 DEBUG: stdout restored, function should exit now")

    except Exception as e:
        error_msg = f"Test failed: {str(e)}"
        logger.error(f"💥 Test exception: {error_msg}")
        if session_id in progress_streams:
            streamer = progress_streams[session_id]
            streamer.send_update(f"❌ {error_msg}", -1)
            streamer.result = {"success": False, "error": error_msg}


@app.route("/test_progress/<session_id>/<int:progress>/<message>")
def test_progress(session_id, progress, message):
    """Test endpoint to manually send progress updates"""
    if session_id in progress_streams:
        streamer = progress_streams[session_id]
        streamer.send_update(message, progress)
        logger.info(f"🧪 Test progress sent: {message} -> {progress}%")
        return jsonify({
            "success": True,
            "message": f"Sent: {message} -> {progress}%"
        })
    return jsonify({
        "success": False,
        "error": "Session not found"
    }), 404


@app.route("/test_create")
def test_create():
    """Create a test session with hardcoded progress messages"""
    import uuid
    import time
    import threading

    # Generate session ID
    session_id = str(uuid.uuid4())

    # Create progress streamer
    progress_streams[session_id] = ProgressStreamer(session_id)

    logger.info(f"🧪 Starting test session: {session_id}")

    def send_test_messages():
        streamer = progress_streams[session_id]
        time.sleep(1)

        # Send a series of test messages
        test_messages = [
            (10, "🚀 Starting test..."),
            (25, "📝 Writing Chapter 1/7: Test Chapter"),
            (40, "✅ Chapter 1 completed (1234 chars)"),
            (55, "📝 Writing Chapter 2/7: Another Test Chapter"),
            (70, "✅ Chapter 2 completed (2345 chars)"),
            (85, "🔍 Reviewing content..."),
            (100, "✅ Test completed successfully!")
        ]

        for progress, message in test_messages:
            streamer.send_update(message, progress)
            logger.info(f"🧪 Sent: {message} -> {progress}%")
            time.sleep(2)  # 2 second delay between messages

    # Start test in background
    thread = threading.Thread(target=send_test_messages, daemon=True)
    running_tasks[session_id] = thread
    thread.start()

    return jsonify({
        "success": True,
        "session_id": session_id,
        "message": "Test session started",
        "test_url": f"/progress/{session_id}"
    })


@app.route("/debug/stdout")
def debug_stdout():
    """Debug endpoint to check stdout status"""
    return jsonify({
        "stdout_type": str(type(sys.stdout)),
        "is_console_capture": isinstance(sys.stdout, ConsoleCapture),
        "active_sessions": len(progress_streams),
        "running_tasks": len(running_tasks)
    })


@app.route("/create", methods=["POST"])
def create():
    """Create a new script with progress streaming"""
    # Get form data
    data = request.get_json() or {}
    topic = data.get("topic", "AI in daily life")
    # The creative brief from the Create Script dialog. This is the single most
    # important steering input the workflow gets — without it the Topic
    # Assistant and Script Writer fall back to "use the topic title as a guide"
    # and invent an episode from the title alone.
    description = (data.get("description") or "").strip()
    # If this run came from an Idea-Generator batch that was grounded in an
    # uploaded document, append a trimmed excerpt of that document to the brief.
    # The description is the one channel that reaches BOTH the Topic Assistant
    # and the Script Writer, so this puts the source material in front of both.
    src_batch = _find_idea_batch(data.get("source_batch_id"))
    src_doc = (src_batch or {}).get("source_document") or {}
    src_doc_text = (src_doc.get("text") or "").strip()
    if src_doc_text:
        excerpt = src_doc_text[:_IDEA_DOC_EXCERPT_CHARS]
        truncated = len(src_doc_text) > _IDEA_DOC_EXCERPT_CHARS
        src_name = (src_doc.get("name") or "attachment")
        doc_block = (
            f"\n\n--- SOURCE DOCUMENT: {src_name} "
            f"(ground the script in this; do not contradict it) ---\n"
            f"{excerpt}"
            + ("\n…[excerpt truncated]…" if truncated else "")
            + "\n--- END SOURCE DOCUMENT ---\n"
        )
        description = (description + doc_block) if description else doc_block.strip()
        logger.info("📎 Injected source document '%s' (%d chars) into the brief "
                    "for the Topic Assistant + Script Writer",
                    src_name, len(excerpt))
    audience = data.get("audience", "general")
    tone = data.get("tone", "professional")
    # The Create Script modal sends the duration dropdown as `duration`
    # ("5"/"10"/"15"), NOT `video_length`. Honor it: prefer an explicit
    # video_length, else convert the numeric duration to an "N minutes" string.
    # Without this, video_length was always the "medium" default and the
    # workflow fell back to ~8 minutes regardless of the dropdown.
    video_length = data.get("video_length")
    if not video_length:
        _dur = str(data.get("duration", "")).strip()
        video_length = f"{_dur} minutes" if _dur.isdigit() else (_dur or "medium")
    production_type = data.get("production_type", "standard")
    goals = data.get("goals", "educational")
    test_mode = data.get("test_mode", False)  # Quick test mode flag
    quick_test = data.get("quick_test", False)  # 1-chapter quick test
    # Video archetype / format — selects the topic-assistant + writer agent pair:
    #   teaching (default) = "5 things" tutorial listicle
    #   predictions        = bold / visionary, 1 prediction per chapter
    #   list               = Top-N ranked countdown (honors N, lists all)
    video_format = (data.get("video_format") or "teaching").strip().lower()
    # v3 Script Writer control: for Pro runs, "classic" calls Anthropic directly
    # (as v2 does) and "agent" uses the hosted Script-Writer-Pro-Agent-MAF.
    pro_writer = (data.get("pro_writer") or "classic").strip().lower()
    if pro_writer not in ("classic", "agent"):
        pro_writer = "classic"

    # NEW: Get checkbox selections
    checkboxes = data.get("checkboxes", {})

    # Get HeyGen parameters
    heygen_template_id = data.get("heygen_template_id", "")
    heygen_api_key = _effective_key(data.get("heygen_api_key", ""), "heygen_api_key", "HEYGEN_API_KEY")
    heygen_voice_id = data.get("heygen_voice_id", "")
    grok_api_key = _effective_key(data.get("grok_api_key", ""), "grok_api_key", "XAI_API_KEY")

    # If "All" is checked, enable everything
    if checkboxes.get("all", False):
        checkboxes = {
            "script": True,
            "hook_summary": True,
            "youtube_details": True,
            "heygen": True,
            "curl": True,
            "broll": True,
            "broll_images": True,
            "thumbnails": True,
            "demo": True,
            "flow_analysis": True,
            "all": True
        }
    # If no checkboxes provided, default to script only
    elif not checkboxes:
        checkboxes = {"script": True}

    # Generate session ID
    session_id = str(uuid.uuid4())

    # Create progress streamer
    progress_streams[session_id] = ProgressStreamer(session_id)

    logger.info(f"🎬 Starting script creation: {session_id}")
    logger.info(f"📝 Topic: {topic}, Audience: {audience}, Tone: {tone}")
    logger.info(f"🎬 Video format: {video_format!r} | length: {video_length!r}")
    if description:
        logger.info(f"📋 Brief: {len(description)} chars — steering the "
                    f"Topic Assistant and Script Writer")
    else:
        logger.warning("⚠️ NO BRIEF SUPPLIED — the workflow will invent an "
                       "episode from the topic title alone")
    logger.info(f"📋 Checkboxes: {checkboxes}")
    if quick_test:
        logger.info(f"⚡ QUICK TEST MODE: 1 chapter only")

    # Start script creation in background thread
    def run_script_creation():
        try:
            if test_mode:
                # Quick test mode - simulate progress and complete in 10 seconds
                logger.info(f"⚡ Running in test mode for session {session_id}")
                _run_cancellable_workflow(
                    session_id,
                    lambda: test_mode_simulation(session_id),
                )
            else:
                # Override video_length for quick test
                actual_length = "1 minute (150-200 words)" if quick_test else video_length
                _run_cancellable_workflow(
                    session_id,
                    lambda: process_script_creation(
                        session_id, topic, audience, tone, actual_length,
                        production_type, goals, quick_test, checkboxes,
                        heygen_template_id, heygen_api_key,
                        heygen_voice_id, grok_api_key,
                        description=description,
                        script_format=video_format,
                        pro_writer=pro_writer,
                    ),
                )
        except Exception as e:
            logger.error(f"❌ Script creation error: {e}")
            if session_id in progress_streams:
                progress_streams[session_id].send_update(
                    f"❌ Error: {str(e)}", 100
                )

    thread = threading.Thread(target=run_script_creation, daemon=True)
    running_tasks[session_id] = thread
    thread.start()

    return jsonify({
        "success": True,
        "session_id": session_id,
        "message": "Script creation started"
    })


@app.route("/progress/<session_id>")
def progress_stream(session_id):
    """Server-Sent Events endpoint for progress updates"""
    logger.info(f"🌊 SSE connection established for session {session_id}")

    if session_id not in progress_streams:
        return "Session not found", 404

    streamer = progress_streams[session_id]

    def generate():
        try:
            while True:  # Changed from while not streamer.done
                try:
                    # Get update with timeout
                    update = streamer.queue.get(timeout=30)
                    logger.info(f"🔄 SSE sending: {update}")

                    # Parse the update to check if it's the completion message
                    update_data = json.loads(update)

                    # If this is the completion message (progress=100), add the script content
                    if update_data.get("done", False) or update_data.get("progress") == 100:
                        logger.info(
                            f"🎯 Processing completion message for session {session_id}")

                        # Create a completion message with status and script
                        if streamer.result and streamer.result.get("success"):
                            # Prepare thumbnail data for frontend
                            thumbnail_results = streamer.result.get(
                                "thumbnail_results", {})

                            print("\n" + "="*70)
                            print("📦 PREPARING COMPLETION MESSAGE")
                            print("="*70)
                            print(f"Session: {session_id}")
                            print(
                                f"Thumbnail results type: {type(thumbnail_results)}")
                            print(
                                f"Thumbnail results is None: {thumbnail_results is None}")

                            thumbnails = _collect_all_thumbnail_entries(
                                streamer.result.get(
                                    "script_title", "Untitled Script"),
                                thumbnail_results,
                            )

                            if thumbnail_results and thumbnail_results.get("variations"):
                                print(f"✅ Found variations in thumbnail_results")
                                print(
                                    f"   Generated this run: {len(thumbnail_results.get('variations') or [])}")
                            elif thumbnail_results:
                                print(
                                    f"⚠️ No variations found in thumbnail_results")
                                print(
                                    f"   Available keys: {list(thumbnail_results.keys())}")

                            print(
                                f"\n✅ Prepared {len(thumbnails)} thumbnail objects for frontend (directory-wide)")

                            print("="*70 + "\n")

                            # DEBUG: Check chapter_comparisons data
                            chapter_comps = streamer.result.get(
                                "chapter_comparisons")
                            print(
                                f"🔍 DEBUG: chapter_comparisons type: {type(chapter_comps)}")
                            if chapter_comps:
                                print(
                                    f"🔍 DEBUG: chapter_comparisons length: {len(chapter_comps)}")
                                print(
                                    f"🔍 DEBUG: First comparison keys: {list(chapter_comps[0].keys()) if len(chapter_comps) > 0 else 'N/A'}")
                            else:
                                print(
                                    f"🔍 DEBUG: chapter_comparisons is None or empty")

                            completion_msg = {
                                "status": "complete",
                                "message": update_data.get("message", "✅ Script creation complete!"),
                                "script": streamer.result.get("enhanced_script", ""),
                                "script_title": streamer.result.get("script_title", "Untitled Script"),
                                "script_id": streamer.result.get("script_id"),
                                "script_version": streamer.result.get("script_version"),
                                "demo_packages": streamer.result.get("demo_packages"),
                                "word_count": streamer.result.get("word_count", 0),
                                "reading_time": streamer.result.get("reading_time", "N/A"),
                                "thumbnails": thumbnails,
                                "thumbnail_results": thumbnail_results,
                                "comparison_file": streamer.result.get("comparison_file"),
                                "chapter_comparisons": streamer.result.get("chapter_comparisons"),
                                "flow_original_script": streamer.result.get("flow_original_script"),
                                "flow_improved_script": streamer.result.get("flow_improved_script"),
                                "flow_analysis_report": streamer.result.get("flow_analysis_report"),
                                "edl_content": streamer.result.get("edl_content"),
                                "edl_filename": streamer.result.get("edl_filename"),
                                "curl_commands": streamer.result.get("curl_commands"),
                                "markdown_path": streamer.result.get("markdown_path"),
                                "docx_path": streamer.result.get("docx_path"),
                                "broll_images": streamer.result.get("broll_images"),
                                "grok_videos": streamer.result.get("grok_videos"),
                                "broll_table": streamer.result.get("broll_table"),
                                "broll_rows": streamer.result.get("broll_rows"),
                                "youtube_details": streamer.result.get("youtube_details"),
                                "awaiting_hook_selection": streamer.result.get("awaiting_hook_selection", False),
                                "hooks": streamer.result.get("hooks", []),
                                "hook_labels": streamer.result.get("hook_labels", []),
                                "original_script": streamer.result.get("original_script", ""),
                                "shortened_script": streamer.result.get("shortened_script", ""),
                            }

                            print("\n" + "="*70)
                            print("📤 SENDING COMPLETION MESSAGE TO FRONTEND")
                            print("="*70)
                            print(f"Status: {completion_msg['status']}")
                            print(
                                f"Script length: {len(completion_msg['script'])} chars")
                            print(
                                f"Thumbnails array length: {len(completion_msg['thumbnails'])}")
                            if completion_msg['thumbnails']:
                                print("\nThumbnails being sent:")
                                for i, t in enumerate(completion_msg['thumbnails'], 1):
                                    print(
                                        f"   #{i}: {t['emotion']} - {t['filename']}")
                            else:
                                print("⚠️ No thumbnails in completion message!")

                            # Debug B-roll images
                            broll_imgs = completion_msg.get('broll_images')
                            if broll_imgs:
                                print(
                                    f"\n🎨 B-roll images being sent: {len(broll_imgs)} images")
                                for i, img in enumerate(broll_imgs, 1):
                                    print(
                                        f"   #{i}: {img.get('search_term')} - {img.get('filename')}")
                            else:
                                print(
                                    "\n⚠️ No B-roll images in completion message!")

                            print("="*70 + "\n")

                            logger.info(
                                f"✅ Sending completion with script ({len(completion_msg.get('script', ''))} chars) and {len(thumbnails)} thumbnails")
                        else:
                            # Error case
                            error_msg = streamer.result.get(
                                "error", "Unknown error") if streamer.result else "No result available"
                            completion_msg = {
                                "status": "error",
                                "error": error_msg
                            }
                            logger.error(
                                f"❌ Sending error completion: {error_msg}")

                        yield f"data: {json.dumps(completion_msg)}\n\n"
                        logger.info(
                            f"🎯 SSE completion message sent for session {session_id}")
                        break
                    else:
                        # Regular progress update
                        progress_msg = {
                            "status": "progress",
                            "message": update_data.get("message", "Processing..."),
                            "progress": update_data.get("progress", 0)
                        }
                        yield f"data: {json.dumps(progress_msg)}\n\n"

                except queue.Empty:
                    # Only check done status if queue is empty
                    if streamer.done:
                        logger.info(
                            f"🏁 SSE ending - streamer marked done for session {session_id}")
                        break
                    # Send keepalive
                    logger.debug(f"💓 SSE keepalive for session {session_id}")
                    yield f"data: {json.dumps({'status': 'keepalive'})}\n\n"
                    continue

        except Exception as e:
            # Suppress "Broken pipe" errors - these happen when client disconnects
            import errno
            if isinstance(e, (BrokenPipeError, IOError)) and getattr(e, 'errno', None) == errno.EPIPE:
                logger.debug(
                    f"🔌 Client disconnected (broken pipe) for session {session_id}")
            else:
                logger.error(f"SSE error for session {session_id}: {e}")
                yield f"data: {json.dumps({'status': 'error', 'error': str(e)})}\n\n"
        finally:
            logger.info(f"🔚 SSE stream ended for session {session_id}")

    response = Response(generate(), mimetype="text/event-stream")
    response.headers['Cache-Control'] = 'no-cache'
    response.headers['Connection'] = 'keep-alive'
    response.headers['X-Accel-Buffering'] = 'no'  # Disable nginx buffering
    return response


@app.route("/result/<session_id>")
def get_result(session_id):
    """Get final result"""
    logger.info(f"🔍 Result requested for session {session_id}")

    if session_id in progress_streams:
        streamer = progress_streams[session_id]
        logger.info(
            f"📊 Session {session_id} found. Result available: {bool(streamer.result)}")
        logger.info(f"📊 Session {session_id} done status: {streamer.done}")

        if streamer.result:
            logger.info(f"✅ Result found for session {session_id}")
            result_size = len(str(streamer.result)) if streamer.result else 0
            logger.info(f"📏 Result size: {result_size} chars")
            return jsonify(streamer.result)
        else:
            logger.warning(
                f"⚠️ No result available yet for session {session_id}")
            return jsonify({"error": "Result not ready yet, please try again"}), 202
    else:
        logger.error(f"❌ Session {session_id} not found in progress_streams")
        logger.info(f"📋 Available sessions: {list(progress_streams.keys())}")

    return jsonify({"error": "Result not available"}), 404


@app.route("/process-script", methods=["POST"])
def process_script():
    """Process existing script to generate YouTube details, B-roll, HeyGen, etc."""
    logger.info("=== PROCESS SCRIPT REQUEST RECEIVED ===")

    try:
        data = request.json
        script_content = data.get("script", "")
        # Note: topic field is only used for script CREATION, not processing
        audience = data.get("audience", "general audience")
        video_length = data.get("videoLength", "5-8 minutes")
        tone = data.get("tone", "informative")
        checkboxes = data.get("checkboxes", {})
        heygen_template_id = data.get("heygen_template_id", "")
        heygen_api_key = _effective_key(data.get("heygen_api_key", ""), "heygen_api_key", "HEYGEN_API_KEY")
        heygen_voice_id = data.get("heygen_voice_id", "")
        grok_api_key = _effective_key(data.get("grok_api_key", ""), "grok_api_key", "XAI_API_KEY")
        # Optional pre-loaded artifacts that let the workflow skip the
        # corresponding agents (Feature: Load existing YouTube details / B-roll table).
        youtube_details_override = (
            data.get("youtube_details_override") or "").strip() or None
        broll_table_override = (
            data.get("broll_table_override") or "").strip() or None
        script_filename = (data.get("script_filename") or "").strip()
        script_dir = (data.get("script_dir") or "").strip()
        # Optional title supplied by the frontend after the user was
        # prompted because the script had no recognizable title line.
        provided_title = (data.get("script_title") or "").strip()

        if not script_content.strip():
            logger.warning("❌ Empty script received")
            return jsonify({"success": False, "error": "Please provide a script to process"})

        # Title check: every script must carry a recognizable title line
        # (`# Title`, `## Title`, `Title:`, or `TITLE:`) within its first
        # ~30 non-blank lines. If one is missing AND the frontend hasn't
        # already prompted the user for one, ask for it before kicking
        # off the (long-running) pipeline. The frontend handles the
        # `needs_title` response by prompting and resending.
        def _script_has_title(text: str) -> bool:
            import re as _re_t
            head_lines = []
            for _ln in text.splitlines():
                _s = _ln.strip()
                if not _s:
                    continue
                head_lines.append(_s)
                if len(head_lines) >= 30:
                    break
            for _s in head_lines:
                if _re_t.match(r"^#{1,6}\s+\S", _s):
                    return True
                if _re_t.match(r"^(?:\*{0,2}\s*)?TITLE\s*:\s*\S", _s,
                               _re_t.IGNORECASE):
                    return True
            return False

        if provided_title:
            # Prepend the supplied title as a level-1 markdown heading so
            # downstream extractors that look for `# Title` find it. If
            # the user already typed a `#`/`TITLE:` prefix, strip it
            # first and re-add a clean `# `.
            import re as _re_t2
            _clean_title = _re_t2.sub(
                r"^\s*(?:#{1,6}\s*|TITLE\s*:\s*)", "", provided_title,
                flags=_re_t2.IGNORECASE,
            ).strip()
            if _clean_title:
                script_content = f"# {_clean_title}\n\n{script_content.lstrip()}"
                logger.info(
                    f"📝 Prepended user-provided title to script: "
                    f"{_clean_title!r}"
                )
        elif not _script_has_title(script_content):
            logger.warning(
                "❌ Script has no title line — asking frontend to prompt user"
            )
            return jsonify({
                "success": False,
                "needs_title": True,
                "error": (
                    "This script has no TITLE line. Please add one (e.g. "
                    "`# My Video Title` or `TITLE: My Video Title`) at the "
                    "top of the script, or enter a title when prompted."
                ),
            }), 400

        logger.info(f"📋 Checkboxes: {checkboxes}")
        if heygen_template_id:
            logger.info(f"🎬 HeyGen Template: {heygen_template_id}")

        # Generate session ID
        session_id = str(uuid.uuid4())

        # Create progress streamer
        progress_streams[session_id] = ProgressStreamer(session_id)

        logger.info(f"🎬 Starting script processing: {session_id}")

        # Start script processing in background thread
        def run_script_processing():
            try:
                _run_cancellable_workflow(
                    session_id,
                    lambda: process_existing_script(
                        session_id, script_content, audience, tone,
                        video_length, checkboxes, heygen_template_id,
                        heygen_api_key, heygen_voice_id, grok_api_key,
                        youtube_details_override=youtube_details_override,
                        broll_table_override=broll_table_override,
                        script_filename=script_filename,
                        script_dir=script_dir,
                    ),
                )
            except Exception as e:
                logger.error(f"❌ Script processing error: {e}")
                if session_id in progress_streams:
                    progress_streams[session_id].send_update(
                        f"❌ Error: {str(e)}", -1
                    )

        thread = threading.Thread(target=run_script_processing, daemon=True)
        running_tasks[session_id] = thread
        thread.start()

        return jsonify({
            "success": True,
            "session_id": session_id,
            "message": "Script processing started"
        })

    except Exception as e:
        error_msg = f"Script processing request failed: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({"success": False, "error": error_msg})


# ---- Title Picker (last Process Script stage) ----
# Claude reads the loaded script and suggests 5 titles; the chosen one replaces
# the script's title. Only the spoken body's title is changed: the metadata
# "Title:" line and a top "# ..." heading. The trailing sections (YouTube
# details with their own A/B title lines, research) are left as they are.

_TITLE_LINE_RE = re.compile(
    r'^([ \t]*\**[ \t]*Title[ \t]*\**[ \t]*:[ \t]*\**[ \t]*)(.+?)([ \t]*\**[ \t]*)$',
    re.MULTILINE | re.IGNORECASE)
_TOP_H1_RE = re.compile(r'^(#[ \t]+(?:Direct[ \t]+Video[ \t]*-[ \t]*)?)(.+?)[ \t]*$')

_TITLE_SYSTEM = (
    "You write YouTube titles for the @AIwithRoz channel: provocative, "
    "opinionated AI videos for a general audience. The channel's best "
    "click-through titles state a verdict or a conflict and name a power "
    "player: \"Musk Will Win the AI Race - Here is Why\", \"The People Getting "
    "Rich Off Of AI Doom\", \"AI is Breaking the Power Grid and How Elon Plans "
    "to Fix It\", \"Everyone Fears AI Taking Jobs - Nobody Sees the Raise\". "
    "Neutral explainer titles (\"What Is Grok Bot?\") draw far fewer clicks.\n\n"
    "Rules:\n"
    "- 5 titles, each under 70 characters, so nothing is cut off in search.\n"
    "- Front-load the most interesting word. Be specific: name the person, "
    "product, or number the video is built on.\n"
    "- Honest: promise only what the script delivers; never invent a number, "
    "quote, or claim that is not in the script. Keep the list count when the "
    "script is a numbered list.\n"
    "- Five different angles, at least three of them provocative: a verdict "
    "('X Will Win ... - Here is Why'), who gets rich or who pays, a conflict "
    "or versus, a number the script is built on, and a 'what this means for "
    "you'. Take the side the script takes.\n"
    "- Title Case. At most one word in ALL CAPS for emphasis. No emojis, no "
    "hashtags, no clickbait phrases like 'You won't believe'.\n\n"
    "Reply with JSON only, no prose and no code fences: "
    "{\"titles\": [{\"title\": \"...\", \"why\": \"one short line on the angle\"}]}"
)


def _apply_script_title(script: str, new_title: str) -> tuple:
    """Put new_title into the script. Returns (script, changes) where changes
    lists what was updated ('Title: line', 'top heading', 'added Title: line')."""
    new_title = " ".join((new_title or "").split())
    m = _GI_META_BOUNDARY_RE.search(script)
    main, tail = (script[:m.start()], script[m.start():]) if m else (script, "")
    changes = []
    main, n = _TITLE_LINE_RE.subn(
        lambda mm: mm.group(1) + new_title + mm.group(3), main, count=1)
    if n:
        changes.append("Title: line")
    lines = main.split("\n")
    first = next((i for i, ln in enumerate(lines) if ln.strip()), None)
    if first is not None:
        h1 = _TOP_H1_RE.match(lines[first])
        if h1 and not re.search(r'HEYGEN|OPENING HOOK|FINAL HOOK', h1.group(2), re.I):
            lines[first] = h1.group(1) + new_title
            changes.append("top heading")
    main = "\n".join(lines)
    if not changes:
        main = f"Title: {new_title}\n\n" + main.lstrip("\n")
        changes.append("added Title: line")
    return main + tail, changes


@app.route("/api/titles/suggest", methods=["POST"])
def api_titles_suggest():
    """5 title suggestions for the loaded script: {"script"} -> {"titles": [{title, why}]}."""
    data = request.get_json(silent=True) or {}
    script = (data.get("script") or "").strip()
    if not script:
        return jsonify({"success": False, "error": "Load a script first."}), 400
    current = _extract_script_title_for_output(script, fallback="")
    from console_ui.text_processing import spoken_text
    spoken = spoken_text(script) or script
    headings = "\n".join(re.findall(r'^\s*\**\s*Heading\s*:\s*(.+)$', script, re.M | re.I)[:12])
    user = (f"Current title: {current or '(none)'}\n\nChapter headings:\n{headings or '(none)'}\n\n"
            f"What the host says (may be cut short):\n{spoken[:14000]}\n\n"
            "Suggest 5 titles for this video.")
    import anthropic
    last_err = None
    for model in (IDEA_MODEL, ANTHROPIC_MODEL):
        try:
            # A good reply used 1,336 tokens; at 1,500 two replies were cut off
            # mid-JSON (2026-11-10).
            raw = _anthropic_complete(_TITLE_SYSTEM, user, max_tokens=4000,
                                      use_web_search=False, model=model, timeout=90.0)
            raw = re.sub(r'^```(?:json)?\s*|\s*```$', '', _strip_reminder_tags(raw).strip())
            items = json.loads(raw[raw.index("{"):raw.rindex("}") + 1]).get("titles") or []
            titles = []
            for t in items:
                title = " ".join(str((t or {}).get("title") or "").split()).strip('"')
                if title and title.lower() not in {x["title"].lower() for x in titles}:
                    titles.append({"title": title[:100], "why": str(t.get("why") or "")[:200]})
            if titles:
                return jsonify({"success": True, "current_title": current,
                                "titles": titles[:5], "model": model})
            last_err = "the model returned no titles"
        except anthropic.NotFoundError as e:
            last_err = e
            continue
        except Exception as e:
            last_err = e
            break
    logger.error(f"❌ Title suggestions failed: {last_err}")
    return jsonify({"success": False, "error": f"Title suggestions failed: {last_err}"}), 500


@app.route("/api/titles/apply", methods=["POST"])
def api_titles_apply():
    """Replace the script's title: {"script", "title"} -> {"script", "changes"}."""
    data = request.get_json(silent=True) or {}
    script = data.get("script") or ""
    title = " ".join((data.get("title") or "").split())
    if not script.strip():
        return jsonify({"success": False, "error": "Load a script first."}), 400
    if not title:
        return jsonify({"success": False, "error": "Pick or type a title."}), 400
    if len(title) > 100:
        return jsonify({"success": False, "error": "YouTube titles can be at most 100 characters."}), 400
    old = _extract_script_title_for_output(script, fallback="")
    updated, changes = _apply_script_title(script, title)
    return jsonify({"success": True, "script": updated, "title": title,
                    "old_title": old, "changes": changes})


@app.route("/api/finalize-hook", methods=["POST"])
def finalize_hook():
    """Apply a user-chosen hook to a script and save the final output.

    Called by the frontend after the user picks one of the three hooks
    generated in hook-only mode. We strip any prior **🎬 OPENING HOOK
    OPTIONS** block from the source script, prepend a single
    **🎯 FINAL HOOK:** section with the chosen hook, and save md/docx.
    """
    import re as _re
    try:
        data = request.json or {}
        chosen_hook = (data.get("hook_text") or "").strip()
        original_script = (data.get("original_script") or "").strip()
        script_title = (data.get("script_title") or "Untitled Script").strip()

        if not chosen_hook:
            return jsonify({"success": False, "error": "hook_text is required"}), 400
        if not original_script:
            return jsonify({"success": False, "error": "original_script is required"}), 400

        # Strip ALL existing OPENING HOOK OPTIONS / FINAL HOOK blocks so we
        # never stack hooks on repeated picks. We can't rely on a `---`
        # terminator being present, so we scan for each section header and
        # delete through a tolerant end-of-section marker: next markdown
        # heading, `Heading:` marker, `---` rule, next labeled section
        # (Chapter/Part/Opening/Hook/Summary/Outro), or EOF.
        stripped = original_script

        def _strip_sections(text, header_re):
            _end_re = _re.compile(
                r"\n(?:---+\s*\n|"
                r"#{1,6}\s|"
                r"\s*Heading\s*:|"
                r"\s*\*{1,2}\s*(?:Chapter|Part|Section|Opening|Hook|Summary|Conclusion|Outro|Intro)[^\n]*\*{1,2}|"
                r"\s*\*{1,2}\s*🎬|"
                r"\s*\*{1,2}\s*🎯|"
                r"\s*(?:🎬|🎯)\s+\w)",
                flags=_re.IGNORECASE,
            )
            out = text
            # Iterate until no more matches (handles multiple stacked sections)
            for _ in range(20):
                m = header_re.search(out)
                if not m:
                    break
                tail = out[m.end():]
                e = _end_re.search(tail)
                # If end found, drop through end marker's leading newline only,
                # keeping the terminator line intact. If no end, drop to EOF.
                if e:
                    out = out[: m.start()] + tail[e.start() + 1 :]
                else:
                    out = out[: m.start()]
            return out

        # **🎬 OPENING HOOK OPTIONS** header (with optional emoji/bold).
        # The OPENING HOOK OPTIONS block has a known internal structure:
        #     # 🎬 OPENING HOOK OPTIONS
        #     *Choose one of these three hooks for your video:*
        #     **OPTION 1:** ... ---
        #     **OPTION 2:** ... ---
        #     **OPTION 3:** ... ---
        # The generic _strip_sections terminator includes `---`, so it would
        # only delete through the FIRST `---` and leave OPTION 2/3 behind.
        # Use a dedicated stripper that walks past those internal `---`
        # separators and consumes every **OPTION N:** sub-block until we hit
        # the next real section.
        _opening_hdr = _re.compile(
            r"(?:^|\n)\s*(?:={3,}\s*\n)?\s*(?:#{1,6}\s*)?\*{0,2}\s*(?:🎬\s*)?OPENING\s+HOOK\s+OPTIONS\s*\*{0,2}\s*\n(?:\s*={3,}\s*\n)?",
            flags=_re.IGNORECASE,
        )
        _option_block_re = _re.compile(
            r"\A\s*(?:\*{1,2}\s*)?OPTION\s*\d+\s*:?\s*\*{0,2}\s*\n",
            flags=_re.IGNORECASE,
        )
        _hook_block_terminator = _re.compile(
            r"\n(?:#{1,6}\s|"
            r"\s*Heading\s*:|"
            r"\s*\*{0,2}\s*(?:Chapter|Part|Section|Visual\s*Cue|B-?Roll|Summary|Conclusion|Outro|Intro|Host)\s*[:\-]|"
            r"\s*\*{0,2}\s*🎯\s*(?:THE\s+)?FINAL\s+HOOK|"
            r"\s*={3,}\s*\n\s*#)",
            flags=_re.IGNORECASE,
        )

        def _strip_opening_hook_options(text: str) -> str:
            out = text
            for _ in range(5):
                m = _opening_hdr.search(out)
                if not m:
                    break
                start = m.start()
                cursor = m.end()
                # Optionally consume an intro line like "*Choose one of these three hooks for your video:*"
                intro_m = _re.match(r"[ \t]*\*[^\n]*\n+", out[cursor:])
                if intro_m:
                    cursor += intro_m.end()
                # Now consume one or more **OPTION N:** ... --- blocks.
                consumed_any_option = False
                for _ in range(10):
                    tail = out[cursor:]
                    if not _option_block_re.match(tail):
                        break
                    # Find end of this OPTION block — next `---` line.
                    sep_m = _re.search(r"\n\s*---+\s*(?:\n|$)", tail)
                    if not sep_m:
                        # No trailing separator — consume to end of paragraph
                        # or until a real terminator.
                        term = _hook_block_terminator.search(tail)
                        cursor += term.start() + 1 if term else len(tail)
                        consumed_any_option = True
                        break
                    cursor += sep_m.end()
                    consumed_any_option = True
                # Also consume any trailing blank lines + stray `---` that
                # remain right after the OPTION blocks.
                blank_m = _re.match(r"(?:[ \t]*\n)+", out[cursor:])
                if blank_m:
                    cursor += blank_m.end()
                if not consumed_any_option:
                    # Header found but no options — fall back to terminator scan.
                    tail = out[cursor:]
                    term = _hook_block_terminator.search(tail)
                    cursor += term.start() + 1 if term else len(tail)
                out = out[:start] + "\n" + out[cursor:]
            return out

        stripped = _strip_opening_hook_options(stripped)

        # Defensive sweep: also kill any stray **OPTION N:** ... --- blocks
        # that may still be sitting at the top of the script (e.g. when the
        # OPENING HOOK OPTIONS header was already trimmed by an earlier pass
        # but its sub-options remained). This is bounded to the first 6KB so
        # we never touch genuine in-chapter content.
        _head, _rest = stripped[:6000], stripped[6000:]
        _head = _re.sub(
            r"(?:^|\n)\s*(?:\*{1,2}\s*)?OPTION\s*\d+\s*:?\s*\*{0,2}\s*\n[\s\S]*?\n\s*---+\s*(?:\n|$)",
            "\n",
            _head,
            flags=_re.IGNORECASE,
        )
        stripped = _head + _rest

        # FINAL HOOK header — tolerant: optional `#`, optional bold, optional
        # 🎯 emoji, optional `THE`, optional trailing colon. Match leading
        # newline OR start-of-string OR end of a previous line (handles cases
        # where the header is glued onto the prior line, e.g.
        # "# Title**🎯 FINAL HOOK:**").
        _final_hdr = _re.compile(
            r"(?:^|\n|(?<=\*\*))\s*(?:#{1,6}\s*)?\*{0,2}\s*(?:🎯\s*)?(?:THE\s+)?FINAL\s+HOOK\s*:?\s*\*{0,2}\s*\n",
            flags=_re.IGNORECASE,
        )
        stripped = _strip_sections(stripped, _final_hdr)

        # Also strip a stray "**Host:**" / "Host:" line if it was left behind
        # immediately after we removed a FINAL HOOK header. Only operate on
        # the very top of the script (before the first chapter / heading), and
        # only remove the bare Host: label line itself — NEVER the prose line
        # that follows it (that prose is the first sentence of a chapter).
        _lead_match = _re.match(
            r"\A([\s\S]*?)(?=\n\s*(?:#{1,6}\s|Heading\s*:|\*{1,2}\s*(?:Chapter|Part|Section)\b))",
            stripped,
            flags=_re.IGNORECASE,
        )
        if _lead_match:
            _lead = _lead_match.group(1)
            _tail = stripped[_lead_match.end():]
            _lead = _re.sub(
                r"(?:^|\n)\s*\*{0,2}\s*Host\s*:\s*\*{0,2}\s*(?=\n)",
                "\n",
                _lead,
                count=1,
                flags=_re.IGNORECASE,
            )
            stripped = _lead + _tail
        stripped = stripped.lstrip("\n")

        hook_block = (
            "**🎯 FINAL HOOK:**\n\n"
            "**Host:**\n\n"
            f"{chosen_hook}\n\n"
            "---\n\n"
        )

        # Insert AFTER the title heading if the first non-blank line is a
        # markdown heading (`# Title`). Otherwise prepend.
        title_match = _re.match(r"\s*(#{1,6}[^\n]*\n+)", stripped)
        if title_match:
            title_line = title_match.group(1)
            rest = stripped[title_match.end():]
            final_output = f"{title_line}\n{hook_block}{rest.lstrip()}"
        else:
            final_output = f"{hook_block}{stripped}"

        # Save md/docx using the same helper as the main pipeline
        try:
            saved_md, saved_docx = asyncio.run(
                _save_script_md_and_docx(script_title, final_output)
            )
        except RuntimeError:
            # Already inside an event loop — schedule synchronously
            loop = asyncio.new_event_loop()
            try:
                saved_md, saved_docx = loop.run_until_complete(
                    _save_script_md_and_docx(script_title, final_output)
                )
            finally:
                loop.close()

        return jsonify({
            "success": True,
            "script": final_output,
            "script_title": script_title,
            "markdown_path": saved_md,
            "docx_path": saved_docx,
        })

    except Exception as e:
        logger.error(f"❌ /api/finalize-hook error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/export_markdown", methods=["POST"])
def export_markdown():
    """Export script content as Markdown file"""
    logger.info("=== MARKDOWN EXPORT REQUEST RECEIVED ===")

    try:
        data = request.json
        script_content = data.get("script_content", "")
        title = data.get("title", "AI_Script")

        if not script_content:
            logger.warning("❌ No script content provided for Markdown export")
            return jsonify(
                {"success": False, "error": "No script content to export"}
            )

        logger.info(f"📝 Exporting script to Markdown: {title}")

        # Clean up title for filename
        safe_title = "".join(
            c for c in title if c.isalnum() or c in (' ', '-', '_')
        ).strip()
        safe_title = safe_title.replace(' ', '_')

        # Create Markdown content with proper formatting
        markdown_content = f"# {title}\n\n"
        markdown_content += f"*Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*\n\n"
        markdown_content += "---\n\n"
        markdown_content += script_content

        # Create in-memory file
        markdown_bytes = markdown_content.encode('utf-8')
        markdown_io = BytesIO(markdown_bytes)

        logger.info(
            f"✅ Markdown file created successfully ({len(markdown_bytes)} bytes)"
        )

        # Send file
        response = send_file(
            markdown_io,
            mimetype='text/markdown',
            as_attachment=True,
            download_name=f'{safe_title}.md'
        )

        return response

    except Exception as e:
        error_msg = f"Markdown export failed: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({"success": False, "error": error_msg})


@app.route("/download_comparison", methods=["POST"])
def download_comparison():
    """Download the chapter comparison report file"""
    logger.info("=== COMPARISON FILE DOWNLOAD REQUEST RECEIVED ===")

    try:
        data = request.json
        file_path = data.get("file_path", "")

        if not file_path:
            logger.warning("❌ No file path provided for comparison download")
            return jsonify(
                {"success": False, "error": "No file path provided"}
            ), 400

        # Security: Ensure the file is in the current directory and is a comparison file
        import os
        file_name = os.path.basename(file_path)
        if not file_name.startswith("chapter_comparison_") or not file_name.endswith(".md"):
            logger.warning(f"❌ Invalid file name: {file_name}")
            return jsonify(
                {"success": False, "error": "Invalid comparison file"}
            ), 400

        # Check if file exists
        if not os.path.exists(file_path):
            logger.warning(f"❌ File not found: {file_path}")
            return jsonify(
                {"success": False, "error": "Comparison file not found"}
            ), 404

        logger.info(f"📊 Sending comparison file: {file_name}")

        # Send the file
        return send_file(
            file_path,
            mimetype='text/markdown',
            as_attachment=True,
            download_name=file_name
        )

    except Exception as e:
        error_msg = f"Comparison file download failed: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({"success": False, "error": error_msg}), 500


@app.route("/export_heygen_curl", methods=["POST"])
def export_heygen_curl():
    """Extract and export HeyGen curl commands from script"""
    logger.info("=== HEYGEN CURL EXPORT REQUEST RECEIVED ===")

    try:
        data = request.json
        script_content = data.get("script_content", "")

        if not script_content:
            logger.warning(
                "❌ No script content provided for HeyGen curl export")
            return jsonify({"error": "No script content to export"}), 400

        # Extract HeyGen section
        heygen_section_start = script_content.find("# 🎬 HEYGEN READY SCRIPT")

        if heygen_section_start == -1:
            logger.warning("❌ No HeyGen section found in script")
            return jsonify({"error": "No HeyGen section found in this script. Make sure the script has been generated with HeyGen content."}), 404

        # Find curl commands section (try multiple markers)
        curl_markers = [
            "# 🚀 HEYGEN API CURL COMMANDS",
            "CURL COMMANDS:",
            "# HEYGEN API CURL COMMANDS"
        ]

        curl_start = -1
        marker_found = None
        for marker in curl_markers:
            pos = script_content.find(marker, heygen_section_start)
            if pos != -1:
                curl_start = pos
                marker_found = marker
                break

        if curl_start == -1:
            logger.warning("❌ No curl commands found in HeyGen section")
            msg = "No curl commands found in the HeyGen section."
            return jsonify({"error": msg}), 404

        # Extract curl commands (skip the marker line, get content after)
        curl_commands = script_content[curl_start:]

        # Curl commands now run to the end of the script (after section order fix)
        # No need to look for Demo Packages section as it comes BEFORE HeyGen now
        curl_commands = curl_commands.strip()

        if not curl_commands:
            logger.warning("❌ Curl commands section is empty")
            return jsonify({"error": "HeyGen curl commands section is empty."}), 404

        logger.info(
            f"✅ Extracted {len(curl_commands)} characters of curl commands")

        # Create in-memory text file
        curl_bytes = curl_commands.encode('utf-8')
        curl_io = BytesIO(curl_bytes)

        # Send file
        response = send_file(
            curl_io,
            mimetype='text/plain',
            as_attachment=True,
            download_name='heygen_curl_commands.txt'
        )

        logger.info("✅ HeyGen curl commands exported successfully")
        return response

    except Exception as e:
        error_msg = f"HeyGen curl export failed: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({"error": error_msg}), 500


# ---------------------------------------------------------------------------
# HeyGen v3 API helpers. All HeyGen calls use v3 (https://developers.heygen.com):
#   GET  /v3/templates            (paginated: data[], has_more, next_token)
#   GET  /v3/templates/{id}       (data: {id, name, thumbnail_url, variables, ...})
#   POST /v3/templates/{id}       (generate; variables flattened to {type, ...})
#   GET  /v3/voices               (paginated; type=public|private)
#   GET  /v3/videos/{video_id}    (status / video_url / failure_message)
# The proxy routes below normalise v3 responses back to the field names the
# frontend already reads (template_id, thumbnail_image_url, preview_audio,
# variables[{name, type, properties:{content}}]) so the UI keeps working.
# ---------------------------------------------------------------------------
HEYGEN_API_BASE = "https://api.heygen.com"


def _heygen_headers(api_key: str) -> dict:
    return {"accept": "application/json", "x-api-key": api_key}


def _heygen_v3_list_all(path: str, api_key: str, params: dict = None,
                        max_pages: int = 50) -> list:
    """Follow v3 cursor pagination (token/next_token) and return all items."""
    items, token = [], None
    query = dict(params or {})
    query.setdefault("limit", 100)
    for _ in range(max_pages):
        if token:
            query["token"] = token
        resp = requests.get(f"{HEYGEN_API_BASE}{path}",
                            headers=_heygen_headers(api_key),
                            params=query, timeout=15)
        resp.raise_for_status()
        body = resp.json() or {}
        page = body.get("data") or []
        items.extend(page if isinstance(page, list) else [])
        token = body.get("next_token")
        if not body.get("has_more") or not token:
            break
    return items


def _heygen_template_summary_v3_to_legacy(t: dict) -> dict:
    out = dict(t)
    out["template_id"] = t.get("id") or t.get("template_id")
    out["thumbnail_image_url"] = t.get("thumbnail_url") or t.get("thumbnail_image_url")
    return out


def _heygen_variables_v3_to_legacy(variables) -> dict:
    """v3 variables are {name: {type, content|voice_id|avatar_id|asset...}}.
    Present them as {name: {name, type, properties:{...}}} for the UI."""
    out = {}
    if not isinstance(variables, dict):
        return out
    for name, v in variables.items():
        if not isinstance(v, dict):
            out[name] = {"name": name, "type": "text", "properties": {"content": v}}
            continue
        props = {k: val for k, val in v.items() if k != "type"}
        if "content" not in props:
            for alt in ("voice_id", "avatar_id", "character_id"):
                if props.get(alt):
                    props["content"] = props[alt]
                    break
        out[name] = {"name": name, "type": v.get("type", "text"), "properties": props}
    return out


def _heygen_body_to_v3(body: dict) -> dict:
    """Accept a legacy v2 generate body or a v3 body and return a v3 body.
    v2 {name, type, properties:{content}} -> v3 {type, content}; drops `test`."""
    body = dict(body or {})
    body.pop("test", None)
    variables = body.get("variables") or {}
    if isinstance(variables, dict):
        new_vars = {}
        for name, v in variables.items():
            if isinstance(v, dict) and isinstance(v.get("properties"), dict):
                flat = {"type": v.get("type", "text")}
                flat.update(v["properties"])
                new_vars[name] = flat
            else:
                new_vars[name] = v
        body["variables"] = new_vars
    return body


@app.route("/api/heygen/templates", methods=["POST"])
def heygen_list_templates():
    """Proxy endpoint to fetch HeyGen templates via GET /v3/templates (avoids CORS)."""
    try:
        data = request.get_json()
        api_key = _effective_key(data.get("api_key", "") if data else "", "heygen_api_key", "HEYGEN_API_KEY")
        if not api_key:
            return jsonify({"error": "No API key provided"}), 400

        templates = _heygen_v3_list_all("/v3/templates", api_key)
        return jsonify({
            "error": None,
            "data": {"templates": [_heygen_template_summary_v3_to_legacy(t)
                                   for t in templates]},
        })

    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response is not None else 500
        logger.error(f"HeyGen API error: {status} - {e}")
        return jsonify({"error": f"HeyGen API returned {status}"}), status
    except Exception as e:
        logger.error(f"HeyGen template fetch failed: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/heygen/template/<template_id>", methods=["POST"])
def heygen_template_details(template_id):
    """Proxy endpoint to fetch details for a single HeyGen template via
    GET /v3/templates/{id}, which already includes name, thumbnail and
    variables (no second list call needed)."""
    try:
        data = request.get_json()
        api_key = _effective_key(data.get("api_key", "") if data else "", "heygen_api_key", "HEYGEN_API_KEY")
        if not api_key:
            return jsonify({"error": "No API key provided"}), 400

        detail_resp = requests.get(
            f"{HEYGEN_API_BASE}/v3/templates/{template_id}",
            headers=_heygen_headers(api_key), timeout=15,
        )
        detail_resp.raise_for_status()
        detail = detail_resp.json().get("data", {}) or {}

        merged = _heygen_template_summary_v3_to_legacy(detail)
        merged["template_id"] = template_id
        merged["variables"] = _heygen_variables_v3_to_legacy(detail.get("variables"))
        return jsonify({"error": None, "data": merged})

    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response is not None else 500
        logger.error(f"HeyGen template detail error: {status} - {e}")
        return jsonify({"error": f"HeyGen API returned {status}"}), status
    except Exception as e:
        logger.error(f"HeyGen template detail fetch failed: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/heygen/voices", methods=["POST"])
def heygen_list_voices():
    """Proxy endpoint to fetch HeyGen voices via GET /v3/voices (avoids CORS).
    Fetches private (cloned) voices first, then the public library."""
    try:
        data = request.get_json()
        api_key = _effective_key(data.get("api_key", "") if data else "", "heygen_api_key", "HEYGEN_API_KEY")
        if not api_key:
            return jsonify({"error": "No API key provided"}), 400

        voices = []
        for vtype in ("private", "public"):
            for v in _heygen_v3_list_all("/v3/voices", api_key, {"type": vtype}):
                v = dict(v)
                v.setdefault("preview_audio", v.get("preview_audio_url") or "")
                voices.append(v)
        return jsonify({"error": None, "data": {"voices": voices}})

    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response is not None else 500
        logger.error(f"HeyGen voices API error: {status} - {e}")
        return jsonify({"error": f"HeyGen API returned {status}"}), status
    except Exception as e:
        logger.error(f"HeyGen voices fetch failed: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/heygen/test-generate", methods=["POST"])
def heygen_test_generate():
    """Proxy endpoint to test HeyGen video generation from template
    (POST /v3/templates/{id}). Legacy v2-shaped bodies are converted."""
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "No data provided"}), 400

        api_key = _effective_key(data.get("api_key", ""), "heygen_api_key", "HEYGEN_API_KEY")
        template_id = data.get("template_id", "")
        request_body = _heygen_body_to_v3(data.get("request_body", {}))

        if not api_key:
            return jsonify({"error": "No API key provided"}), 400
        if not template_id:
            return jsonify({"error": "No template ID provided"}), 400

        url = f"{HEYGEN_API_BASE}/v3/templates/{template_id}"
        headers = {
            "accept": "application/json",
            "content-type": "application/json",
            "x-api-key": api_key,
        }

        logger.info(f"🧪 Test generate: POST {url}")
        logger.info(f"🧪 Request body: {json.dumps(request_body)[:500]}")

        resp = requests.post(url, headers=headers,
                             json=request_body, timeout=30)

        logger.info(f"🧪 Response status: {resp.status_code}")
        logger.info(f"🧪 Response body: {resp.text[:500]}")

        try:
            resp_json = resp.json()
        except Exception:
            resp_json = {"raw_response": resp.text}

        # v3 returns data.id; keep data.video_id for older callers.
        if isinstance(resp_json, dict) and isinstance(resp_json.get("data"), dict):
            d = resp_json["data"]
            if d.get("id") and not d.get("video_id"):
                d["video_id"] = d["id"]

        return jsonify(resp_json), resp.status_code

    except requests.exceptions.Timeout:
        logger.error("HeyGen test-generate timed out")
        return jsonify({"error": "Request timed out after 30 seconds"}), 504
    except Exception as e:
        logger.error(f"HeyGen test-generate failed: {e}")
        return jsonify({"error": str(e)}), 500


# ---- ElevenLabs voiceover from the HeyGen script ----
# The HeyGen script (spoken words only) is read by an ElevenLabs voice and saved
# as one MP3 in the script's output folder. Long scripts go in parts of about
# _ELEVEN_CHUNK_CHARS; each part passes the previous parts' request IDs
# (request stitching) so the joins keep the same delivery.
ELEVEN_API = "https://api.elevenlabs.io"
ELEVEN_MODELS = [
    ("eleven_v4", "Eleven v4 (newest, best quality)"),
    ("eleven_multilingual_v2", "Multilingual v2 (steady long-form)"),
    ("eleven_flash_v2_5", "Flash v2.5 (fastest, half the credits)"),
]
ELEVEN_DEFAULT_MODEL = "eleven_v4"
ELEVEN_OUTPUT_FORMAT = "mp3_44100_128"
_ELEVEN_CHUNK_CHARS = 3000      # under every listed model's per-request limit
ELEVEN_DEFAULT_SIMILARITY = 0.75   # "Clarity + Similarity Enhancement"; closer to the cloned voice
# Clone Strength: professional voice clones on Eleven v4 only. Higher follows
# the training recordings more closely; ElevenLabs suggests starting at 0.
ELEVEN_CLONE_STRENGTH_MODELS = {"eleven_v4"}
_ELEVEN_VOICE_SETTING_KEYS = ("stability", "similarity_boost", "style", "use_speaker_boost",
                              "speed", "clone_strength")
_ELEVEN_MAX_CHARS = 200_000
_ELEVEN_JOBS: dict = {}
_ELEVEN_LOCK = threading.Lock()


def _eleven_key() -> str:
    return _saved_or_env_key("elevenlabs_api_key", "ELEVENLABS_API_KEY")


def _topaz_key() -> str:
    """Topaz Video API key (4K upscales of HeyGen clips)."""
    return _saved_or_env_key("topaz_api_key", "TOPAZ_API_KEY")


def _eleven_error(resp) -> str:
    """Plain-language error from an ElevenLabs response (key never included)."""
    status = getattr(resp, "status_code", 0)
    code, msg = "", ""
    try:
        detail = resp.json().get("detail")
        if isinstance(detail, dict):
            code = str(detail.get("status") or detail.get("code") or "")
            msg = str(detail.get("message") or "")
        elif isinstance(detail, list) and detail:
            msg = "; ".join(str(d.get("msg") or d) for d in detail if d)
        elif detail:
            msg = str(detail)
    except Exception:
        msg = (getattr(resp, "text", "") or "")[:300]
    if code == "quota_exceeded":
        return f"Your ElevenLabs account doesn't have enough credits left. {msg}".strip()
    if code == "missing_permissions":
        return (f"{msg} In ElevenLabs → Developers → API Keys, turn on Text to Speech, "
                "Voice Changer and Voices (read) for this key.").strip()
    if status == 401:
        return f"ElevenLabs rejected the API key (401). {msg}".strip()
    return f"ElevenLabs error {status}: {msg or 'no details'}"


def _eleven_get(path: str, key: str, params=None, timeout: float = 30.0):
    return requests.get(f"{ELEVEN_API}{path}", params=params or {},
                        headers={"xi-api-key": key}, timeout=timeout)


def _eleven_voice_settings(key: str, voice_id: str, similarity: float,
                           clone_strength: Optional[float] = None) -> dict:
    """The voice's saved settings with similarity_boost (and, when given,
    clone_strength) replaced. A request's voice_settings replace the saved
    ones, so the rest are sent unchanged."""
    saved = {}
    try:
        resp = _eleven_get(f"/v1/voices/{urllib.parse.quote(voice_id, safe='')}/settings", key, timeout=15)
        if resp.status_code == 200:
            saved = resp.json() or {}
        else:
            logger.warning(f"⚠️ ElevenLabs voice settings not read ({resp.status_code}); "
                           "sending similarity only")
    except Exception as e:
        logger.warning(f"⚠️ ElevenLabs voice settings not read ({e}); sending similarity only")
    out = {k: saved[k] for k in _ELEVEN_VOICE_SETTING_KEYS if saved.get(k) is not None}
    out["similarity_boost"] = similarity
    if clone_strength is not None:
        out["clone_strength"] = clone_strength
    return out


def _heygen_ready_section(script: str) -> str:
    """The HEYGEN READY SCRIPT section of an assembled script ('' if none)."""
    m = re.search(r"#\s*🎬\s*HEYGEN READY SCRIPT[\s\S]*?={3,}\s*([\s\S]*?)(?:\n\s*\n#\s|$)",
                  script or "")
    return m.group(1).strip() if m else ""


def _eleven_script_text(data: dict) -> "tuple[str, str]":
    """(spoken text, source). Uses the page's HeyGen text, else the script's
    HEYGEN READY section, else extracts it the way the HeyGen stage does."""
    text = (data.get("text") or "").strip()
    if text:
        return text, "HeyGen script"
    script = data.get("script") or ""
    section = _heygen_ready_section(script)
    if section:
        return section, "HeyGen script"
    from console_ui.text_processing import extract_heygen_host_script, scrub_heygen_text
    src = _strip_production_blocks(script)
    text = (extract_heygen_host_script(src, verbose=False) or scrub_heygen_text(src) or "").strip()
    return text, "HeyGen text extracted from the open script"


def _eleven_chunks(text: str, limit: int = _ELEVEN_CHUNK_CHARS) -> list:
    """Split at paragraph breaks into parts of at most `limit` characters;
    an over-long paragraph splits at sentence ends, then at spaces."""
    pieces = []
    for para in re.split(r"\n\s*\n", text or ""):
        para = " ".join(para.split())
        if not para:
            continue
        if len(para) <= limit:
            pieces.append(para)
            continue
        cur = ""
        for sent in re.split(r"(?<=[.!?…])\s+", para):
            while len(sent) > limit:
                cut = sent.rfind(" ", 0, limit)
                cut = cut if cut > 0 else limit
                if cur:
                    pieces.append(cur)
                    cur = ""
                pieces.append(sent[:cut].strip())
                sent = sent[cut:].strip()
            if cur and len(cur) + 1 + len(sent) > limit:
                pieces.append(cur)
                cur = sent
            else:
                cur = f"{cur} {sent}".strip()
        if cur:
            pieces.append(cur)
    chunks, cur = [], ""
    for p in pieces:
        if cur and len(cur) + 2 + len(p) > limit:
            chunks.append(cur)
            cur = p
        else:
            cur = f"{cur}\n\n{p}" if cur else p
    if cur:
        chunks.append(cur)
    return chunks


def _eleven_tts_part(key: str, voice_id: str, model_id: str, text: str,
                     previous_ids: list, voice_settings: dict = None,
                     extra: Optional[dict] = None) -> "tuple[bytes, str]":
    """One text-to-speech request. Returns (mp3 bytes, request id). Retries
    busy/5xx replies; raises RuntimeError with a plain message otherwise.
    `extra` adds body fields (previous_text / next_text for a re-read)."""
    body = {"text": text, "model_id": model_id}
    if voice_settings:
        body["voice_settings"] = voice_settings
    if previous_ids:
        body["previous_request_ids"] = previous_ids[-3:]
    if extra:
        body.update(extra)
    last = ""
    for attempt, wait in enumerate((0, 3, 8, 20)):
        if wait:
            time.sleep(wait)
        try:
            resp = requests.post(
                f"{ELEVEN_API}/v1/text-to-speech/{urllib.parse.quote(voice_id, safe='')}",
                params={"output_format": ELEVEN_OUTPUT_FORMAT},
                headers={"xi-api-key": key, "Content-Type": "application/json",
                         "Accept": "audio/mpeg"},
                json=body, timeout=240)
        except requests.exceptions.RequestException as e:
            last = f"Could not reach ElevenLabs: {e}"
            continue
        if resp.status_code == 200 and resp.content:
            return resp.content, resp.headers.get("request-id") or ""
        last = _eleven_error(resp)
        if resp.status_code not in (429, 500, 502, 503, 504):
            break
    raise RuntimeError(_redact_secret(last, key))


# ---- Even voiceover volume ----
# ElevenLabs gets quieter as it reads one long request, and the next request
# starts loud again (worse at Clone Strength 100%: a 13 min episode measured
# -34 LUFS with 20 s stretches 8 dB apart, one part 6 dB under the first).
# So each part's speech level is measured every 100 ms (EBU R128 momentary
# loudness, pauses left out) and smoothed over ~20 s; a gain curve brings it
# to one level. The parts are then joined, set to ELEVEN_TARGET_LUFS and
# peak-limited. A part's curve never looks into the next part.
ELEVEN_TARGET_LUFS = -18.0       # the voiceover's loudness (mono); the Explainer takes its copy to -14
_ELEVEN_PEAK_LIMIT = 0.75        # limiter ceiling (-2.5 dBFS): true peaks stay under -1.5 dBTP in the MP3
_ELEVEN_LEVEL_WINDOW = 10.0      # seconds each side: the gain follows the slow fade, not single words
_ELEVEN_LEVEL_SMOOTH = 2.0       # seconds each side, moving average of that level
_ELEVEN_LEVEL_RANGE = (-12.0, 18.0)   # dB a stretch may be turned down / up against the rest
_ELEVEN_LEVEL_BITRATE = "192k"   # constant bitrate, so editors seek it exactly


def _eleven_momentary(src: str, cwd: str) -> list:
    """Momentary loudness (LUFS) every 100 ms of an audio file."""
    import math
    import subprocess
    subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-af",
                    "ebur128=metadata=1,ametadata=mode=print:key=lavfi.r128.M:file=m.txt",
                    "-f", "null", "-"], cwd=cwd, check=True, capture_output=True, timeout=300)
    out = []
    for v in re.findall(r"lavfi\.r128\.M=(\S+)", (Path(cwd) / "m.txt").read_text(encoding="utf-8")):
        try:
            x = float(v)
        except ValueError:
            x = -120.0
        out.append(x if math.isfinite(x) else -120.0)
    return out


def _loudness_integrated(ms: list) -> float:
    """EBU R128 integrated loudness from momentary values (400 ms blocks)."""
    import math
    p = [10 ** (m / 10) for m in ms if m > -70]
    if not p:
        return -70.0
    gate = 10 * math.log10(sum(p) / len(p)) - 10
    q = [x for x in p if 10 * math.log10(x) > gate] or p
    return 10 * math.log10(sum(q) / len(q))


def _loudness_swing(ms: list) -> float:
    """dB between the loudest and the quietest 20 s stretch of speech."""
    import statistics
    speech = [m for m in ms if m > -70]
    if not speech:
        return 0.0
    floor = statistics.median(speech) - 20
    buckets = {}
    for i, m in enumerate(ms):
        if m > floor:
            buckets.setdefault(i // 200, []).append(m)
    meds = [statistics.median(v) for v in buckets.values() if len(v) >= 50]
    return max(meds) - min(meds) if meds else 0.0


def _eleven_level_gains(parts: list) -> list:
    """Per part, the dB to add every 100 ms so its speech sits at the level
    of the whole voiceover: the median of the speech within +-10 s (pauses
    left out), averaged over +-2 s."""
    import statistics
    speech = [m for ms in parts for m in ms if m > -70]
    ref = statistics.median(speech) if speech else -30.0
    floor = ref - 20
    w, s = int(_ELEVEN_LEVEL_WINDOW * 10), int(_ELEVEN_LEVEL_SMOOTH * 10)
    lo_db, hi_db = _ELEVEN_LEVEL_RANGE
    out = []
    for ms in parts:
        idx = [i for i, m in enumerate(ms) if m > floor]
        raw, lo, hi = [], 0, 0
        for i in range(len(ms)):
            while lo < len(idx) and idx[lo] < i - w:
                lo += 1
            while hi < len(idx) and idx[hi] <= i + w:
                hi += 1
            if hi - lo >= 20:   # 2 s of speech
                raw.append(statistics.median(ms[j] for j in idx[lo:hi]))
            else:
                raw.append(raw[-1] if raw else ref)
        pre = [0.0]
        for v in raw:
            pre.append(pre[-1] + v)
        n, gains = len(raw), []
        for k in range(n):
            a, b = max(0, k - s), min(n, k + s + 1)
            gains.append(max(lo_db, min(hi_db, ref - (pre[b] - pre[a]) / (b - a))))
        out.append(gains)
    return out


def _eleven_render(cwd: str, names: list, gains: list, shift: float, out: Optional[str]) -> float:
    """Each part through its gain curve (+shift dB), joined and peak-limited,
    into `out` (an MP3), or only measured when `out` is None. Returns the
    measured integrated loudness (LUFS), or 0.0 after writing a file."""
    import subprocess
    chains = []
    for k, (name, g) in enumerate(zip(names, gains)):
        cmds, last = [], None
        for i, db in enumerate(g):
            lin = round(10 ** ((db + shift) / 20), 4)
            if lin != last:
                cmds.append(f"{i / 10:.1f} volume@v{k} volume {lin};")
                last = lin
        first = 10 ** (((g[0] if g else 0.0) + shift) / 20)
        send = ""
        if cmds:
            (Path(cwd) / f"{name}.cmd").write_text("\n".join(cmds) + "\n", encoding="utf-8")
            send = f"asendcmd=f={name}.cmd,"
        chains.append(f"[{k}:a]{send}volume@v{k}={first:.4f}:precision=float[p{k}]")
    graph = (";".join(chains) + ";" + "".join(f"[p{k}]" for k in range(len(names)))
             + f"concat=n={len(names)}:v=0:a=1,"
             + f"alimiter=limit={_ELEVEN_PEAK_LIMIT}:attack=5:release=50:level=0:latency=1")
    cmd = ["ffmpeg", "-y", "-nostats", "-hide_banner"]
    for name in names:
        cmd += ["-i", name]
    if out is None:
        cmd += ["-filter_complex", graph + ",ebur128", "-f", "null", "-"]
    else:
        cmd += ["-filter_complex", graph + "[out]", "-map", "[out]", "-ar", "44100", "-ac", "1",
                "-c:a", "libmp3lame", "-b:a", _ELEVEN_LEVEL_BITRATE, out]
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg: {r.stderr.strip()[-300:]}")
    if out is not None:
        return 0.0
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    if not found:
        raise RuntimeError("ffmpeg ebur128 did not report the loudness")
    return float(found[-1])


def _eleven_level(cwd: str, names: list, out_path: Path) -> dict:
    """Join the part files in `cwd` into out_path with the volume evened out
    (see above). Returns the loudness and swing before and after."""
    ms = [_eleven_momentary(n, cwd) for n in names]
    gains = _eleven_level_gains(ms)
    raw = [m for p in ms for m in p]
    shift = ELEVEN_TARGET_LUFS - _loudness_integrated(
        [m + g for p, gp in zip(ms, gains) for m, g in zip(p, gp)])
    # The limiter takes some loudness off with the peaks (about 1 LU for a
    # cloned voice); measure it once and make it up.
    shift += ELEVEN_TARGET_LUFS - _eleven_render(cwd, names, gains, shift, None)
    out = str(out_path.resolve())   # ffmpeg runs in cwd
    _eleven_render(cwd, names, gains, shift, out)
    after = _eleven_momentary(out, cwd)
    return {"before": round(_loudness_integrated(raw), 1), "after": round(_loudness_integrated(after), 1),
            "swing_before": round(_loudness_swing(raw), 1), "swing_after": round(_loudness_swing(after), 1)}


def _eleven_join_mp3(parts: list, out_path: Path) -> Optional[dict]:
    """Join MP3 parts into out_path with the volume evened out; returns what
    _eleven_level measured. If that fails the parts are only joined (None):
    ffmpeg copies the frames and writes a header with the real length;
    without ffmpeg the bytes are concatenated."""
    import shutil
    import subprocess
    import tempfile
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if shutil.which("ffmpeg"):
        with tempfile.TemporaryDirectory() as td:
            names = []
            for i, b in enumerate(parts):
                (Path(td) / f"part_{i:03d}.mp3").write_bytes(b)
                names.append(f"part_{i:03d}.mp3")
            try:
                return _eleven_level(td, names, out_path)
            except Exception as e:
                logger.warning(f"⚠️ Voiceover volume not evened out ({str(e)[:300]}); joining the parts as they are")
            if len(parts) > 1:
                lst = Path(td) / "parts.txt"
                lst.write_text("".join(f"file '{n}'\n" for n in names), encoding="utf-8")
                r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                                    "-i", str(lst), "-c", "copy", str(out_path)],
                                   capture_output=True, text=True, timeout=300)
                if r.returncode == 0 and out_path.exists() and out_path.stat().st_size:
                    return None
                logger.warning(f"⚠️ ffmpeg join failed ({r.stderr.strip()[:200]}); joining bytes")
    out_path.write_bytes(b"".join(parts))
    return None


def _eleven_set(job_id: str, **kw) -> None:
    with _ELEVEN_LOCK:
        _ELEVEN_JOBS.setdefault(job_id, {}).update(kw)


def _eleven_run(job_id: str, key: str, voice_id: str, voice_name: str, model_id: str,
                chunks: list, out_path: Path, similarity: float = ELEVEN_DEFAULT_SIMILARITY,
                clone_strength: Optional[float] = None, revoice: bool = False,
                revoice_noise: bool = False) -> None:
    started = time.time()
    total = len(chunks)
    try:
        vs = _eleven_voice_settings(key, voice_id, similarity, clone_strength)
        logger.info("🎙️ ElevenLabs voice settings: " + ", ".join(f"{k} {v}" for k, v in vs.items()))
        parts, ids = [], []
        for i, chunk in enumerate(chunks, 1):
            t0 = time.time()
            _eleven_set(job_id, message=f"Reading part {i} of {total} ({len(chunk):,} characters)…")
            audio, rid = _eleven_tts_part(key, voice_id, model_id, chunk, ids, vs)
            parts.append(audio)
            if rid:
                ids.append(rid)
            logger.info(f"🎙️ ElevenLabs part {i}/{total}: {len(chunk):,} chars → "
                        f"{len(audio) / 1024:,.0f} KB in {time.time() - t0:.1f}s")
            _eleven_set(job_id, done=i)
        _eleven_set(job_id, message="Evening out the volume…")
        level = _eleven_join_mp3(parts, out_path)
        if level:
            logger.info(f"🎚️ Voiceover volume evened out: {level['before']} → {level['after']} LUFS, "
                        f"20 s stretches {level['swing_before']} → {level['swing_after']} dB apart")
        # The exact text read, so the explainer video can time every word.
        out_path.with_suffix(".txt").write_text("\n\n".join(chunks), encoding="utf-8")
        # The voice it was read with, so "Fix a section" re-reads with the same one.
        out_path.with_name(out_path.stem + ".voice.json").write_text(json.dumps(
            {"voice_id": voice_id, "voice_name": voice_name, "model_id": model_id,
             "similarity": similarity, "clone_strength": clone_strength}), encoding="utf-8")
        # Clean up the sound: the Voice Changer reads it again (the v4 reading
        # is kept for Undo). If that fails, the v4 MP3 stays as it is.
        revoiced, revoice_error = None, ""
        if revoice:
            _eleven_set(job_id, message="Cleaning up the sound (ElevenLabs Voice Changer)…")
            try:
                revoiced = _eleven_revoice_in_place(
                    None, out_path, key, voice_id, similarity, revoice_noise,
                    progress=lambda k, n: _eleven_set(
                        job_id, message=f"Cleaning up the sound (ElevenLabs Voice Changer): piece {k + 1} of {n}…"))
                revoiced = {k: revoiced[k] for k in ("pieces", "credits", "noise", "n")}
            except Exception as e:
                revoice_error = _redact_secret(str(e), key)
                logger.warning(f"⚠️ Voiceover sound not cleaned up ({revoice_error}); "
                               "the Eleven v4 MP3 is saved as it was")
        size = out_path.stat().st_size
        seconds = int(round(_audio_seconds(out_path)))
        elapsed = time.time() - started
        logger.info(f"✅ ElevenLabs voiceover saved: {out_path} ({size / 1048576:.1f} MB, "
                    f"~{seconds // 60}:{seconds % 60:02d}, {elapsed:.0f}s)")
        _eleven_set(job_id, status="done", path=str(out_path), size=size,
                    audio_seconds=seconds, elapsed=round(elapsed), leveled=level,
                    revoiced=revoiced, revoice_error=revoice_error,
                    message=f"Saved {out_path.name}")
    except Exception as e:
        err = _redact_secret(str(e), key)
        logger.error(f"❌ ElevenLabs voiceover failed after {time.time() - started:.0f}s: {err}")
        _eleven_set(job_id, status="error", error=err, elapsed=round(time.time() - started))


@app.route("/api/elevenlabs/voices", methods=["GET"])
def elevenlabs_voices():
    """The account's voices (own voices first), the models, the saved choice,
    and the character balance when the key may read it."""
    key = _eleven_key()
    if not key:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your ElevenLabs API key in 🔑 API Keys first."}), 400
    try:
        voices, token = [], None
        for _ in range(5):
            params = {"page_size": 100, "include_total_count": "false"}
            if token:
                params["next_page_token"] = token
            resp = _eleven_get("/v2/voices", key, params)
            if resp.status_code != 200:
                return jsonify({"success": False,
                                "error": _redact_secret(_eleven_error(resp), key)}), 502
            body = resp.json() or {}
            voices.extend(body.get("voices") or [])
            token = body.get("next_page_token")
            if not body.get("has_more") or not token:
                break
        own = {"cloned", "professional", "generated"}
        out = []
        for v in voices:
            labels = v.get("labels") or {}
            out.append({
                "voice_id": v.get("voice_id"), "name": v.get("name") or v.get("voice_id"),
                "category": v.get("category") or "",
                "own": (v.get("category") or "") in own,
                "detail": ", ".join(str(labels[k]) for k in ("gender", "accent", "age", "use_case")
                                    if labels.get(k)),
                "preview_url": v.get("preview_url") or "",
            })
        out.sort(key=lambda v: (not v["own"], (v["name"] or "").lower()))
        balance = None
        try:
            sub = _eleven_get("/v1/user/subscription", key, timeout=15)
            if sub.status_code == 200:
                s = sub.json() or {}
                limit, used = s.get("character_limit"), s.get("character_count")
                if isinstance(limit, int) and isinstance(used, int):
                    balance = {"remaining": max(0, limit - used), "limit": limit,
                               "tier": s.get("tier") or ""}
        except Exception:
            pass
        settings = _load_scriptcraft_settings()
        return jsonify({
            "success": True, "voices": out, "balance": balance,
            "models": [{"id": m, "label": label} for m, label in ELEVEN_MODELS],
            "voice_id": settings.get("elevenlabs_voice_id") or "",
            "model_id": settings.get("elevenlabs_model_id") or ELEVEN_DEFAULT_MODEL,
            "similarity": settings.get("elevenlabs_similarity", ELEVEN_DEFAULT_SIMILARITY),
            "clone_strength": settings.get("elevenlabs_clone_strength", 0.0),
            "clone_strength_models": sorted(ELEVEN_CLONE_STRENGTH_MODELS),
            "revoice": bool(settings.get("elevenlabs_revoice", True)),
            "revoice_noise": bool(settings.get("elevenlabs_revoice_noise", False)),
            "revoice_models": sorted(ELEVEN_REVOICE_FOR_MODELS),
            "revoice_credits_per_min": ELEVEN_REVOICE_CREDITS_PER_MIN,
        })
    except Exception as e:
        logger.error(f"❌ ElevenLabs voices failed: {e}")
        return jsonify({"success": False, "error": _redact_secret(str(e), key)}), 500


@app.route("/api/elevenlabs/prepare", methods=["POST"])
def elevenlabs_prepare():
    """What would be read: the HeyGen text, its size, and how many parts."""
    data = request.get_json(silent=True) or {}
    try:
        text, source = _eleven_script_text(data)
    except Exception as e:
        return jsonify({"success": False, "error": f"Could not read the script: {e}"}), 500
    if not text:
        return jsonify({"success": False,
                        "error": "No spoken text found. Open a script with Host: lines or a HeyGen script first."}), 400
    return jsonify({"success": True, "text": text, "source": source, "chars": len(text),
                    "words": len(text.split()), "parts": len(_eleven_chunks(text))})


@app.route("/api/elevenlabs/tts", methods=["POST"])
def elevenlabs_tts_start():
    """Start reading the HeyGen script with the chosen voice. Returns job_id;
    poll /api/elevenlabs/tts/<job_id>."""
    key = _eleven_key()
    if not key:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your ElevenLabs API key in 🔑 API Keys first."}), 400
    data = request.get_json(silent=True) or {}
    voice_id = (data.get("voice_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", voice_id):
        return jsonify({"success": False, "error": "Pick a voice first."}), 400
    model_id = (data.get("model_id") or ELEVEN_DEFAULT_MODEL).strip()
    if model_id not in {m for m, _ in ELEVEN_MODELS}:
        return jsonify({"success": False, "error": f"Unknown model: {model_id}"}), 400
    try:
        similarity = float(data.get("similarity", ELEVEN_DEFAULT_SIMILARITY))
    except (TypeError, ValueError):
        similarity = -1.0
    if not 0.0 <= similarity <= 1.0:
        return jsonify({"success": False, "error": "Similarity must be between 0 and 100%."}), 400
    similarity = round(similarity, 2)
    try:
        clone_strength = float(data.get("clone_strength", 0.0))
    except (TypeError, ValueError):
        clone_strength = -1.0
    if not 0.0 <= clone_strength <= 1.0:
        return jsonify({"success": False, "error": "Clone strength must be between 0 and 100%."}), 400
    clone_strength = round(clone_strength, 2)
    # Only Eleven v4 has Clone Strength; other models keep the voice's settings.
    send_clone = clone_strength if model_id in ELEVEN_CLONE_STRENGTH_MODELS else None
    revoice_on = data.get("revoice") not in (False, "false", 0, "0", None)
    revoice_noise = data.get("revoice_noise") in (True, "true", 1, "1")
    revoice = revoice_on and model_id in ELEVEN_REVOICE_FOR_MODELS
    try:
        text, source = _eleven_script_text(data)
    except Exception as e:
        return jsonify({"success": False, "error": f"Could not read the script: {e}"}), 500
    if not text:
        return jsonify({"success": False,
                        "error": "No spoken text found. Open a script with Host: lines or a HeyGen script first."}), 400
    if len(text) > _ELEVEN_MAX_CHARS:
        return jsonify({"success": False,
                        "error": f"The script is {len(text):,} characters; the limit here is {_ELEVEN_MAX_CHARS:,}."}), 400
    voice_name = (data.get("voice_name") or "voice").strip()[:60]
    title = (data.get("title") or "").strip() or "Voiceover"
    safe_title = _safe_title_for_paths(title) or "Voiceover"
    safe_voice = re.sub(r"[^A-Za-z0-9]+", "_", voice_name).strip("_") or "voice"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = (_get_run_output_dir(title) / "voiceover"
                / f"{safe_title}_elevenlabs_{safe_voice}_{stamp}.mp3")
    chunks = _eleven_chunks(text)

    settings = _load_scriptcraft_settings()
    settings.update(elevenlabs_voice_id=voice_id, elevenlabs_voice_name=voice_name,
                    elevenlabs_model_id=model_id, elevenlabs_similarity=similarity,
                    elevenlabs_clone_strength=clone_strength)
    if model_id in ELEVEN_REVOICE_FOR_MODELS:
        settings.update(elevenlabs_revoice=revoice_on, elevenlabs_revoice_noise=revoice_noise)
    _save_scriptcraft_settings(settings)

    job_id = uuid.uuid4().hex
    with _ELEVEN_LOCK:
        for old in sorted(_ELEVEN_JOBS, key=lambda j: _ELEVEN_JOBS[j].get("created", 0))[:-20]:
            _ELEVEN_JOBS.pop(old, None)
    _eleven_set(job_id, status="running", created=time.time(), total=len(chunks), done=0,
                chars=len(text), words=len(text.split()), source=source, voice=voice_name,
                model=model_id, similarity=similarity, clone_strength=send_clone,
                revoice=revoice, message="Starting…")
    logger.info(f"🎙️ ElevenLabs voiceover for {title[:60]!r}: {len(text):,} chars in "
                f"{len(chunks)} part(s), voice {voice_name!r}, {model_id}, "
                f"similarity {similarity:.0%}"
                + (f", clone strength {send_clone:.0%}" if send_clone is not None else "")
                + (", then the sound cleaned up (Voice Changer"
                   + (", background noise removed)" if revoice_noise else ")") if revoice else ""))
    _threading.Thread(target=_eleven_run, daemon=True,
                      args=(job_id, key, voice_id, voice_name, model_id, chunks, out_path,
                            similarity, send_clone, revoice, revoice_noise)).start()
    return jsonify({"success": True, "job_id": job_id, "parts": len(chunks),
                    "chars": len(text), "source": source, "revoice": revoice})


@app.route("/api/elevenlabs/tts/<job_id>", methods=["GET"])
def elevenlabs_tts_status(job_id):
    with _ELEVEN_LOCK:
        job = dict(_ELEVEN_JOBS.get(job_id) or {})
    if not job:
        return jsonify({"success": False, "error": "Unknown job (the app may have restarted)."}), 404
    job.pop("created", None)
    return jsonify({"success": True, **job})


@app.route("/api/elevenlabs/audio/<job_id>", methods=["GET"])
def elevenlabs_tts_audio(job_id):
    with _ELEVEN_LOCK:
        path = (_ELEVEN_JOBS.get(job_id) or {}).get("path")
    if not path or not Path(path).is_file():
        return jsonify({"success": False, "error": "Audio not found."}), 404
    return send_file(path, mimetype="audio/mpeg", conditional=True,
                     as_attachment=request.args.get("download") == "1",
                     download_name=Path(path).name)


# ---- Fix a section: re-read a few sentences of a saved voiceover ----
# A stretch of a long read can come out echoey or flat. The user picks
# sentences; ElevenLabs reads only those, with the sentences around them as
# context (previous_text / next_text). The take replaces the old reading at
# the same length: its speech is fitted to the old speech's span (atempo,
# within _ELEVEN_FIX_STRETCH) and set to the old stretch's loudness, so the
# Explainer's word timings and the other presenter clips stay in sync. The
# MP3 a fix replaces is kept (Undo), and Explainer projects made from this
# MP3 get the new narration copy.
_ELEVEN_FIX_STRETCH = (0.8, 1.25)   # take speech length / old speech length that is fitted
_ELEVEN_FIX_CONTEXT = 2             # sentences each side sent as context (not read)
_ELEVEN_FIX_PAD = 3.0               # seconds around the section in the before/after previews
_ELEVEN_FIX_EDGE = 0.02             # seconds kept before/after the take's speech
_ELEVEN_FIX_MAX_CHARS = 2500        # one request; pick fewer sentences beyond this
_ELEVEN_FIX_BUSY: set = set()
_ELEVEN_FIX_LOCK = threading.Lock()
_ELEVEN_FIX_TAKE_RE = re.compile(r"^[0-9a-f]{12}$")
_ELEVEN_SENT_END_RE = re.compile(r"[.!?…][\"'”’)\]*_]*$")


def _eleven_fix_mp3(title: str, name: str) -> Path:
    """The voiceover MP3 called `name` in this script's voiceover folder."""
    name = (name or "").strip()
    if not title or not name or Path(name).name != name or name.startswith(".") \
            or not name.lower().endswith(".mp3"):
        raise ValueError("Pick one of this script's voiceover MP3s.")
    path = _voiceover_dir(title) / name
    if not path.is_file():
        raise FileNotFoundError(f"{name} is not in this script's voiceover folder.")
    return path


def _eleven_fix_dir(mp3: Path) -> Path:
    return mp3.parent / "fixes" / mp3.stem


def _eleven_fix_history(mp3: Path) -> list:
    f = _eleven_fix_dir(mp3) / "history.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    except (OSError, ValueError):
        return []


def _eleven_fix_save_history(mp3: Path, history: list) -> None:
    d = _eleven_fix_dir(mp3)
    d.mkdir(parents=True, exist_ok=True)
    (d / "history.json").write_text(json.dumps(history, indent=1), encoding="utf-8")


def _eleven_sentences(words: list) -> list:
    """Sentences of a timed word list: [{i, text, start, end, w0, w1}], w1 exclusive."""
    out, cur = [], []
    for k, w in enumerate(words):
        cur.append(k)
        if _ELEVEN_SENT_END_RE.search(w.get("text") or "") or k == len(words) - 1:
            out.append({"i": len(out), "text": " ".join(words[j]["text"] for j in cur),
                        "start": round(float(words[cur[0]]["start"]), 3),
                        "end": round(float(words[cur[-1]]["end"]), 3), "w0": cur[0], "w1": cur[-1] + 1})
            cur = []
    return out


def _eleven_fix_projects(title: str, mp3: Path) -> list:
    """The Explainer projects narrated by this MP3."""
    root = _get_run_output_dir(title, create=False)
    out = []
    for info in _xv.list_projects(root, title):
        if info.get("voiceover") == mp3.name:
            p = _xv_project(title, info["id"])
            if p is not None:
                out.append(p)
    return out


def _eleven_fix_words(title: str, mp3: Path, key: str) -> "tuple[list, str]":
    """Every word's time in the MP3: cached next to it, else from an Explainer
    made from it (timed against this file), else ElevenLabs forced alignment
    of the text it was read from."""
    seconds = _audio_seconds(mp3)
    cache = mp3.with_name(mp3.stem + ".words.json")
    try:
        d = json.loads(cache.read_text(encoding="utf-8")) if cache.is_file() else {}
    except (OSError, ValueError):
        d = {}
    if d.get("words") and abs(float(d.get("seconds") or 0) - seconds) < 0.3:
        return d["words"], d.get("source") or "saved"
    words, source = None, ""
    for p in _eleven_fix_projects(title, mp3):
        if (p.data.get("timing") or {}).get("source") == "elevenlabs" \
                and abs(float(p.data.get("audio_seconds") or 0) - seconds) < 0.3:
            words = json.loads(p.read("words.json") or "[]") or None
            if words:
                source = "explainer"
                break
    if not words:
        txt = mp3.with_suffix(".txt")
        if not txt.is_file():
            raise RuntimeError(f"{txt.name} (the text this MP3 was read from) is missing, so its words cannot be timed.")
        if not key:
            raise RuntimeError("Add your ElevenLabs API key in 🔑 API Keys first (it times the words).")
        words, _ = _xv.align_words(mp3, txt.read_text(encoding="utf-8"), key)
        source = "elevenlabs"
    cache.write_text(json.dumps({"seconds": round(seconds, 3), "source": source, "words": words}),
                     encoding="utf-8")
    return words, source


def _eleven_fix_lufs(src: Path, start: Optional[float] = None, end: Optional[float] = None) -> float:
    """Integrated loudness (LUFS) of a file, or of start..end of it."""
    import subprocess
    cmd = ["ffmpeg", "-nostats", "-hide_banner"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}"]
    if end is not None:
        cmd += ["-to", f"{end:.3f}"]
    r = subprocess.run(cmd + ["-i", str(src), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=300)
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    if r.returncode != 0 or not found:
        raise RuntimeError(f"Could not measure the loudness of {Path(src).name}")
    return float(found[-1])


def _eleven_fix_cuts(words: list, first: dict, last: dict, duration: float) -> dict:
    """Where the section starts and ends in the MP3: the speech (first word
    start .. last word end), the pauses around it (p0 .. s0, e1 .. p1) and
    cut points halfway into them (the file's start or end at its edges)."""
    w0, w1 = first["w0"], last["w1"]
    s0, e1 = float(words[w0]["start"]), float(words[w1 - 1]["end"])
    p0 = float(words[w0 - 1]["end"]) if w0 > 0 else 0.0
    p1 = float(words[w1]["start"]) if w1 < len(words) else duration
    a = (p0 + s0) / 2 if w0 > 0 else 0.0
    b = (e1 + p1) / 2 if w1 < len(words) else duration
    return {"s0": round(s0, 3), "e1": round(e1, 3), "a": round(max(0.0, min(a, s0)), 3),
            "b": round(min(duration, max(b, e1)), 3), "p0": round(p0, 3), "p1": round(min(duration, p1), 3)}


def _eleven_fix_heard(mp3: Path, cuts: dict) -> dict:
    """The old speech as heard, and quiet places to cut. Forced alignment can
    put a sentence's first word a few tenths late (or its last word early),
    so the speech span is widened through any speech touching it: 10 ms steps
    within 20 dB of the section's loudness, with no gap over 40 ms. A breath
    in the pause (around -45 dB, after a short silence) is not speech. Each
    cut point then moves to the quietest 10 ms of its pause (nearest the
    middle on a tie), so it does not split a breath."""
    import subprocess
    step, a, b = 0.01, cuts["a"], cuts["b"]
    lo, hi = cuts.get("p0", a), cuts.get("p1", b)
    try:
        thr = _eleven_fix_lufs(mp3, cuts["s0"], cuts["e1"]) - 20.0
    except RuntimeError:
        return cuts
    r = subprocess.run(["ffmpeg", "-nostats", "-hide_banner", "-ss", f"{lo:.3f}", "-to", f"{hi:.3f}", "-i", str(mp3),
                        "-af", "aresample=44100,asetnsamples=n=441:p=0,astats=metadata=1:reset=1,"
                               "ametadata=print:key=lavfi.astats.Overall.RMS_level", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=120)
    import math
    levels = []
    for v in re.findall(r"RMS_level=(\S+)", r.stderr):
        try:
            x = float(v)
        except ValueError:
            x = -120.0
        levels.append(x if math.isfinite(x) else -120.0)      # digital silence reads -inf
    if r.returncode != 0 or not levels:
        return cuts
    on = [x >= thr for x in levels]
    n = len(on)
    at = lambda t: max(0, min(n - 1, int((t - lo) / step)))     # noqa: E731

    def walk(k: int, direction: int) -> int:
        edge, gap, j = k, 0, k + direction
        while 0 <= j < n:
            if on[j]:
                edge, gap = j, 0
            else:
                gap += 1
                if gap > 4:
                    break
            j += direction
        return edge

    k0, k1 = at(cuts["s0"]), at(cuts["e1"])
    s0 = min(cuts["s0"], lo + walk(k0, -1) * step) if on[k0] or any(on[max(0, k0 - 4):k0]) else cuts["s0"]
    e1 = max(cuts["e1"], lo + (walk(k1, 1) + 1) * step) if on[k1] or any(on[k1 + 1:k1 + 5]) else cuts["e1"]
    s0, e1 = max(lo, s0), min(hi, e1)

    def quiet(t0: float, t1: float, mid: float, keep: float) -> float:
        ks = range(at(t0), at(t1))
        if t1 - t0 < 0.03 or not ks:
            return keep
        k = min(ks, key=lambda q: (round(levels[q]), abs(lo + (q + 0.5) * step - mid)))
        return lo + (k + 0.5) * step

    a = 0.0 if a <= 0.0 else quiet(lo + 0.03, s0 - 0.02, (lo + s0) / 2, min(a, s0))
    b = cuts["b"] if b >= hi else quiet(e1 + 0.02, hi - 0.03, (e1 + hi) / 2, max(b, e1))
    return {**cuts, "s0": round(s0, 3), "e1": round(e1, 3), "a": round(max(lo if a > 0 else 0.0, min(a, s0)), 3),
            "b": round(min(hi if b < hi else b, max(b, e1)), 3)}


def _eleven_fix_splice(mp3: Path, take_wav: Path, cuts: dict, gain_db: float, out: Path) -> dict:
    """The MP3 with cuts a..b replaced by the take: its speech stretched to the
    old speech's length (plus the edges) and placed where the old speech
    was, silence around it, the same total length. Returns the fit."""
    import subprocess
    take_len = _audio_seconds(take_wav)
    target = (cuts["e1"] - cuts["s0"]) + 2 * _ELEVEN_FIX_EDGE
    ratio = take_len / target if target > 0 else 0.0
    lo, hi = _ELEVEN_FIX_STRETCH
    if not lo <= ratio <= hi:
        longer = ratio > 1
        raise ValueError(f"This reading is {abs(ratio - 1):.0%} {'longer' if longer else 'shorter'} than the "
                         f"original, too much to fit it in its place. Press Try again for another take.")
    seg = cuts["b"] - cuts["a"]
    lead = max(0.0, cuts["s0"] - _ELEVEN_FIX_EDGE - cuts["a"])
    fade = min(0.015, target / 4)
    mono = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=mono"
    graph = (f"[0:a]{mono},asplit=2[o1][o2];"
             f"[o1]atrim=end={cuts['a']:.6f},asetpts=PTS-STARTPTS[pa];"
             f"[o2]atrim=start={cuts['b']:.6f},asetpts=PTS-STARTPTS[pc];"
             f"[1:a]{mono},atempo={ratio:.6f},volume={gain_db:.2f}dB,"
             f"afade=t=in:d={fade:.3f},afade=t=out:st={max(0.0, target - fade):.3f}:d={fade:.3f},"
             f"alimiter=limit={_ELEVEN_PEAK_LIMIT}:attack=5:release=50:level=0:latency=1,"
             f"adelay={int(round(lead * 1000))}:all=1,apad=whole_dur={seg:.6f},"
             f"atrim=end={seg:.6f},asetpts=PTS-STARTPTS[pb];"
             f"[pa][pb][pc]concat=n=3:v=0:a=1[out]")
    tmp = out.with_name(out.name + ".part")
    r = subprocess.run(["ffmpeg", "-y", "-nostats", "-hide_banner", "-loglevel", "error",
                        "-i", str(mp3), "-i", str(take_wav), "-filter_complex", graph, "-map", "[out]",
                        "-ar", "44100", "-ac", "1", "-c:a", "libmp3lame", "-b:a", _ELEVEN_LEVEL_BITRATE,
                        "-f", "mp3", str(tmp)], capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg: {r.stderr.strip()[-300:]}")
    tmp.replace(out)
    return {"ratio": round(ratio, 3), "take_seconds": round(take_len, 3), "target_seconds": round(target, 3)}


def _eleven_fix_clip(src: Path, start: float, end: float, out: Path) -> None:
    import subprocess
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
                    "-i", str(src), "-c:a", "libmp3lame", "-b:a", "128k", str(out)],
                   check=True, capture_output=True, timeout=120)


def _eleven_fix_trim(raw: Path, out: Path) -> None:
    """The take as a WAV without the silence before and after its speech."""
    import subprocess
    keep = f"{_ELEVEN_FIX_EDGE:.3f}"
    trim = (f"silenceremove=start_periods=1:start_threshold=-50dB:start_silence={keep},areverse,"
            f"silenceremove=start_periods=1:start_threshold=-50dB:start_silence={keep},areverse")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af", trim,
                    "-ar", "44100", "-ac", "1", str(out)], check=True, capture_output=True, timeout=120)


def _eleven_fix_refresh(title: str, mp3: Path, cuts: Optional[dict]) -> "tuple[list, list]":
    """Give the Explainer projects made from this MP3 its new copy (same
    length, so their word timings stand). Returns (projects updated,
    presenter clips that overlap the changed stretch: their lip-sync is off).
    cuts None: the words kept their times (a re-voice), so no clip is off."""
    updated, clips = [], []
    for p in _eleven_fix_projects(title, mp3):
        wav, m4a = p.dir / "narration.fix.wav", p.dir / "narration.fix.m4a"
        loud = _xv.normalize_audio(mp3, wav, m4a)
        wav.replace(p.dir / "narration.wav")
        m4a.replace(p.dir / "narration.m4a")
        p.data["loudness"] = loud
        p.save()
        updated.append(p.id)
        if cuts is None:
            continue
        for k, part in enumerate(sorted((p.host() or {}).get("parts") or [], key=lambda x: x["offset"]), 1):
            t0, t1 = float(part["offset"]), float(part["offset"]) + float(part["seconds"])
            if t0 < cuts["b"] and t1 > cuts["a"]:
                clips.append({"project": p.id, "n": k, "name": Path(part.get("orig") or part["file"]).name,
                              "start": round(t0, 2), "end": round(t1, 2)})
    return updated, clips


def _eleven_fix_guard(title: str, mp3: Path) -> Optional[str]:
    """Why this MP3 can't be changed now (an Explainer job is using it), or None."""
    for p in _eleven_fix_projects(title, mp3):
        if _xv.job_running(p.id):
            return "An Explainer job made from this voiceover is running. Wait for it to finish."
    return None


def _eleven_fix_begin(mp3: Path) -> bool:
    with _ELEVEN_FIX_LOCK:
        if str(mp3) in _ELEVEN_FIX_BUSY:
            return False
        _ELEVEN_FIX_BUSY.add(str(mp3))
        return True


def _eleven_fix_end(mp3: Path) -> None:
    with _ELEVEN_FIX_LOCK:
        _ELEVEN_FIX_BUSY.discard(str(mp3))


@app.route("/api/elevenlabs/fix/files", methods=["GET"])
def elevenlabs_fix_files():
    """This script's voiceover MP3s, newest first, with how many fixes each has."""
    title = (request.args.get("title") or "").strip()
    if not title:
        return jsonify({"success": False, "error": "Open a script first."}), 400
    files = _voiceover_files(title)
    for f in files:
        mp3 = _voiceover_dir(title) / f["name"]
        f["has_text"] = mp3.with_suffix(".txt").is_file()
        f["fixes"] = len(_eleven_fix_history(mp3))
        f["cleaned"] = bool(_eleven_revoice_entry(mp3))
    return jsonify({"success": True, "files": files})


@app.route("/api/elevenlabs/fix/load", methods=["POST"])
def elevenlabs_fix_load():
    """The MP3's sentences with their times (times every word once if needed)."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    try:
        mp3 = _eleven_fix_mp3(title, data.get("file"))
        words, source = _eleven_fix_words(title, mp3, _eleven_key())
    except (ValueError, FileNotFoundError) as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        logger.error(f"❌ Voiceover fix: could not time the words: {e}")
        return jsonify({"success": False, "error": _redact_secret(str(e), _eleven_key())}), 500
    voice = {}
    side = mp3.with_name(mp3.stem + ".voice.json")
    if side.is_file():
        try:
            voice = json.loads(side.read_text(encoding="utf-8"))
        except ValueError:
            voice = {}
    sents = [{k: s[k] for k in ("i", "text", "start", "end")} for s in _eleven_sentences(words)]
    return jsonify({"success": True, "file": mp3.name, "seconds": round(_audio_seconds(mp3), 2),
                    "timing": source, "sentences": sents, "voice": voice,
                    "history": _eleven_fix_history(mp3), "cleaned": bool(_eleven_revoice_entry(mp3)),
                    "revoice_credits_per_min": ELEVEN_REVOICE_CREDITS_PER_MIN,
                    "explainers": [p.id for p in _eleven_fix_projects(title, mp3)]})


@app.route("/api/elevenlabs/fix/take", methods=["POST"])
def elevenlabs_fix_take():
    """Re-read sentences first..last and make the MP3 with that take in place
    (not saved over the original until "Use this take"). Returns the take's
    before/after previews."""
    key = _eleven_key()
    if not key:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your ElevenLabs API key in 🔑 API Keys first."}), 400
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    try:
        mp3 = _eleven_fix_mp3(title, data.get("file"))
        first, last = int(data.get("first")), int(data.get("last"))
    except (ValueError, TypeError, FileNotFoundError) as e:
        return jsonify({"success": False, "error": str(e) if not isinstance(e, TypeError) else "Pick sentences."}), 400
    voice_id = (data.get("voice_id") or "").strip()
    model_id = (data.get("model_id") or ELEVEN_DEFAULT_MODEL).strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", voice_id):
        return jsonify({"success": False, "error": "Pick a voice first."}), 400
    if model_id not in {m for m, _ in ELEVEN_MODELS}:
        return jsonify({"success": False, "error": f"Unknown model: {model_id}"}), 400
    try:
        similarity = round(float(data.get("similarity", ELEVEN_DEFAULT_SIMILARITY)), 2)
        clone_strength = round(float(data.get("clone_strength", 0.0)), 2)
    except (TypeError, ValueError):
        similarity = clone_strength = -1.0
    if not (0.0 <= similarity <= 1.0 and 0.0 <= clone_strength <= 1.0):
        return jsonify({"success": False, "error": "Similarity and clone strength go from 0 to 100%."}), 400
    if not _eleven_fix_begin(mp3):
        return jsonify({"success": False, "error": "This voiceover is busy with another fix."}), 409
    import shutil
    import tempfile
    try:
        words, _ = _eleven_fix_words(title, mp3, key)
        sents = _eleven_sentences(words)
        if not (0 <= first <= last < len(sents)):
            return jsonify({"success": False, "error": "Pick sentences of this voiceover."}), 400
        text = " ".join(s["text"] for s in sents[first:last + 1])
        if len(text) > _ELEVEN_FIX_MAX_CHARS:
            return jsonify({"success": False, "error": f"That is {len(text):,} characters; pick up to "
                                                       f"{_ELEVEN_FIX_MAX_CHARS:,} at a time."}), 400
        duration = _audio_seconds(mp3)
        cuts = _eleven_fix_heard(mp3, _eleven_fix_cuts(words, sents[first], sents[last], duration))
        context = {k: v for k, v in (
            ("previous_text", " ".join(s["text"] for s in sents[max(0, first - _ELEVEN_FIX_CONTEXT):first])),
            ("next_text", " ".join(s["text"] for s in sents[last + 1:last + 1 + _ELEVEN_FIX_CONTEXT]))) if v}
        send_clone = clone_strength if model_id in ELEVEN_CLONE_STRENGTH_MODELS else None
        vs = _eleven_voice_settings(key, voice_id, similarity, send_clone)
        try:
            audio, _rid = _eleven_tts_part(key, voice_id, model_id, text, [], vs, context)
        except RuntimeError as e:
            if not context or not re.search(r"previous_text|next_text", str(e)):
                raise
            logger.info("🎙️ Voiceover fix: this model takes no surrounding text; reading without it")
            audio, _rid = _eleven_tts_part(key, voice_id, model_id, text, [], vs)
        # The MP3's sound was cleaned up: the take gets the same treatment, so it sounds the same.
        cleaned = _eleven_revoice_entry(mp3)
        if cleaned and model_id in ELEVEN_REVOICE_FOR_MODELS:
            audio = _eleven_revoice_bytes(audio, key, voice_id, similarity, bool(cleaned.get("noise")))
        folder = _eleven_fix_dir(mp3)
        folder.mkdir(parents=True, exist_ok=True)
        for old in list(folder.glob("take_*")):     # only the newest take can be used
            old.unlink(missing_ok=True)
        tid = uuid.uuid4().hex[:12]
        with tempfile.TemporaryDirectory() as td:
            raw = Path(td) / ("take_raw.wav" if audio[:4] == b"RIFF" else "take_raw.mp3")
            wav = Path(td) / "take.wav"
            raw.write_bytes(audio)
            _eleven_fix_trim(raw, wav)
            try:
                old_lufs = _eleven_fix_lufs(mp3, cuts["s0"], cuts["e1"])
                new_lufs = _eleven_fix_lufs(wav)
                gain = max(-12.0, min(18.0, old_lufs - new_lufs)) if old_lufs > -69 and new_lufs > -69 else 0.0
            except RuntimeError:
                gain = 0.0
            fit = _eleven_fix_splice(mp3, wav, cuts, gain, folder / f"take_{tid}.mp3")
            shutil.copyfile(raw, folder / f"take_{tid}_raw{raw.suffix}")
        p0, p1 = max(0.0, cuts["a"] - _ELEVEN_FIX_PAD), min(duration, cuts["b"] + _ELEVEN_FIX_PAD)
        _eleven_fix_clip(mp3, p0, p1, folder / f"take_{tid}_before.mp3")
        _eleven_fix_clip(folder / f"take_{tid}.mp3", p0, p1, folder / f"take_{tid}_after.mp3")
        st = mp3.stat()
        meta = {"take": tid, "first": first, "last": last, "text": text, "cuts": cuts, "gain_db": round(gain, 1),
                **fit, "chars": len(text), "voice_id": voice_id, "model_id": model_id, "similarity": similarity,
                "clone_strength": send_clone, "context": sorted(context), "cleaned": bool(cleaned),
                "mp3_size": st.st_size,
                "mp3_mtime": st.st_mtime, "created": time.time()}
        (folder / f"take_{tid}.json").write_text(json.dumps(meta), encoding="utf-8")
        logger.info(f"🎙️ Voiceover fix take for {mp3.name}: sentences {first + 1}-{last + 1} "
                    f"({_fmt_mmss(cuts['a'])}-{_fmt_mmss(cuts['b'])}, {len(text):,} chars), fitted x{fit['ratio']}, "
                    f"{gain:+.1f} dB" + (", sound cleaned up like the MP3" if cleaned else ""))
        q = f"title={urllib.parse.quote(title)}&file={urllib.parse.quote(mp3.name)}"
        return jsonify({"success": True, "take": tid, "chars": len(text), "ratio": fit["ratio"],
                        "cleaned": bool(cleaned),
                        "gain_db": round(gain, 1), "start": cuts["a"], "end": cuts["b"],
                        "before": f"/api/elevenlabs/fix/audio?{q}&take={tid}&part=before",
                        "after": f"/api/elevenlabs/fix/audio?{q}&take={tid}&part=after",
                        "preview_start": round(p0, 2)})
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        err = _redact_secret(str(e), key)
        logger.error(f"❌ Voiceover fix take failed: {err}")
        return jsonify({"success": False, "error": err}), 500
    finally:
        _eleven_fix_end(mp3)


def _fmt_mmss(t: float) -> str:
    t = int(round(t))
    return f"{t // 60}:{t % 60:02d}"


@app.route("/api/elevenlabs/fix/apply", methods=["POST"])
def elevenlabs_fix_apply():
    """Put the take in the MP3 (the old MP3 is kept for Undo) and give the
    Explainer projects made from it the new narration."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    tid = (data.get("take") or "").strip()
    try:
        mp3 = _eleven_fix_mp3(title, data.get("file"))
    except (ValueError, FileNotFoundError) as e:
        return jsonify({"success": False, "error": str(e)}), 400
    folder = _eleven_fix_dir(mp3)
    take, meta_f = folder / f"take_{tid}.mp3", folder / f"take_{tid}.json"
    if not _ELEVEN_FIX_TAKE_RE.match(tid) or not take.is_file() or not meta_f.is_file():
        return jsonify({"success": False, "error": "That take is gone; make it again."}), 404
    meta = json.loads(meta_f.read_text(encoding="utf-8"))
    st = mp3.stat()
    if st.st_size != meta.get("mp3_size") or abs(st.st_mtime - float(meta.get("mp3_mtime") or 0)) > 1:
        return jsonify({"success": False, "error": "The MP3 changed after this take was made; make it again."}), 409
    busy = _eleven_fix_guard(title, mp3)
    if busy:
        return jsonify({"success": False, "error": busy}), 409
    if not _eleven_fix_begin(mp3):
        return jsonify({"success": False, "error": "This voiceover is busy with another fix."}), 409
    import shutil
    try:
        history = _eleven_fix_history(mp3)
        n = (history[-1]["n"] if history else 0) + 1
        backup = folder / f"before_fix_{n:02d}.mp3"
        shutil.copy2(mp3, backup)
        take.replace(mp3)
        for f in folder.glob(f"take_{tid}*"):
            f.unlink(missing_ok=True)
        history.append({"n": n, "first": meta["first"], "last": meta["last"], "text": meta["text"][:400],
                        "start": meta["cuts"]["a"], "end": meta["cuts"]["b"], "ratio": meta.get("ratio"),
                        "backup": backup.name, "when": datetime.now().isoformat(timespec="seconds")})
        _eleven_fix_save_history(mp3, history)
        updated, clips = _eleven_fix_refresh(title, mp3, meta["cuts"])
        logger.info(f"✅ Voiceover fix {n} saved in {mp3.name} ({_fmt_mmss(meta['cuts']['a'])}-"
                    f"{_fmt_mmss(meta['cuts']['b'])}); previous MP3 kept as {backup.name}"
                    + (f"; Explainer narration updated ({', '.join(updated)})" if updated else ""))
        return jsonify({"success": True, "n": n, "history": history, "explainers": updated, "clips": clips})
    except Exception as e:
        logger.error(f"❌ Voiceover fix could not be saved: {e}")
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        _eleven_fix_end(mp3)


@app.route("/api/elevenlabs/fix/undo", methods=["POST"])
def elevenlabs_fix_undo():
    """Put back the MP3 from before the last fix."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    try:
        mp3 = _eleven_fix_mp3(title, data.get("file"))
    except (ValueError, FileNotFoundError) as e:
        return jsonify({"success": False, "error": str(e)}), 400
    history = _eleven_fix_history(mp3)
    if not history:
        return jsonify({"success": False, "error": "This voiceover has no fixes to undo."}), 400
    backup = _eleven_fix_dir(mp3) / Path(history[-1]["backup"]).name
    if not backup.is_file():
        return jsonify({"success": False, "error": f"{backup.name} is missing, so the last fix can't be undone."}), 404
    busy = _eleven_fix_guard(title, mp3)
    if busy:
        return jsonify({"success": False, "error": busy}), 409
    if not _eleven_fix_begin(mp3):
        return jsonify({"success": False, "error": "This voiceover is busy with another fix."}), 409
    try:
        last = history.pop()
        backup.replace(mp3)
        for f in _eleven_fix_dir(mp3).glob("take_*"):
            f.unlink(missing_ok=True)
        _eleven_fix_save_history(mp3, history)
        # Undoing a clean-up keeps every word's time, so no presenter clip is off.
        cuts = None if last.get("kind") == "revoice" else {"a": last["start"], "b": last["end"]}
        updated, clips = _eleven_fix_refresh(title, mp3, cuts)
        logger.info(f"↩️ Voiceover fix {last['n']} undone in {mp3.name}"
                    + (f"; Explainer narration updated ({', '.join(updated)})" if updated else ""))
        return jsonify({"success": True, "undone": last["n"], "history": history, "explainers": updated,
                        "clips": clips})
    except Exception as e:
        logger.error(f"❌ Voiceover fix undo failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        _eleven_fix_end(mp3)


@app.route("/api/elevenlabs/fix/audio", methods=["GET"])
def elevenlabs_fix_audio():
    """The voiceover MP3 itself, or a take's before/after preview."""
    title = (request.args.get("title") or "").strip()
    try:
        mp3 = _eleven_fix_mp3(title, request.args.get("file"))
    except (ValueError, FileNotFoundError) as e:
        return jsonify({"success": False, "error": str(e)}), 404
    tid, part = request.args.get("take") or "", request.args.get("part") or ""
    if not tid:
        path = mp3
    elif _ELEVEN_FIX_TAKE_RE.match(tid) and part in ("before", "after"):
        path = _eleven_fix_dir(mp3) / f"take_{tid}_{part}.mp3"
    else:
        return jsonify({"success": False, "error": "Audio not found."}), 404
    if not path.is_file():
        return jsonify({"success": False, "error": "Audio not found."}), 404
    resp = send_file(path, mimetype="audio/mpeg", conditional=True)
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ---- Clean up the sound: re-voice with the ElevenLabs Voice Changer ----
# Eleven v4 stresses the right words, but with a professional voice clone it
# hangs on after each phrase like a small room (measured ~7 dB more at 120 ms
# than Multilingual v2, at any Clone Strength). Filters only shorten that tail
# in the pauses; the echo under the words stays. The Voice Changer (speech to
# speech, a Multilingual v2 model) reads the v4 MP3 again in the same voice:
# it keeps the timing, stress and delivery (every word within 10 ms) and has
# the older model's clean sound. A request takes up to 5 minutes, so the MP3
# is cut at its quietest places into pieces under that. Each piece must come
# back the same length (it is then padded or trimmed to the sample); the
# pieces are joined with the volume evened out, and the MP3 is replaced in
# place with the v4 reading kept for Undo (as a fix). So the Explainer's word
# timings, slides and presenter clips stay as they are. Billed per minute of
# audio (545 credits for 45 s, measured).
ELEVEN_REVOICE_MODEL = "eleven_multilingual_sts_v2"
ELEVEN_REVOICE_FOR_MODELS = {"eleven_v4"}   # offered (on by default) after these models
ELEVEN_REVOICE_CREDITS_PER_MIN = 730
_ELEVEN_REVOICE_PIECE = 280.0       # seconds a request at most (the limit is 300)
_ELEVEN_REVOICE_SEARCH = 60.0       # a cut is looked for this far back from a piece's longest end
_ELEVEN_REVOICE_QUIET = 0.4         # seconds: the quietest stretch this long sets what counts as a pause
_ELEVEN_REVOICE_DRIFT = 0.25        # seconds a piece may come back longer or shorter (then fitted)
_ELEVEN_REVOICE_SEED = 12345        # the same reading for the same piece
_ELEVEN_REVOICE_SR = 44100
_ELEVEN_STS_SETTING_KEYS = ("stability", "similarity_boost", "style", "use_speaker_boost")


def _eleven_levels(src: Path) -> list:
    """RMS level (dB) of every 10 ms of an audio file (-120 for silence)."""
    import math
    import subprocess
    r = subprocess.run(["ffmpeg", "-nostats", "-hide_banner", "-i", str(src), "-af",
                        "aresample=44100,asetnsamples=n=441:p=0,astats=metadata=1:reset=1,"
                        "ametadata=print:key=lavfi.astats.Overall.RMS_level", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg: {r.stderr.strip()[-300:]}")
    out = []
    for v in re.findall(r"RMS_level=(\S+)", r.stderr):
        try:
            x = float(v)
        except ValueError:
            x = -120.0
        out.append(max(-120.0, x) if math.isfinite(x) else -120.0)
    return out


def _eleven_revoice_cuts(levels: list, seconds: float, piece: float = _ELEVEN_REVOICE_PIECE) -> list:
    """Where to cut a voiceover so no piece is longer than `piece` seconds.
    Each cut goes in the middle of the longest pause within the last
    _ELEVEN_REVOICE_SEARCH s before the piece's longest end (the latest on a
    tie): a pause is 10 ms steps within 10 dB of the quietest
    _ELEVEN_REVOICE_QUIET s there. `levels`: dB every 10 ms."""
    step = 0.01
    win = max(1, int(round(_ELEVEN_REVOICE_QUIET / step)))
    pre = [0.0]
    for v in levels:
        pre.append(pre[-1] + v)
    cuts, start = [], 0.0
    while seconds - start > piece:
        hi = start + piece
        lo = max(start + piece / 2, hi - _ELEVEN_REVOICE_SEARCH)
        k0, k1 = int(lo / step), min(len(levels), int(hi / step))
        cut = hi
        if k1 - k0 > win:
            thr = min((pre[k + win] - pre[k]) / win for k in range(k0, k1 - win + 1)) + 10.0
            best, run0 = None, None
            for k in range(k0, k1 + 1):
                quiet = k < k1 and levels[k] <= thr
                if quiet and run0 is None:
                    run0 = k
                elif not quiet and run0 is not None:
                    if best is None or k - run0 >= best[1] - best[0]:
                        best = (run0, k)
                    run0 = None
            if best:
                cut = (best[0] + best[1]) / 2 * step
        cut = round(min(hi, max(start + 1.0, cut)), 3)
        cuts.append(cut)
        start = cut
    return cuts


def _eleven_sts_settings(key: str, voice_id: str, similarity: Optional[float]) -> dict:
    """The voice's saved settings a Voice Changer request takes, with this similarity."""
    sim = ELEVEN_DEFAULT_SIMILARITY if similarity is None else float(similarity)
    vs = _eleven_voice_settings(key, voice_id, sim)
    return {k: vs[k] for k in _ELEVEN_STS_SETTING_KEYS if vs.get(k) is not None}


def _eleven_sts(key: str, voice_id: str, audio: Path, voice_settings: dict,
                noise: bool = False) -> "tuple[bytes, int]":
    """One Voice Changer request: `audio` read again in the voice. Returns
    (the audio: a WAV, or an MP3 where the plan has no WAV; credits charged).
    Retries busy/5xx replies; raises RuntimeError with a plain message."""
    url = f"{ELEVEN_API}/v1/voice-changer/{urllib.parse.quote(voice_id, safe='')}"
    form = {"model_id": ELEVEN_REVOICE_MODEL, "seed": str(_ELEVEN_REVOICE_SEED),
            "voice_settings": json.dumps({k: voice_settings[k] for k in _ELEVEN_STS_SETTING_KEYS
                                          if voice_settings.get(k) is not None}),
            "remove_background_noise": "true" if noise else "false"}
    formats, f, last = ("wav_44100", "mp3_44100_192"), 0, ""
    for wait in (0, 3, 8, 20):
        if wait:
            time.sleep(wait)
        try:
            with open(audio, "rb") as fh:
                resp = requests.post(url, params={"output_format": formats[f]}, headers={"xi-api-key": key},
                                     files={"audio": (Path(audio).name, fh, "audio/wav")}, data=form,
                                     timeout=900)
        except requests.exceptions.RequestException as e:
            last = f"Could not reach ElevenLabs: {e}"
            continue
        if resp.status_code == 200 and resp.content:
            try:
                cost = int(resp.headers.get("character-cost") or 0)
            except (TypeError, ValueError):
                cost = 0
            return resp.content, cost
        last = _eleven_error(resp)
        if f == 0 and resp.status_code in (400, 403, 422) and re.search(r"format|tier|plan|subscription", last, re.I):
            f = 1                     # WAV output needs the Pro plan: MP3 instead
            continue
        if resp.status_code not in (429, 500, 502, 503, 504):
            break
    raise RuntimeError(_redact_secret(last, key))


def _eleven_fit_wav(raw: Path, out: Path, n: int) -> None:
    """`raw` as a mono 16-bit WAV of exactly n samples (silence added or the end trimmed)."""
    import subprocess
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af",
                        f"aresample={_ELEVEN_REVOICE_SR},apad=whole_len={n},atrim=end_sample={n}",
                        "-ac", "1", "-ar", str(_ELEVEN_REVOICE_SR), "-c:a", "pcm_s16le", "-bitexact", str(out)],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg: {r.stderr.strip()[-300:]}")


def _eleven_revoice_file(src: Path, out: Path, key: str, voice_id: str, similarity: Optional[float] = None,
                         noise: bool = False, progress: Optional[Callable] = None) -> dict:
    """`src` (an Eleven v4 MP3) read again by the Voice Changer into `out`: an
    MP3 of the same length to the sample, volume evened out. Returns
    {pieces, credits, seconds, noise, drift_ms, level}."""
    import subprocess
    import tempfile
    import wave
    vs = _eleven_sts_settings(key, voice_id, similarity)
    sr = _ELEVEN_REVOICE_SR
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        wav = tdp / "source.wav"
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", str(sr),
                            "-c:a", "pcm_s16le", "-bitexact", str(wav)], capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise RuntimeError(f"Could not read {src.name}: {r.stderr.strip()[-300:]}")
        with wave.open(str(wav), "rb") as w:
            total = w.getnframes()
        seconds = total / sr
        bounds = [0] + [int(round(c * sr)) for c in _eleven_revoice_cuts(_eleven_levels(wav), seconds)] + [total]
        n = len(bounds) - 1
        names, credits, drift = [], 0, 0.0
        with wave.open(str(wav), "rb") as w:
            for k in range(n):
                a, b = bounds[k], bounds[k + 1]
                if progress:
                    progress(k, n)
                piece = tdp / f"in_{k:02d}.wav"
                w.setpos(a)
                with wave.open(str(piece), "wb") as o:
                    o.setnchannels(1)
                    o.setsampwidth(2)
                    o.setframerate(sr)
                    o.writeframes(w.readframes(b - a))
                audio, cost = _eleven_sts(key, voice_id, piece, vs, noise)
                raw = tdp / (f"raw_{k:02d}.wav" if audio[:4] == b"RIFF" else f"raw_{k:02d}.mp3")
                raw.write_bytes(audio)
                d = _audio_seconds(raw) - (b - a) / sr
                if abs(d) > _ELEVEN_REVOICE_DRIFT:
                    raise RuntimeError(f"The Voice Changer gave part {k + 1} of {n} back {abs(d):.2f} s "
                                       f"{'longer' if d > 0 else 'shorter'}, so the words would move. "
                                       "The voiceover was not changed.")
                drift = max(drift, abs(d))
                _eleven_fit_wav(raw, tdp / f"piece_{k:02d}.wav", b - a)
                names.append(f"piece_{k:02d}.wav")
                credits += cost
                logger.info(f"🧼 Voice Changer part {k + 1}/{n}: {(b - a) / sr:.1f} s, {cost:,} credits, "
                            f"came back {d * 1000:+.0f} ms")
        level = _eleven_level(td, names, Path(out))
    got = _audio_seconds(Path(out))
    if abs(got - seconds) > 0.06:
        Path(out).unlink(missing_ok=True)
        raise RuntimeError(f"The cleaned-up MP3 is {got:.2f} s long, not {seconds:.2f} s. "
                           "The voiceover was not changed.")
    return {"pieces": n, "credits": credits, "seconds": round(seconds, 3), "noise": bool(noise),
            "drift_ms": round(drift * 1000), "level": level}


def _eleven_revoice_bytes(audio: bytes, key: str, voice_id: str, similarity: Optional[float],
                          noise: bool = False) -> bytes:
    """A short reading (a fix's take, MP3 bytes) through the Voice Changer: WAV (or MP3) bytes."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        src, wav = Path(td) / "take_v4.mp3", Path(td) / "take_v4.wav"
        src.write_bytes(audio)
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ac", "1",
                            "-ar", str(_ELEVEN_REVOICE_SR), "-c:a", "pcm_s16le", "-bitexact", str(wav)],
                           capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg: {r.stderr.strip()[-300:]}")
        out, _cost = _eleven_sts(key, voice_id, wav, _eleven_sts_settings(key, voice_id, similarity), noise)
        return out


def _eleven_revoice_entry(mp3: Path) -> Optional[dict]:
    """The clean-up this MP3 has had (its fix history entry), or None."""
    return next((h for h in _eleven_fix_history(mp3) if h.get("kind") == "revoice"), None)


def _eleven_revoice_in_place(title: Optional[str], mp3: Path, key: str, voice_id: str,
                             similarity: Optional[float], noise: bool = False,
                             progress: Optional[Callable] = None, wait: Optional[Callable] = None) -> dict:
    """Clean up the sound of `mp3` in place. The MP3 before is kept as a fix
    backup (Undo); with a title, the Explainer projects made from it get the
    new narration. `wait` runs just before the MP3 is replaced. Returns what
    _eleven_revoice_file did plus n, history and the projects updated."""
    import shutil
    folder = _eleven_fix_dir(mp3)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "revoice.part.mp3"
    try:
        info = _eleven_revoice_file(mp3, tmp, key, voice_id, similarity, noise, progress)
        if wait:
            wait()
        history = _eleven_fix_history(mp3)
        n = (history[-1]["n"] if history else 0) + 1
        backup = folder / f"before_fix_{n:02d}.mp3"
        shutil.copy2(mp3, backup)
        tmp.replace(mp3)
    finally:
        tmp.unlink(missing_ok=True)
    for f in folder.glob("take_*"):     # takes were made against the old sound
        f.unlink(missing_ok=True)
    history.append({"n": n, "kind": "revoice", "first": 0, "last": -1,
                    "text": "Sound cleaned up (ElevenLabs Voice Changer"
                            + (", background noise removed)" if noise else ")"),
                    "start": 0.0, "end": round(info["seconds"], 2), "ratio": 1.0, "backup": backup.name,
                    "credits": info["credits"], "noise": bool(noise),
                    "when": datetime.now().isoformat(timespec="seconds")})
    _eleven_fix_save_history(mp3, history)
    updated = _eleven_fix_refresh(title, mp3, None)[0] if title else []
    lv = info.get("level") or {}
    logger.info(f"🧼 Sound cleaned up in {mp3.name}: {info['pieces']} part(s), {info['credits']:,} credits, "
                f"lengths within {info['drift_ms']} ms, {lv.get('after', '?')} LUFS; the reading before it is kept "
                f"as {backup.name}" + (f"; Explainer narration updated ({', '.join(updated)})" if updated else ""))
    return {**info, "n": n, "history": history, "explainers": updated}


def _eleven_revoice_job(job_id: str, title: str, mp3: Path, key: str, voice_id: str,
                        similarity: Optional[float], noise: bool) -> None:
    started = time.time()

    def wait():   # an Explainer job made from this MP3 started meanwhile: let it finish first
        t0 = time.time()
        while _eleven_fix_guard(title, mp3):
            if time.time() - t0 > 3600:
                raise RuntimeError("An Explainer job made from this voiceover is still running after an hour, "
                                   "so the voiceover was not changed. Try again when it is done.")
            _eleven_set(job_id, message="Waiting for the Explainer job made from this voiceover to finish…")
            time.sleep(5)

    try:
        r = _eleven_revoice_in_place(
            title, mp3, key, voice_id, similarity, noise, wait=wait,
            progress=lambda k, n: _eleven_set(job_id, done=k, total=n,
                                              message=f"ElevenLabs Voice Changer: part {k + 1} of {n}…"))
        _eleven_set(job_id, status="done", done=r["pieces"], total=r["pieces"], path=str(mp3),
                    elapsed=round(time.time() - started), n=r["n"], history=r["history"],
                    explainers=r["explainers"], credits=r["credits"], pieces=r["pieces"],
                    message=f"Cleaned up {mp3.name}")
    except Exception as e:
        err = _redact_secret(str(e), key)
        logger.error(f"❌ Voiceover sound clean-up failed after {time.time() - started:.0f}s: {err}")
        _eleven_set(job_id, status="error", error=err, elapsed=round(time.time() - started))
    finally:
        _eleven_fix_end(mp3)


@app.route("/api/elevenlabs/revoice", methods=["POST"])
def elevenlabs_revoice_start():
    """Clean up the sound of a saved voiceover with the Voice Changer, in
    place (the MP3 before it is kept for Undo). Returns job_id; poll
    /api/elevenlabs/tts/<job_id>."""
    import math
    key = _eleven_key()
    if not key:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your ElevenLabs API key in 🔑 API Keys first."}), 400
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    try:
        mp3 = _eleven_fix_mp3(title, data.get("file"))
    except (ValueError, FileNotFoundError) as e:
        return jsonify({"success": False, "error": str(e)}), 400
    if _eleven_revoice_entry(mp3):
        return jsonify({"success": False, "error": "This voiceover's sound is already cleaned up. "
                                                   "Undo puts the reading from before it back."}), 400
    voice = {}
    side = mp3.with_name(mp3.stem + ".voice.json")
    try:
        voice = json.loads(side.read_text(encoding="utf-8")) if side.is_file() else {}
    except (OSError, ValueError):
        voice = {}
    voice_id = str(voice.get("voice_id") or data.get("voice_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", voice_id):
        return jsonify({"success": False, "error": "Pick the voice it was read with first."}), 400
    sim = voice.get("similarity", data.get("similarity"))
    try:
        similarity = None if sim is None else max(0.0, min(1.0, float(sim)))
    except (TypeError, ValueError):
        similarity = None
    noise = data.get("noise") in (True, "true", 1, "1")
    busy = _eleven_fix_guard(title, mp3)
    if busy:
        return jsonify({"success": False, "error": busy}), 409
    if not _eleven_fix_begin(mp3):
        return jsonify({"success": False, "error": "This voiceover is busy with another fix."}), 409
    try:
        seconds = _audio_seconds(mp3)
        job_id = uuid.uuid4().hex
        with _ELEVEN_LOCK:
            for old in sorted(_ELEVEN_JOBS, key=lambda j: _ELEVEN_JOBS[j].get("created", 0))[:-20]:
                _ELEVEN_JOBS.pop(old, None)
        _eleven_set(job_id, status="running", created=time.time(), kind="revoice", done=0,
                    total=max(1, math.ceil(seconds / _ELEVEN_REVOICE_PIECE)), message="Starting…")
        logger.info(f"🧼 Cleaning up the sound of {mp3.name} ({_fmt_mmss(seconds)}) with the ElevenLabs "
                    f"Voice Changer" + (", background noise removed" if noise else ""))
        _threading.Thread(target=_eleven_revoice_job, daemon=True,
                          args=(job_id, title, mp3, key, voice_id, similarity, noise)).start()
    except Exception as e:
        _eleven_fix_end(mp3)
        return jsonify({"success": False, "error": str(e)}), 500
    return jsonify({"success": True, "job_id": job_id, "seconds": round(seconds, 2),
                    "credits_estimate": int(round(seconds / 60 * ELEVEN_REVOICE_CREDITS_PER_MIN))})


# ---- HeyGen presenter clips from the ElevenLabs voiceover (audio-to-video) ----
# The Explainer makes presenter clips only for the stretches of narration
# where its storyboard shows the presenter: each stretch of the MP3 is cut
# out, uploaded as a HeyGen asset and drives the avatar of one of your
# templates (POST /v3/videos with audio_asset_id). The template supplies the
# avatar look, engine, background, and aspect ratio from its composition.
# The clips go in the script's heygen/ folder, not aRoll/: aRoll can already
# hold chapter clips (the output folder can be shared by scripts), and
# Create DaVinci Project would put both on the timeline. HeyGen renders at
# 25 fps, as long as the audio.
HEYGEN_AUDIO_MAX_BYTES = 32 * 1024 * 1024     # audio-to-video upload limit, per video
HEYGEN_RESOLUTIONS = ("1080p", "720p")
HEYGEN_FPS = 25
_HG_AUDIO_POLL_SECONDS = 20
_HG_AUDIO_MAX_WAIT = 4 * 3600


def _heygen_key() -> str:
    return _saved_or_env_key("heygen_api_key", "HEYGEN_API_KEY")


def _heygen_error(resp) -> str:
    """Plain HeyGen error text from a response (v3 {error:{message}} or older shapes)."""
    try:
        body = resp.json() or {}
    except Exception:
        return f"HeyGen error {resp.status_code}: {(resp.text or '')[:300]}"
    err = body.get("error")
    msg = (err.get("message") if isinstance(err, dict) else err) or body.get("message") or ""
    if resp.status_code == 401:
        return f"HeyGen rejected the API key (401). {msg}".strip()
    return f"HeyGen error {resp.status_code}: {msg or 'no details'}"


def _voiceover_dir(title: str) -> Path:
    return _get_run_output_dir(title, create=False) / "voiceover"


def _voiceover_files(title: str) -> list:
    """This script's ElevenLabs MP3s, newest first."""
    folder = _voiceover_dir(title)
    if not folder.is_dir():
        return []
    files = sorted((p for p in folder.glob("*.mp3") if p.is_file()),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"name": p.name, "size": p.stat().st_size,
             "seconds": round(_audio_seconds(p), 2),
             "modified": int(p.stat().st_mtime)} for p in files]


def _audio_seconds(path: Path) -> float:
    """The audio's length from ffprobe, or estimated at 128 kbps when ffprobe can't read it."""
    import shutil
    import subprocess
    if shutil.which("ffprobe"):
        try:
            r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                "-of", "default=nw=1:nk=1", str(path)],
                               capture_output=True, text=True, timeout=60)
            secs = float((r.stdout or "").strip() or 0)
            if secs > 0:
                return secs
        except (subprocess.SubprocessError, ValueError, OSError):
            pass
    return path.stat().st_size * 8 / 128000


_AUDIO_PAUSES_CACHE: dict = {}


def _audio_pauses(path: Path) -> list:
    """(start, end) of every silence of 0.12 s or more (ffmpeg silencedetect at
    -40 dB): pauses between sentences and the shorter gaps between words."""
    import subprocess
    st = path.stat()
    cache_key = (str(path), st.st_size, st.st_mtime)
    if cache_key in _AUDIO_PAUSES_CACHE:
        return _AUDIO_PAUSES_CACHE[cache_key]
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
                        "-af", "silencedetect=noise=-40dB:d=0.12", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=600)
    pauses, start = [], None
    for line in (r.stderr or "").splitlines():
        m = re.search(r"silence_start: (-?[\d.]+)", line)
        if m:
            start = max(0.0, float(m.group(1)))
            continue
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and start is not None:
            pauses.append((start, float(m.group(1))))
            start = None
    if len(_AUDIO_PAUSES_CACHE) > 50:
        _AUDIO_PAUSES_CACHE.clear()
    _AUDIO_PAUSES_CACHE[cache_key] = pauses
    return pauses


def _heygen_template_avatar(key: str, template_id: str) -> dict:
    """The avatar a template shows: look id, engine, background, aspect ratio,
    plus the look's name and preview. Raises RuntimeError if there is none."""
    resp = requests.get(f"{HEYGEN_API_BASE}/v3/templates/{template_id}",
                        headers=_heygen_headers(key), timeout=20)
    if resp.status_code != 200:
        raise RuntimeError(_redact_secret(_heygen_error(resp), key))
    tpl = (resp.json() or {}).get("data") or {}
    scenes = ((tpl.get("composition") or {}).get("scenes")) or []
    avatar, background = None, None
    for scene in scenes:
        for el in scene.get("elements") or []:
            if el.get("type") == "avatar" and el.get("avatar_id"):
                avatar = el
                background = scene.get("background")
                break
        if avatar:
            break
    if not avatar:
        raise RuntimeError(f"The template “{tpl.get('name') or template_id}” has no avatar in its scenes.")
    bg = None
    if isinstance(background, dict):
        if background.get("type") == "color" and background.get("color"):
            bg = {"type": "color", "value": background["color"]}
        elif background.get("type") == "image" and (background.get("url") or background.get("asset_id")):
            bg = ({"type": "image", "url": background["url"]} if background.get("url")
                  else {"type": "image", "asset_id": background["asset_id"]})
    look = {}
    try:
        lr = requests.get(f"{HEYGEN_API_BASE}/v3/avatars/looks/{avatar['avatar_id']}",
                          headers=_heygen_headers(key), timeout=20)
        if lr.status_code == 200:
            look = (lr.json() or {}).get("data") or {}
    except Exception:
        pass
    engines = look.get("supported_api_engines") or []
    engine = avatar.get("engine") or ""
    if engines and engine not in engines:
        engine = ""                     # let HeyGen pick its default (Avatar IV)
    return {"template_id": template_id, "template_name": tpl.get("name") or "",
            "aspect_ratio": tpl.get("aspect_ratio") or "16:9",
            "avatar_id": avatar["avatar_id"], "avatar_name": look.get("name") or avatar["avatar_id"],
            "avatar_type": look.get("avatar_type") or "", "preview_image_url": look.get("preview_image_url") or "",
            "engine": engine, "background": bg}


def _hg_upload_audio(key: str, path: Path) -> str:
    """Upload an MP3 as a HeyGen asset; returns the asset id."""
    with open(path, "rb") as fh:
        up = requests.post(f"{HEYGEN_API_BASE}/v3/assets", headers=_heygen_headers(key),
                           files={"file": (path.name, fh, "audio/mpeg")}, timeout=600)
    if up.status_code != 200:
        raise RuntimeError(_heygen_error(up))
    asset = (up.json() or {}).get("data") or {}
    asset_id = asset.get("asset_id") or asset.get("id")
    if not asset_id:
        raise RuntimeError("HeyGen accepted the upload but returned no asset id.")
    logger.info(f"🎬 HeyGen audio uploaded: {path.name} → asset {asset_id}")
    return asset_id


_HG_MANIFEST = "heygen_videos.json"
_HG_MANIFEST_LOCK = _threading.Lock()


def _hg_manifest(folder: Path) -> dict:
    """{HeyGen video id: {file, title, saved}} for videos downloaded into this folder."""
    try:
        return json.loads((folder / _HG_MANIFEST).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _hg_manifest_add(folder: Path, video_id: str, path: Path, title: str = "") -> None:
    with _HG_MANIFEST_LOCK:
        m = _hg_manifest(folder)
        m[video_id] = {"file": path.name, "title": (title or "")[:200], "saved": int(time.time())}
        folder.mkdir(parents=True, exist_ok=True)
        (folder / _HG_MANIFEST).write_text(json.dumps(m, indent=1), encoding="utf-8")


def _hg_download(url: str, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".part")
    with requests.get(url, stream=True, timeout=120) as dl:
        dl.raise_for_status()
        with open(tmp, "wb") as f:
            for block in dl.iter_content(chunk_size=1 << 20):
                f.write(block)
    tmp.replace(out_path)


def _cut_audio(path: Path, start: float, end: float, out: Path) -> None:
    """[start, end) of the MP3 into out (frames copied, not re-encoded; a cut
    lands within an MP3 frame, ~26 ms, and the clip is placed by its audio)."""
    import subprocess
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-ss", f"{start:.3f}",
                        "-to", f"{end:.3f}", "-c", "copy", str(out)], capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or not out.is_file() or not out.stat().st_size:
        raise RuntimeError(f"ffmpeg could not cut {out.name}: {(r.stderr or '').strip()[:200]}")


def _hg_render_clips(key: str, avatar: dict, resolution: str, clips: list, status: Callable, cancel) -> None:
    """Have the template's avatar speak each clip's MP3: every MP3 is
    uploaded before any render starts (a failed upload costs no credits),
    the renders run side by side and each finished video is downloaded to
    its "video" path. clips: [{audio, video, title, label}]; each ends with
    status "done" or "failed" (+ error) and its HeyGen video_id. A render
    HeyGen holds back (too many at once) starts again on the next round.
    Cancelling stops the waiting; renders already started finish in your
    HeyGen account."""
    started, n = time.time(), len(clips)
    for c in clips:
        c.update(status="queued", heygen_status="", video_id="", error="")
    assets = []
    for i, c in enumerate(clips, 1):
        if cancel.is_set():
            raise _xv.Cancelled()
        status("heygen", f"Uploading clip {i} of {n} to HeyGen…", 0.02 + 0.08 * (i - 1) / n)
        assets.append(_hg_upload_audio(key, c["audio"]))

    def start_render(c, asset_id):
        body = {"type": "avatar", "avatar_id": avatar["avatar_id"], "audio_asset_id": asset_id,
                "title": c["title"][:200], "aspect_ratio": avatar["aspect_ratio"], "resolution": resolution}
        if avatar.get("engine"):
            body["engine"] = {"type": avatar["engine"]}
        if avatar.get("background"):
            body["background"] = avatar["background"]
        try:
            cr = requests.post(f"{HEYGEN_API_BASE}/v3/videos",
                               headers={**_heygen_headers(key), "Content-Type": "application/json"},
                               json=body, timeout=60)
        except requests.exceptions.RequestException:
            return                                     # try again next round
        if cr.status_code in (200, 201):
            data = (cr.json() or {}).get("data") or {}
            video_id = data.get("video_id") or data.get("id")
            if not video_id:
                c.update(status="failed", error="HeyGen did not return a video id.")
                return
            logger.info(f"🎬 HeyGen {c['label']} started: video {video_id}, avatar {avatar['avatar_name']!r}, "
                        f"{avatar.get('engine') or 'default engine'}, {resolution}")
            c.update(status="rendering", heygen_status="waiting", video_id=video_id)
            return
        err = _redact_secret(_heygen_error(cr), key)
        if cr.status_code in (429, 500, 502, 503, 504) or "concurren" in err.lower():
            if not c.get("held"):
                logger.info(f"⏳ HeyGen held back {c['label']} ({err}); starting it when a render slot frees up")
            c["held"] = True
            return
        c.update(status="failed", error=err)

    def poll(c):
        try:
            sr = requests.get(f"{HEYGEN_API_BASE}/v3/videos/{c['video_id']}", headers=_heygen_headers(key), timeout=30)
        except requests.exceptions.RequestException:
            return                                     # keep polling through a blip
        if sr.status_code != 200:
            if sr.status_code not in (429, 500, 502, 503, 504):
                c.update(status="failed", error=_redact_secret(_heygen_error(sr), key))
            return
        d = (sr.json() or {}).get("data") or {}
        st = (d.get("status") or "").lower()
        if st != c["heygen_status"]:
            logger.info(f"🎬 HeyGen {c['label']} ({c['video_id']}): {st or 'unknown'} "
                        f"({int((time.time() - started) / 60)} min)")
        c["heygen_status"] = st
        if st == "failed":
            c.update(status="failed", error="HeyGen could not render it: "
                     f"{d.get('failure_message') or d.get('failure_code') or 'no reason given'}")
        elif st == "completed":
            if not d.get("video_url"):
                c.update(status="failed", error="HeyGen finished it but returned no download link.")
                return
            try:
                _hg_download(d["video_url"], c["video"])
                _hg_manifest_add(c["video"].parent, c["video_id"], c["video"], c["title"])
            except Exception as e:
                c.update(status="failed", error=f"Download failed: {e}. The video ({c['video_id']}) is in your "
                         "HeyGen account.")
                return
            logger.info(f"✅ HeyGen {c['label']} saved: {c['video']} ({c['video'].stat().st_size / 1048576:.0f} MB)")
            c["status"] = "done"

    while True:
        for c, asset_id in zip(clips, assets):
            if c["status"] == "queued":
                start_render(c, asset_id)
        if all(c["status"] in ("done", "failed") for c in clips):
            break
        if cancel.is_set():
            raise _xv.Cancelled()
        if time.time() - started > _HG_AUDIO_MAX_WAIT:
            for c in clips:
                if c["status"] not in ("done", "failed"):
                    c.update(status="failed", error=f"HeyGen was still rendering after {_HG_AUDIO_MAX_WAIT // 3600} "
                             "hours." + (f" The video ({c['video_id']}) will be in your HeyGen account when it "
                                         "finishes." if c["video_id"] else ""))
            break
        saved = sum(c["status"] == "done" for c in clips)
        status("heygen", f"HeyGen is rendering {n} clip(s) ({saved} saved, {int((time.time() - started) / 60)} min)…",
               0.1 + 0.6 * saved / n)
        time.sleep(_HG_AUDIO_POLL_SECONDS)
        for c in clips:
            if c["status"] == "rendering":
                poll(c)
    logger.info(f"🎬 HeyGen: {sum(c['status'] == 'done' for c in clips)} of {n} clip(s) saved "
                f"({(time.time() - started) / 60:.0f} min)")


@app.route("/api/heygen/template-avatar/<template_id>", methods=["GET"])
def heygen_template_avatar(template_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", template_id or ""):
        return jsonify({"success": False, "error": "Invalid template id."}), 400
    key = _heygen_key()
    if not key:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your HeyGen API key in 🔑 API Keys first."}), 400
    try:
        return jsonify({"success": True, **_heygen_template_avatar(key, template_id)})
    except Exception as e:
        return jsonify({"success": False, "error": _redact_secret(str(e), key)}), 502


# ---- Explainer video: Claude Opus 5.5 builds slides + scenes on the narration ----
# explainer_video.py holds the pipeline (timing, Claude calls, compiler,
# renderer). A project lives in the script's output folder under
# explainer/<id>/; logos come from the folder's images/ (the user's logo
# files). The routes find a project from the script title and its id.
import explainer_video as _xv
import explainer_shorts as _xs

_XV_STATUSES = {"confirmed", "edited", "filled", "dropped"}
_XV_FILE_DIRS = ("renders", "final", "stills", "logos", "host", "working", "articles", "shorts")


def _xv_log(msg: str, level: str = "info") -> None:
    {"warning": logger.warning, "error": logger.error}.get(level, logger.info)(msg)


def _xv_images_dir(title: str) -> Path:
    return _get_run_output_dir(title, create=False) / "images"


def _xv_images(title: str) -> list:
    """Image files in the script folder's images/; ones with transparency (or
    SVG) are ticked as logos by default, flat images (often photos) are not."""
    folder = _xv_images_dir(title)
    out = []
    if not folder.is_dir():
        return out
    for p in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        if not (p.is_file() and p.suffix.lower() in _xv.LOGO_EXTS):
            continue
        try:
            info = _xv.logo_info(p)
        except Exception:
            continue
        out.append({"file": p.name, "name": _xv.logo_name_from_file(p.name), "aspect": info["aspect"],
                    "kind": "wordmark" if info["aspect"] >= 1.8 else "icon",
                    "transparent": info["transparent"], "logo": bool(info["transparent"])})
    return out


def _xv_project(title: str, pid: str):
    if not title or not _xv.PROJECT_ID_RE.match(pid or ""):
        return None
    folder = _get_run_output_dir(title, create=False) / "explainer" / pid
    if not (folder / "project.json").is_file():
        return None
    p = _xv.open_project(folder)
    return p if p.data.get("title") == title else None


def _xv_public_bookend(p, kind: str) -> dict:
    spec = _xv.resolve_bookend(p.data, kind)
    saved = ((p.data.get("bookends") or {}).get(kind) or {})
    ready = bool(spec.get("file") and Path(spec["file"]).is_file())
    url = ""
    if ready and spec.get("source") == "channel":
        url = f"/api/explainer/channel/{kind}/file"
    elif ready and spec.get("source") == "custom":
        rel = spec.get("file") or ""
        url = (f"/api/explainer/{p.id}/file?title={urllib.parse.quote(p.data.get('title') or '')}"
               f"&path={urllib.parse.quote(rel)}")
    lufs = None
    if ready and _xv.bookend_duration(spec) > 0:
        try:
            lufs = _xv.clip_loudness(spec["file"], float(spec.get("start") or 0), _xv.bookend_duration(spec))
        except Exception:
            lufs = None
    return {"source": spec.get("source") or "channel", "ready": ready, "start": spec.get("start") or 0,
            "end": spec.get("end"), "seconds": spec.get("seconds") or 0, "audio": spec.get("audio") or "clip",
            "label": spec.get("label") or ("Intro" if kind == "intro" else "End clip"),
            "after": saved.get("after") or "", "url": url,
            # Its sound is set to the narration's loudness (+ the user's adjustment).
            "volume": _xv.bookend_volume(spec), "lufs": lufs,
            "gain_db": _xv.bookend_gain_db(spec) if ready else 0.0}


def _xv_title() -> str:
    data = request.get_json(silent=True) or {}
    return (request.args.get("title") or request.form.get("title") or data.get("title") or "").strip()


def _xv_inserts_public(p) -> list:
    """The video slides for the slide list: clip, sound, talk track, length."""
    ready = {v["id"]: v for v in _xv.resolve_inserts(p)}
    clips = {c.get("id"): c for c in _xv.load_youtube(p.data)["clips"]}
    out = []
    for rec in _xv.inserts_of(p.data):
        clip, talk, r = clips.get(rec.get("clip")) or {}, rec.get("talk") or {}, ready.get(rec["id"])
        out.append({"id": rec["id"], "after": rec.get("after") or "", "clip": rec.get("clip") or "",
                    "clip_label": clip.get("label") or "", "clip_seconds": float(clip.get("seconds") or 0),
                    "has_audio": bool(clip.get("has_audio", True)), "sound": rec.get("sound") or "clip",
                    "text": talk.get("text") or "", "voice_text": talk.get("voice_text") or "",
                    "talk_seconds": float(talk.get("seconds") or 0), "talk_preview": talk.get("preview") or "",
                    "voice": talk.get("voice") or "", "dur": r["dur"] if r else 0, "ready": bool(r),
                    "kind": rec.get("kind") or "video", "made": bool(rec.get("html")),
                    # 🎙️ A scene from the clip's words beside it (and the clip's spot then).
                    "scene": bool(rec.get("scene_html") and rec.get("voice") == "clip"), "place": rec.get("place") or "",
                    # Where its clip plays: its spot, or large in the middle.
                    "pane": _xv.clip_pane(rec.get("place") if rec.get("place") in _xv.SPOT_BOXES else _xv.INSERT_PLACE,
                                          clip.get("width") or 1920, clip.get("height") or 1080),
                    # A new slide's presenter: where, and whether her clip is made from the current voice.
                    "host_layout": (rec.get("host") or {}).get("layout") or "",
                    "host_frame": (rec.get("host") or {}).get("frame") or "",
                    "host_ready": bool(_xv.insert_host_ready(p, rec)) if rec.get("kind") == "slide" else False,
                    "host_stale": bool((rec.get("host") or {}).get("file")) and not (
                        _xv.insert_host_ready(p, rec) if rec.get("kind") == "slide" else True)})
    return out


def _xv_state(p) -> dict:
    d = p.data
    try:   # the narration copy's version: the preview loads it again when it changes (a fix, a clean-up)
        audio_v = int((p.dir / "narration.m4a").stat().st_mtime)
    except OSError:
        audio_v = 0
    out = {
        "id": p.id, "dir": str(p.dir), "title": d.get("title"), "voiceover": d.get("voiceover"),
        "audio_seconds": d.get("audio_seconds"), "audio_v": audio_v, "timing": d.get("timing"),
        "loudness": d.get("loudness"),
        "text_source": d.get("text_source"), "current": d.get("current"), "approved": d.get("approved"),
        "versions": d.get("versions") or [], "usage": d.get("usage") or {}, "notes": d.get("notes") or [],
        "values": d.get("values") or {}, "logo_choices": d.get("logo_choices") or {},
        "answers": d.get("answers") or {}, "renders": d.get("renders") or [],
        "photos": {k: {x: v.get(x) for x in ("file", "name", "w", "h", "updated")}
                   for k, v in (d.get("photos") or {}).items() if isinstance(v, dict)},
        "pictures": {k: {x: v.get(x) for x in ("file", "name", "w", "h", "updated", "fit", "version", "spot")}
                     for k, v in _xv.pictures_of(d).items()},
        "slide_spots": _xv.slide_spots_of(d),
        "spot_geom": {"boxes": _xv.SPOT_BOXES, "labels": _xv.SPOT_LABELS, "floating": list(_xv.SPOT_FLOATING)},
        "inserts": _xv_inserts_public(p),
        "logos": {k: {**{x: v.get(x) for x in ("name", "kind", "aspect", "recolored", "recolor", "source", "updated")},
                      "path": f"logos/{v.get('file')}"}
                  for k, v in (d.get("logos") or {}).items()},
        "job": _xv.job_status(p.id), "chrome": bool(_xv.find_chrome()), "model": _xv.MODEL_LABEL,
        "span": d.get("span"), "host": None,
        "visual_style": _xv.visual_style_key(None, d.get("visual_style")),
        "film_look": _xv.film_look_key(None, d.get("film_look")),
        "look_test": d.get("look_test") or None,
        "look_tests": [{k: t.get(k) for k in ("id", "look", "path", "seconds", "start", "end", "version", "created")}
                       for t in _xv.look_test_list(p)],
        "transition_mode": _xv.transition_mode_key(None, d.get("transition_mode")),
        "sfx": d.get("sfx", True) is not False,
        "typing_sound": _xv_typing_public(),
        "gap_fx": _xv.normalize_gaps(d.get("gap_fx")),
        "slide_fx": {k: _xv.slide_fx_key(v) for k, v in (d.get("slide_fx") or {}).items()
                     if _xv.slide_fx_key(v) != "auto"},
        "bookends": {
            "intro": _xv_public_bookend(p, "intro"),
            "end": _xv_public_bookend(p, "end"),
        },
        "youtube": _xv.yt_public(p),
        "shorts": _xs.public_state(p),
    }
    import explainer_articles as _xa
    host = p.presenter()
    if host:
        out["host"] = {
            "source": host.get("source"), "label": host.get("label"), "focus": host.get("focus"),
            "share": host.get("share"), "created": host.get("created"),
            "planned": bool(host.get("planned")),
            "proxy": host.get("proxy") if (p.dir / (host.get("proxy") or "-")).is_file() else "",
            "still": "host/still.jpg" if (p.dir / "host" / "still.jpg").is_file() else "",
            "parts": [{"name": Path(x["file"]).name, "orig": Path(x["orig"]).name, "offset": x["offset"],
                       "seconds": x["seconds"], "w": x["w"], "h": x["h"], "score": x["score"],
                       "drift": x.get("drift"), "upscaled": x.get("upscaled"),
                       "topaz": _xv.topaz_model_of(x["file"])} for x in host["parts"]],
            "sections": host.get("sections") or [], "coverage": _xv.host_coverage(host),
            "refused": host.get("refused") or [], "notes": host.get("notes") or []}
    plan = p.plan()
    if plan:
        out["plan"] = {k: plan.get(k) for k in ("summary", "questions", "dropped", "figures", "inserts", "sections")}
        out["plan"]["slides"] = len(plan.get("slides") or [])
    if d.get("current"):
        comp = p.compile()
        out["slides"] = comp["slides"]
        # 📐 Arrange: each slide's spots (where the slide itself went on Auto too).
        out["arrange"] = comp.get("spots") or {}
        # 🎙️ Slides whose clip plays with its sound (a scene can be made from its words).
        try:
            import explainer_clipscene as _xc
            out["clip_voice"] = _xc.audio_on_slides(p)
        except Exception:
            out["clip_voice"] = {}
        out["duration"] = comp["duration"]
        out["clock"] = comp.get("clock") or {}
        out["outstanding"] = p.outstanding(comp)
        out["ph"] = comp["ph"]
        out["used_logos"] = comp["logos"]
        n = d["current"]
        out["stills"] = sorted(str(x.relative_to(p.dir)) for x in (p.dir / "stills").glob(f"sheet_v{n:03d}_*.png"))
        out["start"], out["end"] = comp["start"], comp["end"]
        out["host_windows"] = comp.get("host_windows") or []
        if _xv.sync_demo_placeholders(p, comp.get("slides") or []):
            out["youtube"] = _xv.yt_public(p)
        try:
            import explainer_brands as _xb
            _xb.ensure_brand_logos(p, [s.get("spoken") or "" for s in comp.get("slides") or []])
        except Exception:
            pass
        out["brands"] = _xv_brand_rows(p)
        if out["host"]:
            # Stretches that show the presenter with no clip yet, and the clips that would cover them.
            out["host"]["missing"] = p.missing(comp)
            out["host"]["missing_wall"] = p.missing(comp, wall=True)     # the same, on the preview's clock
            out["host"]["clip_spans"] = _xv.clip_spans(out["host"]["missing"], float(d.get("audio_seconds") or 0),
                                                       timeline=p.timeline())
        out["articles"] = _xa.public_articles(p, comp.get("slides") or [])
        out["emphasis"] = _xa.public_emphasis(p, comp.get("slides") or [], comp.get("html") or "",
                                              comp.get("clock") or {})
        try:
            import explainer_scenes3d as _s3d
            out["scenes3d"] = _s3d.summary(p)
        except Exception as e:
            out["scenes3d"] = {"total": 0, "ready": 0, "stale": [], "missing": [], "error": str(e)}
    else:
        out["articles"] = _xa.public_articles(p, [])
        out["emphasis"] = _xa.public_emphasis(p, [], "")
    out["ocr"] = _xa.ocr_status()
    return out


def _xv_avatar_still(project) -> None:
    """The saved HeyGen template's avatar picture as a planned presenter's
    still (Claude sees it while planning); skipped quietly without one."""
    key, tpl = _heygen_key(), _load_scriptcraft_settings().get("heygen_audio_template_id") or ""
    if not key or not tpl:
        return
    try:
        url = _heygen_template_avatar(key, tpl).get("preview_image_url")
        r = requests.get(url, timeout=30) if url else None
        if r is not None and r.status_code == 200 and r.content:
            from PIL import Image
            im = Image.open(BytesIO(r.content)).convert("RGB")
            im.thumbnail((960, 960))
            (project.dir / "host").mkdir(exist_ok=True)
            im.save(project.dir / "host" / "still.jpg", quality=88)
    except Exception as e:  # noqa: BLE001 - the still only helps Claude
        logger.info(f"ℹ️ No avatar picture for the planned presenter: {_redact_secret(str(e), key)}")


def _xv_presenters(title: str, lengths: list) -> list:
    """Presenter footage in the script folder as long as one of these narrations."""
    try:
        return _xv.find_host_sources(_get_run_output_dir(title, create=False), lengths)
    except Exception as e:
        logger.warning(f"⚠️ Presenter clip scan failed: {e}")
        return []


@app.route("/api/explainer/options", methods=["GET"])
def explainer_options():
    """Voiceovers, logo images and earlier explainer projects for a script."""
    title = _xv_title()
    if not title:
        return jsonify({"success": False, "error": "Open a script first."}), 400
    root = _get_run_output_dir(title, create=False)
    voiceovers = _voiceover_files(title)
    return jsonify({"success": True, "voiceovers": voiceovers, "images": _xv_images(title),
                    "images_dir": str(root / "images"), "projects": _xv.list_projects(root, title),
                    "presenters": _xv_presenters(title, [v["seconds"] for v in voiceovers]),
                    "host_shares": _xv.HOST_SHARES, "pip_devices": list(_xv.PIP_DEVICES), "heygen": bool(_heygen_key()),
                    "visual_styles": list(_xv.VISUAL_STYLES),
                    "film_looks": list(_xv.FILM_LOOKS),
                    "transition_modes": list(_xv.TRANSITION_MODES),
                    "transition_styles": list(_xv.TRANSITION_STYLES),
                    "chrome": bool(_xv.find_chrome()), "claude": bool((os.getenv("ANTHROPIC_API_KEY") or "").strip()),
                    "elevenlabs": bool(_eleven_key()), "model": _xv.MODEL_LABEL,
                    "render_workers": _xv.RENDER_WORKERS})


@app.route("/api/explainer/image", methods=["GET"])
def explainer_image():
    """A file from the script folder's images/ (for the logo picker)."""
    title, name = _xv_title(), request.args.get("file") or ""
    folder = _xv_images_dir(title)
    path = folder / Path(name).name
    if not title or Path(name).name != name or not path.is_file() or path.suffix.lower() not in _xv.LOGO_EXTS:
        return jsonify({"success": False, "error": "Image not found."}), 404
    return send_file(path, conditional=True)


@app.route("/api/explainer/images", methods=["POST"])
def explainer_upload_images():
    """Save uploaded logo files into the script folder's images/."""
    title = _xv_title()
    if not title:
        return jsonify({"success": False, "error": "Open a script first."}), 400
    folder = _get_run_output_dir(title) / "images"
    folder.mkdir(parents=True, exist_ok=True)
    saved = []
    for f in request.files.getlist("files"):
        name = re.sub(r"[^A-Za-z0-9._ -]+", "_", Path(f.filename or "").name).strip(" .")
        if not name or Path(name).suffix.lower() not in _xv.LOGO_EXTS:
            continue
        f.save(folder / name)
        saved.append(name)
    if not saved:
        return jsonify({"success": False, "error": "Choose PNG, SVG, WebP or JPEG logo files."}), 400
    logger.info(f"🖼️ Explainer: saved {len(saved)} logo file(s) to {folder}: {', '.join(saved)}")
    return jsonify({"success": True, "saved": saved, "images": _xv_images(title)})


@app.route("/api/explainer/start", methods=["POST"])
def explainer_start():
    """Create a project and run prepare → plan → build in the background."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    voiceover = (data.get("voiceover") or "").strip()
    if not title:
        return jsonify({"success": False, "error": "Open a script first."}), 400
    if not voiceover or voiceover not in {v["name"] for v in _voiceover_files(title)}:
        return jsonify({"success": False, "error": "Pick the ElevenLabs audio to build on."}), 400
    script = _xv.script_body(data.get("script") or "")
    if "Host:" not in script and len(script) < 200:
        return jsonify({"success": False, "error": "The open script has no Host: lines to build from."}), 400
    client = _get_anthropic_client(timeout=900.0)
    if client is None:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your Anthropic API key in 🔑 API Keys first."}), 400
    audio = _voiceover_dir(title) / voiceover
    sidecar = audio.with_suffix(".txt")
    if sidecar.is_file():
        spoken, source = sidecar.read_text(encoding="utf-8"), "the exact text this MP3 was read from"
    elif (data.get("text") or "").strip():
        spoken, source = data["text"].strip(), "the HeyGen script on the page"
    else:
        spoken, source = _eleven_script_text({"script": data.get("script") or ""})
    if not spoken.strip():
        return jsonify({"success": False, "error": "No spoken text found to time the narration with."}), 400
    images = {i["file"] for i in _xv_images(title)}
    logos = [{"file": l["file"], "name": (l.get("name") or "").strip()[:40],
              "recolor": l.get("recolor") if l.get("recolor") in ("auto", "white", "original") else "auto"}
             for l in data.get("logos") or [] if l.get("file") in images]
    test = None
    if isinstance(data.get("test"), dict):
        try:
            test = {"start": max(0.0, float(data["test"].get("start") or 0)),
                    "minutes": min(10.0, max(0.5, float(data["test"].get("minutes") or 2)))}
        except (TypeError, ValueError):
            return jsonify({"success": False, "error": "The test clip start and length must be numbers."}), 400
    presenter, planned = None, data.get("presenter") == "heygen"
    if data.get("presenter") and not planned:
        presenter = next((x for x in _xv_presenters(title, [_audio_seconds(_voiceover_dir(title) / voiceover)])
                          if x["id"] == data["presenter"]), None)
        if presenter is None:
            return jsonify({"success": False, "error": "That presenter video is no longer in the script folder."}), 400
    share = _xv.host_share_key(data.get("share"))
    visual_style = _xv.visual_style_key(data.get("visual_style"))
    transition_mode = _xv.transition_mode_key(data.get("transition_mode"))
    film_look = _xv.film_look_key(data.get("film_look"))
    pid = _xv.new_project_id()
    folder = _get_run_output_dir(title) / "explainer" / pid
    folder.mkdir(parents=True, exist_ok=True)
    project = _xv.open_project(folder)
    project.write("script.txt", script)
    project.write("spoken.txt", spoken)
    project.data.update(title=title, created=time.time(), voiceover=voiceover, text_source=source,
                        model=_xv.MODEL, status="running",
                        visual_style=visual_style, transition_mode=transition_mode,
                        film_look=film_look)
    if planned:
        project.data["host"] = _xv.planned_host(share)
    project.save()
    counts = _xv.production_counts(script)
    logger.info(f"🎞️ Explainer video for {title[:60]!r}: {voiceover}, {len(spoken.split()):,} spoken words "
                f"(from {source}), {counts['scenes']} scene briefs, {counts['verify']} VERIFY notes, "
                f"{len(logos)} logo(s)"
                + (f", test clip of {test['minutes']:g} min from {_xv.fmt_secs(test['start'])}" if test else "")
                + (f", presenter {presenter['label']!r} ({share})" if presenter else "")
                + (f", a HeyGen presenter made after the storyboard ({share})" if planned else "") + f"; {_xv.MODEL_LABEL}")

    def job(p, cancel, status):
        if planned:
            _xv_avatar_still(p)
        return _xv.run_create(p, client, audio_src=audio, spoken_text=spoken, eleven_key=_eleven_key(),
                              pauses=_audio_pauses, logos=logos, images_dir=_xv_images_dir(title),
                              cancel=cancel, status=status, log=_xv_log, test=test, presenter=presenter,
                              root=_get_run_output_dir(title, create=False), share=share,
                              visual_style=visual_style, transition_mode=transition_mode)

    _xv.start_job(project, "create", job, _xv_log)
    return jsonify({"success": True, "project": pid, "state": _xv_state(project)})


@app.route("/api/explainer/<pid>", methods=["GET"])
def explainer_state(pid):
    p = _xv_project(_xv_title(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    try:
        return jsonify({"success": True, **_xv_state(p)})
    except Exception as e:
        logger.error(f"❌ Explainer state failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/explainer/<pid>/preview", methods=["GET"])
def explainer_preview(pid):
    """The live preview page (played by the dialog over postMessage)."""
    p = _xv_project(_xv_title(), pid)
    if p is None or not p.data.get("current"):
        return Response("No slides yet.", status=404, mimetype="text/plain")
    try:
        n = int(request.args.get("v") or p.data["current"])
    except ValueError:
        n = p.data["current"]
    comp = p.compile(n)
    host = p.page_host(comp)
    if host and p.host() and host.get("proxy"):
        host = {**host, "video": (f"/api/explainer/{pid}/file?title={urllib.parse.quote(p.data.get('title') or '')}"
                                  f"&path={urllib.parse.quote(host['proxy'])}&v={int(host.get('created') or 0)}")}
    if host and comp.get("insert_hosts"):     # new slides' presenter clips, served from the project
        vids = {}
        for x in comp["insert_hosts"]:
            try:
                rel = Path(x["file"]).resolve().relative_to(p.dir.resolve()).as_posix()
            except ValueError:
                continue
            vids[x["id"]] = (f"/api/explainer/{pid}/file?title={urllib.parse.quote(p.data.get('title') or '')}"
                             f"&path={urllib.parse.quote(rel)}")
        host = {**host, "insert_videos": vids}
    visual_style = _xv.visual_style_key(None, p.data.get("visual_style"))
    film_look = _xv.project_look(p)
    quote_title = urllib.parse.quote(p.data.get("title") or "")

    def _clip_url(rel, _pid=pid, _title=quote_title, _dir=p.dir):
        # The file's time: a clip cut again (a new volume, a new trim) is fetched again.
        try:
            stamp = int((_dir / rel).stat().st_mtime)
        except OSError:
            stamp = 0
        return f"/api/explainer/{_pid}/file?title={_title}&path={urllib.parse.quote(rel)}&v={stamp}"

    origin = request.host_url.rstrip("/")
    if not origin.startswith(("http://", "https://")):
        origin = ""
    import explainer_articles as _xa
    article_layer, emphasis_layer = _xa.page_layers(p, comp)
    books = {}
    for _bk in ("intro", "end"):
        pub = _xv_public_bookend(p, _bk)
        if pub.get("url"):
            books[_bk] = pub["url"]
            books[_bk + "_audio"] = pub.get("audio") or "clip"
    page = _xv.page_html(comp, mode="preview", title=p.data.get("title") or "Explainer", host=host,
                         clips=_xv.preview_clip_payloads(p, comp, _clip_url),
                         media_origin=origin, visual={"style": visual_style},
                         film_look=film_look, words=_xv.load_words(p), photos=_xv.photo_payloads(p),
                         articles=article_layer, emphasis=emphasis_layer,
                         demos=_xv.demo_payloads(comp, _xv.load_youtube(p.data)["clips"], "preview"),
                         bookends=books, scenes3d=_xv.scenes3d_for(p, comp, film_look, n),
                         props3d=_xv.props3d_for(p, film_look))
    resp = Response(page, mimetype="text/html")
    resp.headers["Cache-Control"] = "no-store"
    return resp


_XV_SFX_CACHE: dict = {}


def _xv_typing_public() -> Optional[dict]:
    t = _xv.typing_sound()
    return {k: t[k] for k in ("mode", "name", "seconds", "made")} if t else None


@app.route("/api/explainer/sfx/typing", methods=["POST"])
def explainer_sfx_typing():
    """Your own typing sound for the channel (upload a file), or back to the
    made one (reset). A short file is one keystroke; a longer one, typing."""
    import shutil
    import tempfile
    if request.form.get("action") == "reset" or (request.get_json(silent=True) or {}).get("action") == "reset":
        _xv.remove_typing_sound()
        _XV_SFX_CACHE.pop("typing", None)
        logger.info("⌨️ Typing sound: back to the made keystrokes")
        return jsonify({"success": True, "typing_sound": None})
    up = request.files.get("file")
    if not up or not up.filename:
        return jsonify({"success": False, "error": "Choose a sound file."}), 400
    suffix = Path(up.filename).suffix.lower()
    if suffix not in (".wav", ".mp3", ".m4a", ".aac", ".aif", ".aiff", ".flac", ".ogg"):
        return jsonify({"success": False, "error": "Upload a WAV, MP3, M4A, AIFF, FLAC or OGG file."}), 400
    tmp = Path(tempfile.mkdtemp(prefix="xv-typing-")) / f"up{suffix}"
    up.save(tmp)
    try:
        t = _xv.save_typing_sound(tmp, Path(up.filename).name)
    except _xv.YoutubeError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    finally:
        shutil.rmtree(tmp.parent, ignore_errors=True)
    _XV_SFX_CACHE.pop("typing", None)
    logger.info(f"⌨️ Typing sound: {t['name']} ({t['seconds']:.2f} s, "
                + ("one keystroke, played on each letter)" if t["mode"] == "key" else "a typing recording)"))
    return jsonify({"success": True, "typing_sound": _xv_typing_public()})


@app.route("/api/explainer/sfx/<kind>.wav", methods=["GET"])
def explainer_sfx(kind):
    """A click sound (check / item) for the preview: the render mixes the same one.
    "typing": the channel's own typing sound."""
    if kind == "typing":
        t = _xv.typing_sound()
        if not t:
            return jsonify({"success": False, "error": "No typing sound uploaded."}), 404
        resp = send_file(t["file"], mimetype="audio/wav", conditional=True)
        resp.headers["Cache-Control"] = "no-store"
        return resp
    if kind not in _xv.SFX_KINDS:
        return jsonify({"success": False, "error": "Unknown sound."}), 404
    if kind not in _XV_SFX_CACHE:
        _XV_SFX_CACHE[kind] = _xv.sfx_wav_bytes(kind)
    resp = app.response_class(_XV_SFX_CACHE[kind], mimetype="audio/wav")
    resp.headers["Cache-Control"] = "max-age=86400"
    return resp


@app.route("/api/explainer/<pid>/audio", methods=["GET"])
def explainer_audio(pid):
    p = _xv_project(_xv_title(), pid)
    path = p.dir / "narration.m4a" if p else None
    if path is None or not path.is_file():
        return jsonify({"success": False, "error": "Audio not ready."}), 404
    return send_file(path, mimetype="audio/mp4", conditional=True)


def _xv_brand_rows(p) -> list:
    """The brands named in the script, each with its logo: the project file
    (an upload or the cached Simple Icons download) or, with none, the drawn
    monogram the video falls back to."""
    logos = p.data.get("logos") or {}
    rows = []
    for b in (p.data.get("brands") or []):
        row = dict(b)
        f = (logos.get(b.get("key")) or {}).get("file") or ""
        path = p.dir / "logos" / f if f else None
        if path is not None and path.is_file():
            row["path"] = "logos/" + f
            row["v"] = int(path.stat().st_mtime)
        else:
            try:
                import base64 as _b64
                import explainer_brands as _xb
                svg = _xb.monogram_svg(b.get("name") or "?", b.get("color") or "#888888")
                row["mono"] = "data:image/svg+xml;base64," + _b64.b64encode(svg.encode("utf-8")).decode("ascii")
            except Exception:
                pass
        rows.append(row)
    return rows


@app.route("/api/explainer/<pid>/file", methods=["GET"])
def explainer_file(pid):
    """A render, final deliverable or contact sheet from the project folder."""
    p = _xv_project(_xv_title(), pid)
    rel = request.args.get("path") or ""
    if p is None or not rel or rel.split("/")[0] not in _XV_FILE_DIRS:
        return jsonify({"success": False, "error": "File not found."}), 404
    path = (p.dir / rel).resolve()
    if (p.dir / rel.split("/")[0]).resolve() not in path.parents or not path.is_file():
        return jsonify({"success": False, "error": "File not found."}), 404
    return send_file(path, conditional=True, as_attachment=request.args.get("download") == "1",
                     download_name=path.name)


def _xv_youtube_download(p, url: str):
    """Start a yt-dlp download (a YouTube video, or the video in an X post)
    into the project's working/media folder."""
    problem = _xv.youtube_url_problem(url)
    if problem:
        return jsonify({"success": False, "error": problem}), 400
    try:
        _xv.require_ffmpeg()
        _xv.ytdlp_base_cmd()
    except _xv.YoutubeError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    rec, created = _xv.yt_begin_video(p, url)
    if not created:
        return jsonify({"success": True, **_xv_state(p)})
    vid = rec["id"]
    where = {"x": "X", "web": "Web page"}.get(_xv.video_source(rec["url"]), "YouTube")

    def work():
        try:
            last = {"p": -1.0}

            def progress(frac, msg, _last=last):
                if frac < 0.999 and frac - _last["p"] < 0.05:
                    return
                _last["p"] = frac
                _xv.yt_update_video(p, vid, progress=round(frac, 3), message=msg)

            info = _xv.yt_download(rec["url"], p.dir / rec["file"], on_progress=progress, video_id=vid)
            _xv.yt_finish_video(p, vid, info)
            _xv_log(f"⬇️ {where} video for the explainer: {info.get('title') or rec['url']}")
        except _xv.YoutubeError as e:
            _xv.yt_update_video(p, vid, status="error", error=str(e), progress=0, message="")
            _xv_log(f"⚠️ {where} download failed: {e}", "warning")
        except Exception as e:
            _xv.yt_update_video(p, vid, status="error", error="The download failed. " + str(e)[:240],
                               progress=0, message="")
            _xv_log(f"❌ {where} download failed: {e}", "error")

    threading.Thread(target=work, name=f"yt-{vid}", daemon=True).start()
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/video", methods=["POST"])
def explainer_own_video(pid):
    """Add your own recording (a demo) as a clip source, next to the
    downloaded YouTube videos: cut clips from it, or use the whole of it."""
    title = _xv_title()
    p = _xv_project(title, pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    up = request.files.get("file")
    if not up or not up.filename:
        return jsonify({"success": False, "error": "Choose a video file."}), 400
    try:
        _xv.require_ffmpeg()
        rec = _xv.add_own_video(p, up, up.filename)
    except _xv.YoutubeError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    _xv_log(f"🎬 Your video for the explainer: {rec['title']} ({_xv.fmt_secs(rec['seconds'])}, "
            f"{rec['width']}x{rec['height']})")
    return jsonify({"success": True, "video": rec["id"], **_xv_state(p)})


@app.route("/api/explainer/<pid>/photo", methods=["POST"])
def explainer_photo(pid):
    """A photo for a slide's photo spot: upload one (form: title, slide,
    index, file) or remove it (JSON: title, slide, index, remove: true)."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip() or _xv_title()
    p = _xv_project(title, pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    slide = (data.get("slide") or request.form.get("slide") or "").strip()
    index = data.get("index", request.form.get("index", 0))
    try:
        if data.get("remove"):
            _xv.remove_photo(p, slide, index)
            _xv_log(f"🖼️ Photo removed from slide {slide}")
        else:
            up = request.files.get("file")
            if not up or not up.filename:
                return jsonify({"success": False, "error": "Choose a photo."}), 400
            rec = _xv.save_photo(p, slide, index, up, up.filename)
            _xv_log(f"🖼️ Photo for slide {slide}: {rec['name']} ({rec['w']}x{rec['h']})")
    except _xv.PhotoError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/picture", methods=["POST"])
def explainer_picture(pid):
    """A picture on any slide (a screenshot of a post, a chart, a photo).
    Upload (form: title, slide, file) saves it and asks Claude to lay the
    slide out around it (one call); JSON {action: "fit"} asks again;
    {action: "remove"} takes it off (the slide keeps its layout)."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or request.form.get("title") or "").strip() or _xv_title()
    p = _xv_project(title, pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    slide = (data.get("slide") or request.form.get("slide") or "").strip()
    action = (data.get("action") or ("upload" if request.files.get("file") else "")).strip()
    known = {m["id"] for m in p.compile().get("slides") or []}
    if slide not in known:
        return jsonify({"success": False, "error": "That slide is not in this version."}), 400
    if action == "remove":
        _xv.remove_picture(p, slide)
        _xv_log(f"🖼️ Picture removed from slide {slide}")
        return jsonify({"success": True, **_xv_state(p)})
    spot = str(data.get("spot") or request.form.get("spot") or "").strip()
    if spot and spot not in _xv.SPOT_BOXES:
        return jsonify({"success": False, "error": "Unknown spot."}), 400
    if action == "spot":
        # 📐 Arrange: the picture in a spot of its own (no Claude call), or back in the slide ("").
        try:
            _xv.set_picture_spot(p, slide, spot)
        except _xv.PhotoError as e:
            return jsonify({"success": False, "error": str(e)}), 400
        _xv_log(f"🖼️ Picture on slide {slide}: {_xv.SPOT_LABELS.get(spot, 'in the slide')}")
        return jsonify({"success": True, **_xv_state(p)})
    if action == "upload":
        up = request.files.get("file")
        if not up or not up.filename:
            return jsonify({"success": False, "error": "Choose a picture."}), 400
        try:
            rec = _xv.save_picture(p, slide, up, up.filename)
            if spot:
                _xv.set_picture_spot(p, slide, spot)
        except _xv.PhotoError as e:
            return jsonify({"success": False, "error": str(e)}), 400
        _xv_log(f"🖼️ Picture for slide {slide}: {rec['name']} ({rec['w']}x{rec['h']})"
                + (f", {_xv.SPOT_LABELS[spot].lower()}" if spot else ""))
        if spot:     # in a spot of its own: shown whole, nothing for Claude to lay out
            return jsonify({"success": True, **_xv_state(p)})
    elif action != "fit":
        return jsonify({"success": False, "error": "Unknown picture action."}), 400
    if slide not in _xv.pictures_of(p.data):
        return jsonify({"success": False, "error": "Add a picture to that slide first."}), 400
    client = _get_anthropic_client(timeout=900.0)
    if client is None:
        return jsonify({"success": False, "needs_key": True, **_xv_state(p),
                        "error": "The picture is saved. Add your Anthropic API key in 🔑 API Keys, then press ✨ Fit."}), 400

    def job(proj, cancel, status):
        still = None
        status("stills", "Rendering the slide for Claude to see…", 0.05)
        try:
            still = (_xv.slide_stills(proj, [slide]) or {}).get(slide)
        except Exception as e:
            _xv_log(f"⚠️ Slide still skipped: {e}", "warning")
        try:
            return _xv.fit_picture(proj, client, cancel, status, _xv_log, slide_id=slide, still=still)
        except Exception:
            _xv.set_picture_fit(proj, slide, fit="error")
            raise

    if not _xv.start_job(p, "picture", job, _xv_log):
        return jsonify({"success": False, **_xv_state(p),
                        "error": "The picture is saved. Something else is running; press ✨ Fit when it is done."}), 409
    logger.info(f"🖼️ Explainer picture fit for {p.id} {slide}")
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/insert", methods=["POST"])
def explainer_insert(pid):
    """Video slides. add {after, clip}: a slide after `after` that plays a clip
    from the Clips tab large in the middle, while the narration waits. update
    {id, clip?, sound?, text?}. remove {id}. voice {id, text}: the saved
    ElevenLabs voice reads the talk track (one ElevenLabs request, a job)."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    action = (data.get("action") or "").strip()
    iid = str(data.get("id") or "").strip()
    try:
        if action == "add":
            known = {m["id"] for m in p.compile().get("slides") or [] if not m.get("insert")}
            kind = "slide" if data.get("kind") == "slide" else "video"
            rec = _xv.insert_add(p, str(data.get("after") or ""), str(data.get("clip") or ""), known=known,
                                 kind=kind, text=str(data.get("text") or ""))
            _xv_log(("📝 New slide" if kind == "slide" else "🎬 Video slide") + f" added after {rec['after']}")
            return jsonify({"success": True, **_xv_state(p), "insert_id": rec["id"]})
        elif action == "host":
            # Where a new slide's presenter goes ("" for none).
            _xv.insert_set_host(p, iid, str(data.get("layout") or ""), str(data.get("frame") or ""))
        elif action == "host_make":
            # HeyGen speaks the new slide's voice with your template's avatar (HeyGen credits, a job).
            rec = next((v for v in _xv.inserts_of(p.data) if v["id"] == iid and v.get("kind") == "slide"), None)
            if rec is None:
                return jsonify({"success": False, "error": "That new slide is no longer there."}), 404
            if not (rec.get("host") or {}).get("layout"):
                return jsonify({"success": False, "error": "Pick where the presenter goes first."}), 400
            if not _xv._talk_ready(p, rec):
                return jsonify({"success": False, "error": "Make the new slide's voice first."}), 400
            hkey = _heygen_key()
            if not hkey:
                return jsonify({"success": False, "needs_key": True, **_xv_state(p),
                                "error": "Add your HeyGen API key in 🔑 API Keys first."}), 400
            hs = _load_scriptcraft_settings()
            template_id = (hs.get("heygen_audio_template_id") or "").strip()
            resolution = hs.get("heygen_audio_resolution") or "1080p"
            if resolution not in HEYGEN_RESOLUTIONS:
                resolution = "1080p"
            if not template_id:
                return jsonify({"success": False, **_xv_state(p),
                                "error": "Pick your HeyGen template first (🧑‍💼 Presenter → 🎬 Make HeyGen clips)."}), 400
            ptitle = p.data.get("title") or (data.get("title") or "")
            root = _get_run_output_dir(ptitle, create=False)

            def host_job(proj, cancel, status):
                avatar = _heygen_template_avatar(hkey, template_id)
                media = proj.dir / "working" / "media"
                media.mkdir(parents=True, exist_ok=True)
                audio = media / f"newslide_voice_{iid}.mp3"
                secs = _xv.insert_host_audio(proj, iid, audio)
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                out = root / "heygen" / f"{_safe_title_for_paths(ptitle) or 'Video'}_newslide_{iid}_{stamp}.mp4"
                out.parent.mkdir(parents=True, exist_ok=True)
                clips = [{"audio": audio, "video": out, "title": f"{ptitle} new slide {iid}"[:200],
                          "label": f"new slide {iid} ({secs:.1f} s)"}]
                try:
                    _hg_render_clips(hkey, avatar, resolution, clips, status, cancel)
                finally:
                    audio.unlink(missing_ok=True)
                c = clips[0]
                if c["status"] != "done":
                    raise RuntimeError(f"HeyGen: {c.get('error') or 'the clip was not made'}")
                _xv.insert_set_host_clip(proj, iid, out)
                _xv_log(f"🧑‍💼 Presenter clip for new slide {iid}: {out.name} ({secs:.1f} s, {resolution})")
                return {"message": f"Presenter clip made for the new slide ({secs:.1f} s). She shows on it now."}

            if not _xv.start_job(p, "newslide_host", host_job, _xv_log):
                return jsonify({"success": False, **_xv_state(p),
                                "error": "Something is already running for this video. Try again when it is done."}), 409
            logger.info(f"🧑‍💼 Explainer {pid}: HeyGen presenter clip for new slide {iid} ({resolution})")
        elif action == "make":
            # Claude makes a new slide from its words (one Claude request, a job).
            rec = next((v for v in _xv.inserts_of(p.data) if v["id"] == iid and v.get("kind") == "slide"), None)
            if rec is None:
                return jsonify({"success": False, "error": "That new slide is no longer there."}), 404
            if not ((rec.get("talk") or {}).get("text") or "").strip():
                return jsonify({"success": False, "error": "Write the new slide's words first."}), 400
            client = _get_anthropic_client(timeout=900.0)
            if client is None:
                return jsonify({"success": False, "needs_key": True, **_xv_state(p),
                                "error": "Add your Anthropic API key in 🔑 API Keys first."}), 400

            def make_job(proj, cancel, status):
                return _xv.write_insert_slide(proj, client, cancel, status, _xv_log, iid=iid)

            if not _xv.start_job(p, "newslide", make_job, _xv_log):
                return jsonify({"success": False, **_xv_state(p),
                                "error": "Something is already running for this video. Try again when it is done."}), 409
        elif action == "update":
            _xv.insert_update(p, iid, clip=data.get("clip"), sound=data.get("sound"),
                              text=data.get("text") if "text" in data else None)
        elif action == "remove":
            _xv.insert_remove(p, iid)
            _xv_log(f"🎬 Video slide {iid} removed")
        elif action == "voice":
            text = str(data.get("text") or "").strip()[:_xv.INSERT_TALK_MAX]
            if not text:
                return jsonify({"success": False, "error": "Write the talk track first."}), 400
            is_slide = any(v["id"] == iid and v.get("kind") == "slide" for v in _xv.inserts_of(p.data))
            _xv.insert_update(p, iid, text=text, sound="talk")
            key = _eleven_key()
            settings = _load_scriptcraft_settings()
            voice_id = (settings.get("elevenlabs_voice_id") or "").strip()
            if not key:
                return jsonify({"success": False, "needs_key": True, **_xv_state(p),
                                "error": "Add your ElevenLabs API key in 🔑 API Keys first."}), 400
            if not voice_id:
                return jsonify({"success": False, **_xv_state(p),
                                "error": "Pick your ElevenLabs voice first (the 🎙️ ElevenLabs step)."}), 400
            voice_name = (settings.get("elevenlabs_voice_name") or "your voice").strip()
            model_id = settings.get("elevenlabs_model_id") or ELEVEN_DEFAULT_MODEL
            if model_id not in {m for m, _ in ELEVEN_MODELS}:
                model_id = ELEVEN_DEFAULT_MODEL
            try:
                similarity = min(1.0, max(0.0, float(settings.get("elevenlabs_similarity", ELEVEN_DEFAULT_SIMILARITY))))
                clone = min(1.0, max(0.0, float(settings.get("elevenlabs_clone_strength", 0.0))))
            except (TypeError, ValueError):
                similarity, clone = ELEVEN_DEFAULT_SIMILARITY, 0.0
            # Cleaned up like the voiceover (🧼 in the ElevenLabs step), so it sounds the same.
            revoice = bool(settings.get("elevenlabs_revoice", True)) and model_id in ELEVEN_REVOICE_FOR_MODELS
            revoice_noise = bool(settings.get("elevenlabs_revoice_noise", False))

            def job(proj, cancel, status):
                status("talk", f"ElevenLabs is reading the {'new slide' if is_slide else 'talk track'} "
                               f"in {voice_name}…", 0.2)
                vs = _eleven_voice_settings(key, voice_id, similarity,
                                            clone if model_id in ELEVEN_CLONE_STRENGTH_MODELS else None)
                audio, _rid = _eleven_tts_part(key, voice_id, model_id, text, [], vs)
                if cancel.is_set():
                    raise _xv.Cancelled()
                if revoice:
                    status(message="Cleaning up the sound (ElevenLabs Voice Changer)…", progress=0.6)
                    try:
                        audio = _eleven_revoice_bytes(audio, key, voice_id, similarity, revoice_noise)
                    except Exception as e:
                        _xv_log(f"⚠️ Talk track sound not cleaned up ({_redact_secret(str(e), key)}); "
                                "kept as read", "warning")
                raw = proj.dir / "working" / "media" / (f"talk_{iid}_raw.wav" if audio[:4] == b"RIFF"
                                                        else f"talk_{iid}_raw.mp3")
                raw.parent.mkdir(parents=True, exist_ok=True)
                raw.write_bytes(audio)
                status(message="Levelling the talk track like the narration…", progress=0.8)
                try:
                    rec = _xv.insert_set_talk(proj, iid, raw, text, voice=voice_name)
                finally:
                    raw.unlink(missing_ok=True)
                secs = float(rec["talk"]["seconds"])
                what = "new slide" if is_slide else "video slide"
                _xv_log(f"🎙️ Talk track for {what} {iid}: {secs:.1f} s in {voice_name}")
                if is_slide:
                    return {"message": f"Voice ready: {secs:.1f} s in {voice_name}. The new slide now lasts "
                                       f"{secs + _xv.INSERT_SLIDE_TAIL:.1f} s" + ("" if rec.get("html") else
                                       "; press ✨ Make the slide to have Claude design it.")}
                return {"message": f"Talk track ready: {secs:.1f} s in {voice_name}. The video slide now lasts "
                                   f"{secs + _xv.INSERT_TAIL:.1f} s."}

            if not _xv.start_job(p, "talk", job, _xv_log):
                return jsonify({"success": False, **_xv_state(p),
                                "error": "Something is already running for this video. Try again when it is done."}), 409
        else:
            return jsonify({"success": False, "error": "Unknown video slide action."}), 400
    except _xv.InsertError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/youtube", methods=["POST"])
def explainer_youtube(pid):
    """Download a public YouTube video, cut clips, and assign them to slides."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    action = (data.get("action") or "").strip()
    try:
        if action == "download":
            return _xv_youtube_download(p, (data.get("url") or "").strip())
        if action == "clip":
            _xv.yt_add_clip(p, (data.get("video") or "").strip(), data.get("start"), data.get("end"),
                            label=(data.get("label") or ""))
        elif action == "update":
            _xv.yt_update_clip(p, (data.get("id") or "").strip(), start=data.get("start"),
                               end=data.get("end"), label=data.get("label"))
        elif action == "audio":
            _xv.yt_set_audio(p, (data.get("id") or "").strip(), (data.get("audio") or "").strip())
        elif action == "volume":     # the clip's own volume (dB), cut again at that level
            try:
                db = float(data.get("db"))
            except (TypeError, ValueError):
                return jsonify({"success": False, "error": "Give the volume in dB."}), 400
            _xv.yt_update_clip(p, (data.get("id") or "").strip(), volume=db)
        elif action == "level":      # as loud as the narration
            _xv.yt_match_volume(p, (data.get("id") or "").strip())
        elif action == "widen":      # an interview moment: more of it before and / or after
            _xv_widen_section(p, (data.get("video") or "").strip(), data.get("before") or 0, data.get("after") or 0)
        elif action == "place":
            _xv.yt_set_place(p, (data.get("id") or "").strip(), (data.get("place") or "").strip())
        elif action == "zoom":
            # Zoom into the clip inside its spot. A missing field is left as saved.
            _xv.yt_set_zoom(p, (data.get("id") or "").strip(),
                            zoom=data.get("zoom") if "zoom" in data else None,
                            focus=data.get("focus") if "focus" in data else None)
        elif action == "assign":
            known = None
            if p.data.get("current"):
                known = {m["id"] for m in p.compile().get("slides") or []}
            _xv.yt_assign(p, (data.get("id") or "").strip(), data.get("slide") or "", known=known)
        elif action == "no_clip":
            known = None
            if p.data.get("current"):
                known = {m["id"] for m in p.compile().get("slides") or []}
            _xv.yt_no_clip(p, data.get("slide") or "", data.get("on", True) is not False, known=known)
        elif action == "remove":
            _xv.yt_delete_clip(p, (data.get("id") or "").strip())
        elif action == "remove_video":
            _xv.yt_cancel((data.get("id") or "").strip())
            _xv.yt_delete_video(p, (data.get("id") or "").strip())
        elif action == "upload":
            return jsonify({"success": False, "error": "Upload the file with the clip form."}), 400
        else:
            return jsonify({"success": False, "error": "Unknown clip action."}), 400
    except _xv.YoutubeError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/clip-upload", methods=["POST"])
def explainer_clip_upload(pid):
    """A local screen recording becomes a clip. Optional In/Out trim. Narration stays (mute)."""
    title = _xv_title()
    p = _xv_project(title, pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    up = request.files.get("file")
    if up is None or not up.filename:
        return jsonify({"success": False, "error": "Choose an mp4, mov or webm."}), 400
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", Path(up.filename).name).strip(" .")
    if Path(name).suffix.lower() not in _xv.UPLOAD_EXTS:
        return jsonify({"success": False, "error": "Upload an mp4, mov, webm or m4v."}), 400
    folder = p.dir / "working" / "media"
    folder.mkdir(parents=True, exist_ok=True)
    raw = folder / ("src_" + uuid.uuid4().hex[:8] + Path(name).suffix.lower())
    up.save(raw)
    start = request.form.get("start") or "0"
    end = request.form.get("end") or ""
    try:
        start_s = _xv.parse_timecode(start)
        end_s = _xv.parse_timecode(end) if str(end).strip() else None
        _xv.yt_add_upload(p, raw, label=(request.form.get("label") or Path(name).stem),
                          start=start_s, end=end_s)
    except _xv.YoutubeError as e:
        raw.unlink(missing_ok=True)
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        raw.unlink(missing_ok=True)
        return jsonify({"success": False, "error": "Could not read that video. " + str(e)[:180]}), 400
    return jsonify({"success": True, **_xv_state(p)})


# ---- Demo recorder: Claude drives Chrome, the page is recorded, clips land on slides ----
_XV_DEMO_BUILDS: dict = {}          # project dir -> {"state", "message", "error", "run"}
_XV_DEMO_PLACES = ("right", "center-large", "full", "laptop", "monitor")


def _xv_demo_slides(p) -> list:
    compiled = p.compile() if p.data.get("current") else {}
    return [{"id": m["id"], "t0": float(m.get("t0") or 0), "t1": float(m.get("t1") or 0),
             "spoken": m.get("spoken") or ""} for m in (compiled.get("slides") or [])]


def _xv_demo_build(p, run_dir: Path, place: str = "") -> list:
    """Cut the recording into one clip per slide, timed to the narration, and
    put each on its slide in place of that slide's earlier demo clip."""
    import explainer_demo as _xd
    key = str(p.dir.resolve())
    _XV_DEMO_BUILDS[key] = {"state": "building", "message": "Making the clips …", "error": "", "run": run_dir.name}
    try:
        slides = _xv_demo_slides(p)
        if not slides:
            raise _xd.DemoError("Build the slides before making demo clips.")
        tl = p.timeline()

        def say(msg):
            _XV_DEMO_BUILDS[key]["message"] = msg
        made = _xd.build_clips(run_dir, slides, run_dir / "clips", find=tl.find, progress=say)
        known = {s["id"] for s in slides}
        placed = []
        for m in made:
            for c in list(_xv.load_youtube(p.data)["clips"]):
                if c.get("slide") == m["slide"] and str(c.get("label") or "").startswith("🤖 Demo"):
                    _xv.yt_delete_clip(p, c["id"])
            clip = _xv.yt_add_upload(p, Path(m["path"]), label=f"🤖 Demo {m['slide']}")
            _xv.yt_assign(p, clip["id"], m["slide"], known=known)
            if place in _XV_DEMO_PLACES:
                _xv.yt_set_place(p, clip["id"], place)
            placed.append(m["slide"])
        info = json.loads((run_dir / "run.json").read_text())
        info["built"] = placed
        (run_dir / "run.json").write_text(json.dumps(info, indent=1))
        _XV_DEMO_BUILDS[key] = {"state": "done", "error": "", "run": run_dir.name,
                                "message": f"Demo clips on {', '.join(placed) or 'no slides'}."}
        logger.info("🤖 Demo clips placed on %s (run %s)", placed, run_dir.name)
        return placed
    except Exception as e:  # noqa: BLE001 - shown in the Demo tab
        _XV_DEMO_BUILDS[key] = {"state": "error", "message": "", "error": str(e)[:400], "run": run_dir.name}
        logger.error("❌ Demo clips failed: %s", e)
        return []


def _xv_demo_state(p) -> dict:
    import explainer_demo as _xd
    run = _xd.current_run(p.dir)
    plan = _xd.load_plan(p.dir)
    return {"plan": plan, "run": run.status() if run else None,
            "build": _XV_DEMO_BUILDS.get(str(p.dir.resolve())), "runs": _xd.last_runs(p.dir),
            "chrome": bool(_xd.find_browser()), "places": list(_XV_DEMO_PLACES)}


@app.route("/api/explainer/<pid>/demo", methods=["POST"])
def explainer_demo(pid):
    """The Demo tab: plan the browser steps with Claude, record them in the demo
    Chrome (Claude drives; the user signs in and approves risky clicks), and
    turn the recording into clips on the slides."""
    import explainer_demo as _xd
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    action = (data.get("action") or "state").strip()
    run = _xd.current_run(p.dir)
    try:
        if action == "state":
            pass
        elif action == "plan":
            client = _get_anthropic_client(timeout=600.0)
            if client is None:
                return jsonify({"success": False, "error": "Add your Anthropic key in API Keys first."}), 400
            want = [str(x) for x in (data.get("slides") or [])]
            slides = [s for s in _xv_demo_slides(p) if s["id"] in want]
            if not slides:
                return jsonify({"success": False, "error": "Pick the slides the demo covers."}), 400
            notes = {c.get("slide"): c.get("note") or "" for c in _xv.load_youtube(p.data)["clips"]
                     if c.get("status") == "placeholder"}
            tl = p.timeline()
            rows = [{"id": s["id"], "spoken": tl.window_text(s["t0"], s["t1"]) or s["spoken"],
                     "note": notes.get(s["id"], "")} for s in slides]
            plan = _xd.plan_steps(client, title=p.data.get("title") or p.dir.name, slides=rows,
                                  notes=(data.get("notes") or "").strip()[:4000],
                                  start_url=(data.get("start_url") or "").strip())
            plan["notes"] = (data.get("notes") or "").strip()[:4000]
            _xd.save_plan(p.dir, plan)
            logger.info("🤖 Demo plan: %d steps over %d slides ($%.3f)", len(plan["steps"]), len(slides),
                        _xd.usage_cost(plan.get("usage") or {}))
        elif action == "save":
            known = {s["id"] for s in _xv_demo_slides(p)}
            plan = _xd.edit_plan(_xd.load_plan(p.dir), steps=data.get("steps"), start_url=data.get("start_url"),
                                 sites=data.get("sites"), known=known, blur=data.get("blur"))
            if "notes" in data:
                plan["notes"] = str(data.get("notes") or "")[:4000]
            _xd.save_plan(p.dir, plan)
        elif action == "signin":
            url = (data.get("url") or _xd.load_plan(p.dir).get("start_url") or "").strip()
            if url and not re.match(r"^https?://", url):
                url = "https://" + url
            _xd.open_signin(url)
        elif action == "record":
            client = _get_anthropic_client(timeout=300.0)
            if client is None:
                return jsonify({"success": False, "error": "Add your Anthropic key in API Keys first."}), 400
            if not _xd.find_browser():
                return jsonify({"success": False, "error": "Install Google Chrome to record demos."}), 400
            plan = _xd.load_plan(p.dir)
            place = (data.get("place") or "").strip()

            def done(r, _p=p, _place=place):
                if r.state == "done" and any(s["status"] == "done" for s in r.steps):
                    threading.Thread(target=_xv_demo_build, args=(_p, r.dir, _place), daemon=True).start()
            run = _xd.start_run(p.dir, plan, client=client, title=p.data.get("title") or p.dir.name,
                                notes=plan.get("notes") or "")
            run.on_done = done
            logger.info("🤖 Demo recording started (%d steps)", len(plan.get("steps") or []))
        elif action in ("continue", "decide", "take_over", "stop"):
            if run is None:
                return jsonify({"success": False, "error": "No demo is recording."}), 400
            if action == "continue":
                run.cont()
            elif action == "decide":
                run.decide((data.get("choice") or "").strip())
            elif action == "take_over":
                run.take_over()
            else:
                run.stop()
        elif action == "replay":
            # A retake from a saved recording: its clicks play again without Claude.
            # Claude (when the key is set) only steps in where a control moved.
            if not _xd.find_browser():
                return jsonify({"success": False, "error": "Install Google Chrome to record demos."}), 400
            d = _xd.run_dir(p.dir, (data.get("run") or "").strip())
            place = (data.get("place") or "").strip()

            def done(r, _p=p, _place=place):
                if r.state == "done" and any(s["status"] == "done" for s in r.steps):
                    threading.Thread(target=_xv_demo_build, args=(_p, r.dir, _place), daemon=True).start()
            plan = _xd.load_plan(p.dir)
            run = _xd.start_replay(p.dir, d, blur=plan.get("blur"), client=_get_anthropic_client(timeout=300.0),
                                   title=p.data.get("title") or p.dir.name, notes=plan.get("notes") or "")
            run.on_done = done
            logger.info("🤖 Demo retake started from %s", d.name)
        elif action == "build":
            d = _xd.run_dir(p.dir, (data.get("run") or "").strip())
            threading.Thread(target=_xv_demo_build, args=(p, d, (data.get("place") or "").strip()),
                             daemon=True).start()
        else:
            return jsonify({"success": False, "error": "Unknown demo action."}), 400
    except _xd.DemoError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    return jsonify({"success": True, "demo": _xv_demo_state(p)})


# ---- Interview clips: recent interviews by the people the script is about ----
def _iso_seconds(d: str) -> float:
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 0.0
    dd, h, mi, se = (int(x or 0) for x in m.groups())
    return float(dd * 86400 + h * 3600 + mi * 60 + se)


def _xv_youtube_search(person: str, q: str, days: int, limit: int = 8) -> list:
    """Recent long videos for `q`, newest relevant first: the Google key when it
    has YouTube access, else the channel's YouTube sign-in. Shorts and clips
    under 8 minutes are left out (an interview is longer)."""
    from datetime import timezone, timedelta
    after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    params = {"part": "snippet", "q": q, "type": "video", "order": "relevance", "maxResults": limit,
              "relevanceLanguage": "en", "publishedAfter": after, "videoDuration": "long"}
    items, svc = None, None
    api_key = (os.getenv("GOOGLE_API_KEY") or "").strip()
    if api_key:
        try:
            import requests as _rq
            r = _rq.get("https://www.googleapis.com/youtube/v3/search", params={**params, "key": api_key}, timeout=15)
            if r.status_code == 200:
                items = (r.json() or {}).get("items") or []
        except Exception as e:
            logger.info("YouTube search (key) failed: %s", e)
    if items is None:
        try:
            import youtube_publisher as yp
            if not Path(getattr(yp, "TOKEN_PATH", "")).exists():
                raise RuntimeError("no YouTube sign-in")
            svc = yp._build_service()
            items = svc.search().list(**params).execute().get("items") or []
        except Exception as e:
            raise RuntimeError("YouTube search needs YouTube access: enable the YouTube Data API for the Google "
                               "key, or connect the channel in the YouTube tab. " + str(e)[:120])
    ids = [it["id"]["videoId"] for it in items if (it.get("id") or {}).get("videoId")]
    secs = {}
    if ids:
        try:
            if svc is not None:
                det = svc.videos().list(part="contentDetails", id=",".join(ids)).execute().get("items") or []
            else:
                import requests as _rq
                det = _rq.get("https://www.googleapis.com/youtube/v3/videos",
                              params={"part": "contentDetails", "id": ",".join(ids), "key": api_key},
                              timeout=15).json().get("items") or []
            secs = {d["id"]: _iso_seconds((d.get("contentDetails") or {}).get("duration")) for d in det}
        except Exception:
            secs = {}
    out = []
    for it in items:
        vid = (it.get("id") or {}).get("videoId")
        sn = it.get("snippet") or {}
        if not vid or (secs and secs.get(vid, 0) < 480):
            continue
        out.append({"id": vid, "title": _html_unescape(sn.get("title") or "")[:160],
                    "channel": _html_unescape(sn.get("channelTitle") or "")[:80],
                    "published": sn.get("publishedAt") or "", "seconds": secs.get(vid, 0)})
    return out


def _yt_data(resource: str, params: dict) -> dict:
    """One YouTube Data API list call: the Google key when it has YouTube access,
    else the channel's YouTube sign-in."""
    api_key = (os.getenv("GOOGLE_API_KEY") or "").strip()
    if api_key:
        try:
            import requests as _rq
            r = _rq.get(f"https://www.googleapis.com/youtube/v3/{resource}", params={**params, "key": api_key},
                        timeout=15)
            if r.status_code == 200:
                return r.json() or {}
        except Exception as e:
            logger.info("YouTube %s (key) failed: %s", resource, e)
    try:
        import youtube_publisher as yp
        if not Path(getattr(yp, "TOKEN_PATH", "")).exists():
            raise RuntimeError("no YouTube sign-in")
        svc = yp._build_service()
        return getattr(svc, resource)().list(**params).execute() or {}
    except Exception as e:
        raise RuntimeError("YouTube search needs YouTube access: enable the YouTube Data API for the Google "
                           "key, or connect the channel in the YouTube tab. " + str(e)[:120])


def _xv_youtube_channel_videos(ref: dict, topic: str, days: int, limit: int = 8) -> list:
    """A source's own YouTube channel (user, 2026-11-30: e.g. @ArtificialAnalysisAI):
    its videos on the script's topic first, then its latest, within `days`.
    Shorts are left out. Each: {id, title, channel, published, seconds}."""
    import difflib as _dl
    from datetime import timezone, timedelta
    kind, value = ref.get("kind"), str(ref.get("value") or "")
    cid = value if kind == "id" else ""
    if kind == "handle":
        items = _yt_data("channels", {"part": "snippet", "forHandle": value}).get("items") or []
        cid = items[0]["id"] if items else ""
    elif kind == "name":
        items = _yt_data("search", {"part": "snippet", "q": value, "type": "channel", "maxResults": 5}).get("items") or []
        best, score = "", 0.0
        for it in items:
            name = (it.get("snippet") or {}).get("channelTitle") or (it.get("snippet") or {}).get("title") or ""
            r = _dl.SequenceMatcher(None, name.lower(), value.lower()).ratio()
            if r > score:
                best, score = ((it.get("id") or {}).get("channelId") or (it.get("snippet") or {}).get("channelId") or ""), r
        cid = best if score >= 0.55 else ""
    if not cid:
        raise RuntimeError(f"no YouTube channel found for {ref.get('label') or value}")
    after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    base = {"part": "snippet", "channelId": cid, "type": "video", "maxResults": limit, "publishedAfter": after}
    items = []
    if topic:
        items += _yt_data("search", {**base, "q": topic, "order": "relevance"}).get("items") or []
    items += _yt_data("search", {**base, "order": "date"}).get("items") or []
    order, snip = [], {}
    for it in items:
        vid = (it.get("id") or {}).get("videoId")
        if vid and vid not in snip:
            order.append(vid)
            snip[vid] = it.get("snippet") or {}
    secs = {}
    if order:
        try:
            det = _yt_data("videos", {"part": "contentDetails", "id": ",".join(order[:50])}).get("items") or []
            secs = {d["id"]: _iso_seconds((d.get("contentDetails") or {}).get("duration")) for d in det}
        except Exception:
            secs = {}
    out = []
    for vid in order:
        if secs and secs.get(vid, 0) < 90:          # a Short
            continue
        sn = snip[vid]
        out.append({"id": vid, "title": _html_unescape(sn.get("title") or "")[:160],
                    "channel": _html_unescape(sn.get("channelTitle") or "")[:80],
                    "published": sn.get("publishedAt") or "", "seconds": secs.get(vid, 0)})
    return out


def _html_unescape(s: str) -> str:
    import html as _h
    return _h.unescape(s or "")


def _xv_widen_section(p, video_id: str, before, after) -> None:
    """Download a wider stretch of an interview moment (in the background); its
    clips keep their words and can then be trimmed either way."""
    plan = _xv.yt_widen_begin(p, video_id, before, after)
    tmp = p.dir / (plan["file"] + ".wide.mp4")

    def work():
        try:
            def progress(frac, msg):
                _xv.yt_update_video(p, video_id, progress=round(frac, 3), message=msg)
            info = _xv.yt_download(plan["url"], tmp, on_progress=progress, video_id=video_id,
                                   section=tuple(plan["section"]))
            vid_rec = next((v for v in _xv.load_youtube(p.data)["videos"] if v.get("id") == video_id), {})
            info["title"] = vid_rec.get("title") or info.get("title") or ""
            _xv.yt_widen_finish(p, video_id, tmp, info, plan)
            _xv_log(f"🎙️ Interview moment widened: {plan['old']} → {plan['section']} (+{plan['head']:.1f} s before)")
        except Exception as e:  # noqa: BLE001 - shown on the video's row; the old stretch stays
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            _xv.yt_widen_failed(p, video_id, str(e))
            logger.error("❌ Widening the interview moment failed: %s", e)
    threading.Thread(target=work, name="widen-section", daemon=True).start()


def _xv_interview_clip(p, yt_id: str, start: float, end: float, slide: str, mode: str, place: str, label: str) -> None:
    """Download one interview moment and put it in the video: on its slide (under
    the narration) or as a video slide after it (narration pauses, its sound plays)."""
    import explainer_interviews as _xi
    url = _xi.watch_url(yt_id)
    rec, created = _xv.yt_begin_section(p, url, start, end, label)
    if not created:
        return
    vid = rec["id"]

    def work():
        try:
            def progress(frac, msg):
                _xv.yt_update_video(p, vid, progress=round(frac, 3), message=msg)
            info = _xv.yt_download(url, p.dir / rec["file"], on_progress=progress, video_id=vid, section=(start, end))
            info["title"] = label or info.get("title") or ""
            _xv.yt_finish_video(p, vid, info)
            clip = _xv.yt_add_clip(p, vid, "0", f"{max(1.0, float(info.get('seconds') or (end - start))) - 0.05:.2f}",
                                   label=label)
            known = {m["id"] for m in p.compile().get("slides") or []}
            if mode == "after":
                _xv.insert_add(p, slide, clip["id"], known=known)
            else:
                _xv.yt_assign(p, clip["id"], slide, known=known)
                if place in _xv.YT_PLACES:
                    _xv.yt_set_place(p, clip["id"], place)
            _xv_log(f"🎙️ Interview clip on {slide}: {label} ({_xv.fmt_secs(start)}–{_xv.fmt_secs(end)})")
        except Exception as e:  # noqa: BLE001 - shown on the video's row
            _xv.yt_update_video(p, vid, status="error", error=str(e)[:300], message="")
            logger.error("❌ Interview clip failed: %s", e)
    threading.Thread(target=work, name="interview-clip", daemon=True).start()


@app.route("/api/explainer/<pid>/interviews", methods=["POST"])
def explainer_interviews(pid):
    """Clips tab: find moments in recent interviews (Elon Musk, Dwarkesh Patel,
    Dario Amodei, Sam Altman by default) that fit the slides, and cut them in."""
    import explainer_interviews as _xi
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    action = (data.get("action") or "state").strip()
    try:
        if action == "find":
            client = _get_anthropic_client(timeout=600.0)
            if client is None:
                return jsonify({"success": False, "error": "Add your Anthropic key in API Keys first."}), 400
            slides = _xv_demo_slides(p)
            if not slides:
                return jsonify({"success": False, "error": "Build the slides first."}), 400
            tl = p.timeline()
            for s in slides:
                s["spoken"] = tl.window_text(s["t0"], s["t1"]) or s["spoken"]
            # People (their interviews) and sources (their own channels, e.g. @ArtificialAnalysisAI)
            # on the script's topic. An empty people box means no people.
            people = ([x.strip() for x in re.split(r"[,\n]", str(data.get("people") or "")) if x.strip()]
                      if "people" in data else None)
            sources = [x.strip() for x in re.split(r"[,\n]", str(data.get("sources") or "")) if x.strip()]
            topic = str(data.get("topic") or p.data.get("title") or "").strip()
            _xi.start_find(p.dir, search=_xv_youtube_search, client=client, title=p.data.get("title") or "",
                           slides=slides, people=people, days=int(data.get("days") or _xi.DEFAULT_DAYS),
                           sources=sources, topic=topic, channel_search=_xv_youtube_channel_videos)
            logger.info("🎙️ Clips: searching people %s, sources %s, topic %r", people, sources, topic)
        elif action == "clip":
            yt_id = str(data.get("video") or "")
            if not re.fullmatch(r"[\w-]{6,20}", yt_id):
                return jsonify({"success": False, "error": "Unknown video."}), 400
            start, end = float(data.get("start") or 0), float(data.get("end") or 0)
            known = {s["id"] for s in _xv_demo_slides(p)}
            slide = str(data.get("slide") or "")
            if slide not in known:
                return jsonify({"success": False, "error": "That slide is not in this version."}), 400
            mode = "after" if data.get("mode") == "after" else "slide"
            label = re.sub(r"\s+", " ", str(data.get("label") or ""))[:80]
            _xv_interview_clip(p, yt_id, start, end, slide, mode, str(data.get("place") or ""), label)
        elif action != "state":
            return jsonify({"success": False, "error": "Unknown action."}), 400
    except (_xi.InterviewError, _xv.YoutubeError, ValueError) as e:
        return jsonify({"success": False, "error": str(e)}), 400
    return jsonify({"success": True, "interviews": {"job": _xi.job_status(p.dir), "result": _xi.load_result(p.dir),
                                                    "defaults": _xi.DEFAULT_PEOPLE, "days": _xi.DEFAULT_DAYS,
                                                    # the script's own sources and topic, as a start
                                                    "sources": _xi.suggest_sources(p.data),
                                                    "topic": p.data.get("title") or ""},
                    **(_xv_state(p) if action == "clip" else {})})


@app.route("/api/explainer/<pid>/demo-frame", methods=["GET"])
def explainer_demo_frame(pid):
    """The latest recorded frame of the demo that is recording (the live view)."""
    import explainer_demo as _xd
    p = _xv_project(_xv_title(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    run = _xd.current_run(p.dir)
    f = run.latest_frame() if run else None
    if not f or not Path(f).is_file():
        return jsonify({"success": False, "error": "No frame yet."}), 404
    resp = send_file(str(f), mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/api/explainer/<pid>/article", methods=["POST"])
def explainer_article(pid):
    """Save an article screenshot, capture a URL, or choose which lines and slide."""
    import explainer_articles as _xa
    upload = request.files.get("file")
    if upload is not None:
        p = _xv_project(_xv_title(), pid)
        if p is None:
            return jsonify({"success": False, "error": "Project not found."}), 404
        source = (request.form.get("source") or "upload").strip()
        try:
            _xa.add_upload(p, upload.read(), upload.filename or "article.png", source)
        except _xa.ArticleError as e:
            return jsonify({"success": False, "error": str(e)}), 400
        return jsonify({"success": True, **_xv_state(p)})
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    action = (data.get("action") or "").strip()
    slides = []
    if p.data.get("current"):
        slides = p.compile().get("slides") or []
    try:
        if action == "capture":
            _xa.add_captured(p, (data.get("url") or "").strip())
        elif action == "lines":
            _xa.set_chosen(p, (data.get("id") or "").strip(), data.get("chosen") or [])
        elif action == "assign":
            _xa.assign_article(p, (data.get("id") or "").strip(), data.get("slide") or "", slides)
        elif action == "spot":       # 📐 Arrange: the article in a spot, or "" for the middle
            _xa.set_article_spot(p, (data.get("id") or "").strip(), data.get("spot") or "")
        elif action == "remove":
            _xa.remove_article(p, (data.get("id") or "").strip())
        elif action == "ocr":
            _xa.reocr(p, (data.get("id") or "").strip())
        else:
            return jsonify({"success": False, "error": "Unknown article action."}), 400
    except _xa.ArticleError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/emphasis", methods=["POST"])
def explainer_emphasis(pid):
    """Global and per-slide underline switches, and the list the user edits."""
    import explainer_articles as _xa
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    action = (data.get("action") or "").strip()
    known = None
    if p.data.get("current"):
        known = {m["id"] for m in p.compile().get("slides") or []}
    try:
        if action == "global":
            _xa.set_emphasis_global(p, bool(data.get("enabled")))
        elif action == "slide":
            _xa.set_emphasis_slide(p, data.get("slide") or "", bool(data.get("enabled")))
        elif action == "remove":
            _xa.remove_emphasis(p, data.get("slide") or "", data.get("phrase") or "")
        elif action == "add":
            _xa.add_emphasis(p, data.get("slide") or "", data.get("phrase") or "", known)
        else:
            return jsonify({"success": False, "error": "Unknown emphasis action."}), 400
    except _xa.ArticleError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/values", methods=["POST"])
def explainer_values(pid):
    """Save confirmed figures, insert values, logo choices and answers."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    with p.lock:
        vals = p.data.setdefault("values", {})
        for key, v in (data.get("values") or {}).items():
            key = _xv.ph_key(str(key))
            if not isinstance(v, dict) or v.get("status") not in _XV_STATUSES | {None, ""}:
                continue
            if not v.get("status"):
                vals.pop(key, None)
            else:
                vals[key] = {"status": v["status"], "value": str(v.get("value") or "").strip()[:200]}
        choices = p.data.setdefault("logo_choices", {})
        for key, c in (data.get("logo_choices") or {}).items():
            key = _xv.logo_key(str(key))
            if c == "badge":
                choices[key] = "badge"
            else:
                choices.pop(key, None)
        answers = p.data.setdefault("answers", {})
        for q, a in (data.get("answers") or {}).items():
            answers[str(q)[:400]] = str(a or "")[:1000]
    p.save()
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/logo", methods=["POST"])
def explainer_logo(pid):
    """Give a brand key a logo: an uploaded file (saved to images/), a file
    already in images/, or a new recolor mode for its current file. A new
    file replaces the one the logo had. remove=1 takes the file away and
    shows the brand as a text badge instead."""
    title = _xv_title()
    p = _xv_project(title, pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    key = re.sub(r"[^a-z0-9-]", "", (request.form.get("key") or "").lower())[:40]
    recolor = request.form.get("recolor") if request.form.get("recolor") in ("auto", "white", "original") else "auto"
    if not key:
        return jsonify({"success": False, "error": "Which logo?"}), 400
    if request.form.get("remove") == "1":
        with p.lock:
            old = (p.data.get("logos") or {}).pop(key, None)
            p.data.setdefault("logo_choices", {})[key] = "badge"
        p.save()
        logger.info(f"🖼️ Explainer logo {key!r}: text badge instead of {(old or {}).get('source') or 'no file'}")
        return jsonify({"success": True, **_xv_state(p)})
    images = _get_run_output_dir(title) / "images"
    images.mkdir(parents=True, exist_ok=True)
    up = request.files.get("file")
    current = (p.data.get("logos") or {}).get(key) or {}
    if up and up.filename:
        name = re.sub(r"[^A-Za-z0-9._ -]+", "_", Path(up.filename).name).strip(" .")
        if Path(name).suffix.lower() not in _xv.LOGO_EXTS:
            return jsonify({"success": False, "error": "Choose a PNG, SVG, WebP or JPEG file."}), 400
        up.save(images / name)
    else:
        name = Path(request.form.get("image") or current.get("source") or "").name
    if not name or not (images / name).is_file():
        return jsonify({"success": False, "error": "Choose a logo file."}), 400
    brand = (request.form.get("name") or current.get("name") or key).strip()
    try:
        info = _xv.add_logo(p, images / name, brand, recolor, key=key, source_name=name)
    except Exception as e:
        return jsonify({"success": False, "error": f"Could not read that logo: {e}"}), 400
    p.save()
    logger.info(f"🖼️ Explainer logo {key!r} ← {name} ({info['kind']}, recolor {recolor})")
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/revise", methods=["POST"])
def explainer_revise(pid):
    """Claude rewrites the chosen slides from the notes, or every slide."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    client = _get_anthropic_client(timeout=900.0)
    if client is None:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your Anthropic API key in 🔑 API Keys first."}), 400
    feedback = (data.get("feedback") or "").strip()[:4000]
    scope = data.get("scope") if data.get("scope") in ("slides", "all") else "slides"
    ids = [str(i) for i in data.get("slides") or []][:40]
    warnings = {str(k): [str(x)[:200] for x in v][:8] for k, v in (data.get("warnings") or {}).items()
                if isinstance(v, list)}
    if scope == "slides" and not ids:
        return jsonify({"success": False, "error": "Tick the slides to change, or choose the whole video."}), 400
    if scope == "all" and not feedback:
        return jsonify({"success": False, "error": "Say what should change across the video."}), 400

    # In a 3D look, a slide that is a 3D scene is changed in its 3D description
    # (objects, camera); the others are rewritten as slides. One job does both.
    import explainer_scenes3d as _s3d
    ids3d = _s3d.editable(p, ids) if scope == "slides" and _xv.project_look(p) in _xv.THREE_LOOKS else []
    flat_ids = [i for i in ids if i not in ids3d]

    def job(proj, cancel, status):
        if scope == "all":
            return _xv.rebuild(proj, client, cancel, status, _xv_log, feedback=feedback,
                               replan=bool(data.get("replan")))
        stills = {}
        if data.get("see", True):
            status("stills", "Rendering the slides for Claude to see…", 0.05)
            try:
                stills = _xv.slide_stills(proj, ids)
            except Exception as e:
                _xv_log(f"⚠️ Slide stills skipped: {e}", "warning")
        msgs, out = [], {"changed": []}
        if ids3d:
            r = _s3d.revise_scenes_3d(proj, client, cancel, status, _xv_log, ids=ids3d, feedback=feedback,
                                      stills=stills)
            msgs.append(r["message"])
            out["changed"] += r["changed"]
        if flat_ids:
            n, changed, summary = _xv.revise(proj, client, cancel, status, _xv_log, feedback=feedback,
                                             slide_ids=flat_ids, warnings=warnings, stills=stills)
            msgs.append(f"Version {n}: {', '.join(changed)} changed" + (f". {summary}" if summary else ""))
            out.update(version=n)
            out["changed"] += changed
        return {"message": " ".join(msgs), **out}

    if not _xv.start_job(p, "revise", job, _xv_log):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    logger.info(f"✏️ Explainer revise ({scope}{', ' + ', '.join(ids[:10]) if ids else ''}): {feedback[:200]!r}")
    return jsonify({"success": True, **_xv_state(p)})


def _explainer_look_test(pid):
    """Draw about two minutes of the selected look. Does not start a full render."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or request.args.get("title") or "").strip() or "Sample explainer"
    raw = (data.get("film_look") or data.get("look") or "").strip()
    if raw and raw not in _xv.FILM_LOOKS:
        return jsonify({"success": False, "error": "Unknown look."}), 400
    look = raw or _xv.FILM_LOOK_DEFAULT
    p = _xv_project(title, pid) if pid else None
    used_sample = False
    if p is None or not p.data.get("current"):
        p = _xv.ensure_sample_project(_get_run_output_dir(title), title)
        used_sample = True
    if _xv.job_running(p.id):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    try:
        seconds = float(data["seconds"]) if data.get("seconds") is not None else _xv.LOOK_TEST_SECONDS
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "The test length must be a number."}), 400
    seconds = min(180.0, max(1.0, seconds))
    with p.lock:
        approved = p.data.get("approved")
        renders = list(p.data.get("renders") or [])
        p.data["film_look"] = look
    p.save()

    build3d = bool(data.get("build3d")) and look in _xv.THREE_LOOKS and not used_sample
    client = _get_anthropic_client(timeout=900.0) if build3d else None
    if build3d and client is None:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your Anthropic API key in 🔑 API Keys first."}), 400

    def job(proj, cancel, status):
        if build3d:
            import explainer_scenes3d as _s3d
            _s3d.make_scenes_3d(proj, client, cancel, status, _xv_log)
        result = _xv.run_look_test(proj, look, status, cancel, seconds=seconds)
        with proj.lock:
            proj.data["approved"] = approved
            proj.data["renders"] = renders
        proj.save()
        return result

    if not _xv.start_job(p, "look-test", job, _xv_log):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    state = _xv_state(p)
    return jsonify({"success": True, "sample": used_sample, "pid": p.id, **state})


@app.route("/api/explainer/<pid>/look-tests", methods=["POST"])
def explainer_look_tests(pid):
    """Saved 2-minute look tests: {"action": "remove", "id": ...} deletes one and its file."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    if (data.get("action") or "") != "remove":
        return jsonify({"success": False, "error": "Unknown action."}), 400
    try:
        _xv.remove_look_test(p, (data.get("id") or "").strip())
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/scenes3d", methods=["POST"])
def explainer_scenes3d(pid):
    """Claude builds the video's scenes, and the slides that suit it, as 3D
    scenes (one call) for the 3D looks. Only sections with no decision yet, or
    one made before the section changed."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    import explainer_scenes3d as _s3d
    if data.get("action") == "pick":
        # The slide row's 3D menu: Auto, 3D scene or Slide. Picking 3D scene on a
        # slide with no 3D scene yet builds just that slide (one Claude call).
        sid, pick = str(data.get("slide") or ""), str(data.get("pick") or "")
        try:
            _s3d.set_pick(p, sid, pick)
        except ValueError as e:
            return jsonify({"success": False, "error": str(e)}), 400
        building = False
        if pick == "scene" and _s3d.slide_status(p).get(sid) in ("missing", "stale"):
            client = _get_anthropic_client(timeout=900.0)
            if client is None:
                return jsonify({"success": True, **_xv_state(p), "building": False,
                                "note": "Saved. Add your Anthropic API key in 🔑 API Keys to build it."})

            def job(proj, cancel, status):
                return _s3d.make_scenes_3d(proj, client, cancel, status, _xv_log, ids=[sid])

            building = _xv.start_job(p, "scenes3d", job, _xv_log)
            if building:
                logger.info(f"🧊 Explainer 3D scene for {p.id} {sid}")
        return jsonify({"success": True, **_xv_state(p), "building": building})
    if not _s3d.summary(p)["total"]:
        return jsonify({"success": False, "error": "This video has no scenes or slides to build in 3D."}), 400
    client = _get_anthropic_client(timeout=900.0)
    if client is None:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your Anthropic API key in 🔑 API Keys first."}), 400
    ids = [str(i) for i in data.get("slides") or []][:60] or None

    def job(proj, cancel, status):
        return _s3d.make_scenes_3d(proj, client, cancel, status, _xv_log, ids=ids)

    if not _xv.start_job(p, "scenes3d", job, _xv_log):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    logger.info(f"🧊 Explainer 3D scenes for {p.id}")
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/look-test", methods=["POST"])
def explainer_look_test_open():
    return _explainer_look_test(None)


@app.route("/api/explainer/<pid>/look-test", methods=["POST"])
def explainer_look_test(pid):
    return _explainer_look_test(pid)


@app.route("/api/explainer/<pid>/render", methods=["POST"])
def explainer_render(pid):
    """sample (1080p clip), review (whole 1080p cut) or final (4K + phone copy + asset PNG)."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    kind = data.get("kind")
    if kind not in ("sample", "review", "final"):
        return jsonify({"success": False, "error": "Unknown render."}), 400
    if not _xv.find_chrome():
        return jsonify({"success": False, "error": "Rendering needs Google Chrome or Chromium on this computer."}), 400
    if kind == "final":
        left = p.outstanding(p.compile())
        if left:
            return jsonify({"success": False, "error": f"{len(left)} item(s) still need your input before the 4K render.",
                            "outstanding": left}), 400
        if p.data.get("approved") != p.data.get("current"):
            return jsonify({"success": False, "error": "Approve this version first."}), 400
    try:
        start, seconds = float(data.get("start") or 0), float(data.get("seconds") or 30)
    except (TypeError, ValueError):
        start, seconds = 0.0, 30.0

    def job(proj, cancel, status):
        return _xv.render(proj, kind, cancel, status, _xv_log, start=start, seconds=min(180.0, seconds))

    if not _xv.start_job(p, f"render-{kind}", job, _xv_log):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/shorts", methods=["POST"])
def explainer_shorts(pid):
    """Plan or cut 9:16 Shorts from a finished episode. Upload runs only when
    the body says confirm true. Plan and cut never upload."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    if not p.data.get("audio_seconds"):
        return jsonify({"success": False, "error": "This episode has no narration timing yet."}), 400
    action = (data.get("action") or "state").strip()
    try:
        if action == "plan":
            _xs.plan_project(p, hook=data.get("hook"), full_url=(data.get("full_url") or "").strip())
        elif action == "cut":
            ids = data.get("ids")
            if ids is not None and not isinstance(ids, list):
                return jsonify({"success": False, "error": "Unknown Short."}), 400

            def job(proj, cancel, status):
                return _xs.cut_project(proj, ids=ids, cancel=cancel, status=status)

            if not _xv.start_job(p, "shorts", job, _xv_log):
                return jsonify({"success": False, "error": "Something is already running for this video."}), 409
        elif action == "upload":
            if data.get("confirm") is not True:
                return jsonify({"success": False, "error": "Upload stays off until you confirm it."}), 400
            privacy = (data.get("privacy") or "private").strip()
            result = _xs.upload_project(p, str(data.get("id") or ""), confirm=True, privacy=privacy)
            return jsonify({"success": True, "upload": result, "shorts": _xs.public_state(p), **_xv_state(p)})
        elif action != "state":
            return jsonify({"success": False, "error": "Unknown action."}), 400
    except _xs.ShortsError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    return jsonify({"success": True, "shorts": _xs.public_state(p), **_xv_state(p)})


@app.route("/api/explainer/<pid>/stills", methods=["POST"])
def explainer_stills(pid):
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    if not _xv.find_chrome():
        return jsonify({"success": False, "error": "Stills need Google Chrome or Chromium on this computer."}), 400

    def job(proj, cancel, status):
        sheets = _xv.contact_sheets(proj, status, cancel)
        return {"message": f"{len(sheets)} contact sheet(s) ready", "sheets": sheets}

    if not _xv.start_job(p, "stills", job, _xv_log):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/approve", methods=["POST"])
def explainer_approve(pid):
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    p.data["approved"] = p.data["current"] if data.get("approved", True) else None
    p.save()
    logger.info(f"{'✅ Approved' if p.data['approved'] else '↩️ Unapproved'} explainer version {p.data['current']}")
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/version", methods=["POST"])
def explainer_version(pid):
    """Make an earlier version current again."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    try:
        n = int(data.get("n") or 0)
    except (TypeError, ValueError):
        n = 0
    if p is None or n not in {v["n"] for v in p.data.get("versions") or []}:
        return jsonify({"success": False, "error": "Version not found."}), 404
    if _xv.job_running(p.id):
        return jsonify({"success": False, "error": "Wait for the running job to finish."}), 409
    p.data["current"], p.data["approved"] = n, None
    p.save()
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/order", methods=["POST"])
def explainer_order(pid):
    """Put the slides back in narration order (a new version; no Claude call)."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    if _xv.job_running(p.id):
        return jsonify({"success": False, "error": "Wait for the running job to finish."}), 409
    n = _xv.order_slides(p)
    if n:
        _xv_log(f"↕️ Explainer version {n}: slides put back in narration order")
    return jsonify({"success": True, "ordered": n, **_xv_state(p)})


@app.route("/api/explainer/<pid>/host", methods=["POST"])
def explainer_host(pid):
    """The presenter video: plan a HeyGen presenter (its clips are made later,
    only where it shows), pick or change the HeyGen clips (matched to the
    narration in the background), rescan for upscaled copies, remove it, or
    change the side-panel framing or how often the plan uses it."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    p = _xv_project(title, pid)
    if p is None or not (p.dir / "narration.wav").is_file():
        return jsonify({"success": False, "error": "Project not found."}), 404
    if _xv.job_running(p.id):
        return jsonify({"success": False, "error": "Wait for the running job to finish."}), 409
    host = p.presenter()
    if "visual_style" in data or "film_look" in data:
        if "visual_style" in data and data.get("visual_style") not in _xv.VISUAL_STYLES:
            return jsonify({"success": False, "error": "Unknown picture style."}), 400
        if "film_look" in data and data.get("film_look") not in _xv.FILM_LOOKS:
            return jsonify({"success": False, "error": "Unknown look."}), 400
        if not any(k in data for k in ("focus", "share", "remove", "source")):
            with p.lock:
                if "visual_style" in data:
                    p.data["visual_style"] = data["visual_style"]
                if "film_look" in data:
                    p.data["film_look"] = data["film_look"]
            p.save()
            return jsonify({"success": True, **_xv_state(p)})
    if "focus" in data or "share" in data:
        if not host:
            return jsonify({"success": False, "error": "This video has no presenter yet."}), 400
        with p.lock:
            if "focus" in data:
                try:
                    host["focus"] = round(min(0.9, max(0.1, float(data["focus"]))), 3)
                except (TypeError, ValueError):
                    return jsonify({"success": False, "error": "Framing must be a number."}), 400
            if data.get("share") in _xv.HOST_SHARES:
                host["share"] = data["share"]
        p.save()
        return jsonify({"success": True, **_xv_state(p)})
    if data.get("rescan"):
        if not p.host():
            return jsonify({"success": False, "error": "This video has no presenter clips yet."}), 400
        root = _get_run_output_dir(title, create=False)

        def job(proj, cancel, status):
            r = _xv.rescan_upscales(proj, root, status, _xv_log)
            return {"message": (f"{r['changed']} clip(s) switched to a higher-resolution copy; " if r["changed"] else
                                "No new higher-resolution copies found; ") + f"{r['upscaled']} of {r['clips']} clip(s) use one"}

        if not _xv.start_job(p, "presenter", job, _xv_log):
            return jsonify({"success": False, "error": "Something is already running for this video."}), 409
        return jsonify({"success": True, **_xv_state(p)})
    if data.get("remove"):
        name = Path(str(data["remove"])).name

        def job(proj, cancel, status):
            h = _xv.remove_clip(proj, name, status)
            return {"message": f"Removed {name}" + ("" if h else "; no presenter clips left"
                                                    + ("; make them again under Presenter" if proj.presenter() else ""))}

        if not _xv.start_job(p, "presenter", job, _xv_log):
            return jsonify({"success": False, "error": "Something is already running for this video."}), 409
        return jsonify({"success": True, **_xv_state(p)})
    source_id = (data.get("source") or "").strip()
    if not source_id:
        with p.lock:
            p.data["host"] = None
        p.save()
        logger.info(f"🧑‍💼 Explainer {pid}: presenter removed")
        return jsonify({"success": True, **_xv_state(p)})
    if source_id == "heygen":
        # Plan a HeyGen presenter: place it on slides and sections now, make
        # the clips for just those stretches later (heygen-make).
        with p.lock:
            if host:
                host["planned"] = True
            else:
                p.data["host"] = _xv.planned_host(data.get("share_new"))
        p.save()
        if not (p.dir / "host" / "still.jpg").is_file():
            _xv_avatar_still(p)
        logger.info(f"🧑‍💼 Explainer {pid}: HeyGen presenter planned (clips made after the storyboard)")
        return jsonify({"success": True, **_xv_state(p)})
    source = next((x for x in _xv_presenters(title, [p.data.get("audio_seconds") or 0]) if x["id"] == source_id), None)
    if source is None:
        return jsonify({"success": False, "error": "That presenter video is no longer in the script folder."}), 400
    share = _xv.host_share_key(data.get("share_new"), (host or {}).get("share"))
    root = _get_run_output_dir(title, create=False)

    def job(proj, cancel, status):
        h = _xv.attach_host(proj, source, root, status, _xv_log, share)
        ups = sum(1 for x in h["parts"] if x.get("upscaled"))
        return {"message": f"Presenter ready: {len(h['parts'])} clip(s) matched to the narration"
                           + (f", {ups} upscaled" if ups else "")}

    if not _xv.start_job(p, "presenter", job, _xv_log):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    return jsonify({"success": True, **_xv_state(p)})


_XV_HG_ID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


def _xv_hg_local(root: Path, video: dict, manifest: dict, vids: list):
    """A copy of this HeyGen video already in the script folder: recorded when
    it was downloaded, or (for ElevenLabs clips this app made before downloads
    were recorded) a heygen/ clip of the same part and length."""
    vid = video.get("id") or ""
    rec = manifest.get(vid)
    if rec and (root / "heygen" / rec["file"]).is_file():
        return root / "heygen" / rec["file"]
    secs = float(video.get("duration") or 0)
    part = re.search(r"\bpart (\d+)\b", video.get("title") or "", re.I)
    for v in vids:
        stem = v["path"].stem
        if secs and abs(v["seconds"] - secs) < 0.12 and v["path"].parent.name == "heygen" \
                and "(elevenlabs audio)" in (video.get("title") or "").lower():
            if (part and f"_part{part.group(1)}of" in stem) or (not part and "_part" not in stem):
                return v["path"]
    return None


@app.route("/api/explainer/heygen-videos", methods=["GET"])
def explainer_heygen_videos():
    """Videos in the user's HeyGen account (newest first, optionally by
    title), each marked when a copy is already in the script folder or is
    in this explainer's presenter footage."""
    title = _xv_title()
    key = _heygen_key()
    if not key:
        return jsonify({"success": False, "needs_key": True, "error": "Add your HeyGen API key in 🔑 API Keys first."}), 400
    params = {"limit": 50}
    q = (request.args.get("q") or "").strip()[:100]
    if q:
        params["title"] = q
    token = (request.args.get("token") or "").strip()
    if token:
        params["token"] = token[:500]
    try:
        r = requests.get(f"{HEYGEN_API_BASE}/v3/videos", headers=_heygen_headers(key), params=params, timeout=30)
    except requests.exceptions.RequestException as e:
        return jsonify({"success": False, "error": _redact_secret(f"Could not reach HeyGen: {e}", key)}), 502
    if r.status_code != 200:
        return jsonify({"success": False, "error": _redact_secret(_heygen_error(r), key)}), 502
    d = r.json() or {}
    root = _get_run_output_dir(title, create=False) if title else None
    manifest = _hg_manifest(root / "heygen") if root else {}
    vids = _xv.local_videos(root) if root else []
    p = _xv_project(title, request.args.get("pid") or "")
    used = {str(Path(x["orig"])) for x in ((p.host() or {}).get("parts") or [])} if p else set()
    out = []
    for v in d.get("data") or []:
        local = _xv_hg_local(root, v, manifest, vids) if root else None
        out.append({"id": v.get("id") or "", "title": v.get("title") or "(untitled)",
                    "seconds": round(float(v.get("duration") or 0), 2), "created": v.get("created_at"),
                    "status": (v.get("status") or "").lower(), "thumb": v.get("thumbnail_url") or "",
                    "local": local.relative_to(root).as_posix() if local else "",
                    "in_video": bool(local and str(local.resolve()) in used)})
    return jsonify({"success": True, "videos": out, "has_more": bool(d.get("has_more")),
                    "next_token": d.get("next_token") or ""})


@app.route("/api/explainer/<pid>/heygen-add", methods=["POST"])
def explainer_heygen_add(pid):
    """Download the picked HeyGen videos into the script folder's heygen/
    (skipping ones already there) and add them to the presenter footage,
    each placed on the narration by its audio."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    p = _xv_project(title, pid)
    if p is None or not (p.dir / "narration.wav").is_file():
        return jsonify({"success": False, "error": "Project not found."}), 404
    ids = [i for i in data.get("ids") or [] if isinstance(i, str) and _XV_HG_ID.match(i)][:30]
    if not ids:
        return jsonify({"success": False, "error": "Tick the HeyGen videos to add."}), 400
    key = _heygen_key()
    if not key:
        return jsonify({"success": False, "needs_key": True, "error": "Add your HeyGen API key in 🔑 API Keys first."}), 400
    root = _get_run_output_dir(title)

    def job(proj, cancel, status):
        folder = root / "heygen"
        manifest, vids, files = _hg_manifest(folder), _xv.local_videos(root), []
        for k, vid in enumerate(ids, 1):
            if cancel.is_set():
                raise _xv.Cancelled()
            r = requests.get(f"{HEYGEN_API_BASE}/v3/videos/{vid}", headers=_heygen_headers(key), timeout=30)
            if r.status_code != 200:
                raise RuntimeError(_redact_secret(_heygen_error(r), key))
            v = {"id": vid, **((r.json() or {}).get("data") or {})}
            local = _xv_hg_local(root, v, manifest, vids)
            if local:
                files.append(local)
                continue
            name = v.get("title") or vid
            if (v.get("status") or "").lower() != "completed" or not v.get("video_url"):
                raise RuntimeError(f"“{name}” is not finished in HeyGen yet ({v.get('status') or 'no status'}).")
            out = folder / (re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_.")[:90] + f"_{vid[:8]}.mp4")
            status("download", f"Downloading “{name}” from HeyGen ({k} of {len(ids)})…", 0.05 + 0.6 * (k - 1) / len(ids))
            _hg_download(v["video_url"], out)
            _hg_manifest_add(folder, vid, out, name)
            logger.info(f"⬇️ HeyGen video saved for the explainer: {out} ({out.stat().st_size / 1048576:.0f} MB)")
            files.append(out)
        vids = _xv.local_videos(root)
        items = [i for i in (_xv.clip_item(f, vids) for f in files) if i]
        before = len((proj.host() or {}).get("parts") or [])
        h = _xv.attach_clips(proj, items, status, _xv_log)
        added = len(h["parts"]) - before
        return {"message": f"{added} clip(s) added to the presenter footage"
                           + (f"; {len(h['refused'])} refused: {h['refused'][0]}" if h.get("refused") else "")}

    if not _xv.start_job(p, "presenter", job, _xv_log):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    logger.info(f"🧑‍💼 Explainer {pid}: adding {len(ids)} HeyGen video(s) to the presenter footage")
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/topaz", methods=["POST"])
def explainer_topaz(pid):
    """Upscale the presenter clips that are not 4K yet (or have a copy from a
    lesser Topaz model) with the chosen Topaz model. Without "confirm",
    returns the clips and an estimate only (nothing is sent)."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    p = _xv_project(title, pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    host = p.host()
    if not host:
        return jsonify({"success": False, "error": "Add presenter clips first."}), 400
    key = _topaz_key()
    model = data.get("model") if data.get("model") in _xv.TOPAZ_MODELS else _xv.TOPAZ_MODEL
    todo = _xv.topaz_todo(host, model)
    quotes = []
    for x in todo:
        info = _xv.probe_video(Path(x["orig"])) or {}
        quotes.append({"name": Path(x["orig"]).name, "seconds": x["seconds"], "height": x.get("h"),
                       "redo": _xv.topaz_model_of(x["file"]),
                       **_xv.topaz_quote(x["seconds"], info.get("fps") or HEYGEN_FPS, model)})
    quote = {"clips": quotes, "credits": sum(q["credits"] for q in quotes),
             "dollars": round(sum(q["dollars"] for q in quotes), 2), "has_key": bool(key),
             "model": model, "label": _xv.TOPAZ_MODELS[model]["label"]}
    if key and not data.get("confirm"):
        bal = _xv.topaz_balance(key)
        if bal:
            quote["available"] = bal.get("available_credits")
            quote["reserved"] = bal.get("reserved_credits")
            # The clips that fit the balance, in order (each with a 10% margin over the estimate).
            left, fits = quote["available"] or 0, []
            for q in quotes:
                if q["credits"] * 1.1 <= left:
                    fits.append(q["name"])
                    left -= q["credits"] * 1.1
            quote["fits"] = fits
    if not data.get("confirm"):
        return jsonify({"success": True, "quote": quote})
    if not key:
        return jsonify({"success": False, "needs_key": True, "error": "Add your Topaz API key in 🔑 API Keys first."}), 400
    if not todo:
        return jsonify({"success": False, "error": "Every presenter clip is already 4K."}), 400
    if _xv.job_running(p.id):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    root = _get_run_output_dir(title, create=False)

    names = [str(n) for n in data.get("names") or [] if isinstance(n, str)][:20] or None

    def job(proj, cancel, status):
        r = _xv.presenter_topaz(proj, key, root, status, cancel, _xv_log, names=names, model=model)
        return {"message": r["message"]}

    if not _xv.start_job(p, "topaz", job, _xv_log):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    picked = [q for q in quotes if not names or q["name"] in names]
    logger.info(f"⬆️ Explainer {pid}: upscaling {len(picked)} presenter clip(s) to 4K with Topaz {quote['label']} "
                f"(about {sum(q['credits'] for q in picked)} credits, ${sum(q['dollars'] for q in picked):.2f})")
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/heygen-options", methods=["GET"])
def explainer_heygen_options():
    """Your HeyGen templates (whose avatar speaks the presenter clips), the
    saved choice, and whether Topaz can upscale the clips."""
    key = _heygen_key()
    saved = _load_scriptcraft_settings()
    out = {"success": True, "templates": [], "resolutions": list(HEYGEN_RESOLUTIONS), "topaz": bool(_topaz_key()),
           "template_id": saved.get("heygen_audio_template_id") or "",
           "resolution": saved.get("heygen_audio_resolution") or "1080p"}
    if not key:
        out.update(success=False, needs_key=True, error="Add your HeyGen API key in 🔑 API Keys first.")
        return jsonify(out), 400
    try:
        tpls = _heygen_v3_list_all("/v3/templates", key)
        out["templates"] = [{"id": t.get("id"), "name": t.get("name") or t.get("id"),
                             "thumbnail_url": t.get("thumbnail_url") or ""} for t in tpls if t.get("id")]
        return jsonify(out)
    except requests.exceptions.HTTPError as e:
        out.update(success=False, error=_redact_secret(_heygen_error(e.response), key))
        return jsonify(out), 502
    except Exception as e:
        out.update(success=False, error=_redact_secret(str(e), key))
        return jsonify(out), 500


def _xv_make_clips(proj, cancel, status, *, key: str, avatar: dict, resolution: str, spans: list, audio: Path,
                   title: str, root: Path, topaz_key: str = "", model: str = _xv.TOPAZ_MODEL) -> dict:
    """The heygen-make job: cut each span out of the MP3 (voiceover/clips/),
    have HeyGen render them (heygen/…_presenter_<stamp>_NN_at<m>m<ss>s.mp4),
    place each clip where its audio was cut, then upscale the new clips
    with Topaz when topaz_key is given."""
    clip_dir = audio.parent / "clips"
    clip_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{_safe_title_for_paths(title) or 'Video'}_presenter_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    clips = []
    status("heygen", f"Cutting {len(spans)} stretch(es) out of the narration…", 0.01)
    for i, (a, b) in enumerate(spans, 1):
        name = f"{stem}_{i:02d}_at{int(a // 60)}m{int(a % 60):02d}s"
        af = clip_dir / f"{name}.mp3"
        _cut_audio(audio, a, b, af)
        if af.stat().st_size > HEYGEN_AUDIO_MAX_BYTES:
            raise RuntimeError(f"{af.name} is {af.stat().st_size / 1048576:.0f} MB; HeyGen takes up to "
                               f"{HEYGEN_AUDIO_MAX_BYTES // 1048576} MB of audio per video.")
        clips.append({"audio": af, "video": root / "heygen" / f"{name}.mp4", "start": a, "end": b,
                      "title": f"{title} (ElevenLabs audio) presenter {_xv.fmt_secs(a)}-{_xv.fmt_secs(b)}",
                      "label": f"clip {i}/{len(spans)} ({_xv.fmt_secs(a)}-{_xv.fmt_secs(b)})"})
    _hg_render_clips(key, avatar, resolution, clips, status, cancel)
    done = [c for c in clips if c["status"] == "done"]
    failed = [c for c in clips if c["status"] != "done"]
    for c in failed:
        _xv_log(f"⚠️ HeyGen {c['label']} failed: {c['error']}", "warning")
    if not done:
        raise RuntimeError("; ".join(f"HeyGen {c['label']}: {c['error']}" for c in failed) or "No clips were made")
    items = []
    for c in done:
        it = _xv.clip_item(c["video"])
        if it:
            items.append({**it, "at": c["start"]})
    h = _xv.attach_clips(proj, items, status, _xv_log)
    msg = f"{len(done)} HeyGen clip(s) made and placed ({_xv.fmt_secs(sum(c['end'] - c['start'] for c in done))})"
    if failed:
        msg += f"; {len(failed)} failed: {failed[0]['label']}: {failed[0]['error']}"
    if h.get("refused"):
        msg += f"; refused: {h['refused'][0]}"
    if topaz_key:
        r = _xv.presenter_topaz(proj, topaz_key, root, status, cancel, _xv_log,
                                names=[c["video"].name for c in done], model=model)
        msg += "; " + r["message"]
    return {"message": msg}


@app.route("/api/explainer/<pid>/heygen-make", methods=["POST"])
def explainer_heygen_make(pid):
    """Make HeyGen presenter clips for only the stretches of narration where
    the storyboard shows the presenter and no clip covers it yet: each
    stretch of the ElevenLabs MP3 (whole sentences, padded and merged, see clip_spans) is
    spoken by a template's avatar, placed where it was cut, and upscaled
    with Topaz when asked. Without "confirm", returns what would be made."""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    p = _xv_project(title, pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    if not p.presenter():
        return jsonify({"success": False, "error": "Plan the presenter first."}), 400
    audio = _voiceover_dir(title) / Path(p.data.get("voiceover") or "-").name
    if not audio.is_file():
        return jsonify({"success": False, "error": "The ElevenLabs MP3 this video was built on is no longer in "
                        "the script folder's voiceover/."}), 400
    gaps = p.missing(p.compile())
    spans = _xv.clip_spans(gaps, float(p.data.get("audio_seconds") or 0), timeline=p.timeline())
    model = data.get("model") if data.get("model") in _xv.TOPAZ_MODELS else _xv.TOPAZ_MODEL
    upscale = bool(data.get("upscale"))
    tq = [_xv.topaz_quote(b - a, HEYGEN_FPS, model) for a, b in spans]
    quote = {"gaps": gaps, "spans": spans, "seconds": round(sum(b - a for a, b in spans), 1), "upscale": upscale,
             "model": model, "label": _xv.TOPAZ_MODELS[model]["label"],
             "credits": sum(q["credits"] for q in tq), "dollars": round(sum(q["dollars"] for q in tq), 2)}
    if not data.get("confirm"):
        return jsonify({"success": True, "quote": quote})
    if not spans:
        return jsonify({"success": False, "error": "Every stretch that shows the presenter already has a clip."}), 400
    key = _heygen_key()
    if not key:
        return jsonify({"success": False, "needs_key": True, "error": "Add your HeyGen API key in 🔑 API Keys first."}), 400
    template_id = (data.get("template_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", template_id):
        return jsonify({"success": False, "error": "Pick a HeyGen template first."}), 400
    resolution = (data.get("resolution") or "1080p").strip()
    if resolution not in HEYGEN_RESOLUTIONS:
        return jsonify({"success": False, "error": f"Unknown resolution: {resolution}"}), 400
    tkey = _topaz_key() if upscale else ""
    if upscale and not tkey:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your Topaz API key in 🔑 API Keys to upscale the clips."}), 400
    if _xv.job_running(p.id):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    try:
        avatar = _heygen_template_avatar(key, template_id)
    except Exception as e:
        return jsonify({"success": False, "error": _redact_secret(str(e), key)}), 502
    settings = _load_scriptcraft_settings()
    settings.update(heygen_audio_template_id=template_id, heygen_audio_resolution=resolution)
    _save_scriptcraft_settings(settings)
    root = _get_run_output_dir(title)

    def job(proj, cancel, status):
        return _xv_make_clips(proj, cancel, status, key=key, avatar=avatar, resolution=resolution, spans=spans,
                              audio=audio, title=title, root=root, topaz_key=tkey, model=model)

    if not _xv.start_job(p, "heygen", job, _xv_log):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    logger.info(f"🎬 Explainer {pid}: making {len(spans)} HeyGen presenter clip(s), {_xv.fmt_secs(quote['seconds'])} "
                f"of the {_xv.fmt_secs(p.data.get('audio_seconds') or 0)} narration ("
                + ", ".join(f"{_xv.fmt_secs(a)}-{_xv.fmt_secs(b)}" for a, b in spans)
                + f"), template {avatar['template_name']!r} → avatar {avatar['avatar_name']!r}, {resolution}"
                + (f"; then Topaz {quote['label']} (about {quote['credits']} credits, ${quote['dollars']:.2f})"
                   if upscale else ""))
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/sections", methods=["POST"])
def explainer_sections(pid):
    """Save the presenter sections the user placed: [{t0, t1, layout}] on the
    narration timeline (before any clip exists for a planned HeyGen
    presenter). No Claude call; the approval is cleared."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    host = p.presenter()
    if not host:
        return jsonify({"success": False, "error": "Add the presenter first."}), 400
    if _xv.job_running(p.id):
        return jsonify({"success": False, "error": "Wait for the running job to finish."}), 409
    secs = _xv.clean_sections(data.get("sections") or [], float(p.data.get("audio_seconds") or 0) + _xv.TAIL)
    cover = _xv.host_coverage(host)
    bare = [x for x in secs if not any(a - 0.05 <= x["t0"] and x["t1"] <= b + 0.05 for a, b in cover)]
    with p.lock:
        host["sections"] = secs
        p.data["approved"] = None
    p.save()
    out = _xv_state(p)
    if bare:
        out["warning"] = ("No presenter clip yet for " + ", ".join(
            f"{_xv.fmt_secs(x['t0'])}–{_xv.fmt_secs(x['t1'])}" for x in bare)
            + (": make the HeyGen clips once the storyboard is set." if host.get("planned")
               else ": add the clip that covers it."))
    return jsonify({"success": True, **out})


@app.route("/api/explainer/<pid>/transitions", methods=["POST"])
def explainer_transitions(pid):
    """Global strength (off / subtle / full) and a per-slide auto, none, or style."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    if _xv.job_running(p.id):
        return jsonify({"success": False, "error": "Wait for the running job to finish."}), 409
    if "mode" in data and data.get("mode") not in _xv.TRANSITION_MODES:
        return jsonify({"success": False, "error": "Transitions are off, subtle, or full."}), 400
    if "sfx" in data:         # click sounds on checkmarks and list items
        with p.lock:
            p.data["sfx"] = data.get("sfx") not in (False, "false", 0, "0", None)
        p.save()
        logger.info(f"🔊 Explainer {pid}: click sounds {'on' if p.data['sfx'] else 'off'}")
        if not any(k in data for k in ("mode", "from", "fx", "dur")):
            return jsonify({"success": True, **_xv_state(p)})
    if "fx" in data and str(data.get("fx") or "").strip().lower() not in _xv.SLIDE_FX_CHOICES:
        return jsonify({"success": False, "error": "Unknown transition."}), 400
    if "dur" in data and str(data.get("dur") or "").strip().lower() not in _xv.GAP_DURS:
        return jsonify({"success": False, "error": "Duration is short, normal, or long."}), 400
    with p.lock:
        if "mode" in data:
            p.data["transition_mode"] = data["mode"]
        frm, to = str(data.get("from") or ""), str(data.get("to") or "")
        if frm and to:
            gaps = _xv.normalize_gaps(p.data.get("gap_fx"))
            # A legacy per-slide choice is moved onto the boundary into that slide.
            if p.data.get("slide_fx"):
                try:
                    slides = (p.compile().get("slides") or [])
                except Exception:
                    slides = []
                for key, val in _xv.migrate_slide_fx(slides, p.data.get("slide_fx")).items():
                    gaps.setdefault(key, val)
                p.data.pop("slide_fx", None)
            key = _xv.boundary_key(frm, to)
            fx = str(data.get("fx") or "auto").strip().lower()
            if fx == "auto":
                gaps.pop(key, None)
            else:
                gaps[key] = {"fx": fx, "dur": _xv.gap_dur_key(data.get("dur"))}
            p.data["gap_fx"] = gaps
    p.save()
    logger.info(f"✨ Explainer {pid}: transitions {p.data.get('transition_mode') or 'full'}"
                + (f", {data.get('from')} → {data.get('to')} {data.get('fx')}" if data.get("from") else ""))
    return jsonify({"success": True, **_xv_state(p)})


def _xv_save_bookend_upload(kind: str, src: Path, *, start=0, end=None, audio="clip", label="", root=None):
    return _xv.save_channel_bookend(kind, src, start=start, end=end, audio=audio, label=label, root=root)


@app.route("/api/explainer/channel/<kind>/file", methods=["GET"])
def explainer_channel_file(kind):
    if kind not in ("intro", "end"):
        return jsonify({"success": False, "error": "Unknown clip."}), 404
    spec = _xv.load_channel_bookend(kind)
    path = Path(spec.get("file") or "")
    if not path.is_file():
        return jsonify({"success": False, "error": "No channel clip yet."}), 404
    return send_file(path, conditional=True)


@app.route("/api/explainer/channel/<kind>", methods=["POST"])
def explainer_channel_upload(kind):
    """Save the reusable intro or end clip for every project."""
    if kind not in ("intro", "end"):
        return jsonify({"success": False, "error": "Unknown clip."}), 404
    import shutil
    import tempfile
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"success": False, "error": "Choose a video file."}), 400
    suffix = Path(upload.filename).suffix.lower()
    if suffix not in _xv.UPLOAD_EXTS and suffix != ".mp4":
        return jsonify({"success": False, "error": "Upload an mp4, mov, webm or m4v."}), 400
    tmp = Path(tempfile.mkdtemp(prefix="xv-book-")) / f"up{suffix}"
    upload.save(tmp)
    try:
        _xv.save_channel_bookend(kind, tmp, start=request.form.get("start") or 0,
                                 end=request.form.get("end") or None,
                                 audio=request.form.get("audio") or "clip",
                                 label=request.form.get("label") or "")
    except _xv.YoutubeError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    finally:
        shutil.rmtree(tmp.parent, ignore_errors=True)
    return jsonify({"success": True, "kind": kind})


@app.route("/api/explainer/<pid>/bookend", methods=["POST"])
def explainer_bookend(pid):
    """Per-project intro or end clip: channel, a file of its own, or off."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    kind = "end" if data.get("kind") == "end" else "intro"
    saved = dict(((p.data.get("bookends") or {}).get(kind) or {}))
    if "source" in data:
        if data.get("source") not in ("channel", "custom", "off"):
            return jsonify({"success": False, "error": "Use channel, this project, or off."}), 400
        saved["source"] = data["source"]
    if "audio" in data:
        if data.get("audio") not in _xv.BOOKEND_AUDIO:
            return jsonify({"success": False, "error": "Audio is clip, mute, or mix."}), 400
        saved["audio"] = data["audio"]
    if "volume" in data:     # dB on top of matching the narration's loudness
        try:
            saved["volume"] = _xv.bookend_volume({"volume": float(data.get("volume") or 0)})
        except (TypeError, ValueError):
            return jsonify({"success": False, "error": "The volume is a number of dB."}), 400
    if "start" in data or "end" in data:
        spec = _xv.resolve_bookend(p.data, kind)
        dur = float(spec.get("seconds") or 0)
        try:
            a, b = _xv.clamp_trim(data.get("start", saved.get("start") or 0),
                                  data.get("end", saved.get("end")), dur or 0.2)
        except (TypeError, ValueError):
            return jsonify({"success": False, "error": "Those times are not numbers."}), 400
        saved["start"], saved["end"] = a, b
    if kind == "intro" and "after" in data:
        saved["after"] = str(data.get("after") or "")[:40]
    if data.get("move") in ("earlier", "later") and kind == "intro":
        try:
            slides = [s for s in (p.compile().get("slides") or []) if s.get("id") != _xv.INTRO_ID]
        except Exception:
            slides = []
        ids = [s.get("id") for s in slides if s.get("id") != _xv.END_ID]
        current = saved.get("after") or ""
        if not current and ids:
            current = ids[_xv.intro_anchor_index(slides, None)]
        if current in ids:
            i = ids.index(current)
            nxt = i - 1 if data["move"] == "earlier" else i + 1
            if 0 <= nxt < len(ids):
                saved["after"] = ids[nxt]
    books = dict(p.data.get("bookends") or {})
    books[kind] = saved
    p.data["bookends"] = books
    p.save()
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/bookend-file", methods=["POST"])
def explainer_bookend_file(pid):
    """A per-project intro or end clip, instead of the channel one."""
    p = _xv_project(_xv_title(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    kind = "end" if request.form.get("kind") == "end" else "intro"
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"success": False, "error": "Choose a video file."}), 400
    suffix = Path(upload.filename).suffix.lower()
    if suffix not in _xv.UPLOAD_EXTS and suffix != ".mp4":
        return jsonify({"success": False, "error": "Upload an mp4, mov, webm or m4v."}), 400
    folder = p.dir / "working"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{kind}{suffix if suffix == '.mp4' else '.mp4'}"
    tmp = folder / f"{kind}.upload{suffix}"
    upload.save(tmp)
    try:
        info = _xv.probe_video(tmp) or {}
        if suffix != ".mp4":
            _xv._run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp),
                      "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(dest)])
            tmp.unlink(missing_ok=True)
        else:
            tmp.replace(dest)
        seconds = float((info or {}).get("seconds") or _xv.media_seconds(dest))
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400
    books = dict(p.data.get("bookends") or {})
    books[kind] = {"source": "custom", "file": f"working/{dest.name}", "seconds": seconds,
                   "start": 0, "end": seconds, "audio": "clip",
                   "label": "Intro" if kind == "intro" else "End clip"}
    p.data["bookends"] = books
    p.save()
    return jsonify({"success": True, **_xv_state(p)})


def _xv_filmstrip(src: Path, folder: Path) -> list:
    folder.mkdir(parents=True, exist_ok=True)
    frames = sorted(folder.glob("f*.jpg"))
    if frames:
        return frames
    dur = _xv.media_seconds(src) or 1
    count = 8
    every = max(0.2, dur / count)
    _xv._run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
              "-vf", f"fps=1/{every:.3f},scale=160:90", "-frames:v", str(count), str(folder / "f%02d.jpg")])
    return sorted(folder.glob("f*.jpg"))


@app.route("/api/explainer/<pid>/filmstrip", methods=["GET"])
def explainer_filmstrip(pid):
    """JPEG thumbs across a project video, for the trimmer."""
    p = _xv_project(_xv_title(), pid)
    rel = request.args.get("path") or ""
    if p is None or not rel or rel.split("/")[0] not in _XV_FILE_DIRS:
        return jsonify({"success": False, "error": "File not found."}), 404
    path = (p.dir / rel).resolve()
    if not path.is_file():
        return jsonify({"success": False, "error": "File not found."}), 404
    folder = p.dir / "working" / "filmstrip" / _xv.slug(rel)[:40]
    frames = _xv_filmstrip(path, folder)
    title = urllib.parse.quote(p.data.get("title") or "")
    urls = [f"/api/explainer/{pid}/file?title={title}&path={urllib.parse.quote(str(f.relative_to(p.dir)))}"
            for f in frames]
    return jsonify({"success": True, "seconds": _xv.media_seconds(path), "frames": urls})


@app.route("/api/explainer/channel/<kind>/filmstrip", methods=["GET"])
def explainer_channel_filmstrip(kind):
    if kind not in ("intro", "end"):
        return jsonify({"success": False, "error": "Unknown clip."}), 404
    spec = _xv.load_channel_bookend(kind)
    path = Path(spec.get("file") or "")
    if not path.is_file():
        return jsonify({"success": False, "error": "No channel clip yet."}), 404
    folder = path.parent / "filmstrip" / kind
    frames = _xv_filmstrip(path, folder)
    urls = [f"/api/explainer/channel/{kind}/thumb?i={i}" for i in range(len(frames))]
    return jsonify({"success": True, "seconds": _xv.media_seconds(path), "frames": urls})


@app.route("/api/explainer/channel/<kind>/thumb", methods=["GET"])
def explainer_channel_thumb(kind):
    if kind not in ("intro", "end"):
        return jsonify({"success": False, "error": "Unknown clip."}), 404
    frames = sorted((_xv.channel_root() / "filmstrip" / kind).glob("f*.jpg"))
    try:
        i = int(request.args.get("i") or 0)
    except ValueError:
        i = 0
    if i < 0 or i >= len(frames):
        return jsonify({"success": False, "error": "No thumbnail."}), 404
    return send_file(frames[i], conditional=True)


@app.route("/api/explainer/<pid>/layout", methods=["POST"])
def explainer_layout(pid):
    """Show the presenter on one slide (full, left, right, pip, or a corner
    window on a laptop or a computer screen: pip:laptop, pip:monitor) or not:
    a new version, no Claude call."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    if _xv.job_running(p.id):
        return jsonify({"success": False, "error": "Wait for the running job to finish."}), 409
    layout = str(data.get("host") or "")
    if layout and not _xv.split_layout(layout)[0]:
        return jsonify({"success": False, "error": "Unknown presenter layout."}), 400
    if layout and not p.presenter():
        return jsonify({"success": False, "error": "Add the presenter video first."}), 400
    try:
        n = _xv.set_slide_host(p, str(data.get("slide") or ""), layout)
    except RuntimeError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    logger.info(f"🧑‍💼 Explainer version {n}: {data.get('slide')} presenter {layout or 'off'}")
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/clip-scene", methods=["POST"])
def explainer_clip_scene(pid):
    """🎙️ A scene from a clip's own words: {slide, style: flat | 3d} transcribes the
    slide's clip (ElevenLabs, cached) and has Claude make the slide on those words;
    {action: "remove"} takes a video slide's scene off."""
    import explainer_clipscene as _xc
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    if _xv.job_running(p.id):
        return jsonify({"success": False, "error": "Wait for the running job to finish."}), 409
    slide = str(data.get("slide") or "").strip()
    if (data.get("action") or "") == "place":        # 📐 Arrange: a video slide's clip in any spot
        try:
            _xc.set_video_place(p, slide, str(data.get("place") or "").strip())
        except _xc.ClipSceneError as e:
            return jsonify({"success": False, "error": str(e)}), 400
        _xv_log(f"📐 {slide}: clip → {_xv.SPOT_LABELS.get(data.get('place'), data.get('place'))}")
        return jsonify({"success": True, **_xv_state(p)})
    if (data.get("action") or "") == "remove":
        try:
            msg = _xc.remove_scene(p, slide)
        except _xc.ClipSceneError as e:
            return jsonify({"success": False, "error": str(e)}), 400
        _xv_log(f"🎙️ {slide}: {msg}")
        return jsonify({"success": True, "message": msg, **_xv_state(p)})
    if not _xc.clip_of(p, slide):
        return jsonify({"success": False, "error": "That slide has no clip playing with its sound on."}), 400
    style = "3d" if data.get("style") == "3d" else "flat"
    key = _eleven_key()
    if not key and not _xc.cached_words(p, _xc.clip_of(p, slide)["clip"]):
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your ElevenLabs API key in 🔑 API Keys first: it transcribes the clip."}), 400
    client = _get_anthropic_client(timeout=900.0)
    if client is None:
        return jsonify({"success": False, "needs_key": True, **_xv_state(p),
                        "error": "Add your Anthropic API key in 🔑 API Keys first."}), 400

    def job(proj, cancel, status):
        return _xc.make_scene(proj, client, cancel, status, _xv_log, slide_id=slide, style=style, eleven_key=key)

    if not _xv.start_job(p, "clipscene", job, _xv_log):
        return jsonify({"success": False, **_xv_state(p),
                        "error": "Something is already running for this video. Try again when it is done."}), 409
    _xv_log(f"🎙️ Explainer: scene from the clip's words on {slide} ({style})")
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/slide-spot", methods=["POST"])
def explainer_slide_spot(pid):
    """📐 Arrange: where one slide itself goes (a spot), or "" for Auto (beside
    its presenter, clip and picture). No new version, no Claude call."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    slide = str(data.get("slide") or "").strip()
    if slide not in {m["id"] for m in p.compile().get("slides") or []}:
        return jsonify({"success": False, "error": "That slide is not in this version."}), 400
    spot = str(data.get("spot") or "").strip()
    try:
        _xv.set_slide_spot(p, slide, spot)
    except _xv.PhotoError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    _xv_log(f"📐 Slide {slide}: {_xv.SPOT_LABELS.get(spot, 'Auto').lower()}")
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/extend", methods=["POST"])
def explainer_extend(pid):
    """Plan and write the rest of the video around the refined test clip."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    if not p.span():
        return jsonify({"success": False, "error": "This video already covers the whole narration."}), 400
    client = _get_anthropic_client(timeout=900.0)
    if client is None:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your Anthropic API key in 🔑 API Keys first."}), 400

    def job(proj, cancel, status):
        return _xv.extend(proj, client, cancel, status, _xv_log)

    if not _xv.start_job(p, "extend", job, _xv_log):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    logger.info(f"🧩 Explainer {pid}: building the rest of the video around the test clip")
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/regenerate", methods=["POST"])
def explainer_regenerate(pid):
    """A fresh take on the test clip in the same project (new plan and slides,
    same or new stretch); logos, images, clips and values stay."""
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None or not p.data.get("current"):
        return jsonify({"success": False, "error": "Project not found."}), 404
    if not p.span():
        return jsonify({"success": False, "error": "This video covers the whole narration; use Whole video in "
                                                   "the notes box to rewrite it."}), 400
    try:
        start = float(data.get("start") if data.get("start") is not None else p.span()[0])
        minutes = float(data.get("minutes") or (p.span()[1] - p.span()[0]) / 60)
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "The start and length must be numbers."}), 400
    total = float(p.data.get("audio_seconds") or 0)
    if not (0 <= start < max(1.0, total - 5)) or not (0.5 <= minutes <= 10):
        return jsonify({"success": False, "error": "Start inside the narration, 0.5 to 10 minutes long."}), 400
    notes = (data.get("notes") or "").strip()[:2000]
    client = _get_anthropic_client(timeout=900.0)
    if client is None:
        return jsonify({"success": False, "needs_key": True,
                        "error": "Add your Anthropic API key in 🔑 API Keys first."}), 400

    def job(proj, cancel, status):
        return _xv.regenerate_test(proj, client, cancel, status, _xv_log, start=start, minutes=minutes, notes=notes)

    if not _xv.start_job(p, "rebuild", job, _xv_log):
        return jsonify({"success": False, "error": "Something is already running for this video."}), 409
    logger.info(f"🔁 Explainer {pid}: regenerating the test clip from {_xv.fmt_secs(start)} for {minutes:g} min"
                + (f" with notes: {notes[:120]!r}" if notes else ""))
    return jsonify({"success": True, **_xv_state(p)})


@app.route("/api/explainer/<pid>/cancel", methods=["POST"])
def explainer_cancel(pid):
    data = request.get_json(silent=True) or {}
    p = _xv_project((data.get("title") or "").strip(), pid)
    if p is None:
        return jsonify({"success": False, "error": "Project not found."}), 404
    return jsonify({"success": _xv.cancel_job(p.id)})


@app.route("/api/grok/test-video", methods=["POST"])
def grok_test_video_generate():
    """Generate a single Grok test video from a prompt and return a local preview path."""
    try:
        data = request.get_json() or {}
        prompt = (data.get("prompt") or "").strip()
        duration = int(data.get("duration") or 6)
        aspect_ratio = data.get("aspect_ratio") or "16:9"
        resolution = data.get("resolution") or "480p"

        if not prompt:
            return jsonify({"success": False, "error": "Prompt is required"}), 400

        duration = max(1, min(15, duration))

        xai_api_key = _effective_key(data.get("api_key"), "grok_api_key", "XAI_API_KEY")
        if not xai_api_key or xai_api_key == "your-xai-api-key-here":
            return jsonify({
                "success": False,
                "error": "Grok API key is missing. Enter it in the Web GUI Grok Key field (or set XAI_API_KEY)."
            }), 400

        import xai_sdk
        import certifi
        import datetime as dt

        logger.info("🤖 Grok test video request started")
        logger.info(f"🤖 Prompt: {prompt[:180]}")
        logger.info(
            f"🤖 Settings: duration={duration}, aspect_ratio={aspect_ratio}, resolution={resolution}")

        client = xai_sdk.Client(api_key=xai_api_key)
        response = client.video.generate(
            prompt=_grok_prompt_no_audio(prompt),
            model="grok-imagine-video",
            duration=duration,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
        )

        broll_videos_dir = Path.home() / "Dev" / "brollvideos"
        broll_videos_dir.mkdir(parents=True, exist_ok=True)

        timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_prompt = "".join(c if c.isalnum() else "_" for c in prompt)[
            :40].strip("_")
        if not safe_prompt:
            safe_prompt = "test_video"
        filename = f"grok_test_{timestamp}_{safe_prompt}.mp4"
        local_path = broll_videos_dir / filename

        with requests.get(response.url, stream=True, timeout=180, verify=certifi.where()) as dl_resp:
            dl_resp.raise_for_status()
            with open(local_path, "wb") as out_file:
                for chunk in dl_resp.iter_content(chunk_size=8192):
                    if chunk:
                        out_file.write(chunk)

        logger.info(f"✅ Grok test video saved: {local_path}")

        return jsonify({
            "success": True,
            "filename": filename,
            "video_path": f"/broll-videos/{filename}",
            "source_url": response.url,
            "duration": getattr(response, "duration", duration),
            "model": getattr(response, "model", "grok-imagine-video"),
            "respect_moderation": getattr(response, "respect_moderation", None),
        })

    except Exception as e:
        err_text = _grok_error_text(e)[0]
        logger.error(f"❌ Grok test video generation failed: {err_text}")
        return jsonify({"success": False, "error": err_text}), 500


@app.route("/api/cancel-workflow/<session_id>", methods=["POST"])
def api_cancel_workflow(session_id):
    """Kill an in-flight script-creation / script-processing workflow.

    Strategy:
      1. Trip every fine-grained sub-stage cancel event (B-roll images,
         thumbnails, Grok videos) so any tight loop bails immediately.
      2. Set the whole-workflow Event for any cooperative checks added later.
      3. Call ``task.cancel()`` on the asyncio task from its own event loop
         (via ``call_soon_threadsafe``) — this raises ``CancelledError`` at
         the next ``await`` point inside the AutoGen workflow, unwinding it.
      4. Push a terminal 🛑 update to the SSE stream so the UI closes cleanly.

    Honest caveat: a synchronous LLM call already in flight will not be
    interrupted mid-request — cancel takes effect at the next await boundary.
    """
    try:
        # 1. Sub-stage cancel events.
        for evt_dict in (broll_image_cancel_events,
                         thumbnail_cancel_events,
                         grok_video_cancel_events):
            evt = evt_dict.get(session_id)
            if evt is None:
                evt = _threading.Event()
                evt_dict[session_id] = evt
            evt.set()

        # 2. Whole-workflow event mirror.
        wf_evt = workflow_cancel_events.get(session_id)
        if wf_evt is None:
            wf_evt = _threading.Event()
            workflow_cancel_events[session_id] = wf_evt
        wf_evt.set()

        # 3. Cancel the asyncio task on its own loop.
        loop = workflow_loops.get(session_id)
        task = workflow_async_tasks.get(session_id)
        cancelled_task = False
        if loop is not None and task is not None and not task.done():
            try:
                loop.call_soon_threadsafe(task.cancel)
                cancelled_task = True
            except Exception as ce:
                logger.warning(f"⚠️ Could not schedule task.cancel for {session_id}: {ce}")

        # 4. Notify the UI via SSE and mark stream done.
        streamer = progress_streams.get(session_id)
        if streamer is not None:
            try:
                streamer.send_update(
                    "🛑 Cancelled by user — stopping agents…", 100
                )
            except Exception as se:
                logger.warning(f"⚠️ Could not push cancel message: {se}")

        logger.info(
            f"🛑 Workflow cancel requested for session {session_id} "
            f"(task_cancel_scheduled={cancelled_task})"
        )
        return jsonify({
            "success": True,
            "session_id": session_id,
            "task_cancel_scheduled": cancelled_task,
        })
    except Exception as e:
        logger.error(f"❌ Failed to cancel workflow {session_id}: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/cancel-broll-images/<session_id>", methods=["POST"])
def api_cancel_broll_images(session_id):
    """Signal the in-flight B-roll image generation loop to stop ASAP and return what was produced so far."""
    try:
        evt = broll_image_cancel_events.get(session_id)
        if evt is None:
            # Pre-create the event in case the request races image generation startup.
            evt = _threading.Event()
            broll_image_cancel_events[session_id] = evt
        evt.set()
        logger.info(
            f"🛑 B-roll image generation cancel requested for session {session_id}")
        return jsonify({"success": True, "session_id": session_id})
    except Exception as e:
        logger.error(f"❌ Failed to cancel B-roll image generation: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/cancel-thumbnails/<session_id>", methods=["POST"])
def api_cancel_thumbnails(session_id):
    """Signal in-flight thumbnail generation to stop and keep partial results."""
    try:
        evt = thumbnail_cancel_events.get(session_id)
        if evt is None:
            # Pre-create in case cancel arrives before generation fully starts.
            evt = _threading.Event()
            thumbnail_cancel_events[session_id] = evt
        evt.set()
        logger.info(
            f"🛑 Thumbnail generation cancel requested for session {session_id}")
        return jsonify({"success": True, "session_id": session_id})
    except Exception as e:
        logger.error(f"❌ Failed to cancel thumbnail generation: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/extract-docx", methods=["POST"])
def api_extract_docx():
    """Extract plain text from an uploaded .docx file so the front-end can load Word scripts."""
    try:
        upload = request.files.get("file")
        if upload is None or not upload.filename:
            return jsonify({"success": False, "error": "No file uploaded"}), 400

        name_lower = upload.filename.lower()
        if not (name_lower.endswith(".docx") or name_lower.endswith(".doc")):
            return jsonify({"success": False, "error": "Only .docx files are supported"}), 400
        if name_lower.endswith(".doc") and not name_lower.endswith(".docx"):
            return jsonify({"success": False, "error": "Legacy .doc not supported. Please save as .docx first."}), 400

        try:
            from docx import Document  # python-docx
        except ImportError as e:
            return jsonify({"success": False, "error": f"python-docx not installed: {e}"}), 500

        import io
        data = upload.read()
        doc = Document(io.BytesIO(data))

        def _para_text(para):
            """Extract paragraph text, preserving soft line-breaks (<w:br>) as \\n."""
            parts = []
            for node in para._p.iter():
                local = node.tag.split(
                    "}")[-1] if "}" in node.tag else node.tag
                if local == "br":
                    br_type = node.get(
                        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type", "")
                    if br_type not in ("page", "column"):
                        parts.append("\n")
                elif local == "t":
                    parts.append(node.text or "")
            return "".join(parts).rstrip()

        lines = []
        for para in doc.paragraphs:
            raw = _para_text(para)
            style = (para.style.name or "") if para.style else ""
            # A paragraph may itself contain soft-return-separated sub-lines
            sub_lines = raw.split("\n")
            first = True
            for sub in sub_lines:
                sub = sub.rstrip()
                if first and sub and style.startswith("Heading"):
                    try:
                        level = int(style.split()[-1])
                    except (ValueError, IndexError):
                        level = 1
                    level = max(1, min(level, 6))
                    lines.append(("#" * level) + " " + sub)
                else:
                    lines.append(sub)
                first = False

        # Append tables as GitHub-flavored Markdown pipe tables (with a header
        # separator row) so downstream parsers — the B-roll table renderer and
        # parseBrollRowsFromTable — recognize them. (Previously emitted as
        # tab-separated rows, which those parsers ignore, so a loaded B-roll
        # Word doc produced "no selectable rows".)
        for table in doc.tables:
            lines.append("")
            for ri, row in enumerate(table.rows):
                cells = [(c.text or "").strip().replace("\n", " ").replace("|", "/")
                         for c in row.cells]
                lines.append("| " + " | ".join(cells) + " |")
                if ri == 0:
                    lines.append("| " + " | ".join(["---"] * len(cells)) + " |")
            lines.append("")

        text = "\n".join(lines).strip() + "\n"
        # Robust server-side title (Title: line -> Direct Video -> Heading ->
        # H1 -> first line) so the UI shows a title even if its client-side
        # parse misses this doc's format.
        extracted_title = _extract_script_title_for_output(text, "")
        return jsonify({"success": True, "text": text, "title": extracted_title,
                        "filename": upload.filename, "length": len(text)})
    except Exception as e:
        logger.error(f"❌ /api/extract-docx failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/resolve/inspect", methods=["GET"])
def api_resolve_inspect():
    """Inspect the currently-loaded DaVinci Resolve timeline.

    Returns every clip on every video & audio track including B-roll,
    adjustment clips, fusion comp names, and the property bag for each
    timeline item (transform, composite mode, retime, etc.).
    """
    try:
        from resolve_inspector import inspect_current_timeline
        result = inspect_current_timeline()
        status = 200 if result.get("success") else 400
        return jsonify(result), status
    except Exception as e:
        logger.error(f"❌ /api/resolve/inspect failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/resolve/test-swipe", methods=["POST"])
def api_resolve_test_swipe():
    """Fast feedback loop for the V3 broll swipe transition.

    Body JSON:
        {
            "video_path": "/abs/path/to/sample.mp4"   (required),
            "track_index": 3                          (optional, default 3),
            "slide_seconds": 0.4                      (optional, default 0.4),
            "timeline_name": "swipe_test"             (optional)
        }

    Behavior:
        1. Connect to running Resolve, get/create a project.
        2. Import the video into a `swipe_test` bin.
        3. Create a fresh empty timeline (name suffixed with timestamp).
        4. Append the clip to V1 *and* to the configured track (default V3)
           so the swipe (which runs on V3 by default) has something to bite.
        5. Call `_apply_wipe_to_v3_clips(...)` from davinci_resolve_api.

    Returns the wipe-result dict so the UI can show diagnostics.
    """
    payload = request.get_json(silent=True) or {}
    video_path = (payload.get("video_path") or "").strip()
    track_index = int(payload.get("track_index") or 3)
    slide_seconds = float(payload.get("slide_seconds") or 0.4)
    base_name = (payload.get("timeline_name")
                 or "swipe_test").strip() or "swipe_test"

    if not video_path:
        return jsonify({"success": False, "error": "video_path is required"}), 400
    video_path = os.path.expanduser(video_path)
    if not os.path.isfile(video_path):
        return jsonify({"success": False, "error": f"video_path not found: {video_path}"}), 400

    try:
        # Connect to Resolve.
        resolve_script_api = (
            "/Library/Application Support/Blackmagic Design/"
            "DaVinci Resolve/Developer/Scripting"
        )
        resolve_script_lib = (
            "/Applications/DaVinci Resolve/DaVinci Resolve.app/"
            "Contents/Libraries/Fusion/fusionscript.so"
        )
        os.environ["RESOLVE_SCRIPT_API"] = resolve_script_api
        os.environ["RESOLVE_SCRIPT_LIB"] = resolve_script_lib
        modules_path = os.path.join(resolve_script_api, "Modules")
        if modules_path not in sys.path:
            sys.path.append(modules_path)

        import DaVinciResolveScript as dvr_script  # type: ignore
        resolve = dvr_script.scriptapp("Resolve")
        if resolve is None:
            return jsonify({"success": False,
                            "error": "Could not connect to DaVinci Resolve. "
                                     "Is it running?"}), 500

        pm = resolve.GetProjectManager()
        project = pm.GetCurrentProject()
        if project is None:
            # Try to create / open a scratch project.
            project = pm.CreateProject("ScriptCraft_SwipeTest") or \
                pm.LoadProject("ScriptCraft_SwipeTest")
            if project is None:
                return jsonify({"success": False,
                                "error": "No current project and could not "
                                         "create 'ScriptCraft_SwipeTest'"}), 500

        media_pool = project.GetMediaPool()
        root_folder = media_pool.GetRootFolder()

        # Make / find a swipe_test bin.
        bin_name = "swipe_test"
        target_bin = None
        try:
            for sub in (root_folder.GetSubFolderList() or []):
                if sub.GetName() == bin_name:
                    target_bin = sub
                    break
        except Exception:
            pass
        if target_bin is None:
            try:
                media_pool.SetCurrentFolder(root_folder)
                target_bin = media_pool.AddSubFolder(root_folder, bin_name)
            except Exception:
                target_bin = root_folder
        try:
            media_pool.SetCurrentFolder(target_bin)
        except Exception:
            pass

        # Import the video.
        imported = media_pool.ImportMedia([video_path]) or []
        if not imported:
            return jsonify({"success": False,
                            "error": f"ImportMedia returned nothing for {video_path}"}), 500
        clip = imported[0]

        # Create a fresh timeline.
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        timeline_name = f"{base_name}_{ts}"
        timeline = media_pool.CreateEmptyTimeline(timeline_name)
        if timeline is None:
            return jsonify({"success": False,
                            "error": f"CreateEmptyTimeline('{timeline_name}') returned None"}), 500
        project.SetCurrentTimeline(timeline)

        # Make sure the target track exists.
        try:
            current_video_tracks = timeline.GetTrackCount("video") or 1
            while current_video_tracks < track_index:
                timeline.AddTrack("video")
                current_video_tracks = timeline.GetTrackCount(
                    "video") or current_video_tracks + 1
        except Exception as _te:
            logger.warning(f"⚠️ Could not ensure V{track_index} exists: {_te}")

        # Place the clip exactly once on the target track.
        appended_target = media_pool.AppendToTimeline([{
            "mediaPoolItem": clip,
            "startFrame": 0,
            "endFrame": int(clip.GetClipProperty("Frames") or 240) - 1,
            "trackIndex": track_index,
        }]) or []
        logger.info(
            f"🧪 swipe-test: appended V{track_index}={len(appended_target)}")

        # Apply the swipe.
        from davinci_resolve_api import _apply_wipe_to_v3_clips
        wipe_result = _apply_wipe_to_v3_clips(
            timeline,
            track_index=track_index,
            slide_seconds=slide_seconds,
        )

        return jsonify({
            "success": bool(wipe_result.get("success")),
            "timeline": timeline_name,
            "video_path": video_path,
            "track_index": track_index,
            "slide_seconds": slide_seconds,
            "appended_target": len(appended_target),
            "wipe": wipe_result,
        })
    except Exception as e:
        logger.error(f"❌ /api/resolve/test-swipe failed: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/resolve/probe-fusion", methods=["GET"])
def api_resolve_probe_fusion():
    """For a given timeline item unique_id, dump every Fusion comp's tool list.

    Use this to see whether a paid template (e.g. mTuber 4 Tiles Swap) exposes
    its inputs to the scripting API or is encrypted.
    """
    try:
        unique_id = request.args.get("unique_id", "").strip()
        if not unique_id:
            return jsonify({"success": False, "error": "unique_id query param is required"}), 400
        from resolve_inspector import probe_fusion_comp
        result = probe_fusion_comp(unique_id)
        status = 200 if result.get("success") else 400
        return jsonify(result), status
    except Exception as e:
        logger.error(f"❌ /api/resolve/probe-fusion failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/resolve/save-comp-preset", methods=["POST"])
def api_resolve_save_comp_preset():
    """Save the Fusion composition from one timeline clip as a reusable preset.

    Body JSON: { "unique_id": "...", "preset_name": "default_broll" (optional) }

    The preset file (default: scriptcraft-app-v2/fusion_presets/default_broll.setting)
    is what Create DaVinci Project will auto-apply to every V3 broll clip.
    """
    try:
        from resolve_inspector import save_comp_preset
        payload = request.get_json(silent=True) or {}
        unique_id = (payload.get("unique_id") or "").strip()
        if not unique_id:
            return jsonify({"success": False, "error": "unique_id is required"}), 400
        preset_name = (payload.get("preset_name") or "").strip() or None
        result = save_comp_preset(unique_id, preset_name=preset_name)
        return jsonify(result), (200 if result.get("success") else 400)
    except Exception as e:
        logger.error(f"❌ /api/resolve/save-comp-preset failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


_LOOPBACK_ADDRS = ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def _key_access_denied():
    """403 unless this request may read or write full API key values.

    Keys reach the browser only as masked hints, but saving or clearing a key
    changes what the app runs with. Without APP_AUTH_TOKEN the app is open to
    anyone who can reach it (the GUI binds 0.0.0.0, so that includes the local
    network), so only a browser on this machine may read or change keys. With
    the token set, _enforce_app_auth_token has already checked it.
    """
    if APP_AUTH_TOKEN or (request.remote_addr or "") in _LOOPBACK_ADDRS:
        return None
    return jsonify({
        "success": False,
        "error": ("API keys can only be viewed or changed from this computer, "
                  "or after signing in. Set APP_AUTH_TOKEN to manage keys remotely."),
    }), 403


@app.route("/api/keys", methods=["GET"])
def api_keys_get():
    """Return all saved API keys (Claude, Google, HeyGen, ElevenLabs, Grok, X). Falls back to env vars."""
    denied = _key_access_denied()
    if denied:
        return denied
    try:
        settings = _load_scriptcraft_settings()

        def _v(key, env):
            return _saved_or_env_key(key, env)

        def _src(key, env):
            # Where the effective value comes from, for the dialog's source tag.
            # A masked hint in the settings file is not a saved key.
            if _usable_api_key(settings.get(key) or ""):
                return "saved"
            if _env_key(env):
                return "env"
            return "none"

        _map = {
            "google_api_key": "GOOGLE_API_KEY",
            "heygen_api_key": "HEYGEN_API_KEY",
            "elevenlabs_api_key": "ELEVENLABS_API_KEY",
            "topaz_api_key": "TOPAZ_API_KEY",
            "grok_api_key": "XAI_API_KEY",
            "anthropic_api_key": "ANTHROPIC_API_KEY",
        }
        # X (@AIwithRoz) keys: never return the values, only a masked hint
        # (last 4 chars) plus where the effective value comes from.
        def _mask(val):
            return ("\u2022" * 4 + val[-4:]) if len(val) >= 8 else ("\u2022" * 4 if val else "")

        _x_map = {
            "x_api_key": "X_API_KEY",
            "x_api_secret": "X_API_SECRET",
            "x_access_token": "X_ACCESS_TOKEN",
            "x_access_secret": "X_ACCESS_SECRET",
            "x_bearer_token": "X_BEARER_TOKEN",
        }
        return jsonify({
            "success": True,
            # Masked hints only (4 dots + last 4 chars), same as the X keys.
            "keys": {k: _mask_key(_v(k, e)) for k, e in _map.items()},
            "present": {k: bool(_v(k, e)) for k, e in _map.items()},
            "sources": {k: _src(k, e) for k, e in _map.items()},
            "x_keys": {
                k: {"present": bool(_v(k, e)), "masked": _mask(_v(k, e)),
                    "source": _src(k, e)}
                for k, e in _x_map.items()
            },
        })
    except Exception as e:
        logger.error(f"❌ Failed to load API keys: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


def _reload_x_env_fallback(env_var: str) -> None:
    """After clearing a saved key (X or the others), restore the root .env value (if any) so
    the env/.env fallback still applies without a restart."""
    try:
        from dotenv import dotenv_values
        val = (dotenv_values(REPO_ROOT / ".env").get(env_var) or "").strip()
        if val:
            os.environ[env_var] = val
    except Exception:
        pass


@app.route("/api/keys", methods=["POST"])
def api_keys_save():
    """Persist the dialog's keys and update process env so backend modules see them."""
    denied = _key_access_denied()
    if denied:
        return denied
    try:
        data = request.get_json(silent=True) or {}
        settings = _load_scriptcraft_settings()

        mapping = {
            "google_api_key": "GOOGLE_API_KEY",
            "heygen_api_key": "HEYGEN_API_KEY",
            "elevenlabs_api_key": "ELEVENLABS_API_KEY",
            "topaz_api_key": "TOPAZ_API_KEY",
            "grok_api_key": "XAI_API_KEY",
            "anthropic_api_key": "ANTHROPIC_API_KEY",
        }
        x_mapping = {
            "x_api_key": "X_API_KEY",
            "x_api_secret": "X_API_SECRET",
            "x_access_token": "X_ACCESS_TOKEN",
            "x_access_secret": "X_ACCESS_SECRET",
            "x_bearer_token": "X_BEARER_TOKEN",
        }
        updated = []
        # X keys: a blank field means "leave unchanged" (the dialog never
        # receives the saved values); x_clear=true removes all saved X keys.
        if data.get("x_clear"):
            for setting_key, env_var in x_mapping.items():
                if setting_key in settings:
                    settings.pop(setting_key, None)
                    os.environ.pop(env_var, None)
                    _reload_x_env_fallback(env_var)
                updated.append(setting_key)
        else:
            for setting_key, env_var in x_mapping.items():
                val = (data.get(setting_key) or "").strip()
                if val:
                    settings[setting_key] = val
                    os.environ[env_var] = val
                    updated.append(setting_key)
        # Google / HeyGen / ElevenLabs / Grok / Claude keys: a blank or masked value means
        # "leave unchanged" (the dialog only gets masked hints). To remove a
        # saved key, list it in "clear": ["heygen_api_key", ...].
        to_clear = data.get("clear") or []
        if isinstance(to_clear, str):
            to_clear = [to_clear]
        for setting_key, env_var in mapping.items():
            if setting_key in to_clear:
                if setting_key in settings:
                    settings.pop(setting_key, None)
                    os.environ.pop(env_var, None)
                    _reload_x_env_fallback(env_var)
                updated.append(setting_key)
                continue
            val = (data.get(setting_key) or "").strip()
            if val and not _is_masked_key(val):
                settings[setting_key] = val
                os.environ[env_var] = val
                updated.append(setting_key)

        if not updated:
            # Nothing typed (all blank / masked): nothing to change.
            return jsonify({"success": True, "updated": [], "unchanged": True})

        if not _save_scriptcraft_settings(settings):
            return jsonify({"success": False, "error": "Could not save settings"}), 500

        logger.info(f"🔑 API keys updated: {updated}")
        return jsonify({"success": True, "updated": updated})
    except Exception as e:
        logger.error(f"❌ Failed to save API keys: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


# ---- YouTube OAuth client_secret.json management ----
# The YouTube publisher (youtube_publisher.py) loads OAuth client credentials
# from ~/.scriptcraft/youtube_client_secret.json (Desktop OAuth client created
# in Google Cloud Console with YouTube Data API v3 enabled). After first
# successful login the refresh token is cached at ~/.scriptcraft/youtube_token.json.

_YT_CLIENT_SECRET_PATH = Path.home() / ".scriptcraft" / "youtube_client_secret.json"
_YT_TOKEN_PATH = Path.home() / ".scriptcraft" / "youtube_token.json"


# ---- Channel analytics (📊 Analytics) ----
# Per-video performance and retention from the YouTube Analytics API, through
# its own read-only sign-in (youtube_analytics.py). The Analytics API has no
# impressions or CTR: they come from the Reporting API's daily reach reports
# (once the user turns them on) or an imported YouTube Studio export.

def _analytics_error(e: Exception, status: int = 500):
    import youtube_analytics as ya
    msg = ya.explain_error(e)
    logger.error(f"❌ analytics: {msg}")
    return jsonify({"success": False, "error": msg,
                    "connected": ya.is_connected()}), status


@app.route("/api/analytics/status", methods=["GET"])
def api_analytics_status():
    import youtube_analytics as ya
    from youtube_publisher import CLIENT_SECRET_PATH
    reach, daily = ya.load_reach(), ya.load_daily_reach()
    return jsonify({"success": True, "connected": ya.is_connected(),
                    "has_client_secret": CLIENT_SECRET_PATH.exists(),
                    "reach_imported_at": reach.get("imported_at"),
                    "reach_source": reach.get("source"),
                    "reach_videos": len(reach.get("videos", {})),
                    "daily_job": bool(daily.get("job_id")),
                    "daily_since": daily.get("job_created"),
                    "daily_days": len(daily.get("days") or {})})


@app.route("/api/analytics/daily-reach/start", methods=["POST"])
def api_analytics_daily_reach_start():
    """Turn on YouTube's daily reach report (impressions and CTR) for the
    channel: one read-only Reporting API job, created when the user asks."""
    import youtube_analytics as ya
    if not ya.is_connected():
        return jsonify({"success": False, "connected": False,
                        "error": "Connect YouTube Analytics first."}), 401
    try:
        state = ya.start_daily_reach()
        logger.info(f"📡 Daily reach reports on (job {state['job_id']})")
        return jsonify({"success": True, "daily_since": state.get("job_created")})
    except Exception as e:
        return _analytics_error(e)


@app.route("/api/analytics/connect", methods=["POST"])
def api_analytics_connect():
    """Open Google's consent screen on this computer (read-only analytics)."""
    import youtube_analytics as ya
    try:
        ya.connect()
        return jsonify({"success": True, "connected": True})
    except FileNotFoundError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        return _analytics_error(e)


@app.route("/api/analytics/disconnect", methods=["POST"])
def api_analytics_disconnect():
    import youtube_analytics as ya
    return jsonify({"success": True, "removed": ya.disconnect()})


@app.route("/api/analytics/videos", methods=["GET"])
def api_analytics_videos():
    import youtube_analytics as ya
    range_key = (request.args.get("range") or "28").strip()
    if range_key not in ya.RANGES:
        return jsonify({"success": False, "error": "Unknown range"}), 400
    if not ya.is_connected():
        return jsonify({"success": False, "connected": False,
                        "error": "Connect YouTube Analytics first."}), 401
    try:
        ya.sync_daily_reach()       # new reach reports, at most every few hours
    except Exception as e:
        logger.warning(f"⚠️ daily reach sync failed: {ya.explain_error(e)}")
    try:
        report = ya.video_report(range_key)
        return jsonify({"success": True, "connected": True, **report})
    except Exception as e:
        return _analytics_error(e)


@app.route("/api/analytics/retention", methods=["GET"])
def api_analytics_retention():
    import youtube_analytics as ya
    try:
        data = ya.retention((request.args.get("video_id") or "").strip(),
                            (request.args.get("range") or "lifetime").strip())
        return jsonify({"success": True, **data})
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        return _analytics_error(e)


@app.route("/api/analytics/import-reach", methods=["POST"])
def api_analytics_import_reach():
    """Import impressions + CTR from a YouTube Studio export (.csv or .zip)."""
    import youtube_analytics as ya
    f = request.files.get("file")
    if not f:
        return jsonify({"success": False, "error": "Choose the Studio export (.csv or .zip)."}), 400
    data = f.read()
    if len(data) > 20 * 1024 * 1024:
        return jsonify({"success": False, "error": "The export is over 20 MB."}), 400
    try:
        result = ya.import_studio_export(data, f.filename or "")
        return jsonify({"success": True, **result})
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        logger.error(f"❌ Studio export import failed: {e}")
        return jsonify({"success": False, "error": str(e)[:300]}), 500


_ANALYTICS_INSIGHTS_SYSTEM = (
    "You analyze YouTube performance for the @AIwithRoz channel (provocative, "
    "opinionated AI videos for a general audience). From the table you are "
    "given, explain what drives click-through rate (titles, topics, named "
    "people, stance) and what drives average view duration and percentage "
    "(length, format, topic), comparing the top and bottom videos by name. "
    "Use only the numbers in the table; do not invent metrics. Where impressions "
    "or CTR are missing, say so instead of guessing. Averages from fewer than "
    "10 views in the window are noise: use the lifetime columns for those "
    "videos, or leave them out. Then give five specific, "
    "provocative episode ideas and title patterns the channel should try next, "
    "and three things to stop doing. Plain English, short sections with "
    "headings: What drives clicks, What keeps people watching, Make next, Stop "
    "doing. No preamble."
)


@app.route("/api/analytics/insights", methods=["POST"])
def api_analytics_insights():
    """Claude reads the analytics table the dialog shows and explains it."""
    data = request.get_json(silent=True) or {}
    videos = data.get("videos") or []
    if not isinstance(videos, list) or not videos:
        return jsonify({"success": False, "error": "Load the analytics first."}), 400
    lines = ["title | published | length | impressions | CTR % | views | avg view duration | avg viewed % | subs gained"
             " | lifetime views | lifetime avg view duration | lifetime avg viewed %"]
    for v in videos[:60]:
        def _f(x):
            return "n/a" if x is None or x == "" else str(x)
        dur = int(v.get("duration_seconds") or 0)
        avd = int(v.get("avg_view_duration") or 0)
        life = v.get("lifetime") if isinstance(v.get("lifetime"), dict) else {}
        lavd = int(life.get("avg_view_duration") or 0)
        lines.append(" | ".join([
            str(v.get("title") or "")[:120], str(v.get("published_at") or "")[:10],
            f"{dur // 60}:{dur % 60:02d}", _f(v.get("impressions")), _f(v.get("ctr")),
            _f(v.get("views")), f"{avd // 60}:{avd % 60:02d}",
            _f(v.get("avg_view_percentage")), _f(v.get("subscribers_gained")),
            _f(life.get("views")), f"{lavd // 60}:{lavd % 60:02d}" if life else "n/a",
            _f(life.get("avg_view_percentage"))]))
    window_note = f"Window: {data.get('start', '?')} to {data.get('end', '?')}."
    playbook = ""
    try:
        from linedrive_azure.agents.pro_script_writer import load_channel_playbook
        playbook = load_channel_playbook()
    except Exception:
        pass
    user = (window_note + "\n\n" + "\n".join(lines)
            + ("\n\nThe channel's current playbook, for reference (say where the "
               "data supports or contradicts it):\n" + playbook if playbook else ""))
    import anthropic
    for model in (IDEA_MODEL, ANTHROPIC_MODEL):
        try:
            # 10,000: the first real run (31 videos) stopped at 3,000 mid-section.
            text = _anthropic_complete(_ANALYTICS_INSIGHTS_SYSTEM, user, max_tokens=10000,
                                       use_web_search=False, model=model, timeout=120.0)
            return jsonify({"success": True, "insights": _strip_reminder_tags(text).strip(),
                            "model": model})
        except anthropic.NotFoundError:
            continue
        except Exception as e:
            logger.error(f"❌ analytics insights failed: {e}")
            return jsonify({"success": False, "error": str(e)[:300]}), 500
    return jsonify({"success": False, "error": "No Claude model responded."}), 500


@app.route("/api/youtube/credentials/status", methods=["GET"])
def api_youtube_credentials_status():
    try:
        has_secret = _YT_CLIENT_SECRET_PATH.exists()
        has_token = _YT_TOKEN_PATH.exists()
        secret_mtime = None
        if has_secret:
            try:
                secret_mtime = int(_YT_CLIENT_SECRET_PATH.stat().st_mtime)
            except Exception:
                secret_mtime = None
        return jsonify({
            "success": True,
            "has_client_secret": has_secret,
            "client_secret_path": str(_YT_CLIENT_SECRET_PATH),
            "client_secret_mtime": secret_mtime,
            "has_token": has_token,
            "token_path": str(_YT_TOKEN_PATH),
        })
    except Exception as e:
        logger.error(f"❌ /api/youtube/credentials/status failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/credentials", methods=["POST"])
def api_youtube_credentials_upload():
    """Accept a Google OAuth Desktop client_secret JSON (file upload OR JSON body)
    and save it to ~/.scriptcraft/youtube_client_secret.json."""
    try:
        raw_text: Optional[str] = None
        # Multipart file upload from the API Keys modal
        if "file" in request.files:
            f = request.files["file"]
            raw_text = f.read().decode("utf-8", errors="replace")
        # Or JSON body { "client_secret_json": { ... } } / { "raw": "..." }
        if raw_text is None:
            body = request.get_json(silent=True) or {}
            if "client_secret_json" in body and isinstance(body["client_secret_json"], (dict, list)):
                import json as _json
                raw_text = _json.dumps(body["client_secret_json"])
            elif isinstance(body.get("raw"), str):
                raw_text = body["raw"]
        if not raw_text or not raw_text.strip():
            return jsonify({"success": False, "error": "No client_secret JSON provided"}), 400

        # Validate it parses and looks like a Google OAuth client file
        import json as _json
        try:
            parsed = _json.loads(raw_text)
        except Exception as parse_exc:
            return jsonify({"success": False, "error": f"Not valid JSON: {parse_exc}"}), 400
        if not isinstance(parsed, dict) or not ("installed" in parsed or "web" in parsed):
            return jsonify({"success": False,
                            "error": "JSON does not look like a Google OAuth client secret (missing 'installed' or 'web' key)"}), 400

        _YT_CLIENT_SECRET_PATH.parent.mkdir(parents=True, exist_ok=True)
        _YT_CLIENT_SECRET_PATH.write_text(_json.dumps(parsed, indent=2), encoding="utf-8")
        try:
            _YT_CLIENT_SECRET_PATH.chmod(0o600)
        except Exception:
            pass
        logger.info(f"🎬 YouTube client_secret saved: {_YT_CLIENT_SECRET_PATH}")
        return jsonify({
            "success": True,
            "path": str(_YT_CLIENT_SECRET_PATH),
            "mtime": int(_YT_CLIENT_SECRET_PATH.stat().st_mtime),
        })
    except Exception as e:
        logger.error(f"❌ /api/youtube/credentials upload failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/credentials/token", methods=["DELETE"])
def api_youtube_credentials_clear_token():
    """Delete the cached OAuth token, forcing re-auth on next publish."""
    try:
        removed = False
        if _YT_TOKEN_PATH.exists():
            _YT_TOKEN_PATH.unlink()
            removed = True
        return jsonify({"success": True, "removed": removed})
    except Exception as e:
        logger.error(f"❌ /api/youtube/credentials/token DELETE failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/output-dir", methods=["GET"])
def api_output_dir_get():
    """Return the currently configured base output directory (or empty string)."""
    try:
        settings = _load_scriptcraft_settings()
        return jsonify({
            "success": True,
            "output_dir": (settings.get("output_dir") or "").strip(),
        })
    except Exception as e:
        logger.error(f"❌ Failed to load output_dir: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/output-dir", methods=["POST"])
def api_output_dir_save():
    """Persist the base output directory path without creating it immediately."""
    try:
        data = request.get_json(silent=True) or {}
        raw = (data.get("output_dir") or "").strip()
        settings = _load_scriptcraft_settings()

        if not raw:
            settings.pop("output_dir", None)
            _save_scriptcraft_settings(settings)
            return jsonify({"success": True, "output_dir": "", "cleared": True})

        expanded = Path(raw).expanduser().resolve()
        if expanded.exists() and not expanded.is_dir():
            return jsonify({
                "success": False,
                "error": "Path exists but is not a directory",
            }), 400

        settings["output_dir"] = str(expanded)
        if not _save_scriptcraft_settings(settings):
            return jsonify({"success": False, "error": "Could not save settings"}), 500

        logger.info(f"📁 Output directory set: {expanded}")
        return jsonify({"success": True, "output_dir": str(expanded)})
    except Exception as e:
        logger.error(f"❌ Failed to save output_dir: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/browse-dirs", methods=["GET"])
def api_browse_dirs():
    """List immediate subdirectories of a path for the in-app folder browser.

    Query params:
      path: starting absolute or ~-prefixed path. Empty/missing -> $HOME.
      show_hidden: '1' to include dotfile directories.
    Returns:
      {success, path, parent, entries: [{name, path}], home, can_create}
    """
    try:
        raw = (request.args.get("path") or "").strip()
        show_hidden = request.args.get("show_hidden") == "1"
        home = str(Path.home())

        if not raw:
            target = Path.home()
        else:
            target = Path(raw).expanduser()

        try:
            target = target.resolve()
        except Exception:
            return jsonify({"success": False, "error": f"Invalid path: {raw}"}), 400

        if not target.exists():
            return jsonify({"success": False, "error": f"Path does not exist: {target}"}), 404
        if not target.is_dir():
            return jsonify({"success": False, "error": f"Not a directory: {target}"}), 400

        entries = []
        try:
            for child in sorted(target.iterdir(), key=lambda p: p.name.lower()):
                try:
                    if not child.is_dir():
                        continue
                    if not show_hidden and child.name.startswith("."):
                        continue
                    entries.append({"name": child.name, "path": str(child)})
                except (PermissionError, OSError):
                    continue
        except PermissionError:
            return jsonify({"success": False, "error": f"Permission denied: {target}"}), 403

        parent = str(target.parent) if target.parent != target else None
        return jsonify({
            "success": True,
            "path": str(target),
            "parent": parent,
            "home": home,
            "entries": entries,
        })
    except Exception as e:
        logger.error(f"❌ /api/browse-dirs failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/create-dir", methods=["POST"])
def api_create_dir():
    """Create a new subdirectory inside the given parent path. Used by the folder browser."""
    try:
        data = request.get_json(silent=True) or {}
        parent_raw = (data.get("parent") or "").strip()
        name_raw = (data.get("name") or "").strip()
        if not parent_raw or not name_raw:
            return jsonify({"success": False, "error": "parent and name are required"}), 400
        # Reject path separators in folder name
        if "/" in name_raw or "\\" in name_raw or name_raw in (".", ".."):
            return jsonify({"success": False, "error": "Invalid folder name"}), 400

        parent = Path(parent_raw).expanduser().resolve()
        if not parent.is_dir():
            return jsonify({"success": False, "error": f"Parent is not a directory: {parent}"}), 400

        target = parent / name_raw
        target.mkdir(parents=False, exist_ok=True)
        return jsonify({"success": True, "path": str(target)})
    except Exception as e:
        logger.error(f"❌ /api/create-dir failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/save-outputs", methods=["POST"])
def api_save_outputs():
    """Copy the current run's artifacts into {output_parent}/{safe_script_title}.

    Layout:
        {run_dir}/script/<title>.md
        {run_dir}/images/<broll image files>
        {run_dir}/broll/<grok video files>
        {run_dir}/MDL/<edl file>
        {run_dir}/thumbnails/<thumbnail files>
        {run_dir}/curls/<title>_curls.json
    """
    import shutil
    import re as _re

    try:
        data = request.get_json(silent=True) or {}
        title_raw = (data.get("title") or "script").strip() or "script"
        safe_title = _re.sub(r'[^A-Za-z0-9._-]+', '_',
                             title_raw).strip('_') or "script"
        base_path = _get_run_output_dir(title_raw, create=True)

        script_text = data.get("script") or ""
        edl_filename = (data.get("edl_filename") or "").strip()
        edl_content = data.get("edl_content") or ""
        curl_commands = data.get("curl_commands")
        broll_images = data.get("broll_images") or []
        grok_videos = data.get("grok_videos") or []
        thumbnails = data.get("thumbnails") or []

        report = {
            "script": None,
            "edl": None,
            "curls": None,
            "images": [], "images_skipped": [],
            "videos": [], "videos_skipped": [],
            "thumbnails": [], "thumbnails_skipped": [],
        }

        # --- script ---
        if script_text:
            script_dir = base_path / "script"
            script_dir.mkdir(parents=True, exist_ok=True)
            script_path = script_dir / f"{safe_title}.md"
            script_path.write_text(script_text, encoding="utf-8")
            report["script"] = str(script_path)

        # --- EDL (user calls it MDL) ---
        if edl_content or edl_filename:
            mdl_dir = base_path / "MDL"
            mdl_dir.mkdir(parents=True, exist_ok=True)
            target_name = Path(
                edl_filename).name if edl_filename else f"{safe_title}.edl"
            edl_path = mdl_dir / target_name
            if edl_content:
                edl_path.write_text(edl_content, encoding="utf-8")
            else:
                src = _resolve_media_file(target_name, 'edl')
                if src:
                    shutil.copy2(src, edl_path)
                else:
                    edl_path = None
            if edl_path:
                report["edl"] = str(edl_path)

        # --- curl commands ---
        if curl_commands:
            curl_dir = base_path / "curls"
            curl_dir.mkdir(parents=True, exist_ok=True)
            if isinstance(curl_commands, str):
                curl_path = curl_dir / f"{safe_title}_curls.sh"
                curl_path.write_text(curl_commands, encoding="utf-8")
            else:
                curl_path = curl_dir / f"{safe_title}_curls.json"
                curl_path.write_text(json.dumps(
                    curl_commands, indent=2), encoding="utf-8")
            report["curls"] = str(curl_path)

        # --- images / videos / thumbnails: pull names out of structured items ---
        def _names_of(items):
            out = []
            for it in (items or []):
                if isinstance(it, str):
                    out.append(it)
                elif isinstance(it, dict):
                    fn = it.get("filename") or it.get(
                        "filepath") or it.get("path")
                    if fn:
                        out.append(Path(fn).name)
            return out

        image_names = _names_of(broll_images)
        if image_names:
            img_dir = base_path / "images"
            img_dir.mkdir(parents=True, exist_ok=True)
            for fn in image_names:
                src = _resolve_media_file(fn, 'image')
                if src:
                    dst = img_dir / src.name
                    shutil.copy2(src, dst)
                    report["images"].append(str(dst))
                else:
                    report["images_skipped"].append(fn)

        video_names = _names_of(grok_videos)
        if video_names:
            vid_dir = base_path / "broll"
            vid_dir.mkdir(parents=True, exist_ok=True)
            for fn in video_names:
                src = _resolve_media_file(fn, 'video')
                if src:
                    dst = vid_dir / src.name
                    shutil.copy2(src, dst)
                    report["videos"].append(str(dst))
                else:
                    report["videos_skipped"].append(fn)

        thumb_names = _names_of(thumbnails)
        if thumb_names:
            thumb_dir = base_path / "thumbnails"
            thumb_dir.mkdir(parents=True, exist_ok=True)
            for fn in thumb_names:
                src = _resolve_media_file(fn, 'thumbnail')
                if src:
                    dst = thumb_dir / src.name
                    shutil.copy2(src, dst)
                    report["thumbnails"].append(str(dst))
                else:
                    report["thumbnails_skipped"].append(fn)

        total_saved = (
            (1 if report["script"] else 0)
            + (1 if report["edl"] else 0)
            + (1 if report["curls"] else 0)
            + len(report["images"]) + len(report["videos"]) +
            len(report["thumbnails"])
        )
        total_skipped = (
            len(report["images_skipped"])
            + len(report["videos_skipped"])
            + len(report["thumbnails_skipped"])
        )
        logger.info(
            f"💾 save-outputs → run_dir={base_path} | saved={total_saved} skipped={total_skipped}"
        )
        return jsonify({
            "success": True,
            "base_dir": str(base_path),
            "report": report,
            "total_saved": total_saved,
            "total_skipped": total_skipped,
        })
    except Exception as e:
        logger.error(f"❌ /api/save-outputs failed: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/grok/key", methods=["GET"])
def grok_get_saved_key():
    """Return saved Grok API key from server settings (if any)."""
    denied = _key_access_denied()
    if denied:
        return denied
    try:
        settings = _load_scriptcraft_settings()
        key = (settings.get("grok_api_key") or "").strip()
        # Masked hint only; the full key never goes to the browser.
        return jsonify({"success": True, "api_key": _mask_key(key)})
    except Exception as e:
        logger.error(f"❌ Failed to load saved Grok key: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


# Hint appended to every Grok video prompt so the generator avoids audio.
# xai_sdk video.generate has no audio toggle, so we steer the model via prompt.
GROK_NO_AUDIO_HINT = (
    " Silent video only. No audio, no music, no sound effects, no dialogue, "
    "no voiceover, no ambient sound. Visuals only."
)


def _grok_prompt_no_audio(prompt: str) -> str:
    """Append the no-audio hint to a Grok video prompt (idempotent)."""
    base = (prompt or "").strip()
    if not base:
        return base
    if "silent video" in base.lower() or "no audio" in base.lower():
        return base
    return base.rstrip(".") + "." + GROK_NO_AUDIO_HINT


# ---------------------------------------------------------------------------
# Grok "unique visual" prompt rewriting
# ---------------------------------------------------------------------------
# Raw b-roll descriptions are often flat and generic. Grok's value is bespoke,
# theme-specific footage you can't easily stock-source — but it must look
# PROFESSIONAL, not cartoonish. We steer every scene toward either (a)
# photorealistic, cinematic LIVE-ACTION with real people, or (b) clean, modern
# business MOTION GRAPHICS (3D charts, animated diagrams, holographic UI) for
# data/abstract concepts — always with real motion/action. We explicitly avoid
# cartoon / anime / illustrated / hand-drawn styles, which read as amateurish
# here. The scene is rewritten into exactly that before grok-imagine-video.

# Ops kill-switch: set GROK_VISUAL_REWRITE=0 to send raw descriptions instead.
GROK_VISUAL_REWRITE_ENABLED = (
    os.getenv("GROK_VISUAL_REWRITE", "1").strip().lower()
    not in ("0", "false", "no", "off")
)

# Text model used to rewrite scene descriptions into visual prompts.
GROK_REWRITE_MODEL = (
    os.getenv("GROK_REWRITE_MODEL", "grok-3-mini").strip() or "grok-3-mini"
)

# Deterministic fallback styling, used when the LLM rewrite is unavailable — it
# steers a raw description toward photoreal live-action / clean business motion
# graphics (never cartoons) while staying on-scene.
GROK_VISUAL_STYLE_DIRECTIVE = (
    " Render this as photorealistic, cinematic live-action video with real "
    "human actors, natural lighting, and dynamic camera movement and motion "
    "(not a static shot). For data or abstract business concepts, use clean, "
    "modern, professional 3D motion graphics — animated charts, diagrams, or "
    "holographic UI. Absolutely NO cartoon, anime, comic, illustrated, "
    "hand-drawn, or claymation styles. Stay faithful to what is described above."
)

GROK_REWRITE_SYSTEM = (
    "You convert a b-roll scene description into ONE prompt for an AI video "
    "generator (grok-imagine-video) that makes a ~6 second SILENT clip.\n"
    "GOAL: depict EXACTLY WHAT THE DESCRIPTION SAYS — the same subject, "
    "objects, setting, and action — as PHOTOREALISTIC, CINEMATIC, LIVE-ACTION "
    "video with dynamic motion. The viewer must immediately recognize the thing "
    "the description is about.\n"
    "STYLE (strict):\n"
    "- When people are involved, show REAL human actors — photorealistic skin, "
    "natural lighting, real-world settings. Never cartoon or illustrated "
    "characters.\n"
    "- For data, systems, or abstract business concepts, use clean, modern, "
    "professional motion graphics: 3D charts, animated diagrams, holographic "
    "UI, sleek infographics — a corporate/editorial look, NOT cartoonish.\n"
    "- ALWAYS include real motion and action — camera movement, gestures, "
    "moving elements — so the clip feels alive. This dynamic motion is what we "
    "mean by 'more animation'.\n"
    "- ABSOLUTELY FORBIDDEN styles: cartoon, anime, comic, hand-drawn, "
    "children's illustration, claymation, flat 2D character animation, "
    "stylized Pixar/CGI-character looks.\n"
    "Rules:\n"
    "- FIDELITY FIRST: keep the description's concrete nouns, subject, setting, "
    "and action. You set the visual STYLE (photoreal live-action, or clean "
    "business motion graphics), NOT the CONTENT. Never swap the scene for an "
    "unrelated abstract metaphor.\n"
    "- Add a little topic-specific detail from the theme so it clearly belongs "
    "to THIS subject. Describe the key elements, the MOTION, the lighting, and "
    "a photorealistic / cinematic art direction. No on-screen text or "
    "captions.\n"
    "- Output ONLY the final prompt: 1-2 sentences, under ~55 words, no quotes, "
    "no preamble, no lists."
)

# Preferred path: Claude (Opus 4.8) acts as a prompt engineer, turning the
# b-roll description into an optimal grok-imagine-video prompt. Same anti-cartoon
# style rules as the xAI rewrite. Requires ANTHROPIC_API_KEY; falls back to xAI
# (then the deterministic directive) when unavailable.
GROK_PROMPT_ENGINEER_SYSTEM = (
    "You are a prompt engineer for grok-imagine-video (ONE short ~6s SILENT "
    "clip). You are given the SCRIPT LINE this b-roll illustrates. Create ONE "
    "simple animated EXPLAINER scene that conveys the POINT of that line — like a "
    "clean whiteboard / motion-graphic explainer.\n"
    "HOW (the whole job is translating the words into simple symbols):\n"
    "- Turn the key elements of the line into a few CLEAR, SIMPLE visual symbols "
    "and short labels, combined into ONE cohesive scene with gentle motion and a "
    "small setup->payoff arc. Labels and short on-screen text ARE encouraged when "
    "they make the meaning obvious.\n"
    "- Represent named things as simple labeled figures/objects; represent "
    "abstract ideas as simple icons; show the conclusion, using a text label if "
    "it is the punchline.\n"
    "- WORKED EXAMPLE. Line: 'every month a Yale team checks the entire US labor "
    "market for AI damage and finds no disruption.' Good prompt: 'a small "
    "research team labeled Yale Research examines a cluster of little factories "
    "through a big magnifying glass as calendar months fly past, then a large "
    "label reading No AI Disruption stamps onto the scene.'\n"
    "- Keep it SIMPLE and readable — a few symbols in ONE scene. NOT a photoreal "
    "literal shot ('a person at a laptop' is boring filler), and NOT a montage of "
    "several separate shots.\n"
    "STYLE: clean, modern, simple 2D animated motion-graphic look — simple line "
    "icons/symbols and labels, minimal flat color, plain background, light gentle "
    "motion.\n"
    "- FORBIDDEN: cartoon/anime characters, claymation, mascots, busy cluttered "
    "compositions.\n"
    "Output ONLY the final prompt: 1-2 short sentences, ~20-45 words, naming the "
    "symbols, labels, and gentle motion. No quotes, no preamble, no lists."
)

# The "Grok Chalk Prompt" column is the SAME visual as the cinematic prompt,
# redrawn as rough white chalk on black — so the two columns always match, just
# in different styles. It is given the already-chosen cinematic prompt as input.
GROK_CHALK_PROMPT_ENGINEER_SYSTEM = (
    "You are a prompt engineer for grok-imagine-video (ONE short ~4-6s SILENT "
    "clip). You are GIVEN a visual scene that has already been chosen. Redraw "
    "that SAME scene — the same subject, symbol, and action — as ONE simple "
    "ROUGH WHITE CHALK DRAWING on a BLACK background (hand-sketched chalkboard "
    "look). Do NOT invent a different subject; keep the given visual, only change "
    "the style to chalk.\n"
    "STYLE:\n"
    "- BEGIN with exactly: 'Rough white chalk drawing on black background, simple "
    "and clean, show ' then the same subject/action from the given scene.\n"
    "- White chalk strokes only on matte black; loose, hand-drawn; the lines "
    "draw themselves on with gentle motion. Keep it one simple sketch.\n"
    "- FORBIDDEN: photorealism, live action, color, 3D renders, cartoon/anime "
    "characters, any colored or non-black background.\n"
    "Output ONLY the final prompt: 1-2 short sentences, ~20-45 words (starting "
    "with the required phrase), keeping the same symbols and labels. No quotes, "
    "no preamble, no lists."
)


def _grok_prompt_via_claude(
    description: str,
    scene_context: str = "",
    theme: str = "",
    system: Optional[str] = None,
    max_len: int = 600,
    script_excerpt: str = "",
) -> Optional[str]:
    """Ask Claude (Opus 4.8) to craft an optimal grok-imagine-video prompt from
    the b-roll description. ``system`` selects the style engine (default cinematic
    ``GROK_PROMPT_ENGINEER_SYSTEM``; pass ``GROK_CHALK_PROMPT_ENGINEER_SYSTEM``
    for the chalk variant). ``script_excerpt`` is the actual script moment the
    clip illustrates — passed so the visual is specific to the scene, not generic.
    Returns the prompt, or None if ANTHROPIC_API_KEY / the SDK is missing or the
    call fails."""
    api_key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if not api_key:
        return None
    try:
        import anthropic
    except ImportError:
        return None
    try:
        parts = []
        if (scene_context or "").strip():
            parts.append(
                "SCRIPT LINE this clip must make the point of — anchor the visual "
                f"to THIS: {scene_context.strip()}")
        if (script_excerpt or "").strip():
            parts.append(
                f"Surrounding script (context only): \"{script_excerpt.strip()}\"")
        parts.append(
            "Scene / suggested visual (a starting idea — it may be over-elaborate; "
            "simplify it into ONE clear symbolic shot, don't copy it literally): "
            f"{description}")
        if (theme or "").strip():
            parts.append(
                "Overall video topic (flavor only, do NOT replace the scene): "
                f"{theme.strip()}")
        user_msg = "\n".join(parts)

        # Fail fast: the B-roll table now generates a cinematic AND an
        # chalk prompt for every row (dozens of calls per table). When
        # Anthropic is overloaded (HTTP 529), retrying turns that into a
        # multi-minute stall that blocks the B-roll step from returning. With
        # max_retries=0 an overloaded call falls straight through to the
        # deterministic/xAI fallback (cinematic) or an empty cell (chalk)
        # instead of hanging.
        client = anthropic.Anthropic(
            api_key=api_key, timeout=45.0, max_retries=0)
        resp = client.messages.create(
            model="claude-opus-4-8",
            max_tokens=500,
            system=system or GROK_PROMPT_ENGINEER_SYSTEM,
            messages=[{"role": "user", "content": user_msg}],
        )
        out = "".join(
            b.text for b in resp.content
            if getattr(b, "type", None) == "text"
        ).strip().strip('"').strip()
        if out and len(out) <= max_len:
            logger.info(f"🎨 Grok prompt (Claude): {out[:140]}")
            return out
    except Exception as e:
        logger.warning(f"⚠️ Claude Grok-prompt rewrite failed: {e}")
    return None


def _resolve_xai_api_key() -> str:
    """xAI key for Grok calls.

    Saved dialog key, then XAI_API_KEY (desktop .env), then GROK_API_KEY (the
    name the container deploy injects). Blank, masked, and placeholder values
    are skipped so they cannot shadow a real key.
    """
    return _saved_or_env_key("grok_api_key", "XAI_API_KEY")


def _grok_prompt_via_xai(
    description: str,
    scene_context: str = "",
    theme: str = "",
    system: Optional[str] = None,
    max_len: int = 600,
    script_excerpt: str = "",
) -> Optional[str]:
    """Ask Grok (xAI ``GROK_REWRITE_MODEL``) to craft a grok-imagine-video prompt,
    using the SAME engineer/chalk system prompts as ``_grok_prompt_via_claude`` so
    the visual style is identical — this is the fallback used when the Anthropic
    key is missing or failing. Returns the prompt, or None when the xAI key/SDK is
    unavailable or the call fails."""
    api_key = _resolve_xai_api_key()
    if not api_key:
        return None
    try:
        import xai_sdk
        from xai_sdk.chat import system as _xai_system, user as _xai_user
    except ImportError:
        return None
    try:
        parts = []
        if (scene_context or "").strip():
            parts.append(
                "SCRIPT LINE this clip must make the point of — anchor the visual "
                f"to THIS: {scene_context.strip()}")
        if (script_excerpt or "").strip():
            parts.append(
                f"Surrounding script (context only): \"{script_excerpt.strip()}\"")
        parts.append(
            "Scene / suggested visual (a starting idea — it may be over-elaborate; "
            "simplify it into ONE clear symbolic shot, don't copy it literally): "
            f"{description}")
        if (theme or "").strip():
            parts.append(
                "Overall video topic (flavor only, do NOT replace the scene): "
                f"{theme.strip()}")
        user_msg = "\n".join(parts)

        client = xai_sdk.Client(api_key=api_key)
        chat = client.chat.create(model=GROK_REWRITE_MODEL, temperature=0.6)
        chat.append(_xai_system(system or GROK_PROMPT_ENGINEER_SYSTEM))
        chat.append(_xai_user(user_msg))
        resp = chat.sample()
        out = (getattr(resp, "content", "") or "").strip().strip('"').strip()
        if out and len(out) <= max_len:
            logger.info(f"🎨 Grok prompt (xAI): {out[:140]}")
            return out
    except Exception as e:
        logger.warning(f"⚠️ xAI Grok-prompt rewrite failed: {e}")
    return None


def _grok_prompt_via_llm(
    description: str,
    scene_context: str = "",
    theme: str = "",
    system: Optional[str] = None,
    max_len: int = 600,
    script_excerpt: str = "",
) -> Optional[str]:
    """Craft a grok-imagine-video prompt via Claude (Opus 4.8) when available,
    falling back to Grok (xAI) with the SAME system prompt when the Anthropic key
    is missing/failing. Returns None only if BOTH providers are unavailable."""
    out = _grok_prompt_via_claude(
        description, scene_context, theme, system=system, max_len=max_len,
        script_excerpt=script_excerpt)
    if out:
        return out
    return _grok_prompt_via_xai(
        description, scene_context, theme, system=system, max_len=max_len,
        script_excerpt=script_excerpt)


def _grok_build_chalk_prompt(
    base_visual: str,
    scene_context: str = "",
    theme: str = "",
    script_excerpt: str = "",
) -> str:
    """Redraw an already-chosen visual (the cinematic Grok prompt) as its white-
    chalk-on-black twin, so the "Grok Imagine" and "Grok Chalk" table columns show
    the SAME scene in two styles. Uses Claude when available, falling back to Grok
    (xAI). Returns "" when the rewrite is disabled or BOTH providers are
    unavailable (this column is a bonus, no deterministic fallback)."""
    base = (base_visual or "").strip()
    if not base or not GROK_VISUAL_REWRITE_ENABLED:
        return ""
    out = _grok_prompt_via_llm(
        base, system=GROK_CHALK_PROMPT_ENGINEER_SYSTEM, max_len=900)
    return out or ""


def _grok_chalk_prompts_from_cinematic(grok_prompts: dict, max_workers: int = 8) -> dict:
    """Redraw each cinematic Grok prompt as its white-chalk twin (same visual, two
    styles) so the two b-roll table columns always match. Returns
    ``{row_index: chalk_prompt}``. Best-effort — a failing row yields ""."""
    out: dict = {}
    items = [(i, p) for i, p in (grok_prompts or {}).items() if (p or "").strip()]
    if not items:
        return out

    def _one(item):
        i, cine = item
        try:
            return i, (_grok_build_chalk_prompt(cine) or "")
        except Exception as e:
            logger.warning(f"⚠️ Chalk-from-cinematic failed (row {i}): {e}")
            return i, ""

    try:
        from concurrent.futures import ThreadPoolExecutor
        workers = max(1, min(max_workers, len(items)))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for i, p in ex.map(_one, items):
                out[i] = p
    except Exception as e:
        logger.warning(f"⚠️ Chalk batch failed ({e}); running sequentially")
        for item in items:
            i, p = _one(item)
            out[i] = p
    return out


def _grok_build_video_prompt(
    description: str,
    scene_context: str = "",
    theme: str = "",
    client=None,
    script_excerpt: str = "",
) -> str:
    """Rewrite a stock-style b-roll description into a unique, theme-specific
    Grok video prompt (animation / diagram / artwork).

    Falls back to the original description plus a style directive whenever the
    LLM rewrite is disabled or fails, so generation never breaks on this step.
    """
    base = (description or "").strip()
    if not base:
        return base
    styled_fallback = base.rstrip(".") + "." + GROK_VISUAL_STYLE_DIRECTIVE

    if not GROK_VISUAL_REWRITE_ENABLED:
        return styled_fallback

    # 1) Preferred: Claude (Opus 4.8) writes the optimal grok-imagine prompt;
    #    falls back to Grok (xAI) with the same engineer system prompt when the
    #    Anthropic key is missing/failing.
    llm_out = _grok_prompt_via_llm(
        base, scene_context, theme, script_excerpt=script_excerpt)
    if llm_out:
        return llm_out

    # 2) Fallback: xAI grok-3-mini rewrite (needs an explicitly-passed xAI client).
    if client is None:
        return styled_fallback

    try:
        from xai_sdk.chat import system as _xai_system, user as _xai_user

        parts = []
        parts.append(
            "SCENE TO DEPICT (most important — your prompt MUST show exactly "
            f"this, keeping its specific subject and objects): {base}")
        if (script_excerpt or "").strip():
            parts.append(
                "EXACT SCRIPT MOMENT this b-roll illustrates — depict THIS "
                "specific content literally, not a generic stock version: "
                f"\"{script_excerpt.strip()}\"")
        if (scene_context or "").strip():
            parts.append(f"Why this scene appears in the video: {scene_context.strip()}")
        if (theme or "").strip():
            parts.append(
                f"Overall video topic (for flavor/detail only, do NOT replace "
                f"the scene with it): {theme.strip()}")
        user_msg = "\n".join(parts)

        chat = client.chat.create(model=GROK_REWRITE_MODEL, temperature=0.6)
        chat.append(_xai_system(GROK_REWRITE_SYSTEM))
        chat.append(_xai_user(user_msg))
        resp = chat.sample()
        out = (getattr(resp, "content", "") or "").strip().strip('"').strip()
        # Reject empty / runaway output (model ignored the length rule).
        if out and len(out) <= 600:
            logger.info(f"🎨 Grok prompt rewritten: {out[:140]}")
            return out
        return styled_fallback
    except Exception as e:
        logger.warning(
            f"⚠️ Grok prompt rewrite failed; using styled fallback: {e}")
        return styled_fallback


@app.route("/api/grok/key", methods=["POST"])
def grok_save_key():
    """Persist Grok API key in server settings so it survives browser/session changes."""
    denied = _key_access_denied()
    if denied:
        return denied
    try:
        data = request.get_json() or {}
        api_key = (data.get("api_key") or "").strip()
        if not api_key:
            return jsonify({"success": False, "error": "api_key is required"}), 400
        if _is_masked_key(api_key):
            # The browser only holds the masked hint: nothing to change.
            return jsonify({"success": True, "unchanged": True})

        settings = _load_scriptcraft_settings()
        settings["grok_api_key"] = api_key
        if not _save_scriptcraft_settings(settings):
            return jsonify({"success": False, "error": "Could not save settings"}), 500

        return jsonify({"success": True})
    except Exception as e:
        logger.error(f"❌ Failed to save Grok key: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


def _grok_get_output_dir(script_title: Optional[str] = None) -> Path:
    """Resolve directory for Grok video output under the active run folder."""
    if script_title:
        base = _get_run_output_dir(script_title, create=True)
    else:
        base = _get_output_parent_dir()
    target = base / "broll"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _grok_emit(session_id: str, payload: dict) -> None:
    q = grok_video_streams.get(session_id)
    if q is not None:
        try:
            q.put_nowait(payload)
        except Exception:
            pass


def _upscale_video_to_1080p(path) -> bool:
    """Best-effort upscale a Grok clip to 1080p via ffmpeg (grok-imagine-video
    maxes out at 720p natively, and xAI has no upscale API). Re-encodes in place
    with Lanczos scaling to 1080p height, preserving aspect ratio. On any problem
    (ffmpeg missing, timeout, error) the original file is left untouched. Returns
    True only if the file was actually replaced with the 1080p version."""
    try:
        import shutil
        import subprocess
        if shutil.which("ffmpeg") is None:
            logger.info("ℹ️ ffmpeg not on PATH — keeping 720p Grok clip")
            return False
        src = Path(path)
        if not src.exists() or src.stat().st_size == 0:
            return False
        tmp = src.with_name(src.stem + ".1080p" + src.suffix)
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
            "-vf", "scale=-2:1080:flags=lanczos",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart",
            str(tmp),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if res.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0:
            tmp.replace(src)
            logger.info(f"⬆️ Upscaled Grok clip to 1080p → {src.name}")
            return True
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
        logger.warning(
            f"⚠️ 1080p upscale failed (rc={res.returncode}): "
            f"{(res.stderr or '')[:200]}")
    except Exception as e:
        logger.warning(f"⚠️ 1080p upscale error: {e}")
    return False


def _grok_error_text(err) -> tuple:
    """Readable text for an xAI SDK error, and whether the rest of a batch
    should stop. str() of a gRPC error is a multi-line repr; details() is the
    message. Credit / spending-limit and key refusals fail every later request
    too (instantly, unbilled), so they end the batch instead of each clip."""
    code, details = "", ""
    try:
        code = err.code().name
        details = err.details() or ""
    except Exception:
        details = str(err)
    low = details.lower()
    if "credits" in low or "spending limit" in low:
        return ("xAI API credits are used up or the team's monthly spending "
                "limit is reached. Add credits or raise the limit at "
                "console.x.ai → Billing (a Grok app subscription does not "
                "fund API calls).", True)
    if code in ("UNAUTHENTICATED", "PERMISSION_DENIED"):
        return (f"xAI refused the Grok API key ({code}): {details}", True)
    return ((f"{code}: {details}" if code else details) or repr(err), False)


def _grok_generate_worker(session_id: str, selected_rows: list, api_key: str, script_title: str = "", script_id: str = "") -> None:
    """Background worker: generate Grok videos one-by-one, streaming progress and honoring cancel."""
    cancel_evt = grok_video_cancel_events.setdefault(
        session_id, _threading.Event())
    out_dir = _grok_get_output_dir(script_title or None)
    videos: list = []
    failures: list = []
    # Each selected scene yields up to TWO clips — a cinematic take and a
    # chalk-sketch take — so the total is ~2× the rows.
    total = len(selected_rows) * 2
    cancelled = False
    stopped_reason = None

    try:
        import xai_sdk  # type: ignore
        import certifi  # type: ignore
        client = xai_sdk.Client(api_key=api_key)
    except Exception as e:
        _grok_emit(session_id, {
            "type": "error",
            "message": f"❌ Failed to init Grok client: {e}",
        })
        _grok_emit(session_id, {
            "type": "done", "cancelled": False, "videos": [], "failures": [],
            "generated_count": 0, "failed_count": 0, "total_requested": total,
            "output_dir": str(out_dir),
        })
        grok_video_results[session_id] = {
            "videos": [], "failures": [], "cancelled": False}
        return

    _grok_emit(session_id, {
        "type": "start",
        "message": f"🎬 Starting Grok video generation: {total} clip(s) → {out_dir}",
        "total": total,
        "output_dir": str(out_dir),
    })

    clip_no = 0
    for i, row in enumerate(selected_rows):
        if cancel_evt.is_set():
            cancelled = True
            break

        desc = (row.get("description") or row.get(
            "search_term") or "").strip()
        term = row.get("search_term", f"vid{i}") or f"vid{i}"
        timecode = row.get("timecode", "")
        scene_context = (row.get("scene_context") or "").strip()

        if not desc:
            clip_no += 1
            failures.append(
                {"index": i, "error": "Missing prompt", "row": row})
            _grok_emit(session_id, {
                "type": "video_failed",
                "index": i, "current": clip_no, "total": total,
                "search_term": term, "timecode": timecode,
                "error": "Missing prompt",
                "message": f"⚠️ [{clip_no}/{total}] Skipped '{term}' — missing prompt",
            })
            continue

        # Pull MORE out of each scene: generate TWO clips — a cinematic take and
        # a rough white-chalk-on-black hand-drawn take. Reuse the prompts already
        # prepared on the row (from the B-roll table) when present; otherwise
        # build them now (Claude, with xAI fallback for the cinematic one).
        variants = []
        cine = (row.get("grok_prompt") or "").strip() or _grok_build_video_prompt(
            desc, scene_context, script_title, client=client)
        if cine:
            variants.append(("cinematic", cine))
        # Chalk is the SAME visual as the cinematic prompt, redrawn in chalk.
        chalk = (row.get("grok_chalk_prompt") or "").strip() or \
            _grok_build_chalk_prompt(cine or desc)
        if chalk:
            variants.append(("chalk", chalk))
        if not variants:
            variants.append(("cinematic", desc))

        for style, gen_prompt in variants:
            if cancel_evt.is_set():
                cancelled = True
                break
            clip_no += 1

            _grok_emit(session_id, {
                "type": "video_start",
                "index": i, "current": clip_no, "total": total,
                "search_term": term, "style": style,
                "timecode": timecode, "description": desc,
                "generated_prompt": gen_prompt,
                "message": f"🎨 [{clip_no}/{total}] Generating {style} visual for '{term}'…",
            })

            try:
                # Generate at 720p — the highest resolution grok-imagine-video
                # supports natively (its only options are 480p / 720p).
                response = client.video.generate(
                    prompt=_grok_prompt_no_audio(gen_prompt),
                    model="grok-imagine-video",
                    duration=6,
                    aspect_ratio="16:9",
                    resolution="720p",
                )

                if cancel_evt.is_set():
                    cancelled = True
                    break

                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                safe_term = "".join(
                    c if c.isalnum() else "_" for c in term)[:30]
                filename = f"grok_{timestamp}_{i}_{style}_{safe_term}.mp4"
                local_path = out_dir / filename

                with requests.get(response.url, stream=True, timeout=180, verify=certifi.where()) as dl_resp:
                    dl_resp.raise_for_status()
                    with open(local_path, "wb") as out_file:
                        for chunk in dl_resp.iter_content(chunk_size=8192):
                            if cancel_evt.is_set():
                                break
                            if chunk:
                                out_file.write(chunk)

                if cancel_evt.is_set():
                    # Partial download — drop the incomplete file.
                    try:
                        if local_path.exists():
                            local_path.unlink()
                    except Exception:
                        pass
                    cancelled = True
                    break

                # Grok caps at 720p; upscale to full 1080p (best-effort, via
                # ffmpeg) so clips drop crisply onto a 1080p timeline. Falls back
                # to the 720p original if ffmpeg is unavailable or fails.
                upscaled = _upscale_video_to_1080p(local_path)

                video_entry = {
                    "timecode": timecode,
                    "search_term": term,
                    "style": style,
                    "description": desc,
                    "generated_prompt": gen_prompt,
                    "resolution": "1080p" if upscaled else "720p",
                    "url": response.url,
                    "filename": str(local_path),
                }
                # Persist to Azure under the permanent Script-ID so the video is
                # restored next time this script is loaded (survives refresh). The
                # durable blob SAS URL replaces the short-lived xAI url for playback.
                blob_url = _persist_grok_video(
                    script_id, local_path, video_entry)
                if blob_url:
                    video_entry["url"] = blob_url
                    video_entry["persisted"] = True
                    video_entry["script_id"] = _safe_blob_id(script_id)
                videos.append(video_entry)

                _grok_emit(session_id, {
                    "type": "video_ready",
                    "index": i, "current": clip_no, "total": total,
                    "video": video_entry,
                    "message": f"✅ [{clip_no}/{total}] Saved {style} '{term}' → {local_path}",
                })
            except Exception as row_err:
                err_text, fatal = _grok_error_text(row_err)
                logger.warning(f"❌ Grok {style} clip '{term}' failed: {err_text}")
                failures.append({
                    "index": i,
                    "timecode": timecode,
                    "search_term": term,
                    "style": style,
                    "error": err_text,
                })
                _grok_emit(session_id, {
                    "type": "video_failed",
                    "index": i, "current": clip_no, "total": total,
                    "search_term": term, "style": style, "timecode": timecode,
                    "error": err_text,
                    "message": f"❌ [{clip_no}/{total}] Failed {style} '{term}': {err_text}",
                })
                if fatal:
                    stopped_reason = err_text
                    break

        if cancelled or stopped_reason:
            break

    grok_video_results[session_id] = {
        "videos": videos,
        "failures": failures,
        "cancelled": cancelled,
        "stopped_reason": stopped_reason,
        "output_dir": str(out_dir),
    }

    if cancelled:
        final_msg = f"🛑 Cancelled — kept {len(videos)} of {total} videos"
    elif stopped_reason:
        final_msg = (f"⛔ Grok videos stopped after {len(videos)}/{total}: "
                     f"{stopped_reason} Re-run the rows that are missing once that's fixed.")
    else:
        final_msg = f"✅ Grok videos complete: {len(videos)}/{total} (failed: {len(failures)})"
    logger.info(final_msg)
    _grok_emit(session_id, {
        "type": "done",
        "cancelled": cancelled,
        "stopped_reason": stopped_reason,
        "videos": videos,
        "failures": failures,
        "generated_count": len(videos),
        "failed_count": len(failures),
        "total_requested": total,
        "output_dir": str(out_dir),
        "message": final_msg,
    })


@app.route("/api/grok/generate-selected", methods=["POST"])
def grok_generate_selected_videos():
    """Start background Grok video generation for selected B-roll rows. Streams via SSE."""
    try:
        data = request.get_json() or {}
        selected_rows = data.get("selected_rows") or []
        api_key = _effective_key(data.get("api_key"), "grok_api_key", "XAI_API_KEY")
        script_title = (data.get("script_title") or "").strip()
        # Grok videos are tied to the permanent Script-ID so they accumulate
        # across every processing version of the script.
        script_id = (data.get("script_id") or "").strip()
        session_id = (data.get("session_id")
                      or "").strip() or str(uuid.uuid4())

        if not api_key:
            return jsonify({"success": False, "error": "Grok API key is required"}), 400
        if not selected_rows:
            return jsonify({"success": False, "error": "No rows selected"}), 400

        # Reset per-session state
        grok_video_cancel_events[session_id] = _threading.Event()
        grok_video_streams[session_id] = _queue.Queue()
        grok_video_results.pop(session_id, None)

        thread = _threading.Thread(
            target=_grok_generate_worker,
            args=(session_id, selected_rows, api_key, script_title, script_id),
            daemon=True,
        )
        thread.start()

        return jsonify({
            "success": True,
            "session_id": session_id,
            "total": len(selected_rows),
            "stream_url": f"/api/grok/progress/{session_id}",
            "cancel_url": f"/api/grok/cancel/{session_id}",
        })
    except Exception as e:
        logger.error(f"❌ Grok selected generation failed to start: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/grok/progress/<session_id>")
def grok_progress_stream(session_id):
    """SSE stream of per-video progress events for a Grok generation session."""
    q = grok_video_streams.get(session_id)
    if q is None:
        return "Session not found", 404

    def generate():
        try:
            while True:
                try:
                    payload = q.get(timeout=300)
                except _queue.Empty:
                    yield ": keepalive\n\n"
                    continue
                yield f"data: {json.dumps(payload)}\n\n"
                if payload.get("type") == "done":
                    break
        finally:
            # Leave results in grok_video_results for inspection; clean stream + cancel event.
            grok_video_streams.pop(session_id, None)
            grok_video_cancel_events.pop(session_id, None)

    return Response(generate(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    })


@app.route("/api/grok/cancel/<session_id>", methods=["POST"])
def grok_cancel(session_id):
    """Signal an in-flight Grok generation to stop after the current step. Already-saved videos are kept."""
    try:
        evt = grok_video_cancel_events.get(session_id)
        if evt is None:
            evt = _threading.Event()
            grok_video_cancel_events[session_id] = evt
        evt.set()
        logger.info(
            f"🛑 Grok video generation cancel requested for session {session_id}")
        return jsonify({"success": True, "session_id": session_id})
    except Exception as e:
        logger.error(f"❌ Failed to cancel Grok generation: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/test_word")
def test_word_page():
    """Test page for Word export functionality"""
    return render_template("test_word_export.html")


@app.route("/export_word", methods=["POST"])
def export_word():
    """Export script content to Word document"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "No data provided"})

        script_content = data.get("script_content", "")
        title = data.get("title", "AI Script")

        if not script_content:
            return jsonify({"success": False, "error": "No script content to export"})

        logger.info(
            f"📄 Exporting script to Word: {len(script_content)} characters")

        # Import Word processing libraries directly
        try:
            from docx import Document
            from docx.shared import Inches, Pt
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            logger.info("✅ Word processing libraries imported successfully")
        except ImportError as e:
            logger.error(f"❌ Failed to import docx libraries: {e}")
            return jsonify({"success": False, "error": "python-docx not available"})

        # Create temporary file path
        import tempfile
        temp_dir = Path(tempfile.gettempdir())
        temp_file = temp_dir / f"script_{uuid.uuid4().hex[:8]}.docx"

        # Convert script to Word document directly
        try:
            logger.info("📝 Creating Word document...")

            # Create a new Word document
            doc = Document()

            # Process the script content line by line
            lines = script_content.split('\n')
            logger.info(f"🔍 Processing {len(lines)} lines")

            i = 0
            while i < len(lines):
                line = lines[i].rstrip()

                # Skip empty lines
                if not line:
                    i += 1
                    continue

                # Handle markdown tables - detect header row with pipes
                if '|' in line:
                    # Look ahead to check if next line is a separator
                    is_table = False
                    if i + 1 < len(lines):
                        next_line = lines[i + 1].rstrip()
                        # Check if next line is a table separator (pipes, dashes, colons, spaces)
                        if '|' in next_line and all(c in '|-: \t' for c in next_line.replace('|', '')):
                            is_table = True
                    if not is_table:
                        # Not a table — treat as a regular paragraph and advance.
                        # (Lines like "Audience: [a | b | c]" used to cause an
                        # infinite loop because i was never incremented here.)
                        paragraph = doc.add_paragraph()
                        paragraph.add_run(line)
                        i += 1
                        continue
                    # This is a markdown table!
                    logger.info(f"📊 Detected table at line {i}")

                    # Collect header row
                    header_line = line
                    i += 1  # Skip to separator line
                    i += 1  # Skip separator, move to first data row

                    # Collect all data rows (lines with pipes)
                    data_lines = []
                    while i < len(lines):
                        data_line = lines[i].rstrip()
                        if '|' in data_line:
                            data_lines.append(data_line)
                            i += 1
                        else:
                            break

                    # Parse the table
                    # Split on pipes and clean up
                    header_cells = [cell.strip()
                                    for cell in header_line.split('|')]
                    # Remove empty cells from start/end if table has leading/trailing pipes
                    if header_cells and not header_cells[0]:
                        header_cells = header_cells[1:]
                    if header_cells and not header_cells[-1]:
                        header_cells = header_cells[:-1]

                    # Parse data rows
                    data_rows = []
                    for data_line in data_lines:
                        cells = [cell.strip()
                                 for cell in data_line.split('|')]
                        # Remove empty cells from start/end
                        if cells and not cells[0]:
                            cells = cells[1:]
                        if cells and not cells[-1]:
                            cells = cells[:-1]
                        if cells:  # Only add non-empty rows
                            data_rows.append(cells)

                    # Create Word table
                    if header_cells and data_rows:
                        logger.info(
                            f"📊 Creating Word table: {len(header_cells)} columns, {len(data_rows)} rows")

                        table = doc.add_table(
                            rows=1 + len(data_rows), cols=len(header_cells))
                        table.style = 'Light Grid Accent 1'

                        # Add headers
                        for col_idx, header in enumerate(header_cells):
                            if col_idx < len(table.rows[0].cells):
                                cell = table.rows[0].cells[col_idx]
                                cell.text = header
                                # Make header bold
                                for paragraph in cell.paragraphs:
                                    for run in paragraph.runs:
                                        run.bold = True

                        # Add data rows
                        for row_idx, row_data in enumerate(data_rows, start=1):
                            for col_idx, cell_text in enumerate(row_data):
                                if col_idx < len(header_cells) and row_idx < len(table.rows):
                                    table.rows[row_idx].cells[col_idx].text = cell_text

                        # Add spacing after table
                        doc.add_paragraph()
                        logger.info(f"✅ Table created successfully")
                    else:
                        logger.warning(
                            f"⚠️ Table parsing failed: headers={len(header_cells)}, rows={len(data_rows)}")

                    continue

                # Handle horizontal rules (---)
                elif line.strip() in ['---', '___', '***']:
                    doc.add_paragraph('_' * 50)
                    i += 1
                    continue

                # Handle headers (lines starting with #)
                elif line.startswith('#'):
                    level = len(line) - len(line.lstrip('#'))
                    text = line.lstrip('#').strip()

                    if level == 1:  # Main title
                        paragraph = doc.add_heading(text, level=1)
                        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    elif level == 2:  # Chapter/Section
                        paragraph = doc.add_heading(text, level=2)
                    else:  # Sub-sections
                        paragraph = doc.add_heading(text, level=3)
                    i += 1
                    continue

                # Handle bold text (**text**)
                elif '**' in line:
                    paragraph = doc.add_paragraph()
                    parts = line.split('**')
                    for idx, part in enumerate(parts):
                        if idx % 2 == 0:  # Normal text
                            if part:
                                paragraph.add_run(part)
                        else:  # Bold text
                            if part:
                                run = paragraph.add_run(part)
                                run.bold = True
                    i += 1
                    continue

                # Handle visual cues (lines with 🎬 emoji or [Visual:])
                elif ('🎬' in line or '[Visual:' in line or
                      (line.startswith('[') and ']' in line)):
                    paragraph = doc.add_paragraph()
                    run = paragraph.add_run(line)
                    run.italic = True
                    paragraph.space_before = Pt(6)
                    paragraph.space_after = Pt(6)
                    i += 1
                    continue

                # Regular paragraph
                else:
                    paragraph = doc.add_paragraph()
                    paragraph.add_run(line)
                    i += 1

            # Save document to temporary file
            doc.save(str(temp_file))
            logger.info(f"💾 Word document saved to: {temp_file}")

            if not temp_file.exists():
                return jsonify({"success": False, "error": "Failed to create Word document"})

            # Optionally also copy into the run's broll/ folder so the user has
            # a per-project archived copy of the B-roll table docx.
            if data.get("save_to_broll_dir"):
                try:
                    archive_title = data.get("script_title") or title
                    archive_root = _get_run_output_dir(
                        archive_title, create=True)
                    archive_dir = archive_root / "broll"
                    archive_dir.mkdir(parents=True, exist_ok=True)
                    archive_path = archive_dir / f"{title}.docx"
                    import shutil
                    shutil.copy2(str(temp_file), str(archive_path))
                    logger.info(
                        f"💾 Archived broll docx → {archive_path}")
                except Exception as arc_err:
                    logger.warning(
                        f"⚠️ Could not archive broll docx: {arc_err}")

            # Read the file and return as binary response
            with open(temp_file, 'rb') as f:
                file_content = f.read()

            # Clean up temp file
            temp_file.unlink()

            logger.info(f"✅ Word export successful: {len(file_content)} bytes")

            # Return file as binary response
            response = make_response(file_content)
            response.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            response.headers['Content-Disposition'] = f'attachment; filename="{title}.docx"'
            return response

        except Exception as e:
            logger.error(f"❌ Word conversion failed: {e}")
            return jsonify({"success": False, "error": f"Word conversion failed: {str(e)}"})

    except Exception as e:
        error_msg = f"Export to Word failed: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({"success": False, "error": error_msg})


# ---------------------------------------------------------------------------
# YouTube Publishing (AI for Roz channel)
# ---------------------------------------------------------------------------

def _yt_uploads_dir() -> Path:
    """Working directory for browser-uploaded videos and thumbnails."""
    base = Path.home() / ".scriptcraft" / "youtube_uploads"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _osascript_pick_file(prompt: str, types_clause: str = "") -> dict:
    """Show a macOS native file-open dialog and return the chosen path.

    ``types_clause`` is the literal AppleScript clause appended to the
    ``choose file`` command (e.g. ``of type {"mp4","mov"}``)."""
    import subprocess
    if sys.platform != "darwin":
        return {"success": False,
                "error": "Native file picker is only supported on macOS."}
    script = (
        'try\n'
        f'  set theFile to POSIX path of (choose file with prompt "{prompt}" {types_clause})\n'
        '  return theFile\n'
        'on error number -128\n'
        '  return "__CANCELLED__"\n'
        'end try'
    )
    try:
        out = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=300, check=False
        )
    except Exception as ex:
        return {"success": False, "error": f"osascript failed: {ex}"}
    if out.returncode != 0:
        return {"success": False,
                "error": (out.stderr or "osascript error").strip()}
    path = (out.stdout or "").strip()
    if not path or path == "__CANCELLED__":
        return {"success": False, "cancelled": True}
    return {"success": True, "path": path}


@app.route("/api/youtube/generate-details-from-transcript", methods=["POST"])
def api_youtube_generate_details_from_transcript():
    """Generate YouTube upload-details markdown from a timestamped Whisper
    transcript and save it as .md + .docx in the chosen output directory.

    Body JSON:
        {
            "transcript_text":  "[00:00:00] line one\n[00:00:03] line two...",  (preferred)
            "transcript_path":  "/abs/path/to/transcript.md",  (alternative)
            "script_title":     "AI for Beginners",
            "output_dir":       "/abs/path/to/output",  (optional, default current)
            "target_audience":  "general",   (optional)
            "video_length":     "10 minutes" (optional)
        }

    Returns:
        {
          "success": true,
          "youtube_details_md": "<full markdown>",
          "saved_md_path": "...",
          "saved_docx_path": "..."  (may be null if python-docx unavailable)
        }
    """
    try:
        data = request.get_json(silent=True) or {}

        transcript_text = (data.get("transcript_text") or "").strip()
        transcript_path = (data.get("transcript_path") or "").strip()
        script_title = (data.get("script_title") or "").strip() or "Untitled Video"
        target_audience = (data.get("target_audience") or "general").strip() or "general"
        video_length = (data.get("video_length") or "").strip() or None

        # Load transcript text from file if not inlined
        if not transcript_text and transcript_path:
            try:
                p = Path(transcript_path).expanduser()
                if not p.exists():
                    return jsonify({"success": False, "error": f"transcript_path not found: {transcript_path}"}), 400
                suffix = p.suffix.lower()
                if suffix == ".docx":
                    # python-docx required for binary Word files
                    try:
                        from docx import Document  # type: ignore
                    except ImportError:
                        return jsonify({
                            "success": False,
                            "error": "python-docx is required to read .docx transcripts. Install with: pip install python-docx",
                        }), 400
                    try:
                        doc = Document(str(p))
                        parts = []
                        for para in doc.paragraphs:
                            if para.text:
                                parts.append(para.text)
                        # Tables can also contain transcript rows
                        for tbl in doc.tables:
                            for row in tbl.rows:
                                for cell in row.cells:
                                    if cell.text:
                                        parts.append(cell.text)
                        transcript_text = "\n".join(parts).strip()
                    except Exception as docx_err:
                        return jsonify({
                            "success": False,
                            "error": f"failed to extract text from .docx: {docx_err}",
                        }), 400
                else:
                    transcript_text = p.read_text(encoding="utf-8", errors="replace").strip()
            except Exception as read_err:
                return jsonify({"success": False, "error": f"failed to read transcript: {read_err}"}), 400

        if not transcript_text:
            return jsonify({"success": False, "error": "transcript_text or transcript_path is required"}), 400

        # Guard against binary blobs that slipped through (e.g. a .docx renamed
        # to .md). If >5% of the first 4 KB is non-printable, the file is
        # almost certainly not a readable transcript.
        sample = transcript_text[:4096]
        if sample:
            non_print = sum(1 for c in sample if c not in "\r\n\t" and (ord(c) < 32 or ord(c) == 127))
            if non_print / max(len(sample), 1) > 0.05:
                return jsonify({
                    "success": False,
                    "error": (
                        "Transcript file appears to be binary, not text. "
                        "If you picked a .docx, re-pick it (the loader now handles .docx natively). "
                        "If it's a .md or .txt, re-export it as UTF-8 plain text."
                    ),
                }), 400

        # Resolve output directory
        out_dir_raw = (data.get("output_dir") or "").strip()
        if out_dir_raw:
            output_dir = Path(out_dir_raw).expanduser()
        else:
            output_dir = _get_output_parent_dir()
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except Exception as mkd_err:
            return jsonify({"success": False, "error": f"cannot create output_dir: {mkd_err}"}), 400

        # Call the existing YouTube details agent. The agent prompt already has
        # explicit rules for handling timestamped transcripts as chapter source.
        from linedrive_azure.agents import YouTubeUploadDetailsAgentClient
        agent = YouTubeUploadDetailsAgentClient()
        result = agent.generate_upload_details(
            script_content=transcript_text,
            script_title=script_title,
            target_audience=target_audience,
            video_length=video_length,
            primary_keywords=None,
            channel_focus=None,
            timeout=300,
        )
        if not result or not result.get("success"):
            err = (result or {}).get("error") or "agent returned no result"
            return jsonify({"success": False, "error": f"YouTube agent failed: {err}"}), 500

        details_md = (result.get("upload_details") or "").strip()
        if not details_md:
            return jsonify({"success": False, "error": "agent returned empty upload_details"}), 500

        # Refuse to write garbage to disk. A valid YouTube-details doc has
        # multiple "## " section headers; a refusal/empty response has none.
        if details_md.count("## ") < 3:
            return jsonify({
                "success": False,
                "error": (
                    "Agent returned a response without the expected markdown "
                    "sections (likely a content-filter refusal or truncation). "
                    f"First 300 chars: {details_md[:300]!r}. "
                    "Try renaming the video to remove ALL-CAPS words and re-run."
                ),
            }), 502

        # Safe filename stem
        safe_title = re.sub(r'[^A-Za-z0-9._-]+', '_', script_title).strip('_') or "youtube_details"
        md_path = output_dir / f"{safe_title}_youtube_details.md"
        md_path.write_text(details_md, encoding="utf-8")

        docx_path_str = None
        try:
            from docx import Document  # python-docx
            doc = Document()
            doc.add_heading(f"YouTube Details: {script_title}", level=1)
            for line in details_md.splitlines():
                doc.add_paragraph(line)
            docx_path = output_dir / f"{safe_title}_youtube_details.docx"
            doc.save(str(docx_path))
            docx_path_str = str(docx_path)
        except Exception as docx_err:
            logger.warning(f"⚠️ Could not save YouTube details .docx: {docx_err}")

        logger.info(
            f"📺 YouTube details generated from transcript ({len(details_md)} chars) → {md_path}")
        return jsonify({
            "success": True,
            "youtube_details_md": details_md,
            "saved_md_path": str(md_path),
            "saved_docx_path": docx_path_str,
        })
    except Exception as e:
        logger.error(f"❌ /api/youtube/generate-details-from-transcript failed: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


def _osascript_pick_folder(prompt: str) -> dict:
    """Show a macOS native folder-choose dialog and return the chosen path."""
    import subprocess
    if sys.platform != "darwin":
        return {"success": False,
                "error": "Native folder picker is only supported on macOS."}
    script = (
        'try\n'
        f'  set theFolder to POSIX path of (choose folder with prompt "{prompt}")\n'
        '  return theFolder\n'
        'on error number -128\n'
        '  return "__CANCELLED__"\n'
        'end try'
    )
    try:
        out = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=300, check=False
        )
    except Exception as ex:
        return {"success": False, "error": f"osascript failed: {ex}"}
    if out.returncode != 0:
        return {"success": False,
                "error": (out.stderr or "osascript error").strip()}
    path = (out.stdout or "").strip()
    if not path or path == "__CANCELLED__":
        return {"success": False, "cancelled": True}
    return {"success": True, "path": path}


@app.route("/api/youtube/pick-output-dir", methods=["GET"])
def api_youtube_pick_output_dir():
    """Native folder picker for the YouTube pipeline output directory."""
    res = _osascript_pick_folder("Choose output directory for YouTube details")
    if not res.get("success"):
        return jsonify(res), (200 if res.get("cancelled") else 500)
    return jsonify({"success": True, "path": res["path"]})


@app.route("/api/youtube/pick-transcript", methods=["GET"])
def api_youtube_pick_transcript():
    """Native file picker for a Whisper-style transcript (.md / .txt / .docx)."""
    res = _osascript_pick_file(
        "Choose a transcript file (.md / .txt / .docx)",
        'of type {"md","markdown","txt","docx"}'
    )
    if not res.get("success"):
        return jsonify(res), (200 if res.get("cancelled") else 500)
    p = Path(res["path"])
    if not p.exists() or not p.is_file():
        return jsonify({"success": False, "error": f"Selected file not found: {p}"}), 400
    return jsonify({"success": True, "path": str(p), "filename": p.name})


@app.route("/api/youtube/pick-video-path", methods=["GET"])
def youtube_pick_video_path():
    """Open a native OS file dialog and return the selected video path
    without uploading anything. The video must remain on the local disk
    where the YouTube uploader can read it directly."""
    res = _osascript_pick_file(
        "Choose the finished video to publish to YouTube",
        'of type {"mp4","mov","m4v","mkv","webm"}'
    )
    if not res.get("success"):
        return jsonify(res), (200 if res.get("cancelled") else 500)
    p = Path(res["path"])
    if not p.exists() or not p.is_file():
        return jsonify({"success": False,
                        "error": f"Selected file not found: {p}"}), 400
    return jsonify({
        "success": True,
        "path": str(p),
        "filename": p.name,
        "size_bytes": p.stat().st_size,
    })


@app.route("/api/youtube/pick-thumbnail-path", methods=["GET"])
def youtube_pick_thumbnail_path():
    """Open a native OS file dialog and return the selected thumbnail
    path. We validate extension and YouTube's 50 MB limit here."""
    import youtube_publisher as yp
    res = _osascript_pick_file(
        "Choose a thumbnail image (PNG or JPG, up to 50 MB)",
        'of type {"png","jpg","jpeg"}'
    )
    if not res.get("success"):
        return jsonify(res), (200 if res.get("cancelled") else 500)
    p = Path(res["path"])
    if not p.exists() or not p.is_file():
        return jsonify({"success": False,
                        "error": f"Selected file not found: {p}"}), 400
    if p.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        return jsonify({"success": False,
                        "error": f"Unsupported extension {p.suffix}"}), 400
    size = p.stat().st_size
    if size > yp.MAX_THUMBNAIL_BYTES:
        return jsonify({"success": False,
                        "error": "Thumbnail exceeds YouTube's 50 MB limit."
                        }), 400
    return jsonify({
        "success": True,
        "path": str(p),
        "filename": p.name,
        "size_bytes": size,
    })


@app.route("/api/youtube/pick-srt-path", methods=["GET"])
def youtube_pick_srt_path():
    """Open a native OS file dialog and return the selected .srt caption
    file path. Used by the Publish dialog so the user can attach an
    existing SRT (e.g. one exported alongside the DaVinci render) as
    the YouTube caption track instead of generating a new one."""
    res = _osascript_pick_file(
        "Choose an existing .srt caption file",
        'of type {"srt"}'
    )
    if not res.get("success"):
        return jsonify(res), (200 if res.get("cancelled") else 500)
    p = Path(res["path"])
    if not p.exists() or not p.is_file():
        return jsonify({"success": False,
                        "error": f"Selected file not found: {p}"}), 400
    if p.suffix.lower() != ".srt":
        return jsonify({"success": False,
                        "error": f"Unsupported extension {p.suffix} (need .srt)"}), 400
    return jsonify({
        "success": True,
        "path": str(p),
        "filename": p.name,
        "size_bytes": p.stat().st_size,
    })


@app.route("/api/youtube/upload-video-file", methods=["POST"])
def youtube_upload_video_file():
    """Receive a video file from the browser and save it to a working
    directory so the publisher can upload it by path."""
    try:
        from werkzeug.utils import secure_filename
        f = request.files.get("file")
        if not f:
            return jsonify({"success": False, "error": "no file"}), 400
        safe_name = secure_filename(f.filename or "video.mp4") or "video.mp4"
        target = _yt_uploads_dir() / safe_name
        f.save(str(target))
        return jsonify({
            "success": True,
            "path": str(target),
            "filename": safe_name,
            "size_bytes": target.stat().st_size,
        })
    except Exception as e:
        logger.error(f"❌ youtube_upload_video_file error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/upload-thumbnail", methods=["POST"])
def youtube_upload_thumbnail():
    """Receive a thumbnail image from the browser and save it locally."""
    try:
        from werkzeug.utils import secure_filename
        f = request.files.get("file")
        if not f:
            return jsonify({"success": False, "error": "no file"}), 400
        safe_name = secure_filename(f.filename or "thumbnail.png") \
            or "thumbnail.png"
        ext = Path(safe_name).suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg"}:
            return jsonify({"success": False,
                            "error": f"unsupported extension {ext}"}), 400
        target = _yt_uploads_dir() / safe_name
        f.save(str(target))
        import youtube_publisher as yp
        if target.stat().st_size > yp.MAX_THUMBNAIL_BYTES:
            target.unlink(missing_ok=True)
            return jsonify({"success": False,
                            "error": "Thumbnail exceeds YouTube's 50 MB limit."
                            }), 400
        return jsonify({
            "success": True,
            "path": str(target),
            "filename": safe_name,
            "size_bytes": target.stat().st_size,
        })
    except Exception as e:
        logger.error(f"❌ youtube_upload_thumbnail error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/auth-status", methods=["GET"])
def youtube_auth_status():
    try:
        import youtube_publisher as yp
        return jsonify({
            "success": True,
            "has_client_secret": yp.has_client_secret(),
            "is_authorized": yp.is_authorized(),
            "client_secret_path": str(yp.CLIENT_SECRET_PATH),
            "token_path": str(yp.TOKEN_PATH),
            "default_video_dir": str(yp.DEFAULT_VIDEO_DIR),
        })
    except Exception as e:
        logger.error(f"❌ youtube_auth_status error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/recent-videos", methods=["GET"])
def youtube_recent_videos():
    """List recently-modified video files in the configured Final dir."""
    try:
        import youtube_publisher as yp
        directory = request.args.get("dir") or None
        base = Path(directory).expanduser() if directory else None
        videos = yp.list_recent_videos(directory=base)
        return jsonify({
            "success": True,
            "videos": videos,
            "directory": str(base or yp.DEFAULT_VIDEO_DIR),
        })
    except Exception as e:
        logger.error(f"❌ youtube_recent_videos error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/published-videos", methods=["GET"])
def youtube_published_videos():
    """List the @AIwithRoz channel's published (uploaded) videos, newest first.

    Powers the "Promote a published video" browser in the Post to X composer so
    any older episode can be turned into a promo at any time. Returns an empty
    list (not an error) when YouTube isn't authorized yet, so the composer can
    show a friendly hint instead of failing.
    """
    try:
        import youtube_publisher as yp
        if not yp.is_authorized():
            return jsonify({
                "success": True,
                "authorized": False,
                "videos": [],
                "message": ("Connect the YouTube account first (Publish tab) "
                            "to browse published videos."),
            })
        try:
            max_results = int(request.args.get("max", 100))
        except (TypeError, ValueError):
            max_results = 100
        max_results = max(1, min(max_results, 200))
        videos = yp.list_published_videos(max_results=max_results)
        return jsonify({
            "success": True,
            "authorized": True,
            "videos": videos,
        })
    except Exception as e:
        logger.error(f"❌ youtube_published_videos error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/thumbnails", methods=["GET"])
def youtube_thumbnails():
    """List thumbnail images in the ``thumbnails`` folder next to a
    selected video (e.g. ~/Dev/Videos/Edited/Final/projectX/thumbnails)."""
    try:
        import youtube_publisher as yp
        video_path = (request.args.get("video_path") or "").strip()
        if not video_path:
            return jsonify({"success": False,
                            "error": "video_path is required"}), 400
        thumbs = yp.list_thumbnails_for_video(video_path)
        # Build serving URLs the UI can drop straight into <img src>.
        for t in thumbs:
            t["url"] = ("/api/youtube/thumbnail-image?path="
                        + urllib.parse.quote(t["path"], safe=""))
        return jsonify({
            "success": True,
            "thumbnails": thumbs,
            "directory": str(Path(video_path).expanduser().parent
                              / "thumbnails"),
        })
    except Exception as e:
        logger.error(f"❌ youtube_thumbnails error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/thumbnail-image", methods=["GET"])
def youtube_thumbnail_image():
    """Serve a thumbnail image file from disk. Restricted to images that
    live inside a ``thumbnails`` directory under the configured Final
    video root, so this cannot be used to read arbitrary files."""
    try:
        import youtube_publisher as yp
        raw = request.args.get("path", "")
        if not raw:
            return jsonify({"success": False,
                            "error": "path is required"}), 400
        target = Path(raw).expanduser().resolve()
        if not target.exists() or not target.is_file():
            return jsonify({"success": False,
                            "error": "file not found"}), 404
        if target.suffix.lower() not in yp.THUMBNAIL_EXTS:
            return jsonify({"success": False,
                            "error": "unsupported file type"}), 400
        # Containment check: must live under DEFAULT_VIDEO_DIR and inside
        # a directory literally named "thumbnails".
        root = yp.DEFAULT_VIDEO_DIR.expanduser().resolve()
        try:
            target.relative_to(root)
        except ValueError:
            return jsonify({"success": False,
                            "error": "path outside allowed root"}), 403
        if "thumbnails" not in {p.name for p in target.parents}:
            return jsonify({"success": False,
                            "error": "path is not in a thumbnails dir"}), 403
        return send_file(str(target), mimetype=None, conditional=True)
    except Exception as e:
        logger.error(f"❌ youtube_thumbnail_image error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/local-preview", methods=["GET"])
def youtube_local_preview():
    """Serve any image or video file from the user's home directory so
    the publish modal can preview the selected video and thumbnail.
    Restricted to $HOME and to known media extensions to prevent
    arbitrary disk reads."""
    try:
        raw = request.args.get("path", "")
        if not raw:
            return jsonify({"success": False,
                            "error": "path is required"}), 400
        target = Path(raw).expanduser().resolve()
        if not target.exists() or not target.is_file():
            return jsonify({"success": False,
                            "error": "file not found"}), 404
        # Containment: must live somewhere under the user's home dir.
        home = Path.home().resolve()
        try:
            target.relative_to(home)
        except ValueError:
            return jsonify({"success": False,
                            "error": "path outside home directory"}), 403
        ext = target.suffix.lower()
        media_exts = {".png", ".jpg", ".jpeg", ".webp", ".gif",
                      ".mp4", ".mov", ".m4v", ".mkv", ".webm"}
        if ext not in media_exts:
            return jsonify({"success": False,
                            "error": f"unsupported file type {ext}"}), 400
        mimetype = None
        if ext in {".mp4", ".m4v"}:
            mimetype = "video/mp4"
        elif ext == ".mov":
            mimetype = "video/quicktime"
        elif ext == ".webm":
            mimetype = "video/webm"
        elif ext == ".mkv":
            mimetype = "video/x-matroska"
        elif ext in {".jpg", ".jpeg"}:
            mimetype = "image/jpeg"
        elif ext == ".png":
            mimetype = "image/png"
        elif ext == ".webp":
            mimetype = "image/webp"
        elif ext == ".gif":
            mimetype = "image/gif"
        return send_file(str(target), mimetype=mimetype, conditional=True)
    except Exception as e:
        logger.error(f"❌ youtube_local_preview error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/preview-metadata", methods=["POST"])
def youtube_preview_metadata():
    """Parse the YouTube details markdown and return the metadata that
    will be sent to YouTube — lets the UI show a final review."""
    try:
        import youtube_publisher as yp
        data = request.get_json(silent=True) or {}
        md = data.get("youtube_details_md", "")
        if not md.strip():
            return jsonify({"success": False,
                            "error": "youtube_details_md is required"}), 400
        meta = yp.parse_youtube_details_markdown(md)
        return jsonify({
            "success": True,
            "metadata": {
                "title": meta.title,
                "description": meta.description,
                "tags": meta.tags,
                "hashtags": meta.hashtags,
                "category_id": meta.category_id,
                "made_for_kids": meta.made_for_kids,
            },
        })
    except Exception as e:
        logger.error(f"❌ youtube_preview_metadata error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/reveal-path", methods=["POST"])
def youtube_reveal_path():
    """Open Finder with the given file selected so the user can drag
    the SRT into the YouTube Studio captions uploader."""
    try:
        data = request.get_json(silent=True) or {}
        p = (data.get("path") or "").strip()
        if not p:
            return jsonify({"success": False, "error": "path required"}), 400
        target = Path(p).expanduser()
        if not target.exists():
            return jsonify({"success": False,
                            "error": f"Not found: {target}"}), 400
        import subprocess
        subprocess.Popen(["open", "-R", str(target)])
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/generate-srt", methods=["POST"])
def youtube_generate_srt():
    """Run whisper on the chosen video file and produce a .srt subtitle
    file the user can upload to YouTube. Does NOT touch the DaVinci
    timeline. Returns the absolute path of the .srt and a sibling URL
    the browser can use to download it."""
    try:
        data = request.get_json(silent=True) or {}
        video_path = (data.get("video_path") or "").strip()
        model = (data.get("model") or "medium").strip()
        language = (data.get("language") or "en").strip()
        if not video_path:
            return jsonify({"success": False,
                            "error": "video_path is required"}), 400
        src = Path(video_path).expanduser()
        if not src.exists() or not src.is_file():
            return jsonify({"success": False,
                            "error": f"Video file not found: {src}"}), 400

        whisper_bin = _find_whisper_cli()
        if not whisper_bin:
            return jsonify({
                "success": False,
                "error": "whisper CLI not found. Install with: "
                         "pip install openai-whisper",
            }), 500

        out_dir = src.parent / "captions"
        out_dir.mkdir(parents=True, exist_ok=True)

        import subprocess
        cmd = [
            whisper_bin, str(src),
            "--model", model,
            "--output_format", "srt",
            "--output_dir", str(out_dir),
            "--task", "transcribe",
            "--verbose", "False",
        ]
        if language:
            cmd += ["--language", language]
        logger.info(f"🎙️ Generating SRT: {' '.join(cmd)}")
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=60 * 60)
        if proc.returncode != 0:
            logger.error(f"❌ whisper SRT failed: {proc.stderr[:2000]}")
            return jsonify({"success": False,
                            "error": "whisper failed: "
                                     + (proc.stderr or proc.stdout)[-500:]}), 500

        srt_path = out_dir / (src.stem + ".srt")
        if not srt_path.exists():
            # Whisper may name it differently; pick newest .srt in out_dir.
            srts = sorted(out_dir.glob("*.srt"),
                          key=lambda p: p.stat().st_mtime, reverse=True)
            if srts:
                srt_path = srts[0]
        if not srt_path.exists():
            return jsonify({"success": False,
                            "error": "SRT file was not produced"}), 500
        return jsonify({
            "success": True,
            "srt_path": str(srt_path),
            "filename": srt_path.name,
            "size_bytes": srt_path.stat().st_size,
        })
    except Exception as e:
        logger.error(f"❌ youtube_generate_srt error: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/publish", methods=["POST"])
def youtube_publish():
    """Publish a finished video to YouTube. Returns immediately with
    an upload_id; poll /api/youtube/publish/status/<id> for progress."""
    try:
        import youtube_publisher as yp
        data = request.get_json(silent=True) or {}
        video_path = (data.get("video_path") or "").strip()
        md = data.get("youtube_details_md", "")
        privacy = (data.get("privacy_status") or "private").lower()
        notify = bool(data.get("notify_subscribers", True))
        # Optional manual overrides from the review modal.
        overrides = data.get("overrides") or {}

        if not video_path:
            return jsonify({"success": False,
                            "error": "video_path is required"}), 400
        if not md.strip() and not overrides.get("title"):
            return jsonify({"success": False,
                            "error": "youtube_details_md or overrides.title required"}), 400
        # We never publish publicly from this app — going public must be a
        # manual action in YouTube Studio.
        ALLOWED_PRIVACY = {"private", "unlisted"}
        if privacy not in ALLOWED_PRIVACY:
            return jsonify({"success": False,
                            "error": f"privacy_status must be one of {sorted(ALLOWED_PRIVACY)} "
                                     f"(public uploads must be toggled in YouTube Studio)"}), 400

        path = Path(video_path).expanduser()
        if not path.exists() or not path.is_file():
            return jsonify({"success": False,
                            "error": f"Video file not found: {path}"}), 400

        if not yp.has_client_secret():
            return jsonify({
                "success": False,
                "error": "Missing OAuth client secret",
                "setup_required": True,
                "client_secret_path": str(yp.CLIENT_SECRET_PATH),
            }), 400

        meta = yp.parse_youtube_details_markdown(md) if md.strip() else \
            yp.YouTubeMetadata(title=overrides.get("title", "Untitled"),
                               description=overrides.get("description", ""))
        # Apply overrides from the review modal (if user edited fields).
        if overrides.get("title"):
            meta.title = overrides["title"]
        if overrides.get("description"):
            meta.description = overrides["description"]
        if "tags" in overrides and isinstance(overrides["tags"], list):
            meta.tags = [str(t).strip() for t in overrides["tags"] if str(t).strip()]
        if "hashtags" in overrides and isinstance(overrides["hashtags"], list):
            meta.hashtags = [str(h).strip() for h in overrides["hashtags"] if str(h).strip()]
        if overrides.get("category_id"):
            meta.category_id = str(overrides["category_id"])
        if "made_for_kids" in overrides:
            meta.made_for_kids = bool(overrides["made_for_kids"])
        # Newer fields (synthetic media, language, recording date, embed).
        if "contains_synthetic_media" in overrides:
            meta.contains_synthetic_media = bool(
                overrides["contains_synthetic_media"])
        if overrides.get("default_language"):
            meta.default_language = str(overrides["default_language"])
        if overrides.get("default_audio_language"):
            meta.default_audio_language = str(overrides["default_audio_language"])
        if overrides.get("recording_date"):
            meta.recording_date = str(overrides["recording_date"])
        if "embeddable" in overrides:
            meta.embeddable = bool(overrides["embeddable"])
        meta.privacy_status = privacy

        # Optional thumbnail.
        thumbnail_path = (data.get("thumbnail_path") or "").strip() or None
        if thumbnail_path:
            tp = Path(thumbnail_path).expanduser()
            if not tp.exists() or not tp.is_file():
                return jsonify({"success": False,
                                "error": f"Thumbnail file not found: {tp}"}), 400
            if tp.suffix.lower() not in yp.THUMBNAIL_EXTS:
                return jsonify({
                    "success": False,
                    "error": f"Unsupported thumbnail extension {tp.suffix}. "
                             f"Allowed: {sorted(yp.THUMBNAIL_EXTS)}"
                }), 400
            if tp.stat().st_size > yp.MAX_THUMBNAIL_BYTES:
                return jsonify({
                    "success": False,
                    "error": f"Thumbnail is larger than YouTube's 50 MB limit: {tp}"
                }), 400
            thumbnail_path = str(tp)

        # Optional playlists to add the video to after upload.
        raw_pls = data.get("playlist_ids") or []
        if not isinstance(raw_pls, list):
            return jsonify({"success": False,
                            "error": "playlist_ids must be a list"}), 400
        playlist_ids = [str(p).strip() for p in raw_pls if str(p).strip()]

        # Optional existing .srt caption track (uploaded via captions.insert).
        srt_path = (data.get("srt_path") or "").strip() or None
        if srt_path:
            sp = Path(srt_path).expanduser()
            if not sp.exists() or not sp.is_file():
                return jsonify({"success": False,
                                "error": f"SRT caption file not found: {sp}"}), 400
            if sp.suffix.lower() != ".srt":
                return jsonify({"success": False,
                                "error": f"Caption file must be .srt (got {sp.suffix})"}), 400
            srt_path = str(sp)
        srt_language = (data.get("srt_language") or "en").strip() or "en"
        srt_track_name = (data.get("srt_track_name") or "English").strip() or "English"

        upload_id = str(uuid.uuid4())

        def _worker():
            try:
                yp.upload_video(str(path), meta, upload_id,
                                notify_subscribers=notify,
                                thumbnail_path=thumbnail_path,
                                playlist_ids=playlist_ids,
                                srt_path=srt_path,
                                srt_language=srt_language,
                                srt_track_name=srt_track_name)
            except Exception as ex:
                logger.error(f"❌ YouTube upload failed: {ex}")
                # The publisher already records error state, but ensure
                # we have a final status entry even for setup errors.
                from youtube_publisher import _set_state
                _set_state(upload_id, status="error", error=str(ex))

        _threading.Thread(target=_worker, daemon=True).start()

        return jsonify({
            "success": True,
            "upload_id": upload_id,
            "video_path": str(path),
            "filesize_bytes": path.stat().st_size,
            "metadata_preview": {
                "title": meta.title,
                "tags_count": len(meta.tags),
                "hashtags_count": len(meta.hashtags),
                "category_id": meta.category_id,
                "privacy_status": meta.privacy_status,
                "made_for_kids": meta.made_for_kids,
                "thumbnail_path": thumbnail_path,
                "srt_path": srt_path,
            },
        })
    except Exception as e:
        logger.error(f"❌ youtube_publish error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/playlists", methods=["GET"])
def youtube_list_playlists():
    """Return all playlists owned by the authorized channel so the UI
    can render a picker. Triggers OAuth on first call (same as publish)."""
    try:
        import youtube_publisher as yp
        if not yp.has_client_secret():
            return jsonify({
                "success": False,
                "error": "Missing OAuth client secret",
                "setup_required": True,
                "client_secret_path": str(yp.CLIENT_SECRET_PATH),
            }), 400
        playlists = yp.list_my_playlists()
        return jsonify({"success": True, "playlists": playlists})
    except Exception as e:
        logger.error(f"❌ youtube_list_playlists error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/publish/status/<upload_id>", methods=["GET"])
def youtube_publish_status(upload_id):
    """Poll endpoint for upload progress."""
    try:
        import youtube_publisher as yp
        state = yp.get_upload_status(upload_id)
        if state is None:
            return jsonify({"success": False,
                            "error": "Unknown upload_id"}), 404
        return jsonify({"success": True, "state": state})
    except Exception as e:
        logger.error(f"❌ youtube_publish_status error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/youtube/set-thumbnail", methods=["POST"])
def youtube_set_thumbnail():
    """Set (or retry) the custom thumbnail of an already-published video, so a
    failed thumbnail step never needs a re-upload."""
    data = request.get_json(silent=True) or {}
    video_id = (data.get("video_id") or "").strip()
    thumbnail_path = (data.get("thumbnail_path") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", video_id):
        return jsonify({"success": False, "error": "A valid video_id is required."}), 400
    try:
        import youtube_publisher as yp
        tp = Path(thumbnail_path).expanduser()
        if not thumbnail_path or not tp.is_file():
            return jsonify({"success": False,
                            "error": f"Thumbnail file not found: {tp}"}), 400
        if tp.suffix.lower() not in yp.THUMBNAIL_EXTS:
            return jsonify({"success": False,
                            "error": f"Unsupported thumbnail extension {tp.suffix}."}), 400
        if tp.stat().st_size > yp.MAX_THUMBNAIL_BYTES:
            return jsonify({"success": False,
                            "error": f"Thumbnail is larger than YouTube's 50 MB limit: {tp}"}), 400
        ok, err = yp.set_thumbnail(video_id, tp)
    except Exception as e:
        logger.error(f"❌ youtube_set_thumbnail error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500
    if not ok:
        return jsonify({"success": False, "error": err}), 502
    return jsonify({"success": True})


@app.route("/test-thumbnails")
def test_thumbnails():
    """Test page to view thumbnail gallery with existing thumbnails"""
    try:
        thumbnail_dir = Path.home() / "Dev" / "Thumbnails"

        # Get all PNG files
        if thumbnail_dir.exists():
            png_files = list(thumbnail_dir.glob("*.png"))
            # Take the most recent 6 files
            png_files.sort(key=lambda x: x.stat().st_mtime, reverse=True)
            png_files = png_files[:6]

            # Create thumbnail data
            thumbnails = []
            emotions = ["ANGRY", "SHOCKED", "SCARED",
                        "EXCITED", "SKEPTICAL", "DETERMINED"]
            for i, file_path in enumerate(png_files):
                thumbnails.append({
                    "emotion": emotions[i] if i < len(emotions) else f"VARIANT_{i+1}",
                    "text": f"Test thumbnail {i+1}",
                    "filename": file_path.name
                })

            return render_template("test_thumbnails.html", thumbnails=thumbnails)
        else:
            return "Thumbnail directory not found", 404
    except Exception as e:
        return f"Error: {str(e)}", 500


@app.route("/thumbnail-test")
def thumbnail_test():
    """Interactive thumbnail generation test page"""
    return render_template("thumbnail_test.html")


def _thumbnail_test_worker(session_id, topic, headlines, variations_per_option, engine=None):
    """Background worker: generates test thumbnails and streams progress events."""
    q = thumbnail_test_streams.get(session_id)

    def _emit(event_type, **kwargs):
        if q is None:
            return
        payload = {"type": event_type, **kwargs, "ts": time.time()}
        try:
            q.put(payload)
        except Exception:
            pass

    def _log(msg):
        print(msg)
        _emit("log", message=str(msg))

    try:
        _log(f"🎬 Generating thumbnails for: {topic}")
        if headlines:
            _log(f"🏷️ Hooks ({len(headlines)}): {headlines}")
        if variations_per_option:
            _log(f"🔢 Variations per hook: {variations_per_option}")

        from tools.media.emotional_thumbnail_generator import (
            EmotionalThumbnailGenerator,
        )

        thumbnail_gen = _make_thumbnail_generator(engine=engine)
        _log(f"✅ Generator initialized: "
             + ("Grok Imagine, " + str(getattr(thumbnail_gen, "model", "")) + ", "
                + str(len(getattr(thumbnail_gen, "refs", []))) + " style references"
                if getattr(thumbnail_gen, "engine", "") == "grok" else "Gemini (classic)"))
        _log(f"   Template: {thumbnail_gen.template_path}")
        _log(f"   Output:   {thumbnail_gen.output_dir}")

        thumb_cancel_evt = _threading.Event()
        thumbnail_cancel_events[session_id] = thumb_cancel_evt

        thumbnail_results = thumbnail_gen.generate_all_thumbnails(
            script_title=topic,
            script_content="Test script content",
            youtube_upload_details=None,
            headline_options=headlines or None,
            variations_per_option=variations_per_option,
            progress_callback=_log,
            cancel_check=thumb_cancel_evt.is_set,
        )

        if thumbnail_results and thumbnail_results.get("variations"):
            variations = thumbnail_results["variations"]
            output_dir = thumbnail_results.get("output_dir")
            _log(f"✅ Generated {len(variations)} thumbnails")
            if output_dir:
                _log(f"📁 Saved to: {output_dir}")

            thumbnail_test_results[session_id] = {
                "success": True,
                "thumbnails": variations,
                "output_dir": output_dir,
                "count": len(variations),
                "topic": topic,
            }
            _emit("done", success=True, thumbnails=variations,
                  output_dir=output_dir, count=len(variations),
                  download_url=f"/api/thumbnails/download/{session_id}")
        else:
            err = (thumbnail_results or {}).get(
                "error") or "No thumbnails generated"
            output_dir = (thumbnail_results or {}).get("output_dir")
            _log(f"❌ {err}")
            thumbnail_test_results[session_id] = {
                "success": False,
                "error": err,
                "output_dir": output_dir,
                "thumbnails": [],
            }
            _emit("done", success=False, error=err,
                  output_dir=output_dir, thumbnails=[])

    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        _log(f"❌ Thumbnail worker error: {e}")
        _log(tb)
        thumbnail_test_results[session_id] = {
            "success": False,
            "error": str(e),
            "thumbnails": [],
        }
        _emit("done", success=False, error=str(e), thumbnails=[])
    finally:
        thumbnail_cancel_events.pop(session_id, None)


@app.route("/generate-test-thumbnails", methods=["POST"])
def generate_test_thumbnails():
    """Start a thumbnail-generation session; progress streams via /api/thumbnails/progress/<id>."""
    try:
        data = request.json or {}
        topic = data.get("topic", "AI Testing")
        raw_headlines = data.get("headlines") or []
        headlines = [str(h).strip()
                     for h in raw_headlines if str(h or "").strip()][:3]
        variations_per_option = int(
            data.get("variations_per_option") or 0) or None
        engine = (data.get("engine") or "").strip().lower() or None

        session_id = str(uuid.uuid4())
        thumbnail_test_streams[session_id] = _queue.Queue()
        thumbnail_test_results.pop(session_id, None)

        print(f"\n{'='*70}")
        print(f"🎬 GENERATING TEST THUMBNAILS (session={session_id})")
        print(f"📝 Topic: {topic}")
        if headlines:
            print(f"🏷️ Headlines: {headlines}")
        if variations_per_option:
            print(f"🔢 Variations per headline: {variations_per_option}")
        print(f"{'='*70}\n")

        thread = _threading.Thread(
            target=_thumbnail_test_worker,
            args=(session_id, topic, headlines, variations_per_option, engine),
            daemon=True,
        )
        thread.start()

        return jsonify({
            "success": True,
            "session_id": session_id,
            "stream_url": f"/api/thumbnails/progress/{session_id}",
            "download_url": f"/api/thumbnails/download/{session_id}",
        })
    except Exception as e:
        print(f"\n❌ Error starting test thumbnails: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500


@app.route("/api/thumbnails/progress/<session_id>")
def thumbnails_progress_stream(session_id):
    """SSE stream of log/done events for a thumbnail generation session."""
    q = thumbnail_test_streams.get(session_id)
    if q is None:
        return "Session not found", 404

    def generate():
        try:
            while True:
                try:
                    payload = q.get(timeout=300)
                except _queue.Empty:
                    yield ": keepalive\n\n"
                    continue
                yield f"data: {json.dumps(payload)}\n\n"
                if payload.get("type") == "done":
                    break
        finally:
            thumbnail_test_streams.pop(session_id, None)

    return Response(generate(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    })


@app.route("/api/thumbnails/download/<session_id>")
def thumbnails_download_zip(session_id):
    """Download all thumbnails generated for a session as a single ZIP."""
    info = thumbnail_test_results.get(session_id)
    if not info or not info.get("thumbnails"):
        return jsonify({"error": "Session not found or no thumbnails"}), 404

    import io
    import zipfile

    buf = io.BytesIO()
    added = 0
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for var in info["thumbnails"]:
            fp = var.get("filepath")
            fn = var.get("filename") or (Path(fp).name if fp else None)
            if not fp or not fn:
                continue
            try:
                p = Path(fp)
                if p.exists():
                    zf.write(p, arcname=fn)
                    added += 1
            except Exception as e:
                logger.warning(f"Skipping thumbnail {fp}: {e}")

    if added == 0:
        return jsonify({"error": "No thumbnail files found on disk"}), 404

    buf.seek(0)
    safe_topic = re.sub(r'[^\w\-]+', '_', (info.get("topic")
                        or "thumbnails")).strip('_') or "thumbnails"
    zip_name = f"{safe_topic}_thumbnails_{session_id[:8]}.zip"
    return send_file(
        buf,
        mimetype="application/zip",
        as_attachment=True,
        download_name=zip_name,
    )


@app.route("/videos")
def public_videos():
    """Public read-only Video Gallery (finished videos). No toolbar/forms."""
    html = """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<meta name="robots" content="noindex,nofollow" />
<title>Video Gallery</title>
<style>
  :root { color-scheme: light dark; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:#0b1220; color:#e5e7eb; }
  header { padding:14px 22px; border-bottom:1px solid #1f2937; display:flex; align-items:center; gap:12px; flex-wrap:wrap; position:sticky; top:0; background:#0b1220; z-index:10; }
  header h1 { font-size:18px; margin:0; font-weight:600; }
  header .count { color:#9ca3af; font-size:13px; }
  main { padding:20px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(320px,1fr)); gap:18px; }
  .card { background:#111827; border:1px solid #1f2937; border-radius:10px; overflow:hidden; display:flex; flex-direction:column; }
  .card video { width:100%; height:auto; display:block; aspect-ratio:16/9; object-fit:cover; background:#000; }
  .card .body { padding:10px 12px; font-size:13px; }
  .card .title { font-weight:600; color:#f3f4f6; margin-bottom:6px; line-height:1.3; word-break:break-word; }
  .card .meta { color:#9ca3af; font-size:12px; }
  .empty, .err { color:#9ca3af; padding:24px; }
  .err { color:#fca5a5; }
  footer { padding:14px 22px; color:#6b7280; font-size:12px; border-top:1px solid #1f2937; }
</style></head>
<body>
  <header>
    <h1>🎥 Video Gallery</h1>
    <span id="count" class="count">Loading…</span>
  </header>
  <main>
    <div id="status" class="empty">Loading videos…</div>
    <div id="grid" class="grid" style="display:none"></div>
  </main>
  <footer>Read-only shared gallery.</footer>
<script>
(async function(){
  const grid = document.getElementById('grid');
  const status = document.getElementById('status');
  const countEl = document.getElementById('count');
  function fmtSize(n){ if(!n) return ''; const u=['B','KB','MB','GB']; let i=0; let v=n; while(v>=1024&&i<u.length-1){v/=1024;i++;} return v.toFixed(v>=100?0:1)+' '+u[i]; }
  function fmtDate(t){ if(!t) return ''; try { return new Date(t*1000).toLocaleDateString(); } catch(e){ return ''; } }
  try {
    const r = await fetch('/api/finished-videos');
    const data = await r.json();
    if (!data.success) {
      status.className = 'err';
      status.textContent = '⚠️ ' + (data.error || 'Failed to load videos');
      countEl.textContent = '';
      return;
    }
    const videos = data.videos || [];
    countEl.textContent = videos.length + ' video' + (videos.length===1?'':'s');
    if (videos.length === 0) {
      status.textContent = 'No videos available.';
      return;
    }
    status.style.display = 'none';
    grid.style.display = '';
    for (const v of videos) {
      const card = document.createElement('div');
      card.className = 'card';
      const title = v.title || v.filename || 'Untitled';
      const meta = [fmtSize(v.size), fmtDate(v.mtime), (v.ext||'').toUpperCase()].filter(Boolean).join(' · ');
      card.innerHTML = `
        <video controls preload="metadata" playsinline src="${v.stream_url}"></video>
        <div class="body">
          <div class="title">${title}</div>
          <div class="meta">${meta}</div>
        </div>`;
      grid.appendChild(card);
    }
  } catch (e) {
    status.className = 'err';
    status.textContent = '⚠️ ' + e.message;
  }
})();
</script>
</body></html>"""
    return Response(html, mimetype="text/html")


def _find_thumbnail_file(filename: str):
    """A generated thumbnail by file name, searched under the output folder and
    ~/Dev/Thumbnails, or None. The name is matched literally: glob characters
    and path separators are refused, so a request can't match other files."""
    name = (filename or "").strip()
    if not name or name.startswith(".") or any(c in name for c in "*?[]/\\"):
        return None
    for root in (_get_output_parent_dir(), Path.home() / "Dev" / "Thumbnails"):
        if root.exists():
            for match in root.rglob(name):
                return match
    return None


@app.route("/thumbnails/<filename>")
def serve_thumbnail(filename):
    """Serve generated thumbnail images"""
    try:
        file_path = _find_thumbnail_file(filename)

        if file_path and file_path.exists() and file_path.suffix.lower() in ['.png', '.jpg', '.jpeg']:
            mimetype = 'image/png'
            if file_path.suffix.lower() in ['.jpg', '.jpeg']:
                mimetype = 'image/jpeg'
            return send_file(file_path, mimetype=mimetype)
        return jsonify({"error": "Thumbnail not found"}), 404
    except Exception as e:
        logger.error(f"Error serving thumbnail: {e}")
        return jsonify({"error": str(e)}), 500


# ---- Thumbnail themes and prompt edits (Grok Imagine) ----
# The themes are the channel's reference thumbnails in tools/media/thumbnail_refs/
# (local only: the images are gitignored, so the cloud build has none). Any theme,
# generated thumbnail, or uploaded image can be edited with a plain-language
# prompt; each edit is saved as a new file next to its source.

def _thumbnail_themes() -> list:
    from tools.media.grok_thumbnail_generator import REFS_DIR, load_references
    return [dict(r, path=REFS_DIR / r["file"]) for r in load_references(REFS_DIR)]


@app.route("/api/thumbnails/themes", methods=["GET"])
def api_thumbnail_themes():
    try:
        themes = [{"file": t["file"], "description": t["description"],
                   "layouts": t["layouts"], "host": t["host"],
                   "url": f"/api/thumbnails/theme-image/{urllib.parse.quote(t['file'])}"}
                  for t in _thumbnail_themes()]
        return jsonify({"success": True, "themes": themes})
    except Exception as e:
        logger.error(f"❌ /api/thumbnails/themes failed: {e}")
        return jsonify({"success": False, "error": str(e), "themes": []}), 500


@app.route("/api/thumbnails/theme-image/<filename>", methods=["GET"])
def api_thumbnail_theme_image(filename):
    theme = next((t for t in _thumbnail_themes() if t["file"] == filename), None)
    if not theme:
        return jsonify({"error": "Theme not found"}), 404
    return send_file(theme["path"])


@app.route("/api/thumbnails/edit", methods=["POST"])
def api_thumbnail_edit():
    """Apply one prompt edit to a thumbnail with Grok Imagine (XAI_API_KEY).

    Body: {"source_kind": "generated" | "theme" | "upload", "source": <file
    name, theme file, or image data URL>, "instruction": "change the 3 to a 9",
    "include_images": [<image data URL>, ...]} (optional: up to 3 images to
    add, e.g. a logo). Returns {"success", "thumbnail"} where thumbnail has
    the gallery's fields.
    """
    import base64 as _b64
    data = request.get_json(silent=True) or {}
    kind = (data.get("source_kind") or "generated").strip().lower()
    source = (data.get("source") or "").strip()
    instruction = (data.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"success": False, "error": "Describe the change to make."}), 400
    data_url_re = re.compile(r"^data:image/(png|jpe?g|webp);base64,(.+)$", re.S)
    includes = []
    for item in (data.get("include_images") or [])[:4]:
        m = data_url_re.match(str(item or ""))
        if not m:
            return jsonify({"success": False,
                            "error": "Included images must be PNG, JPEG or WebP."}), 400
        includes.append(_b64.b64decode(m.group(2)))
    if len(includes) > 3:
        return jsonify({"success": False, "error": "Include at most 3 images per edit."}), 400
    if any(len(b) > 15 * 1024 * 1024 for b in includes):
        return jsonify({"success": False, "error": "An included image is over 15 MB."}), 400
    edits_dir = Path.home() / "Dev" / "Thumbnails" / "edits"
    try:
        if kind == "theme":
            theme = next((t for t in _thumbnail_themes() if t["file"] == source), None)
            if not theme:
                return jsonify({"success": False, "error": "Theme not found."}), 404
            src, out_dir = theme["path"], edits_dir
        elif kind == "upload":
            m = data_url_re.match(source)
            if not m:
                return jsonify({"success": False,
                                "error": "Upload a PNG, JPEG or WebP image."}), 400
            raw = _b64.b64decode(m.group(2))
            if len(raw) > 25 * 1024 * 1024:
                return jsonify({"success": False, "error": "Image is over 25 MB."}), 400
            edits_dir.mkdir(parents=True, exist_ok=True)
            ext = "jpg" if m.group(1).startswith("jp") else m.group(1)
            src = edits_dir / f"upload_{datetime.now():%Y%m%d_%H%M%S}.{ext}"
            src.write_bytes(raw)
            out_dir = edits_dir
        else:
            found = _find_thumbnail_file(source)
            if not found or found.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                return jsonify({"success": False, "error": f"Thumbnail not found: {source}"}), 404
            # Edit the full-resolution original when there is one; save next to the source.
            full = found.parent / "full" / f"{found.stem}_full.png"
            src = full if full.is_file() else found
            out_dir = found.parent
        from tools.media.grok_thumbnail_generator import GrokThumbnailGenerator
        gen = GrokThumbnailGenerator()
        logger.info(f"✏️ Thumbnail edit ({kind}: {src.name}"
                    f"{f', +{len(includes)} included image(s)' if includes else ''}): "
                    f"{instruction[:120]}")
        thumb = gen.edit_thumbnail(src, instruction, out_dir=out_dir, include_images=includes)
        return jsonify({"success": True, "thumbnail": thumb})
    except Exception as e:
        msg = str(e)
        if "moderation" in msg.lower():
            msg = "Grok Imagine's moderation blocked this edit. Try wording it differently."
        logger.error(f"❌ Thumbnail edit failed: {e}")
        return jsonify({"success": False, "error": msg[:400]}), 500


@app.route("/broll-images/<filename>")
def serve_broll_image(filename):
    """Serve generated B-roll images"""
    try:
        search_roots = [
            _get_output_parent_dir(),
            Path.home() / "Dev" / "brollimages",
        ]

        file_path = None
        for root in search_roots:
            if not root.exists():
                continue
            matches = list(root.rglob(filename))
            if matches:
                file_path = matches[0]
                break

        if file_path and file_path.exists() and file_path.suffix.lower() in ['.png', '.jpg', '.jpeg', '.webp']:
            # Determine mimetype based on extension
            mimetype = 'image/png'
            if file_path.suffix.lower() in ['.jpg', '.jpeg']:
                mimetype = 'image/jpeg'
            elif file_path.suffix.lower() == '.webp':
                mimetype = 'image/webp'

            return send_file(file_path, mimetype=mimetype)
        return jsonify({"error": "B-roll image not found"}), 404
    except Exception as e:
        logger.error(f"Error serving B-roll image: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/broll-videos/<filename>")
def serve_broll_video(filename):
    """Serve generated Grok B-roll videos from {output_dir}/broll or legacy ~/Dev/brollvideos."""
    try:
        safe_name = Path(filename).name
        candidates = []
        base = _get_output_base_dir()
        if base is not None:
            candidates.append(base / "broll" / safe_name)
            for run_broll in base.glob("*/broll"):
                candidates.append(run_broll / safe_name)
        candidates.append(Path.home() / "Dev" / "brollvideos" / safe_name)
        for file_path in candidates:
            if file_path.exists() and file_path.suffix.lower() == '.mp4':
                return send_file(file_path, mimetype='video/mp4')
        return jsonify({"error": "B-roll video not found"}), 404
    except Exception as e:
        logger.error(f"Error serving B-roll video: {e}")
        return jsonify({"error": str(e)}), 500


def _resolve_media_file(filename: str, kind: str):
    """Resolve a media filename to an absolute path. kind: 'image' | 'video' | 'thumbnail' | 'edl'."""
    # Strip any path components for safety
    safe_name = Path(filename).name
    if not safe_name or safe_name in ('.', '..'):
        return None

    if kind == 'video':
        candidates = []
        base = _get_output_base_dir()
        if base is not None:
            candidates.append(base / "broll" / safe_name)
            for run_broll in base.glob("*/broll"):
                candidates.append(run_broll / safe_name)
        candidates.append(Path.home() / "Dev" / "brollvideos" / safe_name)
        for candidate in candidates:
            if candidate.exists() and candidate.suffix.lower() == '.mp4':
                return candidate
        return None

    if kind == 'thumbnail':
        search_roots = [
            _get_output_parent_dir(),
            Path.home() / "Dev" / "Thumbnails",
        ]
        allowed_ext = {'.png', '.jpg', '.jpeg'}
        for root in search_roots:
            if not root.exists():
                continue
            matches = list(root.rglob(safe_name))
            if matches and matches[0].suffix.lower() in allowed_ext:
                return matches[0]
        return None

    if kind == 'edl':
        base = _get_output_base_dir()
        if base is not None:
            direct = base / "MDL" / safe_name
            if direct.exists() and direct.suffix.lower() == '.edl':
                return direct
            for run_mdl in base.glob("*/MDL"):
                candidate = run_mdl / safe_name
                if candidate.exists() and candidate.suffix.lower() == '.edl':
                    return candidate

        # Legacy fallback: previous flow wrote EDLs in cwd.
        candidate = Path.cwd() / safe_name
        if candidate.exists() and candidate.suffix.lower() == '.edl':
            return candidate
        # Also search the repo root just in case.
        repo_root = Path(__file__).resolve().parent.parent
        for root in (repo_root, repo_root.parent):
            c = root / safe_name
            if c.exists() and c.suffix.lower() == '.edl':
                return c
        return None

    # images: search the same roots used by serve_broll_image
    search_roots = [
        _get_output_parent_dir(),
        Path.home() / "Dev" / "brollimages",
    ]
    allowed_ext = {'.png', '.jpg', '.jpeg', '.webp'}
    for root in search_roots:
        if not root.exists():
            continue
        matches = list(root.rglob(safe_name))
        if matches:
            match = matches[0]
            if match.suffix.lower() in allowed_ext:
                return match
    return None


@app.route("/api/download-media-zip", methods=["POST"])
def download_media_zip():
    """Bundle selected B-roll images and/or Grok videos into a ZIP for download.

    Request JSON:
      {
        "title": "Optional script title (used in zip filename)",
        "images": ["filename1.png", ...],   # optional
        "videos": ["filename1.mp4", ...]    # optional
      }
    """
    import zipfile
    import re as _re

    try:
        data = request.get_json(silent=True) or {}
        title = (data.get("title") or "media").strip() or "media"
        images = data.get("images") or []
        videos = data.get("videos") or []

        if not images and not videos:
            return jsonify({"success": False, "error": "No files requested"}), 400

        # Sanitize title for filename
        safe_title = _re.sub(r'[^A-Za-z0-9._-]+', '_',
                             title).strip('_') or "media"
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_name = f"{safe_title}_media_{ts}.zip"

        buf = BytesIO()
        added = 0
        skipped = []
        with zipfile.ZipFile(buf, mode='w', compression=zipfile.ZIP_DEFLATED) as zf:
            for fn in images:
                path = _resolve_media_file(fn, 'image')
                if path is None:
                    skipped.append(fn)
                    continue
                zf.write(path, arcname=f"broll-images/{path.name}")
                added += 1
            for fn in videos:
                path = _resolve_media_file(fn, 'video')
                if path is None:
                    skipped.append(fn)
                    continue
                zf.write(path, arcname=f"grok-videos/{path.name}")
                added += 1

        if added == 0:
            return jsonify({
                "success": False,
                "error": "None of the requested files could be found on disk",
                "skipped": skipped,
            }), 404

        if skipped:
            logger.warning(
                f"⚠️ Media zip skipped {len(skipped)} missing files: {skipped[:5]}{'…' if len(skipped) > 5 else ''}")

        buf.seek(0)
        logger.info(
            f"📦 Built media zip '{zip_name}' with {added} files ({len(buf.getvalue())} bytes)")
        response = make_response(buf.getvalue())
        response.headers['Content-Type'] = 'application/zip'
        response.headers['Content-Disposition'] = f'attachment; filename="{zip_name}"'
        return response
    except Exception as e:
        logger.error(f"❌ download_media_zip failed: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/create_resolve_project", methods=["POST"])
def create_resolve_project():
    """Create a new DaVinci Resolve project with automated setup"""
    logger.info("=== DAVINCI RESOLVE PROJECT CREATION REQUEST ===")

    try:
        data = request.json
        script_title = data.get("script_title", "AI_Video_Project")
        edl_content = data.get("edl_content")
        edl_filename = data.get("edl_filename")
        generate_subtitles = bool(data.get("generate_subtitles", True))

        logger.info(f"📊 Script Title: {script_title}")
        logger.info(f"📄 EDL Filename: {edl_filename}")
        logger.info(
            f"📄 EDL Content Length: {len(edl_content) if edl_content else 0}")

        # Ensure generated Grok videos/images are in expected DaVinci project folders.
        try:
            sync_info = _sync_generated_media_to_project(
                _get_run_output_dir(script_title, create=True)
            )
            logger.info(
                f"🎞️ Pre-Resolve media sync: {sync_info['videos_copied']} video(s), "
                f"{sync_info['images_copied']} image(s) copied"
            )
        except Exception as sync_err:
            logger.warning(
                f"⚠️ Media sync before create_resolve_project failed: {sync_err}")

        # Save EDL content to temp file if provided
        edl_file_path = None
        if edl_content:
            import tempfile
            # Create temp file with .edl extension
            temp_fd, edl_file_path = tempfile.mkstemp(suffix='.edl', text=True)
            try:
                with os.fdopen(temp_fd, 'w') as f:
                    f.write(edl_content)
                logger.info(f"💾 Saved EDL to temp file: {edl_file_path}")
            except Exception as write_error:
                logger.error(f"❌ Failed to write EDL temp file: {write_error}")
                edl_file_path = None

        project_root = _get_run_output_dir(script_title, create=True)
        broll_media_path = str(project_root / "bRoll")
        images_media_path = str(project_root / "images")

        # Import the DaVinci Resolve API module
        from davinci_resolve_api import create_resolve_project as create_project

        # Create the project with EDL file path
        result = create_project(
            script_title,
            edl_file_path,
            broll_folder=broll_media_path,
            images_folder=images_media_path,
        )

        # Clean up temp file
        if edl_file_path and os.path.exists(edl_file_path):
            try:
                os.unlink(edl_file_path)
                logger.info(f"🗑️ Deleted temp EDL file: {edl_file_path}")
            except Exception as cleanup_error:
                logger.warning(
                    f"⚠️ Failed to delete temp EDL file: {cleanup_error}")

        if result.get("success"):
            logger.info(f"✅ Project created: {result.get('project_name')}")
            return jsonify(result)
        else:
            logger.error(f"❌ Project creation failed: {result.get('error')}")
            return jsonify(result), 500

    except ImportError as import_error:
        error_msg = f"Failed to import DaVinci Resolve API: {str(import_error)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({
            "success": False,
            "error": error_msg
        }), 500
    except Exception as e:
        error_msg = f"Unexpected error: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({
            "success": False,
            "error": error_msg
        }), 500


@app.route("/check_aroll_videos", methods=["POST"])
def check_aroll_videos():
    """Check if aRoll folder has any videos"""
    logger.info("=== CHECKING AROLL VIDEOS ===")

    def _is_video_file(filename: str) -> bool:
        return filename.lower().endswith((".mp4", ".mov", ".m4v"))

    def _get_default_aroll_source():
        """Return (folder_path, sorted_video_files) for default A-roll test clips.

        Search order:
        1. SCRIPTCRAFT_DEFAULT_AROLL_DIR env var (if set)
        2. ~/Dev/Davinci/Template/aRoll
        3. ~/Dev/Davinci/Template/Raw
        """
        candidate_dirs = []

        env_dir = (os.environ.get(
            "SCRIPTCRAFT_DEFAULT_AROLL_DIR") or "").strip()
        if env_dir:
            candidate_dirs.append(os.path.expanduser(env_dir))

        candidate_dirs.append(os.path.expanduser(
            "~/Dev/Davinci/Template/aRoll"))
        candidate_dirs.append(os.path.expanduser("~/Dev/Davinci/Template/Raw"))

        for folder in candidate_dirs:
            if not os.path.isdir(folder):
                continue
            files = sorted(
                [f for f in os.listdir(folder) if _is_video_file(f)])
            if files:
                return folder, files

        return None, []

    try:
        data = request.json
        script_title = data.get("script_title", "")

        if not script_title:
            return jsonify({
                "success": False,
                "error": "No script title provided"
            }), 400

        project_path = _get_run_output_dir(script_title, create=False)
        aroll_path = str(project_path / "aRoll")

        logger.info(f"📁 Script title: '{script_title}'")
        logger.info(f"📁 Run folder: '{project_path}'")
        logger.info(f"📁 Checking aroll path: {aroll_path}")
        logger.info(f"📁 Path exists: {os.path.exists(aroll_path)}")

        # Fallback: if the title-derived aRoll folder is missing OR empty,
        # also try the configured output_dir/aRoll directly. This matches the
        # user expectation: "set output dir = source for aRoll".
        def _has_videos(p: str) -> bool:
            try:
                return os.path.isdir(p) and any(
                    _is_video_file(f) for f in os.listdir(p)
                )
            except Exception:
                return False

        if not _has_videos(aroll_path):
            configured_dir = _get_output_parent_dir()
            alt_aroll = str(configured_dir / "aRoll")
            if alt_aroll != aroll_path and _has_videos(alt_aroll):
                logger.info(
                    f"📁 Falling back to configured output_dir aRoll: {alt_aroll}"
                )
                aroll_path = alt_aroll

        if not os.path.exists(aroll_path):
            # List what's actually in the output parent path to help debug
            base_path = _get_output_parent_dir()
            if os.path.exists(base_path):
                logger.info(f"📁 Base path exists, folders found:")
                for folder in os.listdir(base_path):
                    logger.info(f"   - {folder}")
            else:
                logger.info(f"📁 Base path does not exist: {base_path}")

            logger.info(f"📁 aRoll folder does not exist yet")

            default_source, default_videos = _get_default_aroll_source()
            return jsonify({
                "success": True,
                "video_count": 0,
                "videos": [],
                "default_available": len(default_videos) > 0,
                "default_video_count": len(default_videos),
                "default_source": default_source,
                "default_videos": default_videos,
            })

        # Count local project video files in aRoll folder
        video_files = [f for f in os.listdir(aroll_path) if _is_video_file(f)]

        logger.info(f"✅ Found {len(video_files)} video(s) in aRoll folder:")
        for vf in video_files:
            logger.info(f"   - {vf}")

        default_source, default_videos = _get_default_aroll_source()

        return jsonify({
            "success": True,
            "video_count": len(video_files),
            "videos": video_files,
            "default_available": len(default_videos) > 0,
            "default_video_count": len(default_videos),
            "default_source": default_source,
            "default_videos": default_videos,
        })

    except Exception as e:
        error_msg = f"Error checking aRoll videos: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({
            "success": False,
            "error": error_msg
        }), 500


@app.route("/create_resolve_with_videos", methods=["POST"])
def create_resolve_with_videos():
    """Create a DaVinci Resolve project with aRoll videos added to timeline"""
    logger.info("=== DAVINCI RESOLVE PROJECT CREATION WITH VIDEOS ===")

    try:
        data = request.json
        script_title = data.get("script_title", "AI_Video_Project")
        edl_content = data.get("edl_content")
        edl_filename = data.get("edl_filename")
        generate_subtitles = bool(data.get("generate_subtitles", True))

        logger.info(f"📊 Script Title: {script_title}")

        # Ensure generated Grok videos/images are in expected DaVinci project folders.
        try:
            sync_info = _sync_generated_media_to_project(
                _get_run_output_dir(script_title, create=True)
            )
            logger.info(
                f"🎞️ Pre-Resolve media sync: {sync_info['videos_copied']} video(s), "
                f"{sync_info['images_copied']} image(s) copied"
            )
        except Exception as sync_err:
            logger.warning(
                f"⚠️ Media sync before create_resolve_with_videos failed: {sync_err}")

        def _is_video_file(filename: str) -> bool:
            return filename.lower().endswith((".mp4", ".mov", ".m4v"))

        def _get_default_aroll_source():
            candidate_dirs = []

            env_dir = (os.environ.get(
                "SCRIPTCRAFT_DEFAULT_AROLL_DIR") or "").strip()
            if env_dir:
                candidate_dirs.append(os.path.expanduser(env_dir))

            candidate_dirs.append(os.path.expanduser(
                "~/Dev/Davinci/Template/aRoll"))
            candidate_dirs.append(os.path.expanduser(
                "~/Dev/Davinci/Template/Raw"))

            for folder in candidate_dirs:
                if not os.path.isdir(folder):
                    continue
                files = sorted(
                    [f for f in os.listdir(folder) if _is_video_file(f)])
                if files:
                    return folder, files

            return None, []

        use_default_aroll = bool(data.get("use_default_aroll", False))

        project_path = _get_run_output_dir(script_title, create=False)
        aroll_path = str(project_path / "aRoll")

        # Get list of video files
        video_files = []
        if os.path.exists(aroll_path):
            video_files = [f for f in os.listdir(
                aroll_path) if _is_video_file(f)]
            logger.info(f"📹 Found {len(video_files)} video(s) in aroll folder")

        # Fallback to configured output_dir/aRoll if title-derived folder is empty.
        if len(video_files) == 0:
            configured_dir = _get_output_parent_dir()
            alt_aroll = str(configured_dir / "aRoll")
            if alt_aroll != aroll_path and os.path.isdir(alt_aroll):
                alt_videos = [
                    f for f in os.listdir(alt_aroll) if _is_video_file(f)
                ]
                if alt_videos:
                    logger.info(
                        f"📁 Falling back to configured output_dir aRoll: "
                        f"{alt_aroll} ({len(alt_videos)} videos)"
                    )
                    aroll_path = alt_aroll
                    video_files = alt_videos

        # Optional fallback for testing DaVinci flow without downloaded HeyGen aRoll.
        used_default_aroll = False
        default_source = None
        if use_default_aroll and len(video_files) == 0:
            default_source, default_videos = _get_default_aroll_source()
            if default_source and default_videos:
                logger.info(
                    f"🧪 Using default A-roll test clips from: {default_source} "
                    f"({len(default_videos)} videos)"
                )
                aroll_path = default_source
                video_files = default_videos
                used_default_aroll = True
            else:
                logger.warning(
                    "⚠️ use_default_aroll requested, but no default clips were found"
                )

        # Sort videos by chapter/part order
        def parse_chapter_info(filename):
            """Extract chapter and part numbers from filename.

            Matches any filename containing Ch{N} and p{N}, with any
            non-alphanumeric separators in between (or none):
              Ch1p1, Ch1p2, Ch6p1         (no separator)
              Ch1-Pt1, Ch1-pt1, Ch2-p2   (dash + optional 't')
              Ch1_Pt1, Ch_1_p_1, Ch1.p1  (underscore / dot)
              Title-Ch3p2.mp4            (title prefix, any separator)
              heygen_...-Ch1p1_id.mp4    (heygen with ID suffix)
              Ch1p1b                     (b-duplicate sorts after Ch1p1)

            'AI with Roz' intro files always sort first.
            'AI with Roz Exit' files always sort last.
            Unknown files sort to the end.
            """
            import re
            name = filename

            # Exit clip ("AI with Roz Exit Clip.mov") always goes LAST,
            # after every chapter clip and any unknown clips.
            if re.search(r'AI\s+with\s+Roz.*Exit', name, re.IGNORECASE):
                return (99999, 0)

            # Hook clip(s) always sort to the FRONT of the timeline (before any
            # chapter clip). HeyGen names them like "{title}-hook",
            # "{title}-hook-2", "{title}-hook_{id}.mp4", etc. Multiple hooks
            # keep their numeric suffix order (hook = 1, hook-2 = 2, …).
            hook_match = re.search(
                r'[-_\s]hook(?:[-_]?(\d+))?(?:[-_.]|$)',
                name,
                re.IGNORECASE,
            )
            if hook_match:
                hook_idx = int(hook_match.group(1)) if hook_match.group(1) else 1
                logger.info(
                    f"   🔢 parse_chapter_info: {name} → HOOK (-1, {hook_idx})"
                )
                return (-1, hook_idx)

            # Detect chapter pattern first — a chapter clip wins even if its
            # title contains "AI with Roz" (e.g.
            # "AI with Roz  AI ZERO Knowledge of AI-Ch1p1_xxx.mp4").
            # Permissive pattern: Ch [sep] {X} [sep] p [t]? [sep] {Y} [b]?
            # where [sep] is any run of non-alphanumeric characters (or empty).
            chapter_match = re.search(
                r'Ch[^A-Za-z0-9]*?(\d+)[^A-Za-z0-9]*?[Pp][Tt]?[^A-Za-z0-9]*?(\d+)(b?)',
                name
            )
            if chapter_match:
                chapter_num = int(chapter_match.group(1))
                part_num = int(chapter_match.group(2))
                # 'b' duplicate sorts just after the main part
                part_frac = 0.5 if chapter_match.group(
                    3).lower() == 'b' else 0
                logger.info(
                    f"   🔢 parse_chapter_info: {name} → (Ch{chapter_num}, P{part_num}{'b' if part_frac else ''})"
                )
                return (chapter_num, part_num + part_frac)

            # Only treat as intro when there is NO chapter marker. This keeps
            # the standalone "AI with Roz v2.mov" intro at position 0 without
            # collapsing every chapter clip to (0, 0).
            if re.search(r'AI\s+with\s+Roz', name, re.IGNORECASE):
                logger.info(f"   🔢 parse_chapter_info: {name} → INTRO (0, 0)")
                return (0, 0)

            # Default to end of list
            logger.warning(
                f"   ⚠️ parse_chapter_info: NO chapter marker found in {name} → (999, 999)"
            )
            return (999, 999)

        # Sort videos by chapter order
        sorted_videos = sorted(video_files, key=parse_chapter_info)
        logger.info(f"📋 Sorted video order: {sorted_videos}")

        # Save EDL content to temp file if provided
        edl_file_path = None
        if edl_content:
            import tempfile
            temp_fd, edl_file_path = tempfile.mkstemp(suffix='.edl', text=True)
            try:
                with os.fdopen(temp_fd, 'w') as f:
                    f.write(edl_content)
                logger.info(f"💾 Saved EDL to temp file: {edl_file_path}")
            except Exception as write_error:
                logger.error(f"❌ Failed to write EDL temp file: {write_error}")
                edl_file_path = None

        # Import the DaVinci Resolve API module (force reload to get latest changes)
        import importlib
        import sys
        if 'davinci_resolve_api' in sys.modules:
            logger.info("🔄 Reloading davinci_resolve_api module...")
            import davinci_resolve_api
            importlib.reload(davinci_resolve_api)
            from davinci_resolve_api import create_resolve_project_with_videos
            logger.info("✅ Module reloaded successfully")
        else:
            logger.info(
                "📦 Loading davinci_resolve_api module for first time...")
            from davinci_resolve_api import create_resolve_project_with_videos

        logger.info(f"🎬 Calling create_resolve_project_with_videos...")
        logger.info(f"   Script title: {script_title}")
        logger.info(f"   EDL file: {edl_file_path}")
        logger.info(f"   aRoll path: {aroll_path}")
        logger.info(f"   Videos to add: {len(sorted_videos)}")

        broll_media_path = str(project_path / "bRoll")
        images_media_path = str(project_path / "images")

        # Create the project with videos
        result = create_resolve_project_with_videos(
            script_title,
            edl_file_path,
            aroll_path,
            sorted_videos,
            broll_media_path,
            images_media_path,
            generate_subtitles,
        )

        if isinstance(result, dict):
            result["used_default_aroll"] = used_default_aroll
            result["aroll_source"] = aroll_path
            if used_default_aroll:
                result["default_aroll_source"] = default_source

        # Clean up temp file
        if edl_file_path and os.path.exists(edl_file_path):
            try:
                os.unlink(edl_file_path)
                logger.info(f"🗑️ Deleted temp EDL file: {edl_file_path}")
            except Exception as cleanup_error:
                logger.warning(
                    f"⚠️ Failed to delete temp EDL file: {cleanup_error}")

        if result.get("success"):
            logger.info(
                f"✅ Project created with {len(sorted_videos)} videos: {result.get('project_name')}")
            return jsonify(result)
        else:
            logger.error(f"❌ Project creation failed: {result.get('error')}")
            return jsonify(result), 500

    except ImportError as import_error:
        error_msg = f"Failed to import DaVinci Resolve API: {str(import_error)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({
            "success": False,
            "error": error_msg
        }), 500
    except Exception as e:
        error_msg = f"Unexpected error: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({
            "success": False,
            "error": error_msg
        }), 500


@app.route("/execute_curl", methods=["POST"])
def execute_curl():
    """Execute a curl command and return the result"""
    logger.info("=== CURL COMMAND EXECUTION REQUEST ===")

    try:
        data = request.json
        curl_command = data.get("curl_command", "")

        if not curl_command:
            return jsonify({
                "success": False,
                "error": "No curl command provided"
            }), 400

        logger.info(
            f"📤 Executing curl command (first 100 chars): {curl_command[:100]}...")

        # Execute the curl command using subprocess
        import subprocess
        import shlex

        # Parse the curl command
        # Remove leading/trailing whitespace and newlines
        curl_command = curl_command.strip()

        # Execute the command
        try:
            result = subprocess.run(
                curl_command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=30
            )

            # Parse the response
            if result.returncode == 0:
                # Try to parse JSON response
                try:
                    import json
                    response_data = json.loads(result.stdout)

                    # Extract job ID if available (HeyGen specific).
                    # HeyGen V3 (/v3/templates/{id}) returns the video id at
                    # data.id; the legacy V2 endpoint used data.video_id. Check
                    # both so polling starts regardless of endpoint version.
                    job_id = None
                    if isinstance(response_data, dict):
                        data_obj = response_data.get('data') or {}
                        if not isinstance(data_obj, dict):
                            data_obj = {}
                        job_id = data_obj.get('video_id') or \
                            data_obj.get('id') or \
                            response_data.get('video_id') or \
                            response_data.get('job_id') or \
                            response_data.get('id')

                    logger.info(f"✅ Curl command executed successfully")
                    if job_id:
                        logger.info(f"📋 Job ID: {job_id}")

                    return jsonify({
                        "success": True,
                        "response": response_data,
                        "job_id": job_id,
                        "raw_output": result.stdout
                    })
                except json.JSONDecodeError:
                    # Not JSON, return raw output
                    logger.info(f"✅ Curl command executed (non-JSON response)")
                    return jsonify({
                        "success": True,
                        "raw_output": result.stdout
                    })
            else:
                error_msg = result.stderr or "Command failed with no error message"
                logger.error(f"❌ Curl command failed: {error_msg}")
                return jsonify({
                    "success": False,
                    "error": error_msg,
                    "return_code": result.returncode
                }), 500

        except subprocess.TimeoutExpired:
            logger.error("❌ Curl command timed out after 30 seconds")
            return jsonify({
                "success": False,
                "error": "Command timed out after 30 seconds"
            }), 500

    except Exception as e:
        error_msg = f"Error executing curl command: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({
            "success": False,
            "error": error_msg
        }), 500


@app.route("/setup_project", methods=["POST"])
def setup_project():
    """Set up project folder structure and copy template files"""
    logger.info("=== PROJECT SETUP REQUEST ===")

    try:
        data = request.json
        script_title = data.get("script_title", "")
        script_content = data.get("script_content", "")

        if not script_title:
            return jsonify({
                "success": False,
                "error": "No script title provided"
            }), 400

        import os
        import shutil
        from pathlib import Path

        # Define paths
        safe_title = _safe_title_for_paths(script_title)
        project_path = _get_run_output_dir(script_title, create=True)
        template_path = Path.home() / "Dev" / "Davinci" / "Template"

        logger.info(f"📁 Creating project folder: {project_path}")

        # Create project directory if it doesn't exist
        # IMPORTANT: Do NOT delete existing project - preserve downloaded videos!
        if project_path.exists():
            logger.info(f"✅ Project folder already exists: {project_path}")
            logger.info(
                "   Preserving existing aRoll videos and other content")
        else:
            project_path.mkdir(parents=True, exist_ok=True)
            logger.info(f"✅ Created new project folder")

        # Ensure subfolders exist (without deleting existing content)
        aroll_path = project_path / "aRoll"
        aroll_path.mkdir(exist_ok=True)
        broll_path = project_path / "bRoll"
        broll_path.mkdir(exist_ok=True)
        images_path = project_path / "images"
        images_path.mkdir(exist_ok=True)
        script_path = project_path / "script"
        script_path.mkdir(exist_ok=True)

        # Copy template files ONLY if project is new (no aroll videos exist)
        aroll_videos = list(aroll_path.glob("*.mp4"))
        if template_path.exists() and len(aroll_videos) == 0:
            logger.info(f"📋 Copying template from: {template_path}")
            file_count = sum(
                1 for _ in template_path.rglob('*') if _.is_file())
            logger.info(f"📦 Found {file_count} files to copy...")

            copied_count = 0
            for item in template_path.iterdir():
                # Never copy the heygen folder into the project.
                if item.name.lower() == "heygen":
                    logger.info(
                        f"⏭️ Skipping heygen folder (excluded from project copy)")
                    continue
                dest = project_path / item.name
                if item.is_dir():
                    # Count files in directory
                    dir_files = sum(1 for _ in item.rglob('*') if _.is_file())
                    logger.info(
                        f"📁 Copying directory: {item.name} ({dir_files} files)..."
                    )
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                    copied_count += dir_files
                else:
                    shutil.copy2(item, dest)
                    copied_count += 1

                # Log progress every 100 files
                if copied_count % 100 == 0:
                    logger.info(
                        f"📊 Progress: {copied_count}/{file_count} files copied")

            logger.info(f"✅ Template files copied ({copied_count} total)")
        elif len(aroll_videos) > 0:
            logger.info(
                f"ℹ️ Skipping template copy - {len(aroll_videos)} "
                f"aRoll videos already exist"
            )
        else:
            logger.warning(
                f"⚠️ Template path not found: {template_path}"
            )

        # Create script subdirectory
        script_dir = project_path / "script"
        script_dir.mkdir(exist_ok=True)

        # Sync generated media into DaVinci project structure.
        # - Grok videos: broll -> bRoll
        # - Generated images already produced in project/images are kept there
        # - Legacy fallback copies from ~/Dev/brollimages when needed
        media_sync = _sync_generated_media_to_project(project_path)
        logger.info(
            f"🎞️ Media sync complete: {media_sync['videos_copied']} video(s) -> bRoll, "
            f"{media_sync['images_copied']} image(s) copied"
        )

        # Save script as Word document if content provided
        if script_content:
            import sys
            import asyncio

            # Import word processing from console_ui
            sys.path.insert(
                0, str(Path(__file__).parent.parent / "console_ui")
            )
            from word_processing import convert_markdown_to_word

            script_file = script_dir / f"{safe_title}.docx"
            logger.info(f"📝 Creating script document: {script_file}")

            # Convert and save (handle async function)
            try:
                asyncio.run(convert_markdown_to_word(
                    markdown_content=script_content,
                    output_file_path=str(script_file),
                    template_path=None,
                    title=script_title
                ))
                logger.info(f"✅ Script saved: {script_file}")
            except Exception as word_error:
                logger.error(f"❌ Word document error: {word_error}")
                # Continue anyway - project still set up

        return jsonify({
            "success": True,
            "project_path": str(project_path),
            "script_dir": str(script_dir),
            "media_sync": media_sync,
        })

    except Exception as e:
        error_msg = f"Error setting up project: {str(e)}"
        logger.error(f"❌ {error_msg}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            "success": False,
            "error": error_msg
        }), 500


@app.route("/check_video_status", methods=["POST"])
def check_video_status():
    """Check HeyGen video generation status and download when complete"""
    logger.info("=== VIDEO STATUS CHECK REQUEST ===")

    try:
        data = request.json
        video_id = data.get("video_id", "")
        api_key = _effective_key(data.get("api_key", ""), "heygen_api_key", "HEYGEN_API_KEY")

        if not video_id:
            return jsonify({
                "success": False,
                "error": "No video ID provided"
            }), 400

        if not api_key:
            return jsonify({
                "success": False,
                "error": "No API key provided"
            }), 400

        logger.info(f"📹 Checking status for video ID: {video_id}")

        import requests

        # Check video status
        # HeyGen v3: GET /v3/videos/{video_id} (replaces v1/video_status.get)
        video_status_url = f"https://api.heygen.com/v3/videos/{video_id}"
        headers = {
            "accept": "application/json",
            "x-api-key": api_key,
        }

        try:
            response = requests.get(
                video_status_url, headers=headers, timeout=10
            )
            response_data = response.json()

            if response.status_code != 200:
                error_msg = ((response_data.get("error") or {}).get("message") if isinstance(response_data.get("error"), dict) else response_data.get("error")) or response_data.get("message") or "Unknown error"
                logger.error(f"❌ HeyGen API error: {error_msg}")
                return jsonify({
                    "success": False,
                    "error": f"HeyGen API error: {error_msg}"
                }), 500

            status = response_data.get("data", {}).get("status", "unknown")
            logger.info(f"📊 Video status: {status}")

            result = {
                "success": True,
                "status": status,
                "video_id": video_id
            }

            if status == "completed":
                video_url = response_data.get("data", {}).get("video_url")
                thumb_url = response_data.get("data", {}).get(
                    "thumbnail_url"
                )

                if video_url:
                    result["video_url"] = video_url
                    result["thumbnail_url"] = thumb_url
                    logger.info(f"✅ Video completed! URL: {video_url}")
                else:
                    msg = "⚠️ Video marked as completed but no URL"
                    logger.warning(msg)

            elif status == "failed":
                error = (response_data.get("data", {}).get("failure_message")
                    or response_data.get("data", {}).get("failure_code")
                    or "Unknown error")
                result["error"] = error
                logger.error(f"❌ Video generation failed: {error}")

            return jsonify(result)

        except requests.RequestException as req_error:
            error_msg = f"Network error: {str(req_error)}"
            logger.error(f"❌ {error_msg}")
            return jsonify({
                "success": False,
                "error": error_msg
            }), 500

    except Exception as e:
        error_msg = f"Error checking video status: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({
            "success": False,
            "error": error_msg
        }), 500


@app.route("/download_heygen_video", methods=["POST"])
def download_heygen_video():
    """Download completed HeyGen video to project folder"""
    logger.info("=== VIDEO DOWNLOAD REQUEST ===")

    try:
        data = request.json
        video_url = data.get("video_url", "")
        video_id = data.get("video_id", "")
        chapter_name = data.get("chapter_name", "video")
        script_title = data.get("script_title", "")

        if not video_url:
            return jsonify({
                "success": False,
                "error": "No video URL provided"
            }), 400

        logger.info(f"⬇️ Downloading video: {video_id}")

        import requests
        from pathlib import Path

        try:
            # Download video content
            video_response = requests.get(video_url, timeout=60)

            if video_response.status_code != 200:
                status_code = video_response.status_code
                logger.error(f"❌ Failed to download video: {status_code}")
                return jsonify({
                    "success": False,
                    "error": f"Failed to download video: {status_code}"
                }), 500

            # Create safe names
            safe_chars = (' ', '-', '_')
            safe_chapter_name = "".join(
                c for c in chapter_name
                if c.isalnum() or c in safe_chars
            ).rstrip()

            safe_title = "".join(
                c for c in script_title
                if c.isalnum() or c in safe_chars
            ).rstrip().replace(' ', '_') if script_title else "default"

            filename = f"{safe_chapter_name}_{video_id[:8]}.mp4"

            # Save to project aroll folder if script title provided
            if script_title:
                project_path = _get_run_output_dir(script_title, create=True)
                aroll_path = project_path / "aRoll"

                # Create project folders if they don't exist
                aroll_path.mkdir(parents=True, exist_ok=True)
                broll_path = project_path / "bRoll"
                broll_path.mkdir(parents=True, exist_ok=True)
                images_path = project_path / "images"
                images_path.mkdir(parents=True, exist_ok=True)

                # Save video file
                video_file = aroll_path / filename
                with open(video_file, 'wb') as f:
                    f.write(video_response.content)

                logger.info(
                    f"✅ Video saved to project: {video_file}"
                )

                return jsonify({
                    "success": True,
                    "filename": filename,
                    "path": str(video_file)
                })
            else:
                # No script title - return as download
                from io import BytesIO
                video_buffer = BytesIO(video_response.content)
                video_buffer.seek(0)

                logger.info(
                    f"✅ Video downloaded successfully: {filename}"
                )

                return send_file(
                    video_buffer,
                    mimetype='video/mp4',
                    as_attachment=True,
                    download_name=filename
                )

        except requests.RequestException as req_error:
            error_msg = f"Network error: {str(req_error)}"
            logger.error(f"❌ {error_msg}")
            return jsonify({
                "success": False,
                "error": error_msg
            }), 500

    except Exception as e:
        error_msg = f"Error downloading video: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return jsonify({
            "success": False,
            "error": error_msg
        }), 500


@app.route("/test-comparisons")
def test_comparisons():
    """Test endpoint to preview the chapter comparisons tab without running full workflow"""

    # Mock chapter comparison data
    mock_comparisons = [
        {
            'chapter_num': 1,
            'original': '''Welcome to our channel! Today we're diving into an amazing topic that will change how you think about productivity.

Let's start with the basics and understand why this matters.''',
            'revised': '''Welcome to our channel! Today we're exploring a game-changing approach to productivity that actually works.

Let's dive into the fundamentals and discover why this is so important for your success.''',
            'feedback': '''Reviewer Feedback:
- Opening hook needs more impact
- Changed "amazing topic" to "game-changing approach" for stronger language
- Adjusted second paragraph for better flow'''
        },
        {
            'chapter_num': 2,
            'original': '''The first key principle is understanding your goals. You need to know what you want to achieve.

Without clear goals, you'll struggle to make progress.''',
            'revised': '''The first crucial principle is crystal-clear goal setting. You must define exactly what success looks like.

Without specific, measurable goals, you're just wandering without direction.''',
            'feedback': '''Reviewer Feedback:
- Made language more specific and actionable
- Changed "understanding" to "crystal-clear goal setting"
- Strengthened the consequence statement'''
        },
        {
            'chapter_num': 3,
            'original': '''Now let's talk about time management. It's important to schedule your day properly.

Make sure you allocate time for important tasks.''',
            'revised': '''Here's where time management becomes your superpower. Block out your day strategically, not randomly.

Protect prime hours for your most critical, high-impact work.''',
            'feedback': '''Reviewer Feedback:
- Added energy to the opening with "superpower"
- Changed passive "schedule" to active "block out"
- Made the advice more specific and actionable'''
        }
    ]

    # Mock thumbnails for testing
    mock_thumbnails = [
        {
            'id': 'test-thumb-1',
            'url': 'data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMTI4MCIgaGVpZ2h0PSI3MjAiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+PHJlY3Qgd2lkdGg9IjEyODAiIGhlaWdodD0iNzIwIiBmaWxsPSIjMWU0MGFmIi8+PHRleHQgeD0iNTAlIiB5PSI1MCUiIGZvbnQtZmFtaWx5PSJBcmlhbCIgZm9udC1zaXplPSI4MCIgZmlsbD0id2hpdGUiIHRleHQtYW5jaG9yPSJtaWRkbGUiIGR5PSIuM2VtIj5UZXN0IFRodW1ibmFpbCAxPC90ZXh0Pjwvc3ZnPg==',
            'style': 'bold'
        }
    ]

    # Render the main template
    return render_template('index.html',
                           test_mode=True,
                           test_comparisons=mock_comparisons,
                           test_thumbnails=mock_thumbnails)


# ── DaVinci Resolve Audio Render ──────────────────────────────────────────────

def _resolve_env_setup():
    """Set RESOLVE_SCRIPT_API/LIB env vars and ensure Modules path is in sys.path."""
    resolve_script_api = (
        "/Library/Application Support/Blackmagic Design/"
        "DaVinci Resolve/Developer/Scripting"
    )
    os.environ["RESOLVE_SCRIPT_API"] = resolve_script_api
    os.environ["RESOLVE_SCRIPT_LIB"] = (
        "/Applications/DaVinci Resolve/DaVinci Resolve.app/"
        "Contents/Libraries/Fusion/fusionscript.so"
    )
    modules_path = os.path.join(resolve_script_api, "Modules")
    if modules_path not in sys.path:
        sys.path.append(modules_path)


@app.route("/api/resolve/list-projects", methods=["GET"])
def api_resolve_list_projects():
    """Return the projects in the current Resolve project-manager folder.

    Lets the user pick a project from the web GUI before rendering, instead of
    requiring it to already be open in Resolve.
    """
    try:
        _resolve_env_setup()
        import DaVinciResolveScript as dvr_script  # type: ignore
        resolve = dvr_script.scriptapp("Resolve")
        if resolve is None:
            return jsonify({"success": False, "error": "DaVinci Resolve is not running or not reachable."}), 500

        pm = resolve.GetProjectManager()
        try:
            projects = list(pm.GetProjectListInCurrentFolder() or [])
        except Exception as _e:
            projects = []
        current = pm.GetCurrentProject()
        current_name = current.GetName() if current else None
        return jsonify({
            "success": True,
            "projects": projects,
            "current_project": current_name,
        })
    except Exception as e:
        logger.error(f"❌ /api/resolve/list-projects failed: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/resolve/load-project", methods=["POST"])
def api_resolve_load_project():
    """Load (open) a Resolve project by name from the current folder.

    Body JSON: {"project_name": "My Project"}
    """
    try:
        data = request.get_json(silent=True) or {}
        project_name = (data.get("project_name") or "").strip()
        if not project_name:
            return jsonify({"success": False, "error": "project_name is required"}), 400

        _resolve_env_setup()
        import DaVinciResolveScript as dvr_script  # type: ignore
        resolve = dvr_script.scriptapp("Resolve")
        if resolve is None:
            return jsonify({"success": False, "error": "DaVinci Resolve is not running or not reachable."}), 500

        pm = resolve.GetProjectManager()
        current = pm.GetCurrentProject()
        if current and current.GetName() == project_name:
            return jsonify({"success": True, "project": project_name, "already_open": True})

        ok = bool(pm.LoadProject(project_name))
        if not ok:
            return jsonify({
                "success": False,
                "error": f"LoadProject('{project_name}') returned False. Make sure the project exists in the currently selected Resolve project folder.",
            }), 400

        loaded = pm.GetCurrentProject()
        loaded_name = loaded.GetName() if loaded else project_name
        return jsonify({"success": True, "project": loaded_name, "already_open": False})
    except Exception as e:
        logger.error(f"❌ /api/resolve/load-project failed: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/resolve/list-timelines", methods=["GET"])
def api_resolve_list_timelines():
    """Return the current DaVinci Resolve project and its timelines."""
    try:
        _resolve_env_setup()
        import DaVinciResolveScript as dvr_script  # type: ignore
        resolve = dvr_script.scriptapp("Resolve")
        if resolve is None:
            return jsonify({"success": False, "error": "DaVinci Resolve is not running or not reachable."}), 500

        pm = resolve.GetProjectManager()
        project = pm.GetCurrentProject()
        if project is None:
            return jsonify({"success": False, "error": "No project is open in DaVinci Resolve."}), 400

        project_name = project.GetName()
        timelines = []
        for i in range(1, project.GetTimelineCount() + 1):
            tl = project.GetTimelineByIndex(i)
            if tl:
                timelines.append(tl.GetName())

        current_tl = project.GetCurrentTimeline()
        current_tl_name = current_tl.GetName() if current_tl else None

        return jsonify({
            "success": True,
            "project": project_name,
            "timelines": timelines,
            "current_timeline": current_tl_name,
        })
    except Exception as e:
        logger.error(
            f"❌ /api/resolve/list-timelines failed: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


def _audio_render_worker(session_id: str, timeline_name: str, output_path: str):
    """Background worker that runs the Resolve audio export and posts progress to the session queue."""
    q = audio_render_streams.get(session_id)
    if q is None:
        return

    def push(msg, progress=None, status="progress", **extra):
        payload = {"type": status, "message": msg}
        if progress is not None:
            payload["progress"] = progress
        if extra:
            payload.update(extra)
        q.put(payload)

    try:
        push(f"🔌 Connecting to DaVinci Resolve…", 5)
        _resolve_env_setup()
        import DaVinciResolveScript as dvr_script  # type: ignore
        resolve = dvr_script.scriptapp("Resolve")
        if resolve is None:
            push("❌ DaVinci Resolve is not running or not reachable.", status="error")
            audio_render_results[session_id] = {
                "success": False, "error": "Resolve not running"}
            return

        pm = resolve.GetProjectManager()
        project = pm.GetCurrentProject()
        if project is None:
            push("❌ No project is open in DaVinci Resolve.", status="error")
            audio_render_results[session_id] = {
                "success": False, "error": "No project open"}
            return

        push(f"🎬 Switching to timeline '{timeline_name}'…", 10)

        # Find and set the timeline
        tl = None
        for i in range(1, project.GetTimelineCount() + 1):
            t = project.GetTimelineByIndex(i)
            if t and t.GetName() == timeline_name:
                tl = t
                break
        if tl is None:
            push(f"❌ Timeline '{timeline_name}' not found.", status="error")
            audio_render_results[session_id] = {
                "success": False, "error": f"Timeline '{timeline_name}' not found"}
            return
        project.SetCurrentTimeline(tl)

        push(f"⚙️ Configuring render settings (WAV / 48 kHz / 24-bit)…", 20)
        output_dir = str(Path(output_path).parent)
        # Strip extension from CustomName — Resolve appends it based on format
        output_filename = Path(output_path).stem
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        # Try the "Audio Only" preset first (most reliable across Resolve versions)
        try:
            presets = project.GetRenderPresetList() or []
        except Exception:
            presets = []
        audio_preset = next(
            (p for p in presets if isinstance(p, str)
             and p.lower() in ("audio only", "audio_only")),
            None,
        )
        if audio_preset:
            try:
                project.LoadRenderPreset(audio_preset)
                push(f"   • Loaded render preset: {audio_preset}", 22)
            except Exception:
                pass

        # Set format+codec BEFORE SetRenderSettings (codec keys depend on format)
        try:
            project.SetCurrentRenderFormatAndCodec("wav", "LinearPCM")
        except Exception as _e:
            push(f"   • Note: SetCurrentRenderFormatAndCodec raised: {_e}", 22)

        # Minimal settings dict — Resolve rejects the entire dict if any key is
        # unknown for the current format. Audio-specific keys are already set
        # by the format/codec selection above.
        settings = {
            "SelectAllFrames": True,
            "TargetDir": output_dir,
            "CustomName": output_filename,
            "ExportVideo": False,
            "ExportAudio": True,
        }
        if not project.SetRenderSettings(settings):
            # Fallback: try without ExportVideo/ExportAudio (some Resolve versions reject these)
            push(
                "   • Initial SetRenderSettings rejected — retrying with minimal keys…", 23)
            minimal = {
                "SelectAllFrames": True,
                "TargetDir": output_dir,
                "CustomName": output_filename,
            }
            if not project.SetRenderSettings(minimal):
                push(
                    "❌ SetRenderSettings failed. Open Resolve → Deliver page, choose 'Audio Only' "
                    "preset manually once, then retry. Also verify the output directory exists and "
                    "is writable.",
                    status="error",
                )
                audio_render_results[session_id] = {
                    "success": False, "error": "SetRenderSettings failed"}
                return

        push(f"📋 Queueing render job…", 30)
        job_id = project.AddRenderJob()
        if not job_id:
            push(
                "❌ AddRenderJob failed. Check the Deliver page in Resolve.", status="error")
            audio_render_results[session_id] = {
                "success": False, "error": "AddRenderJob failed"}
            return

        if not project.StartRendering(job_id):
            project.DeleteRenderJobList()
            push("❌ StartRendering failed.", status="error")
            audio_render_results[session_id] = {
                "success": False, "error": "StartRendering failed"}
            return

        push(f"🎵 Render started — polling for completion…", 35)
        import time as _time
        deadline = _time.time() + 1800  # 30 min max
        job_status = ""
        while _time.time() < deadline:
            _time.sleep(3)
            status_info = project.GetRenderJobStatus(job_id) or {}
            job_status = status_info.get("JobStatus", "")
            completion_pct = status_info.get("CompletionPercentage", 0)
            sse_progress = 35 + int(completion_pct *
                                    0.6)  # maps 0-100% → 35-95%
            push(
                f"⏳ Rendering… {completion_pct:.0f}% ({job_status})", sse_progress)
            if job_status in ("Complete", "Cancelled", "Failed"):
                break

        if job_status != "Complete":
            push(f"❌ Render ended with status '{job_status}'.", status="error")
            audio_render_results[session_id] = {
                "success": False, "error": f"Render status: {job_status}"}
            return

        # Locate output file (Resolve appends extension; output_filename is stem only)
        candidates = sorted(Path(output_dir).glob(f"{output_filename}*.wav")) \
            or sorted(Path(output_dir).glob(f"{output_filename}*"))
        actual_file = str(
            candidates[0]) if candidates else f"{Path(output_dir) / output_filename}.wav"
        push(f"✅ Audio exported to: {actual_file}",
             100, status="done", output_file=actual_file)
        audio_render_results[session_id] = {
            "success": True, "output_file": actual_file}

    except Exception as e:
        logger.error(f"❌ _audio_render_worker failed: {e}", exc_info=True)
        push(f"❌ Unexpected error: {e}", status="error")
        audio_render_results[session_id] = {"success": False, "error": str(e)}
    finally:
        # Always clear the Resolve render queue so the next render starts clean.
        # Without this, stale completed/failed jobs accumulate and subsequent
        # AddRenderJob / StartRendering calls can wedge — forcing the user to
        # refresh the web GUI between renders.
        try:
            if 'project' in locals() and project is not None:
                project.DeleteRenderJobList()
        except Exception as _cleanup_err:
            logger.warning(
                f"audio render cleanup: DeleteRenderJobList raised {_cleanup_err}")


@app.route("/api/resolve/render-audio", methods=["POST"])
def api_resolve_render_audio_start():
    """Start an audio-only render job in DaVinci Resolve.

    Body JSON:
        {
            "timeline_name": "My Timeline",   (required)
            "script_title":  "My Script",     (used for output filename)
        }

    Returns:
        {"success": true, "session_id": "...", "stream_url": "..."}
    """
    try:
        data = request.get_json(silent=True) or {}
        timeline_name = (data.get("timeline_name") or "").strip()
        script_title = (data.get("script_title")
                        or "audio_export").strip() or "audio_export"

        if not timeline_name:
            return jsonify({"success": False, "error": "timeline_name is required"}), 400

        # Build output path: <output_dir>/<safe_title> (no extension; Resolve adds it)
        safe_title = re.sub(r'[^A-Za-z0-9._-]+', '_',
                            script_title).strip('_') or "audio"

        # Optional per-request output directory override (e.g. from pipeline modal)
        override_dir = (data.get("output_dir") or "").strip()
        if override_dir:
            try:
                cand = Path(override_dir).expanduser().resolve()
                cand.mkdir(parents=True, exist_ok=True)
                if not cand.is_dir():
                    raise ValueError(f"{cand} is not a directory")
                output_parent = cand
                logger.info(f"🎵 Using override output dir: {output_parent}")
            except Exception as e:
                return jsonify({"success": False, "error": f"Invalid output_dir: {e}"}), 400
        else:
            output_parent = _get_output_parent_dir()
        output_path = str(output_parent / safe_title)

        session_id = str(uuid.uuid4())
        audio_render_streams[session_id] = _queue.Queue()
        audio_render_results.pop(session_id, None)

        thread = _threading.Thread(
            target=_audio_render_worker,
            args=(session_id, timeline_name, output_path),
            daemon=True,
        )
        thread.start()

        logger.info(
            f"🎵 Audio render started: session={session_id} timeline='{timeline_name}' output='{output_path}'")
        return jsonify({
            "success": True,
            "session_id": session_id,
            "output_path": output_path,
            "stream_url": f"/api/resolve/render-audio/progress/{session_id}",
        })
    except Exception as e:
        logger.error(f"❌ /api/resolve/render-audio failed to start: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/resolve/render-audio/progress/<session_id>")
def api_resolve_render_audio_progress(session_id):
    """SSE stream of progress events for an in-flight audio render session."""
    q = audio_render_streams.get(session_id)
    if q is None:
        return "Session not found", 404

    def generate():
        try:
            while True:
                try:
                    payload = q.get(timeout=60)
                except _queue.Empty:
                    yield ": keepalive\n\n"
                    continue
                yield f"data: {json.dumps(payload)}\n\n"
                if payload.get("type") in ("done", "error"):
                    break
        finally:
            audio_render_streams.pop(session_id, None)

    return Response(generate(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    })


# ---------------------------------------------------------------------------
# Audio from a finished video file (no DaVinci Resolve project needed).
#
# Videos from an outside producer arrive without a Resolve project, so the
# Render Audio tool can also extract the WAV straight from the video with
# ffmpeg. Progress goes to the same session queue and SSE stream the Resolve
# render uses, so the modal and the YouTube pipeline treat both the same way.
# ---------------------------------------------------------------------------
def _find_media_tool(name: str):
    """Path to ffmpeg/ffprobe; the GUI's PATH may not include Homebrew."""
    import shutil
    for cand in (name, f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}"):
        path = shutil.which(cand) or (cand if Path(cand).is_file() else None)
        if path:
            return path
    return None


def _audio_extract_worker(session_id: str, video_path: str, output_file: str):
    """Extract the video's first audio track to a 16-bit PCM WAV with ffmpeg."""
    import subprocess
    q = audio_render_streams.get(session_id)
    if q is None:
        return

    def push(msg, progress=None, status="progress", **extra):
        payload = {"type": status, "message": msg}
        if progress is not None:
            payload["progress"] = progress
        payload.update(extra)
        q.put(payload)

    try:
        ffmpeg, ffprobe = _find_media_tool("ffmpeg"), _find_media_tool("ffprobe")
        if not ffmpeg or not ffprobe:
            raise RuntimeError("ffmpeg is not installed. Install it with: brew install ffmpeg")
        push(f"🎬 Reading {Path(video_path).name}…", 5)
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a",
             "-show_entries", "stream=codec_name,sample_rate,channels:format=duration",
             "-of", "json", video_path],
            capture_output=True, text=True, timeout=120)
        if probe.returncode != 0:
            raise RuntimeError(probe.stderr.strip() or "ffprobe could not read the video")
        info = json.loads(probe.stdout or "{}")
        streams = info.get("streams") or []
        if not streams:
            raise RuntimeError("This video has no audio track.")
        audio = streams[0]
        duration = float((info.get("format") or {}).get("duration") or 0)
        push(f"   • Audio track: {audio.get('codec_name')}, {audio.get('sample_rate')} Hz, "
             f"{audio.get('channels')} channel(s), {duration / 60:.1f} min", 10)
        push(f"🎵 Extracting WAV → {output_file}", 12)
        proc = subprocess.Popen(
            [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
             "-i", video_path, "-map", "0:a:0", "-vn", "-c:a", "pcm_s16le",
             "-progress", "pipe:1", "-nostats", output_file],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        last, errors = 12, []
        for line in proc.stdout:
            key, sep, val = line.strip().partition("=")
            if not sep:
                if line.strip():
                    errors.append(line.strip())
                continue
            if key in ("out_time_us", "out_time_ms") and duration > 0 and val.isdigit():
                pct = 12 + int(87 * min(1.0, int(val) / 1e6 / duration))
                if pct >= last + 5:
                    last = pct
                    push(f"   • {pct}%", pct)
        if proc.wait() != 0:
            raise RuntimeError(errors[-1] if errors else "ffmpeg failed")
        size_mb = Path(output_file).stat().st_size / 1e6
        push(f"✅ Audio extracted to: {output_file} ({size_mb:.0f} MB)",
             100, status="done", output_file=output_file)
        audio_render_results[session_id] = {"success": True, "output_file": output_file}
    except Exception as e:
        logger.error(f"❌ _audio_extract_worker failed: {e}", exc_info=True)
        push(f"❌ {e}", status="error")
        audio_render_results[session_id] = {"success": False, "error": str(e)}


@app.route("/api/extract-audio", methods=["POST"])
def api_extract_audio_start():
    """Start extracting a WAV from a finished video file.

    Body JSON: {"video_path": "/path/video.mp4", "script_title": "base name",
                "output_dir": "/optional/dir"}
    Returns the same shape as /api/resolve/render-audio, with progress on the
    same stream URL.
    """
    try:
        data = request.get_json(silent=True) or {}
        raw = (data.get("video_path") or "").strip()
        if not raw:
            return jsonify({"success": False, "error": "Choose the finished video first."}), 400
        video = Path(raw).expanduser()
        if not video.is_file():
            return jsonify({"success": False, "error": f"Video not found: {video}"}), 400
        script_title = (data.get("script_title") or video.stem).strip() or video.stem
        safe_title = re.sub(r'[^A-Za-z0-9._-]+', '_', script_title).strip('_') or "audio"
        override_dir = (data.get("output_dir") or "").strip()
        if override_dir:
            try:
                output_parent = Path(override_dir).expanduser().resolve()
                output_parent.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                return jsonify({"success": False, "error": f"Invalid output_dir: {e}"}), 400
        else:
            output_parent = _get_output_parent_dir()
        output_path = str(output_parent / safe_title)

        session_id = str(uuid.uuid4())
        audio_render_streams[session_id] = _queue.Queue()
        audio_render_results.pop(session_id, None)
        _threading.Thread(
            target=_audio_extract_worker,
            args=(session_id, str(video), output_path + ".wav"),
            daemon=True,
        ).start()
        logger.info(f"🎵 Audio extract started: session={session_id} video='{video}' "
                    f"output='{output_path}.wav'")
        return jsonify({
            "success": True,
            "session_id": session_id,
            "output_path": output_path,
            "stream_url": f"/api/resolve/render-audio/progress/{session_id}",
        })
    except Exception as e:
        logger.error(f"❌ /api/extract-audio failed to start: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


# ---------------------------------------------------------------------------
# Whisper transcription
# ---------------------------------------------------------------------------

# Local openai-whisper CLI (preferred). Falls back to OpenAI Whisper API if
# the CLI is not installed.
_WHISPER_CLI_CANDIDATES = [
    "/Library/Frameworks/Python.framework/Versions/3.14/bin/whisper",
    "/opt/homebrew/bin/whisper",
    "whisper",
]


def _find_whisper_cli():
    import shutil
    for c in _WHISPER_CLI_CANDIDATES:
        path = shutil.which(c) or (c if Path(c).is_file() else None)
        if path:
            return path
    return None


@app.route("/api/transcribe-audio/upload", methods=["POST"])
def api_transcribe_audio_upload():
    """Accept a browser-uploaded audio/video file and start transcription.

    multipart/form-data:
        file:     the audio/video file (required)
        model:    whisper model name (optional, default 'medium')
        language: ISO language code (optional)

    Returns: { success, session_id, stream_url }
    Stream events identical to /api/transcribe-audio/progress/<session_id>.
    """
    import tempfile
    import uuid
    import shutil as _shutil
    try:
        if "file" not in request.files:
            return jsonify({"success": False, "error": "No file uploaded (expected form field 'file')"}), 400
        f = request.files["file"]
        if not f or not f.filename:
            return jsonify({"success": False, "error": "Empty file upload"}), 400

        model = (request.form.get("model") or "medium").strip() or "medium"
        language = (request.form.get("language") or "").strip()
        output_dir_override = (request.form.get("output_dir") or "").strip() or None
        project_name_override = (request.form.get("project_name") or "").strip() or None

        whisper_bin = _find_whisper_cli()
        if not whisper_bin:
            return jsonify({
                "success": False,
                "error": "whisper CLI not found. Install with: pip install openai-whisper",
            }), 500

        # Save upload to a per-session temp dir; cleaned up by the worker’s rmtree of out_dir
        # is separate — we keep the input file in its own temp dir and let the OS clean tmp.
        upload_dir = Path(tempfile.mkdtemp(prefix="whisper_in_"))
        # Preserve a safe filename + original extension
        safe_name = Path(f.filename).name.replace("/", "_").replace("\\", "_")
        if not safe_name:
            safe_name = "upload.bin"
        src = upload_dir / safe_name
        f.save(str(src))

        if src.stat().st_size == 0:
            _shutil.rmtree(upload_dir, ignore_errors=True)
            return jsonify({"success": False, "error": "Uploaded file is empty"}), 400

        session_id = str(uuid.uuid4())
        transcribe_streams[session_id] = _queue.Queue()
        transcribe_results.pop(session_id, None)

        def _worker_then_cleanup():
            try:
                _transcribe_worker(session_id, whisper_bin,
                                   str(src), model, language,
                                   output_dir_override=output_dir_override,
                                   project_name_override=project_name_override)
            finally:
                _shutil.rmtree(upload_dir, ignore_errors=True)

        thread = _threading.Thread(target=_worker_then_cleanup, daemon=True)
        thread.start()

        logger.info(
            f"🎙️ Transcribe-upload started: session={session_id} file='{src.name}' model={model} size={src.stat().st_size}")
        return jsonify({
            "success": True,
            "session_id": session_id,
            "stream_url": f"/api/transcribe-audio/progress/{session_id}",
            "filename": src.name,
        })
    except Exception as e:
        logger.error(
            f"❌ /api/transcribe-audio/upload failed: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


# ---------------------------------------------------------------------------
# Finished Videos Gallery
# ---------------------------------------------------------------------------
# When FINISHED_VIDEOS_BLOB_CONTAINER is set, list/stream from Azure Blob
# Storage instead of the local iCloud folder. Auth uses DefaultAzureCredential
# (system-assigned managed identity in Container Apps; az login locally) and
# returns short-lived user-delegation SAS URLs so the browser streams the
# video directly from Azure with native HTTP Range support.
FINISHED_VIDEOS_ROOT = Path(
    os.path.expanduser(
        "~/Library/Mobile Documents/com~apple~CloudDocs/Desktop/Podcast/Videos/Final"
    )
).resolve()
FINISHED_VIDEOS_BLOB_ACCOUNT = os.environ.get(
    "FINISHED_VIDEOS_BLOB_ACCOUNT", "linedrivestorage"
)
FINISHED_VIDEOS_BLOB_CONTAINER = os.environ.get(
    "FINISHED_VIDEOS_BLOB_CONTAINER", ""
).strip()
FINISHED_VIDEOS_SAS_MINUTES = int(
    os.environ.get("FINISHED_VIDEOS_SAS_MINUTES", "120")
)
_VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
_MIME_MAP = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
}
# Cached user-delegation key (refreshed ~hourly)
_udk_cache: "dict[str, object]" = {"key": None, "expires": 0.0}


def _finished_videos_blob_service():
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import BlobServiceClient
    account_url = f"https://{FINISHED_VIDEOS_BLOB_ACCOUNT}.blob.core.windows.net"
    return BlobServiceClient(account_url=account_url, credential=DefaultAzureCredential())


def _get_user_delegation_key():
    import time as _t
    now = _t.time()
    if _udk_cache["key"] and now < float(_udk_cache["expires"]) - 300:
        return _udk_cache["key"]
    from datetime import datetime, timedelta, timezone
    svc = _finished_videos_blob_service()
    start = datetime.now(timezone.utc) - timedelta(minutes=5)
    expiry = datetime.now(timezone.utc) + timedelta(hours=2)
    key = svc.get_user_delegation_key(
        key_start_time=start, key_expiry_time=expiry)
    _udk_cache["key"] = key
    _udk_cache["expires"] = expiry.timestamp()
    return key


def _blob_sas_url(blob_name: str) -> str:
    from datetime import datetime, timedelta, timezone
    from urllib.parse import quote as _q
    from azure.storage.blob import generate_blob_sas, BlobSasPermissions
    udk = _get_user_delegation_key()
    expiry = datetime.now(timezone.utc) + \
        timedelta(minutes=FINISHED_VIDEOS_SAS_MINUTES)
    sas = generate_blob_sas(
        account_name=FINISHED_VIDEOS_BLOB_ACCOUNT,
        container_name=FINISHED_VIDEOS_BLOB_CONTAINER,
        blob_name=blob_name,
        user_delegation_key=udk,
        permission=BlobSasPermissions(read=True),
        expiry=expiry,
    )
    encoded = "/".join(_q(seg) for seg in blob_name.split("/"))
    return (
        f"https://{FINISHED_VIDEOS_BLOB_ACCOUNT}.blob.core.windows.net/"
        f"{FINISHED_VIDEOS_BLOB_CONTAINER}/{encoded}?{sas}"
    )


# --- Script artifact persistence (Feature 2) --------------------------------
# Generated artifacts are stored in Azure Blob so a script reloaded in any
# session (or after a refresh) restores them into the main-page tabs:
#   <script_id>/videos/<file>.mp4(+.json)   Grok videos, by permanent Script-ID
#   <script_id>/versions/<version_id>/...    everything else, by Script-Version
# Uses the same account + cached user-delegation key as the video gallery.
SCRIPT_ARTIFACTS_BLOB_CONTAINER = os.environ.get(
    "SCRIPT_ARTIFACTS_BLOB_CONTAINER", "script-artifacts"
).strip()
_artifacts_container_ready = {"done": False}


def _artifacts_enabled() -> bool:
    return bool(FINISHED_VIDEOS_BLOB_ACCOUNT and SCRIPT_ARTIFACTS_BLOB_CONTAINER)


def _safe_blob_id(s: str) -> str:
    return re.sub(r'[^A-Za-z0-9._\-]', '_', (s or '').strip()) or 'unknown'


def _artifacts_container():
    svc = _finished_videos_blob_service()
    cc = svc.get_container_client(SCRIPT_ARTIFACTS_BLOB_CONTAINER)
    if not _artifacts_container_ready["done"]:
        try:
            cc.create_container()
        except Exception:
            pass  # already exists, or no create permission (fine to read/write)
        _artifacts_container_ready["done"] = True
    return cc


def _artifacts_sas_url(blob_name: str) -> str:
    from datetime import datetime, timedelta, timezone
    from urllib.parse import quote as _q
    from azure.storage.blob import generate_blob_sas, BlobSasPermissions
    udk = _get_user_delegation_key()
    expiry = datetime.now(timezone.utc) + \
        timedelta(minutes=FINISHED_VIDEOS_SAS_MINUTES)
    sas = generate_blob_sas(
        account_name=FINISHED_VIDEOS_BLOB_ACCOUNT,
        container_name=SCRIPT_ARTIFACTS_BLOB_CONTAINER,
        blob_name=blob_name,
        user_delegation_key=udk,
        permission=BlobSasPermissions(read=True),
        expiry=expiry,
    )
    encoded = "/".join(_q(seg) for seg in blob_name.split("/"))
    return (
        f"https://{FINISHED_VIDEOS_BLOB_ACCOUNT}.blob.core.windows.net/"
        f"{SCRIPT_ARTIFACTS_BLOB_CONTAINER}/{encoded}?{sas}"
    )


def _artifacts_upload_bytes(blob_name: str, data, content_type: "Optional[str]" = None) -> bool:
    try:
        from azure.storage.blob import ContentSettings
        cc = _artifacts_container()
        cs = ContentSettings(
            content_type=content_type) if content_type else None
        cc.upload_blob(name=blob_name, data=data,
                       overwrite=True, content_settings=cs)
        return True
    except Exception as e:
        logger.warning(f"⚠️ artifact upload failed ({blob_name}): {e}")
        return False


def _artifacts_upload_file(blob_name: str, path, content_type: "Optional[str]" = None) -> bool:
    try:
        with open(path, "rb") as f:
            return _artifacts_upload_bytes(blob_name, f, content_type)
    except Exception as e:
        logger.warning(f"⚠️ artifact upload (file) failed ({blob_name}): {e}")
        return False


def _persist_grok_video(script_id: str, local_path, entry: dict) -> "Optional[str]":
    """Upload a generated Grok mp4 + sidecar metadata under
    <script_id>/videos/. Returns a read SAS URL for the mp4, or None if
    persistence is disabled/unavailable (generation must never break on this).
    """
    if not _artifacts_enabled() or not script_id:
        return None
    sid = _safe_blob_id(script_id)
    fname = os.path.basename(str(local_path))
    blob = f"{sid}/videos/{fname}"
    if not _artifacts_upload_file(blob, local_path, "video/mp4"):
        return None
    meta = {
        "filename": fname,
        "blob_name": blob,
        "search_term": entry.get("search_term", ""),
        "timecode": entry.get("timecode", ""),
        "description": entry.get("description", ""),
        "generated_prompt": entry.get("generated_prompt", ""),
        "resolution": entry.get("resolution", ""),
        "script_id": sid,
        # Where the mp4 was saved, so Delete still finds it after the output
        # folder setting changes.
        "local_path": str(local_path),
    }
    _artifacts_upload_bytes(
        blob + ".json", json.dumps(meta).encode("utf-8"), "application/json")
    try:
        return _artifacts_sas_url(blob)
    except Exception:
        return None


def _list_grok_videos_for_script(script_id: str) -> list:
    """All persisted Grok videos for a Script-ID, with fresh SAS playback URLs."""
    if not _artifacts_enabled() or not script_id:
        return []
    sid = _safe_blob_id(script_id)
    out: list = []
    try:
        cc = _artifacts_container()
        names = [b.name for b in cc.list_blobs(name_starts_with=f"{sid}/videos/")]
        nameset = set(names)
        for n in sorted(x for x in names if x.lower().endswith(".mp4")):
            meta = {}
            if n + ".json" in nameset:
                try:
                    meta = json.loads(cc.download_blob(n + ".json").readall())
                except Exception:
                    meta = {}
            out.append({
                "filename": os.path.basename(n),
                "url": _artifacts_sas_url(n),
                "search_term": meta.get("search_term", ""),
                "timecode": meta.get("timecode", ""),
                "description": meta.get("description", ""),
                "generated_prompt": meta.get("generated_prompt", ""),
                "resolution": meta.get("resolution", ""),
                "local_path": meta.get("local_path", ""),
                "script_id": sid,
                "persisted": True,
            })
    except Exception as e:
        logger.warning(f"⚠️ listing grok videos failed for {script_id}: {e}")
    return out


@app.route("/api/script-artifacts/videos", methods=["GET"])
def api_script_artifacts_videos():
    """Restore previously generated Grok videos for a Script-ID."""
    script_id = (request.args.get("script_id") or "").strip()
    if not script_id:
        return jsonify({"success": False, "error": "script_id required"}), 400
    vids = _list_grok_videos_for_script(script_id)
    return jsonify({"success": True, "videos": vids, "count": len(vids)})


# --- Phase C: persist + restore ALL artifacts of a Script-Version -----------
def _find_media_file(filename: str) -> "Optional[Path]":
    """Locate a generated thumbnail/b-roll image on disk by filename (mirrors
    the /thumbnails and /broll-images serving routes)."""
    if not filename:
        return None
    for root in (_get_output_parent_dir(),
                 Path.home() / "Dev" / "Thumbnails",
                 Path.home() / "Dev" / "brollimages"):
        try:
            if root.exists():
                matches = list(root.rglob(filename))
                if matches:
                    return matches[0]
        except Exception:
            continue
    return None


def _persist_version_artifacts(script_id: str, version_id: str, result: dict,
                               script_title: str = "") -> None:
    """Upload every artifact produced by a create/process run to Azure under
    <script_id>/versions/<version_id>/ so the script reopened later restores
    its tabs. Text artifacts go in artifacts.json; thumbnails + b-roll images
    are uploaded as files (durable SAS urls served on restore). Grok videos are
    persisted separately by Script-ID. Never raises into the caller.
    """
    if not _artifacts_enabled() or not script_id or not version_id or not result:
        return
    try:
        sid = _safe_blob_id(script_id)
        vid = _safe_blob_id(version_id)
        prefix = f"{sid}/versions/{vid}"
        title = script_title or result.get("script_title", "")

        # Thumbnails (collect entries, upload each image file).
        thumb_entries = []
        try:
            tlist = _collect_all_thumbnail_entries(
                title, result.get("thumbnail_results"))
        except Exception:
            tlist = result.get("thumbnails") or []
        for t in (tlist or []):
            fn = (t.get("filename") or "").split("/")[-1]
            if not fn:
                continue
            fp = _find_media_file(fn)
            blob = f"{prefix}/thumbnails/{fn}"
            if fp and _artifacts_upload_file(blob, fp, "image/png"):
                thumb_entries.append({
                    "filename": fn, "blob_name": blob,
                    "emotion": t.get("emotion", ""), "text": t.get("text", ""),
                })

        # B-roll images.
        broll_entries = []
        for b in (result.get("broll_images") or []):
            fn = ((b.get("filename") or b.get("filepath") or "")
                  .split("/")[-1])
            if not fn:
                continue
            fp = _find_media_file(fn)
            blob = f"{prefix}/broll/{fn}"
            if fp and _artifacts_upload_file(blob, fp, "image/png"):
                broll_entries.append({
                    "filename": fn, "blob_name": blob,
                    "search_term": b.get("search_term", ""),
                    "timecode": b.get("timecode", ""),
                })

        # The initial generated script body + the creative brief that produced
        # it, so both can be pulled back from the cloud (and recent scripts can
        # seed style context for future generations). A reprocess run bumps the
        # version and carries no brief — carry the newest prior brief forward so
        # every version's manifest stays self-contained (single-read listing).
        enhanced_script = (result.get("enhanced_script")
                           or result.get("script") or "")
        brief = (result.get("brief") or "").strip()
        if not brief:
            try:
                brief = (_read_latest_brief_for_script(script_id) or "").strip()
            except Exception:
                brief = ""

        manifest = {
            "script_id": sid, "version_id": vid, "script_title": title,
            "enhanced_script": enhanced_script,
            "brief": brief,
            "broll_table": result.get("broll_table"),
            "broll_rows": result.get("broll_rows"),
            "youtube_details": result.get("youtube_details"),
            "demo_packages": result.get("demo_packages"),
            "flow_original_script": result.get("flow_original_script"),
            "flow_improved_script": result.get("flow_improved_script"),
            "flow_analysis_report": result.get("flow_analysis_report"),
            "chapter_comparisons": result.get("chapter_comparisons"),
            "edl_content": result.get("edl_content"),
            "edl_filename": result.get("edl_filename"),
            "curl_commands": result.get("curl_commands"),
            "hooks": result.get("hooks"),
            "hook_labels": result.get("hook_labels"),
            "stages_run": result.get("stages_run"),
            "thumbnails": thumb_entries,
            "broll_images": broll_entries,
        }
        _artifacts_upload_bytes(
            f"{prefix}/artifacts.json",
            json.dumps(manifest).encode("utf-8"), "application/json")
        logger.info(
            f"📦 Persisted version artifacts {sid}/{vid}: "
            f"{len(thumb_entries)} thumbnails, {len(broll_entries)} b-roll images")
    except Exception as e:
        logger.warning(f"⚠️ persist version artifacts failed: {e}")


def _read_version_artifacts(script_id: str, version_id: str) -> "Optional[dict]":
    """Read a version's artifacts.json and attach fresh SAS urls to media."""
    if not _artifacts_enabled() or not script_id or not version_id:
        return None
    sid = _safe_blob_id(script_id)
    vid = _safe_blob_id(version_id)
    try:
        cc = _artifacts_container()
        raw = cc.download_blob(f"{sid}/versions/{vid}/artifacts.json").readall()
        manifest = json.loads(raw)
    except Exception:
        return None
    for t in (manifest.get("thumbnails") or []):
        if t.get("blob_name"):
            try:
                t["url"] = _artifacts_sas_url(t["blob_name"])
            except Exception:
                pass
    for b in (manifest.get("broll_images") or []):
        if b.get("blob_name"):
            try:
                b["url"] = _artifacts_sas_url(b["blob_name"])
            except Exception:
                pass
    return manifest


@app.route("/api/script-artifacts/version", methods=["GET"])
def api_script_artifacts_version():
    """Restore all stored artifacts for a specific Script-Version."""
    script_id = (request.args.get("script_id") or "").strip()
    version_id = (request.args.get("version_id") or "").strip()
    if not script_id or not version_id:
        return jsonify({"success": False,
                        "error": "script_id and version_id required"}), 400
    data = _read_version_artifacts(script_id, version_id)
    if data is None:
        return jsonify({"success": True, "found": False})
    return jsonify({"success": True, "found": True, "artifacts": data})


def _read_latest_broll_table_for_script(script_id: str) -> "Optional[dict]":
    """Newest persisted B-roll table for a Script-ID, across ALL versions.

    Version artifacts are keyed by exact Script-Version, but every processing
    run (including a standalone B-roll agent run) bumps the version — so a
    script reloaded from an older file points at a version whose manifest
    predates the table. This walks every version manifest for the Script-ID,
    newest-written first, and returns the first B-roll table it finds — so the
    table (and its Shutterstock links) come back on load without re-running the
    agent. Restore-by-Script-ID, the same way Grok videos are restored.
    Returns {"broll_table", "broll_rows", "version_id"} or None.
    """
    if not _artifacts_enabled() or not script_id:
        return None
    sid = _safe_blob_id(script_id)
    try:
        cc = _artifacts_container()
        blobs = [
            b for b in cc.list_blobs(name_starts_with=f"{sid}/versions/")
            if b.name.endswith("/artifacts.json")
            and getattr(b, "last_modified", None)
        ]
        # Version ids are random, not time-ordered — sort by blob write time.
        blobs.sort(key=lambda b: b.last_modified, reverse=True)
        for b in blobs:
            try:
                manifest = json.loads(cc.download_blob(b.name).readall())
            except Exception:
                continue
            table = manifest.get("broll_table")
            if table and str(table).strip():
                return {
                    "broll_table": table,
                    "broll_rows": manifest.get("broll_rows"),
                    "version_id": manifest.get("version_id"),
                }
    except Exception as e:
        logger.warning(
            f"⚠️ latest broll table lookup failed for {script_id}: {e}")
    return None


@app.route("/api/script-artifacts/latest-broll", methods=["GET"])
def api_script_artifacts_latest_broll():
    """Newest persisted B-roll table for a Script-ID (across versions)."""
    script_id = (request.args.get("script_id") or "").strip()
    if not script_id:
        return jsonify({"success": False, "error": "script_id required"}), 400
    data = _read_latest_broll_table_for_script(script_id)
    if not data:
        return jsonify({"success": True, "found": False})
    return jsonify({"success": True, "found": True, **data})


def _read_latest_brief_for_script(script_id: str) -> "Optional[str]":
    """Newest persisted creative brief for a Script-ID, across ALL versions.

    Only the create run carries a brief; reprocess runs bump the version with
    no brief. Walk every version manifest newest-written first and return the
    first non-empty brief. Mirrors _read_latest_broll_table_for_script.
    """
    if not _artifacts_enabled() or not script_id:
        return None
    sid = _safe_blob_id(script_id)
    try:
        cc = _artifacts_container()
        blobs = [
            b for b in cc.list_blobs(name_starts_with=f"{sid}/versions/")
            if b.name.endswith("/artifacts.json")
            and getattr(b, "last_modified", None)
        ]
        blobs.sort(key=lambda b: b.last_modified, reverse=True)
        for b in blobs:
            try:
                manifest = json.loads(cc.download_blob(b.name).readall())
            except Exception:
                continue
            brief = manifest.get("brief")
            if brief and str(brief).strip():
                return str(brief)
    except Exception as e:
        logger.warning(f"⚠️ latest brief lookup failed for {script_id}: {e}")
    return None


# How many recent scripts to expose in the cloud picker / feed as style memory,
# and how much of each script to include as a style sample (chars).
_CLOUD_SCRIPTS_MAX = 50
_STYLE_CONTEXT_SCRIPTS = 8
_STYLE_CONTEXT_CHARS_PER_SCRIPT = 2000


def _list_cloud_scripts(limit: int = _CLOUD_SCRIPTS_MAX) -> list:
    """List saved scripts in the cloud, newest first, one entry per Script-ID.

    Walks every version manifest, groups by Script-ID, and keeps the
    newest-written version per script. Returns lightweight cards:
    {script_id, version_id, title, created, has_script, has_brief, word_count}.
    """
    if not _artifacts_enabled():
        return []
    try:
        cc = _artifacts_container()
        # Newest artifacts.json per Script-ID (first path segment).
        newest: "dict[str, object]" = {}
        for b in cc.list_blobs():
            name = getattr(b, "name", "") or ""
            if not name.endswith("/artifacts.json") or "/versions/" not in name:
                continue
            if not getattr(b, "last_modified", None):
                continue
            sid = name.split("/", 1)[0]
            cur = newest.get(sid)
            if cur is None or b.last_modified > cur.last_modified:
                newest[sid] = b
        # Newest scripts first; cap how many manifests we actually download.
        ordered = sorted(
            newest.values(), key=lambda b: b.last_modified, reverse=True)
        truncated = len(ordered) > limit
        ordered = ordered[:limit]
        cards = []
        for b in ordered:
            try:
                m = json.loads(cc.download_blob(b.name).readall())
            except Exception:
                continue
            script_text = (m.get("enhanced_script") or "").strip()
            cards.append({
                "script_id": m.get("script_id") or b.name.split("/", 1)[0],
                "version_id": m.get("version_id"),
                "title": (m.get("script_title") or "Untitled").strip(),
                "created": b.last_modified.isoformat(),
                "has_script": bool(script_text),
                "has_brief": bool((m.get("brief") or "").strip()),
                "word_count": _spoken_word_count(script_text) if script_text else 0,
            })
        if truncated:
            logger.info(
                f"ℹ️ Cloud script list truncated to newest {limit} "
                f"(of {len(newest)} total scripts)")
        return cards
    except Exception as e:
        logger.warning(f"⚠️ list cloud scripts failed: {e}")
        return []


@app.route("/api/cloud-scripts", methods=["GET"])
def api_cloud_scripts():
    """List saved scripts in the cloud for the Load-from-Cloud picker."""
    if not _artifacts_enabled():
        return jsonify({"success": True, "enabled": False, "scripts": []})
    try:
        limit = int(request.args.get("limit", _CLOUD_SCRIPTS_MAX))
    except (TypeError, ValueError):
        limit = _CLOUD_SCRIPTS_MAX
    scripts = _list_cloud_scripts(max(1, min(limit, 200)))
    return jsonify({"success": True, "enabled": True,
                    "scripts": scripts, "count": len(scripts)})


def _recent_scripts_for_style_context(
        limit: int = _STYLE_CONTEXT_SCRIPTS,
        exclude_script_id: str = "") -> list:
    """The newest saved scripts (title + trimmed body) to seed style memory for
    a new generation. Returns [{title, excerpt}] newest first, skipping the
    current Script-ID and any script with no body. Best-effort; never raises.
    """
    if not _artifacts_enabled():
        return []
    exclude = _safe_blob_id(exclude_script_id) if exclude_script_id else ""
    out = []
    try:
        cc = _artifacts_container()
        newest: "dict[str, object]" = {}
        for b in cc.list_blobs():
            name = getattr(b, "name", "") or ""
            if not name.endswith("/artifacts.json") or "/versions/" not in name:
                continue
            if not getattr(b, "last_modified", None):
                continue
            sid = name.split("/", 1)[0]
            if exclude and sid == exclude:
                continue
            cur = newest.get(sid)
            if cur is None or b.last_modified > cur.last_modified:
                newest[sid] = b
        # Scan a few more than `limit` so reference-flagged scripts can jump the
        # queue, then rank reference-first, newest-first.
        candidates = sorted(
            newest.values(), key=lambda b: b.last_modified,
            reverse=True)[:max(limit * 3, 12)]
        rows = []
        for b in candidates:
            try:
                m = json.loads(cc.download_blob(b.name).readall())
            except Exception:
                continue
            body = (m.get("enhanced_script") or "").strip()
            if not body:
                continue
            rows.append((
                bool(m.get("reference") or m.get("final")),
                b.last_modified,
                (m.get("script_title") or "Untitled").strip(),
                body,
            ))
        rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
        for _is_ref, _lm, title, body in rows[:limit]:
            out.append({
                "title": title + (" [REFERENCE]" if _is_ref else ""),
                "excerpt": body[:_STYLE_CONTEXT_CHARS_PER_SCRIPT],
            })
    except Exception as e:
        logger.warning(f"⚠️ recent scripts (style context) lookup failed: {e}")
    return out


def _set_script_reference_flag(script_id: str, version_id: str,
                               reference: bool = True) -> bool:
    """Read a version manifest, set its `reference` (and `final`) flag, and
    re-upload it. Reference scripts lead the style context for new generations."""
    if not _artifacts_enabled() or not script_id or not version_id:
        return False
    sid = _safe_blob_id(script_id)
    vid = _safe_blob_id(version_id)
    try:
        cc = _artifacts_container()
        path = f"{sid}/versions/{vid}/artifacts.json"
        m = json.loads(cc.download_blob(path).readall())
        m["reference"] = bool(reference)
        m["final"] = bool(reference)  # a marked reference == a production-final
        _artifacts_upload_bytes(
            path, json.dumps(m).encode("utf-8"), "application/json")
        return True
    except Exception as e:
        logger.warning(f"⚠️ mark-reference failed for {script_id}/{version_id}: {e}")
        return False


@app.route("/api/script/mark-reference", methods=["POST"])
def api_script_mark_reference():
    """Mark a saved cloud script as a REFERENCE (used in production / golden).
    Reference scripts lead the style context fed into every new generation."""
    data = request.get_json(silent=True) or {}
    sid = (data.get("script_id") or "").strip()
    vid = (data.get("version_id") or "").strip()
    ref = bool(data.get("reference", True))
    if not sid or not vid:
        return jsonify({
            "success": False,
            "error": "script_id and version_id are required — save the script "
                     "to the cloud first.",
        }), 400
    ok = _set_script_reference_flag(sid, vid, ref)
    if ok:
        logger.info("⭐ Marked %s/%s reference=%s", sid, vid, ref)
    return jsonify({"success": ok})


_GOLDEN_CLOUD_SID = "golden-reference"
# v2 (2026-10-29): the Musk script replaced the Top 10 AI Tools script (v1).
_GOLDEN_CLOUD_VID = "v2"
_GOLDEN_CLOUD_TITLE = "GOLDEN REFERENCE — Musk Will Win the AI Race - Here is Why"


def _seed_golden_reference_to_cloud() -> bool:
    """Upload the local golden reference script to the cloud as a reference
    script, once. Best-effort and idempotent (skips if already present)."""
    if not _artifacts_enabled():
        return False
    try:
        from linedrive_azure.agents.pro_script_writer import load_golden_reference
        body = load_golden_reference(max_chars=100000)
        if not body:
            return False
        cc = _artifacts_container()
        path = f"{_GOLDEN_CLOUD_SID}/versions/{_GOLDEN_CLOUD_VID}/artifacts.json"
        try:
            existing = json.loads(cc.download_blob(path).readall())
            if (existing.get("enhanced_script") or "").strip():
                return True  # already seeded
        except Exception:
            pass
        manifest = {
            "script_id": _GOLDEN_CLOUD_SID,
            "version_id": _GOLDEN_CLOUD_VID,
            "script_title": _GOLDEN_CLOUD_TITLE,
            "enhanced_script": body,
            "brief": "",
            "reference": True,
            "final": True,
        }
        _artifacts_upload_bytes(
            path, json.dumps(manifest).encode("utf-8"), "application/json")
        logger.info("⭐ Seeded golden reference script to the cloud (reference)")
        return True
    except Exception as e:
        logger.warning(f"⚠️ seed golden reference to cloud failed: {e}")
        return False


@app.route("/api/golden-reference/save-to-cloud", methods=["POST"])
def api_golden_reference_save_to_cloud():
    """Save the golden reference script to the cloud, marked as a reference."""
    ok = _seed_golden_reference_to_cloud()
    return jsonify({"success": ok,
                    "enabled": _artifacts_enabled()})


def _channel_playbook_block() -> str:
    """The channel playbook as a prompt block for ideas and briefs, or ''."""
    try:
        from linedrive_azure.agents.pro_script_writer import load_channel_playbook
        playbook = load_channel_playbook()
    except Exception:
        playbook = ""
    if not playbook:
        return ""
    return ("\n\nCHANNEL PLAYBOOK (what this channel's own analytics show earns "
            "clicks and keeps viewers watching; follow it):\n" + playbook)


def _golden_reference_digest() -> dict:
    """The current golden reference script, condensed for idea generation: its
    published title, spoken hook, chapter headings, and the opening of its
    verdict. {} if the file is missing."""
    try:
        from linedrive_azure.agents.pro_script_writer import _GOLDEN_REF_PATH
        raw = open(_GOLDEN_REF_PATH, encoding="utf-8").read()
    except Exception:
        return {}
    header = re.match(r"(?s)\s*<!--(.*?)-->", raw)
    published = re.search(r'Published as\s+"([^"]+)"', header.group(1)) if header else None
    body = _strip_production_blocks(raw[header.end():] if header else raw)
    title_line = re.search(r"(?m)^Title:\s*(.+)$", body)

    def spoken(chunk: str, limit: int) -> str:
        lines = [ln.strip() for ln in chunk.splitlines()
                 if ln.strip() and not re.match(r"(Host:|_{5,}|#|[A-Z][A-Za-z -]+:\s)", ln.strip())]
        text = " ".join(lines)
        return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."

    hook = re.search(r"(?s)FINAL HOOK:(.*?)(?:\n_{5,}|\n# Heading:)", body)
    chapters = re.findall(r"(?m)^#\s*Heading:\s*(Chapter .+)$", body)
    last = None
    for last in re.finditer(r"(?m)^#\s*Heading:\s*Chapter .+$", body):
        pass
    verdict = ""
    if last:
        end = re.search(r"\n_{5,}|\n# ===", body[last.end():])
        verdict = spoken(body[last.end():last.end() + (end.start() if end else 3000)], 500)
    return {
        "title": (published.group(1) if published else
                  title_line.group(1).strip() if title_line else ""),
        "hook": spoken(hook.group(1), 600) if hook else "",
        "chapters": chapters,
        "verdict": verdict,
    }


def _golden_reference_ideas_block(follow_ups: bool) -> str:
    """The golden reference as the model episode for the idea generator. With
    follow_ups (no producer topic or document), about three of the ten ideas
    continue its story; otherwise it shapes stance and structure only."""
    g = _golden_reference_digest()
    if not g.get("title"):
        return ""
    block = (
        "\n\nMODEL EPISODE (the channel's golden reference and best performer; "
        "every idea should carry its DNA: a named power player, a provocative "
        "verdict in the title, a numbered scoreboard of reasons, real stakes for "
        "the viewer, and the verdict delivered at the end):\n"
        f'  Title: "{g["title"]}"\n'
        + (f'  Hook: "{g["hook"]}"\n' if g.get("hook") else "")
        + ("  Chapters: " + "; ".join(g["chapters"]) + "\n" if g.get("chapters") else "")
        + (f'  Verdict: "{g["verdict"]}"\n' if g.get("verdict") else "")
    )
    if follow_ups:
        block += (
            "Use it as motivation. About three of the ten ideas should continue "
            "it: a sequel built on what has happened since in that story, the "
            "strongest case against its verdict, or the same verdict frame "
            "applied to another player or another race (who wins, who loses, "
            "and why). Ground each in current news. Do not re-pitch its own "
            "title. The other ideas use its stance and structure on new topics."
        )
    else:
        block += ("Use it for stance and structure only; the producer's topic or "
                  "document below sets the subject.")
    return block


def _build_style_context_block(exclude_script_id: str = "") -> str:
    """A delimited style-reference block built from recent saved scripts, or ''
    when style memory is unavailable/empty. Fed to the Script Writer so new
    scripts stay consistent in voice, structure, and pacing with recent work.
    """
    parts = []
    # The GOLDEN REFERENCE always leads — it is the approved target the user
    # wants every generation to follow (the Pro single-pass writer embeds the
    # full copy; the Foundry pipeline gets a trimmed copy here).
    try:
        from linedrive_azure.agents.pro_script_writer import load_golden_reference
        golden = load_golden_reference(max_chars=9000)
    except Exception:
        golden = ""
    if golden:
        parts.append(
            "\n\n--- GOLDEN REFERENCE SCRIPT (the channel's best-performing "
            "script, the approved target: match its provocative stance, hook and "
            "open loop, numbered structure, closing verdict, production "
            "conventions, and SPOKEN VOICE exactly — no contractions, no "
            "em-dashes or en-dashes, numbers and names spelled the way the avatar "
            "says them, a FINAL HOOK, 'Heading: Chapter N -' lines, [PRODUCTION "
            "BEGIN] / [PRODUCTION END] blocks, [VERIFY BEFORE RENDER] for legal "
            "or numeric claims, a [PROMPT OVERLAY] in the final chapter, and "
            "trailing === … === sections. Do NOT copy its topic or wording) ---\n"
            + golden + "\n--- END GOLDEN REFERENCE ---\n"
        )
    try:
        from linedrive_azure.agents.pro_script_writer import load_channel_playbook
        playbook = load_channel_playbook()
    except Exception:
        playbook = ""
    if playbook:
        parts.append(
            "\n\n--- CHANNEL PLAYBOOK (what this channel's analytics show earns "
            "clicks and keeps viewers watching; apply it) ---\n"
            + playbook + "\n--- END CHANNEL PLAYBOOK ---\n"
        )
    recent = _recent_scripts_for_style_context(
        exclude_script_id=exclude_script_id)
    if recent:
        parts.append(
            "\n\n--- STYLE REFERENCE: recent scripts (match their voice, "
            "structure, and pacing; do NOT copy their topics or content) ---")
        for i, r in enumerate(recent, 1):
            parts.append(
                f"\n[Recent script {i} — \"{r['title']}\"]\n{r['excerpt']}")
        parts.append("\n--- END STYLE REFERENCE ---\n")
    if not parts:
        return ""
    logger.info(
        f"🎨 Style memory: golden reference=%s + %d recent script(s) seeded "
        "as style context", "yes" if golden else "no", len(recent))
    return "".join(parts)


def _list_finished_videos_from_blob():
    """Returns (items, source_label) by listing blobs in the configured container.

    Groups by the first path segment ('folder'); picks the first video blob in
    each group. Loose root-level video blobs become their own cards.
    """
    svc = _finished_videos_blob_service()
    container = svc.get_container_client(FINISHED_VIDEOS_BLOB_CONTAINER)
    folders: "dict[str, list]" = {}
    loose: list = []
    poster_stems: set = set()
    for b in container.list_blobs():
        name = b.name
        if not name or name.endswith("/"):
            continue
        ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
        if ext == ".jpg":
            poster_stems.add(name[:-4])
            continue
        if ext not in _VIDEO_EXTS:
            continue
        if "/" in name:
            folder = name.split("/", 1)[0]
            folders.setdefault(folder, []).append(b)
        else:
            loose.append(b)

    def _poster_for(blob_name: str):
        stem = blob_name.rsplit(".", 1)[0]
        if stem in poster_stems:
            return _blob_sas_url(stem + ".jpg")
        return None

    items = []
    for folder in sorted(folders.keys(), key=str.lower):
        blobs = sorted(folders[folder], key=lambda x: x.name.lower())
        b = blobs[0]
        size = getattr(b, "size", 0) or 0
        mtime = 0.0
        try:
            if getattr(b, "last_modified", None):
                mtime = b.last_modified.timestamp()
        except Exception:  # noqa: BLE001
            mtime = 0.0
        ext = b.name.rsplit(".", 1)[-1].lower()
        items.append({
            "title": folder,
            "filename": b.name.rsplit("/", 1)[-1],
            "rel_path": b.name,
            "ext": ext,
            "size": size,
            "mtime": mtime,
            "stream_url": _blob_sas_url(b.name),
            "poster_url": _poster_for(b.name),
        })
    for b in sorted(loose, key=lambda x: x.name.lower()):
        size = getattr(b, "size", 0) or 0
        mtime = 0.0
        try:
            if getattr(b, "last_modified", None):
                mtime = b.last_modified.timestamp()
        except Exception:  # noqa: BLE001
            mtime = 0.0
        ext = b.name.rsplit(".", 1)[-1].lower()
        stem = b.name.rsplit(".", 1)[0]
        items.append({
            "title": stem,
            "filename": b.name,
            "rel_path": b.name,
            "ext": ext,
            "size": size,
            "mtime": mtime,
            "stream_url": _blob_sas_url(b.name),
            "poster_url": _poster_for(b.name),
        })
    label = (
        f"azure://{FINISHED_VIDEOS_BLOB_ACCOUNT}/"
        f"{FINISHED_VIDEOS_BLOB_CONTAINER}"
    )
    return items, label


@app.route("/api/finished-videos", methods=["GET"])
def api_finished_videos():
    """List finished videos (Azure Blob if configured, else local iCloud folder)."""
    from urllib.parse import quote
    try:
        if FINISHED_VIDEOS_BLOB_CONTAINER:
            try:
                items, label = _list_finished_videos_from_blob()
                return jsonify({"success": True, "root": label,
                                "source": "blob", "videos": items})
            except Exception as e:  # noqa: BLE001
                logger.error(f"❌ blob listing failed: {e}", exc_info=True)
                return jsonify({
                    "success": False,
                    "error": f"Azure blob listing failed: {e}",
                    "root": (f"azure://{FINISHED_VIDEOS_BLOB_ACCOUNT}/"
                             f"{FINISHED_VIDEOS_BLOB_CONTAINER}"),
                    "source": "blob",
                    "videos": [],
                }), 500

        root = FINISHED_VIDEOS_ROOT
        if not root.exists() or not root.is_dir():
            return jsonify({
                "success": False,
                "error": f"Finished videos folder not found: {root}",
                "root": str(root),
                "source": "local",
                "videos": [],
            }), 404

        items = []
        for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                vids = sorted(
                    [p for p in entry.iterdir()
                     if p.is_file() and p.suffix.lower() in _VIDEO_EXTS
                     and not p.name.startswith(".")],
                    key=lambda p: p.name.lower(),
                )
                if not vids:
                    continue
                vid = vids[0]
                rel = vid.relative_to(root).as_posix()
                try:
                    size = vid.stat().st_size
                    mtime = vid.stat().st_mtime
                except OSError:
                    size, mtime = 0, 0
                items.append({
                    "title": entry.name,
                    "filename": vid.name,
                    "rel_path": rel,
                    "ext": vid.suffix.lower().lstrip("."),
                    "size": size,
                    "mtime": mtime,
                    "stream_url": f"/api/finished-videos/file?path={quote(rel)}",
                })
            elif entry.is_file() and entry.suffix.lower() in _VIDEO_EXTS:
                rel = entry.name
                try:
                    size = entry.stat().st_size
                    mtime = entry.stat().st_mtime
                except OSError:
                    size, mtime = 0, 0
                items.append({
                    "title": entry.stem,
                    "filename": entry.name,
                    "rel_path": rel,
                    "ext": entry.suffix.lower().lstrip("."),
                    "size": size,
                    "mtime": mtime,
                    "stream_url": f"/api/finished-videos/file?path={quote(rel)}",
                })

        return jsonify({"success": True, "root": str(root),
                        "source": "local", "videos": items})
    except Exception as e:
        logger.error(f"❌ /api/finished-videos failed: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/finished-videos/file", methods=["GET"])
def api_finished_videos_file():
    """Stream a local video file (used in local mode only)."""
    try:
        rel = request.args.get("path", "").strip()
        if not rel:
            return jsonify({"success": False, "error": "Missing 'path' query param"}), 400
        root = FINISHED_VIDEOS_ROOT
        candidate = (root / rel).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            return jsonify({"success": False, "error": "Path escapes finished-videos root"}), 400
        if not candidate.is_file():
            return jsonify({"success": False, "error": "File not found"}), 404
        if candidate.suffix.lower() not in _VIDEO_EXTS:
            return jsonify({"success": False, "error": "Not a supported video type"}), 400
        mimetype = _MIME_MAP.get(
            candidate.suffix.lower(), "application/octet-stream")
        return send_file(str(candidate), mimetype=mimetype, conditional=True)
    except Exception as e:
        logger.error(f"❌ /api/finished-videos/file failed: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/finished-videos/delete", methods=["POST"])
def api_finished_videos_delete():
    """Delete a finished video from the gallery.

    POST body: {"rel_path": "<blob name or local rel path>"}

    - When FINISHED_VIDEOS_BLOB_CONTAINER is set: deletes the blob, plus any
      sibling `<stem>.jpg` poster blob.
    - Otherwise: deletes the local file under FINISHED_VIDEOS_ROOT. If the
      parent folder is then empty, removes the folder as well.
    """
    try:
        data = request.get_json(silent=True) or {}
        rel = (data.get("rel_path") or data.get("path") or "").strip()
        if not rel:
            return jsonify({"success": False, "error": "Missing 'rel_path'"}), 400
        if ".." in rel.split("/") or rel.startswith("/"):
            return jsonify({"success": False, "error": "Invalid path"}), 400

        # Azure Blob mode
        if FINISHED_VIDEOS_BLOB_CONTAINER:
            try:
                svc = _finished_videos_blob_service()
                container = svc.get_container_client(
                    FINISHED_VIDEOS_BLOB_CONTAINER)
                deleted = []
                try:
                    container.delete_blob(rel)
                    deleted.append(rel)
                except Exception as e:  # noqa: BLE001
                    logger.error(f"❌ blob delete failed for {rel}: {e}")
                    return jsonify({
                        "success": False,
                        "error": f"Blob delete failed: {e}",
                    }), 500
                # Best-effort: delete sidecar poster <stem>.jpg
                if "." in rel:
                    stem = rel.rsplit(".", 1)[0]
                    for poster in (stem + ".jpg", stem + ".jpeg"):
                        try:
                            container.delete_blob(poster)
                            deleted.append(poster)
                        except Exception:  # noqa: BLE001
                            pass
                return jsonify({"success": True, "deleted": deleted,
                                "source": "blob"})
            except Exception as e:  # noqa: BLE001
                logger.error(f"❌ /api/finished-videos/delete (blob) "
                             f"failed: {e}", exc_info=True)
                return jsonify({"success": False, "error": str(e)}), 500

        # Local mode
        root = FINISHED_VIDEOS_ROOT
        candidate = (root / rel).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            return jsonify({"success": False,
                            "error": "Path escapes finished-videos root"}), 400
        if not candidate.is_file():
            return jsonify({"success": False, "error": "File not found"}), 404
        if candidate.suffix.lower() not in _VIDEO_EXTS:
            return jsonify({"success": False,
                            "error": "Not a supported video type"}), 400
        try:
            candidate.unlink()
        except Exception as e:  # noqa: BLE001
            return jsonify({"success": False,
                            "error": f"Delete failed: {e}"}), 500
        deleted = [str(candidate.relative_to(root))]
        # Best-effort: matching local poster
        for suf in (".jpg", ".jpeg", ".png"):
            poster = candidate.with_suffix(suf)
            if poster.exists():
                try:
                    poster.unlink()
                    deleted.append(str(poster.relative_to(root)))
                except Exception:  # noqa: BLE001
                    pass
        # If parent folder is now empty (and isn't the gallery root), drop it.
        try:
            parent = candidate.parent
            if parent != root and parent.is_dir() and not any(
                p for p in parent.iterdir() if not p.name.startswith(".")
            ):
                parent.rmdir()
        except Exception:  # noqa: BLE001
            pass
        return jsonify({"success": True, "deleted": deleted,
                        "source": "local"})
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"❌ /api/finished-videos/delete failed: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/grok-videos/delete", methods=["POST"])
def api_grok_video_delete():
    """Delete a single Grok-generated B-roll video file by filename.

    POST body: {"filename": "grok_20260517_0_clip.mp4"}

    Searches the same candidate directories used by /broll-videos/<filename>
    and deletes every matching .mp4 it finds (covers both the current run's
    output dir and the legacy ~/Dev/brollvideos cache).
    """
    try:
        data = request.get_json(silent=True) or {}
        raw_name = (data.get("filename") or "").strip()
        if not raw_name:
            return jsonify({"success": False, "error": "Missing 'filename'"}), 400
        safe_name = Path(raw_name).name  # strip any path components
        if not safe_name or not safe_name.lower().endswith(".mp4"):
            return jsonify({"success": False,
                            "error": "Filename must be a .mp4"}), 400

        candidates = []
        # The path recorded when the clip was generated, so a clip saved under
        # an earlier output folder is still removed. Only a Grok mp4 in a
        # broll folder under the home directory qualifies.
        hint = (data.get("path") or "").strip()
        if hint:
            try:
                hp = Path(hint).expanduser().resolve()
                if (hp.name == safe_name and safe_name.startswith("grok_")
                        and hp.parent.name in ("broll", "brollvideos")
                        and Path.home().resolve() in hp.parents):
                    candidates.append(hp)
            except Exception:  # noqa: BLE001
                pass
        base = _get_output_base_dir()
        if base is not None:
            candidates.append(base / "broll" / safe_name)
            for run_broll in base.glob("*/broll"):
                candidates.append(run_broll / safe_name)
        candidates.append(Path.home() / "Dev" / "brollvideos" / safe_name)

        deleted = []
        for path in candidates:
            try:
                if path.exists() and path.is_file():
                    path.unlink()
                    deleted.append(str(path))
            except Exception as e:  # noqa: BLE001
                logger.error(f"❌ grok-video delete failed for {path}: {e}")

        # Also delete the DURABLE blob copy (mp4 + sidecar .json) under
        # <script_id>/videos/. Without this the video reappears from Azure on the
        # next load as a dead grey card (local file gone, blob entry still there).
        blob_deleted = []
        blob_errors = []
        script_id = (data.get("script_id") or "").strip()
        if script_id and _artifacts_enabled():
            try:
                cc = _artifacts_container()
                sid = _safe_blob_id(script_id)
                for bn in (f"{sid}/videos/{safe_name}",
                           f"{sid}/videos/{safe_name}.json"):
                    try:
                        cc.delete_blob(bn)
                        blob_deleted.append(bn)
                    except Exception as be:  # noqa: BLE001
                        # Missing blob (already gone) is fine; anything else
                        # would bring the clip back on the next load.
                        if type(be).__name__ == "ResourceNotFoundError":
                            logger.info(f"grok-video blob already gone: {bn}")
                        else:
                            blob_errors.append(f"{bn}: {be}")
            except Exception as e:  # noqa: BLE001
                blob_errors.append(str(e))
        if blob_errors:
            logger.error(f"❌ grok-video blob delete failed: {blob_errors}")
            return jsonify({
                "success": False, "deleted": deleted,
                "error": "Deleted from disk, but the cloud copy could not be "
                         "removed, so it would come back on reload: "
                         + blob_errors[0][:300],
            }), 502
        logger.info(f"🗑️ Deleted Grok video {safe_name}: "
                    f"{len(deleted)} file(s), {len(blob_deleted)} blob(s)")

        # Idempotent: even if the file was already gone locally AND in blob, the
        # desired end state (not present anywhere) is met — return success so the
        # gallery always removes the card. This is what clears the leftover grey
        # boxes for blob-only videos that have no local file to unlink.
        return jsonify({"success": True, "deleted": deleted,
                        "blob_deleted": blob_deleted, "filename": safe_name})
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"❌ /api/grok-videos/delete failed: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


def _video_height(path) -> int:
    """Return the pixel height of a video's first stream via ffprobe, or 0."""
    try:
        import subprocess
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=height", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=30)
        return int((out.stdout or "0").strip().split("\n")[0] or 0)
    except Exception:
        return 0


@app.route("/api/grok/upscale", methods=["POST"])
def api_grok_upscale():
    """Upscale ONE generated Grok video to 1080p (ffmpeg). The gallery calls this
    once per checked video. Resolves a local copy (or pulls the blob down),
    upscales in place, and re-persists to blob so the durable copy + gallery both
    get the HD version. Skips re-encoding if the clip is already ≥1080p.

    POST body: {"filename": "grok_..mp4", "script_id": "..", "blob_name": ".."}
    """
    try:
        import shutil
        import tempfile
        data = request.get_json(silent=True) or {}
        safe_name = Path((data.get("filename") or "").strip()).name
        script_id = (data.get("script_id") or "").strip()
        blob_name = (data.get("blob_name") or "").strip()
        if not safe_name or not safe_name.lower().endswith(".mp4"):
            return jsonify({"success": False,
                            "error": "filename must be a .mp4"}), 400
        if shutil.which("ffmpeg") is None:
            return jsonify({"success": False,
                            "error": "ffmpeg not available on the server"}), 500

        derived_blob = blob_name or (
            f"{_safe_blob_id(script_id)}/videos/{safe_name}"
            if script_id else "")

        # Resolve a local copy; otherwise pull the blob down to a temp file.
        local = _resolve_media_file(safe_name, "video")
        tmpdir = None
        if local is None and _artifacts_enabled() and derived_blob:
            try:
                raw = _artifacts_container().download_blob(
                    derived_blob).readall()
                tmpdir = Path(tempfile.mkdtemp(prefix="grok_upscale_"))
                local = tmpdir / safe_name
                local.write_bytes(raw)
            except Exception as e:
                return jsonify({"success": False,
                                "error": f"could not fetch video: {e}"}), 404
        if local is None or not Path(local).exists():
            return jsonify({"success": False,
                            "error": "video file not found"}), 404

        cur_h = _video_height(local)
        already = bool(cur_h and cur_h >= 1080)
        if not already:
            if not _upscale_video_to_1080p(local):
                if tmpdir:
                    shutil.rmtree(tmpdir, ignore_errors=True)
                return jsonify({"success": False,
                                "error": "upscale failed"}), 500
            # Keep the durable blob copy in sync with the new HD file.
            if _artifacts_enabled() and derived_blob:
                try:
                    _artifacts_upload_file(derived_blob, local, "video/mp4")
                except Exception as e:
                    logger.warning(f"⚠️ re-persist upscaled video failed: {e}")

        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)

        # Prefer the local serve URL when a local file exists (now HD); else blob.
        if _resolve_media_file(safe_name, "video") is not None:
            url = f"/broll-videos/{safe_name}"
        elif _artifacts_enabled() and derived_blob:
            try:
                url = _artifacts_sas_url(derived_blob)
            except Exception:
                url = ""
        else:
            url = ""
        return jsonify({
            "success": True, "filename": safe_name,
            "resolution": f"{cur_h}p" if already else "1080p",
            "already": already, "url": url,
        })
    except Exception as e:  # noqa: BLE001
        logger.error(f"❌ /api/grok/upscale failed: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/finished-videos/upload", methods=["POST"])
def api_finished_videos_upload():
    """Start a background transcode + upload to the gallery.

    multipart/form-data fields:
      - file:   the video file (any common video container)
      - folder: optional gallery card name (defaults to file stem)

    Returns immediately with {success, job_id}. Poll GET
    /api/finished-videos/upload/status/<job_id> for progress + final result.
    """
    import subprocess
    import tempfile
    import shutil
    import uuid
    import re as _re
    import threading
    import time
    import json as _json
    from werkzeug.utils import secure_filename
    from azure.storage.blob import ContentSettings

    if not FINISHED_VIDEOS_BLOB_CONTAINER:
        return jsonify({
            "success": False,
            "error": "Uploads disabled: FINISHED_VIDEOS_BLOB_CONTAINER not set",
        }), 400

    if shutil.which("ffmpeg") is None:
        return jsonify({"success": False, "error": "ffmpeg not found on PATH"}), 500

    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"success": False, "error": "No file uploaded"}), 400

    safe_name = secure_filename(f.filename) or f"upload-{uuid.uuid4().hex}.mp4"
    stem = Path(safe_name).stem or f"upload-{uuid.uuid4().hex}"

    folder_raw = (request.form.get("folder") or "").strip()
    if folder_raw:
        folder = _re.sub(r"[^A-Za-z0-9 ._-]+", "_",
                         folder_raw).strip("/. ") or stem
    else:
        folder = stem
    blob_name = f"{folder}/{stem}.mp4"

    # Persist the upload to a temp dir BEFORE returning (FileStorage dies with the request).
    tmpdir = Path(tempfile.mkdtemp(prefix="scriptcraft-upload-"))
    src_path = tmpdir / safe_name
    f.save(str(src_path))

    job_id = uuid.uuid4().hex
    with video_upload_jobs_lock:
        video_upload_jobs[job_id] = {
            "state": "queued",
            "percent": 0,
            "duration": None,
            "out_time": 0.0,
            "error": None,
            "video": None,
            "filename": safe_name,
            "blob_name": blob_name,
            "started": time.time(),
            "finished": None,
        }

    def _set(**kw):
        with video_upload_jobs_lock:
            video_upload_jobs[job_id].update(kw)

    def _worker():
        out_path = tmpdir / f"{stem}.mp4"
        ffmpeg_log = tmpdir / "ffmpeg.log"
        try:
            # 1) Probe duration so we can compute %.
            duration = None
            try:
                pr = subprocess.run(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                     "-of", "default=noprint_wrappers=1:nokey=1", str(src_path)],
                    capture_output=True, text=True, timeout=60,
                )
                if pr.returncode == 0 and pr.stdout.strip():
                    duration = float(pr.stdout.strip())
                    _set(duration=duration)
            except Exception as pe:
                logger.warning(f"ffprobe failed (continuing without %): {pe}")

            # 2) Transcode. Progress key=value lines on stdout, errors to file.
            ffmpeg_cmd = [
                "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
                "-i", str(src_path),
                "-vf", "scale='min(1920,iw)':'-2'",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
                "-progress", "pipe:1", "-nostats",
                str(out_path),
            ]
            logger.info(
                f"📼 [{job_id[:8]}] transcoding {src_path.name} -> {blob_name} (dur={duration})")
            _set(state="transcoding")
            with ffmpeg_log.open("wb") as logf:
                proc = subprocess.Popen(
                    ffmpeg_cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=logf,
                    bufsize=1, text=True,
                )
                try:
                    assert proc.stdout is not None
                    for line in proc.stdout:
                        line = line.strip()
                        if not line or "=" not in line:
                            continue
                        k, _, v = line.partition("=")
                        if k == "out_time_ms":
                            try:
                                secs = int(v) / 1_000_000.0
                                pct = int((secs / duration) *
                                          100) if duration else 0
                                pct = max(0, min(99, pct))
                                _set(out_time=secs, percent=pct)
                            except Exception:
                                pass
                        elif k == "out_time_us":
                            try:
                                secs = int(v) / 1_000_000.0
                                pct = int((secs / duration) *
                                          100) if duration else 0
                                pct = max(0, min(99, pct))
                                _set(out_time=secs, percent=pct)
                            except Exception:
                                pass
                        elif k == "progress" and v == "end":
                            break
                finally:
                    rc = proc.wait()

            if rc != 0 or not out_path.exists() or out_path.stat().st_size == 0:
                try:
                    tail = ffmpeg_log.read_bytes(
                    )[-2000:].decode("utf-8", errors="replace").strip()
                except Exception:
                    tail = ""
                err = tail or f"ffmpeg exited {rc}"
                logger.error(f"❌ [{job_id[:8]}] transcode failed: {err}")
                _set(state="error", error=f"Transcode failed: {err[:500]}",
                     finished=time.time())
                return

            # 3) Generate poster (thumbnail) — single frame at ~3s (or 10% in for short clips).
            poster_path = tmpdir / f"{stem}.jpg"
            poster_blob = f"{folder}/{stem}.jpg"
            try:
                seek = 3.0
                if duration and duration > 0:
                    seek = min(3.0, max(0.5, duration * 0.1))
                pcmd = [
                    "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
                    "-ss", f"{seek:.2f}", "-i", str(out_path),
                    "-vframes", "1",
                    "-vf", "scale='min(1280,iw)':'-2'",
                    "-q:v", "3",
                    str(poster_path),
                ]
                pres = subprocess.run(pcmd, stdin=subprocess.DEVNULL,
                                      capture_output=True, timeout=120)
                if pres.returncode != 0 or not poster_path.exists() or poster_path.stat().st_size == 0:
                    logger.warning(
                        f"⚠️ [{job_id[:8]}] poster generation failed (rc={pres.returncode}); continuing without thumbnail")
                    poster_path = None
            except Exception as pe:
                logger.warning(
                    f"⚠️ [{job_id[:8]}] poster generation error: {pe}")
                poster_path = None

            # 4) Upload to blob.
            _set(state="uploading", percent=99)
            svc = _finished_videos_blob_service()
            container = svc.get_container_client(
                FINISHED_VIDEOS_BLOB_CONTAINER)
            with out_path.open("rb") as fh:
                container.upload_blob(
                    name=blob_name,
                    data=fh,
                    overwrite=True,
                    content_settings=ContentSettings(content_type="video/mp4"),
                )
            if poster_path is not None:
                try:
                    with poster_path.open("rb") as ph:
                        container.upload_blob(
                            name=poster_blob,
                            data=ph,
                            overwrite=True,
                            content_settings=ContentSettings(
                                content_type="image/jpeg"),
                        )
                    logger.info(
                        f"🖼️ [{job_id[:8]}] uploaded poster {poster_blob}")
                except Exception as ue:
                    logger.warning(
                        f"⚠️ [{job_id[:8]}] poster upload failed: {ue}")
            size = out_path.stat().st_size
            logger.info(
                f"✅ [{job_id[:8]}] uploaded {blob_name} ({size} bytes)")
            _set(
                state="done",
                percent=100,
                finished=time.time(),
                video={
                    "title": folder,
                    "filename": f"{stem}.mp4",
                    "rel_path": blob_name,
                    "ext": "mp4",
                    "size": size,
                    "stream_url": _blob_sas_url(blob_name),
                    "poster_url": _blob_sas_url(poster_blob) if poster_path is not None else None,
                },
            )
        except Exception as e:
            logger.error(
                f"❌ [{job_id[:8]}] upload worker failed: {e}", exc_info=True)
            _set(state="error", error=str(e), finished=time.time())
        finally:
            try:
                shutil.rmtree(tmpdir, ignore_errors=True)
            except Exception:
                pass

    threading.Thread(
        target=_worker, name=f"video-upload-{job_id[:8]}", daemon=True).start()
    return jsonify({"success": True, "job_id": job_id, "filename": safe_name})


@app.route("/api/finished-videos/upload/status/<job_id>", methods=["GET"])
def api_finished_videos_upload_status(job_id: str):
    with video_upload_jobs_lock:
        job = video_upload_jobs.get(job_id)
        if not job:
            return jsonify({"success": False, "error": "Unknown job_id"}), 404
        # Return a shallow copy so the caller doesn't see live mutations.
        snap = dict(job)
    return jsonify({"success": True, "job": snap})


@app.route("/api/finished-videos/regenerate-posters", methods=["POST"])
def api_finished_videos_regenerate_posters():
    """Backfill poster JPGs for any video blobs that don't already have one.

    Streams the source video into ffmpeg via a temp file, extracts a single
    frame at ~3s, and uploads as `<stem>.jpg`. Skips blobs whose poster
    already exists. Returns a summary list.
    """
    import subprocess
    import tempfile
    import shutil as _shutil
    from azure.storage.blob import ContentSettings

    if not FINISHED_VIDEOS_BLOB_CONTAINER:
        return jsonify({"success": False, "error": "Blob container not configured"}), 400
    if _shutil.which("ffmpeg") is None:
        return jsonify({"success": False, "error": "ffmpeg not found on PATH"}), 500

    svc = _finished_videos_blob_service()
    container = svc.get_container_client(FINISHED_VIDEOS_BLOB_CONTAINER)
    existing_posters: set = set()
    videos: list = []
    for b in container.list_blobs():
        n = b.name or ""
        if n.endswith(".jpg"):
            existing_posters.add(n[:-4])
        else:
            ext = n.rsplit(".", 1)[-1].lower() if "." in n else ""
            if ("." + ext) in _VIDEO_EXTS:
                videos.append(n)

    created, skipped, failed = [], [], []
    tmp_root = Path(tempfile.mkdtemp(prefix="poster-backfill-"))
    try:
        for vname in videos:
            stem = vname.rsplit(".", 1)[0]
            if stem in existing_posters:
                skipped.append(vname)
                continue
            local_vid = tmp_root / Path(vname).name
            try:
                with local_vid.open("wb") as fh:
                    container.download_blob(vname).readinto(fh)
                poster_local = tmp_root / (Path(vname).stem + ".jpg")
                pcmd = [
                    "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
                    "-ss", "3", "-i", str(local_vid),
                    "-vframes", "1",
                    "-vf", "scale='min(1280,iw)':'-2'",
                    "-q:v", "3",
                    str(poster_local),
                ]
                pres = subprocess.run(pcmd, stdin=subprocess.DEVNULL,
                                      capture_output=True, timeout=180)
                if pres.returncode != 0 or not poster_local.exists() or poster_local.stat().st_size == 0:
                    failed.append({"blob": vname, "error": "ffmpeg failed"})
                    continue
                with poster_local.open("rb") as ph:
                    container.upload_blob(
                        name=stem + ".jpg", data=ph, overwrite=True,
                        content_settings=ContentSettings(
                            content_type="image/jpeg"),
                    )
                created.append(stem + ".jpg")
                logger.info(f"🖼️ backfilled poster for {vname}")
            except Exception as e:
                logger.error(
                    f"❌ poster backfill failed for {vname}: {e}", exc_info=True)
                failed.append({"blob": vname, "error": str(e)})
            finally:
                try:
                    if local_vid.exists():
                        local_vid.unlink()
                except Exception:
                    pass
    finally:
        _shutil.rmtree(tmp_root, ignore_errors=True)

    return jsonify({
        "success": True,
        "created": created,
        "skipped": len(skipped),
        "failed": failed,
        "total_videos": len(videos),
    })


@app.route("/api/transcribe-audio", methods=["POST"])
def api_transcribe_audio():
    """Start a local-whisper transcription in the background.

    Body JSON:
        { "file_path": "/abs/path/to/audio.wav",
          "model":     "medium" (optional),
          "language":  "en"     (optional) }

    Returns: { success, session_id, stream_url }
    Stream events on /api/transcribe-audio/progress/<session_id>:
      {type:"progress", message:"...", line:"..."}
      {type:"segment",  start:"00:00.000", end:"00:05.000", text:"..."}
      {type:"done",     text:"<full transcript>", model:"medium"}
      {type:"error",    error:"..."}
    """
    try:
        data = request.get_json(silent=True) or {}
        file_path = (data.get("file_path") or "").strip()
        model = (data.get("model") or "medium").strip() or "medium"
        language = (data.get("language") or "").strip()
        output_dir_override = (data.get("output_dir") or "").strip() or None
        project_name_override = (data.get("project_name") or "").strip() or None

        if not file_path:
            return jsonify({"success": False, "error": "file_path is required"}), 400

        src = Path(file_path).expanduser()
        if not src.exists() or not src.is_file():
            return jsonify({"success": False, "error": f"File not found: {src}"}), 404

        whisper_bin = _find_whisper_cli()
        if not whisper_bin:
            return jsonify({
                "success": False,
                "error": "whisper CLI not found. Install with: pip install openai-whisper",
            }), 500

        session_id = str(uuid.uuid4())
        transcribe_streams[session_id] = _queue.Queue()
        transcribe_results.pop(session_id, None)

        thread = _threading.Thread(
            target=_transcribe_worker,
            args=(session_id, whisper_bin, str(src), model, language),
            kwargs={
                "output_dir_override": output_dir_override,
                "project_name_override": project_name_override,
            },
            daemon=True,
        )
        thread.start()

        logger.info(
            f"🎙️ Transcribe started: session={session_id} file='{src.name}' model={model}")
        return jsonify({
            "success": True,
            "session_id": session_id,
            "stream_url": f"/api/transcribe-audio/progress/{session_id}",
        })
    except Exception as e:
        logger.error(
            f"❌ /api/transcribe-audio failed to start: {e}", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500


def _transcribe_worker(session_id: str, whisper_bin: str, file_path: str,
                       model: str, language: str,
                       output_dir_override: Optional[str] = None,
                       project_name_override: Optional[str] = None):
    """Run whisper CLI as a subprocess and stream stdout lines as SSE events.

    Optional overrides (used by the YouTube pipeline modal):
      output_dir_override   — write transcript to this dir (not <output_parent>/transcript)
      project_name_override — base filename (sanitized) for the saved .md/.docx
    """
    import subprocess
    import tempfile
    import shutil as _shutil
    import re as _re
    import time as _time

    q = transcribe_streams.get(session_id)

    def push(payload):
        if q is not None:
            try:
                q.put(payload)
            except Exception:
                pass

    out_dir = Path(tempfile.mkdtemp(prefix="whisper_out_"))
    cmd = [
        whisper_bin,
        file_path,
        "--model", model,
        "--output_format", "txt",
        "--output_dir", str(out_dir),
        # --verbose True (default) prints "[mm:ss.xxx --> mm:ss.xxx]  text" per segment
        "--verbose", "True",
    ]
    if language:
        cmd += ["--language", language]

    push({"type": "progress",
         "message": f"🎙️ Loading whisper model '{model}' (first run downloads weights)…"})
    logger.info(f"🎙️ whisper cmd: {' '.join(cmd)}")

    seg_re = _re.compile(r"^\[(\d+:\d+\.\d+)\s*-->\s*(\d+:\d+\.\d+)\]\s*(.*)$")

    def _to_hhmmss(ts: str) -> str:
        # ts is "MM:SS.mmm" or "HH:MM:SS.mmm" (whisper uses minutes:seconds when <1h)
        try:
            base = ts.split(".")[0]
            parts = base.split(":")
            if len(parts) == 2:
                h, m, s = 0, int(parts[0]), int(parts[1])
            elif len(parts) == 3:
                h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
            else:
                return ts
            # normalize overflow
            m += s // 60
            s = s % 60
            h += m // 60
            m = m % 60
            return f"{h:02d}:{m:02d}:{s:02d}"
        except Exception:
            return ts

    collected_segments: list = []  # list of (start_hhmmss, text)

    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    # Force UTF-8 locale so the child's stdio encoding (and our pipe decode)
    # don't fall back to ASCII and crash on tqdm's non-ASCII progress chars.
    env.setdefault("LC_ALL", "en_US.UTF-8")
    env.setdefault("LANG", "en_US.UTF-8")

    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,  # whisper's Python child fails with
                                       # "init_sys_streams: can't initialize sys
                                       # standard streams / [Errno 9] Bad file
                                       # descriptor" if it inherits a closed
                                       # stdin (web_gui is often detached from
                                       # a controlling terminal). DEVNULL gives
                                       # it a valid fd 0.
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=0,  # unbuffered — we'll segment manually on \n and \r
            env=env,
        )
    except Exception as e:
        push({"type": "error", "error": f"failed to launch whisper: {e}"})
        _shutil.rmtree(out_dir, ignore_errors=True)
        return

    # Heartbeat thread — keeps the UI alive while whisper loads the model silently
    stop_heartbeat = _threading.Event()

    def _heartbeat():
        secs = 0
        while not stop_heartbeat.wait(5):
            secs += 5
            push({"type": "progress", "message": f"…still working ({secs}s elapsed)"})

    hb_thread = _threading.Thread(target=_heartbeat, daemon=True)
    hb_thread.start()

    try:
        assert proc.stdout is not None
        # Read char-by-char so we capture both \n (segment lines) and \r (tqdm updates)
        buf = []
        first_output_seen = False
        while True:
            ch = proc.stdout.read(1)
            if ch == "" and proc.poll() is not None:
                break
            if ch in ("\n", "\r"):
                line = "".join(buf).strip()
                buf = []
                if not line:
                    continue
                if not first_output_seen:
                    first_output_seen = True
                    # First real output — model is loaded
                    stop_heartbeat.set()
                m = seg_re.match(line)
                if m:
                    start_hms = _to_hhmmss(m.group(1))
                    end_hms = _to_hhmmss(m.group(2))
                    seg_text = m.group(3).strip()
                    collected_segments.append((start_hms, seg_text))
                    push({
                        "type": "segment",
                        "start": start_hms,
                        "end": end_hms,
                        "text": seg_text,
                        "line": line,
                    })
                else:
                    push({"type": "progress", "message": line, "line": line})
            else:
                buf.append(ch)

        # Drain any trailing buffered text
        if buf:
            tail = "".join(buf).strip()
            if tail:
                push({"type": "progress", "message": tail, "line": tail})

        stop_heartbeat.set()
        rc = proc.wait()
        if rc != 0:
            push({"type": "error", "error": f"whisper exited with code {rc}"})
            _shutil.rmtree(out_dir, ignore_errors=True)
            return

        txt_files = sorted(out_dir.glob("*.txt"))
        if not txt_files:
            push({"type": "error", "error": "whisper produced no .txt output"})
            _shutil.rmtree(out_dir, ignore_errors=True)
            return

        plain_text = txt_files[0].read_text(
            encoding="utf-8", errors="replace").strip()
        # Build a timestamped transcript in the format the YouTube agent expects:
        #   [HH:MM:SS] spoken text
        if collected_segments:
            text = "\n".join(f"[{ts}] {seg}" for ts,
                             seg in collected_segments if seg).strip()
        else:
            text = plain_text

        # Auto-save the transcript to <chosen_dir>/<project>_transcript.{md,docx}
        # Chosen dir = pipeline override if provided, else the current default output dir.
        # We deliberately do NOT create a "transcript/" subdirectory anymore — the
        # YouTube Publish pipeline's Output Directory is the single source of truth.
        saved_md_path: Optional[str] = None
        saved_docx_path: Optional[str] = None
        save_error: Optional[str] = None
        try:
            if output_dir_override:
                transcript_dir = Path(output_dir_override).expanduser().resolve()
            else:
                transcript_dir = _get_output_parent_dir()
            transcript_dir.mkdir(parents=True, exist_ok=True)

            if project_name_override:
                project_name = _safe_title_for_paths(project_name_override) or "transcript"
            else:
                project_name = _safe_title_for_paths(transcript_dir.name) or "transcript"
            src_path = Path(file_path)
            generated_at = _time.strftime("%Y-%m-%d %H:%M:%S")
            md_body = (
                f"# Transcript: {project_name}\n\n"
                f"- **Source:** `{src_path}`\n"
                f"- **Model:** {model}\n"
                f"- **Language:** {language or 'auto'}\n"
                f"- **Generated:** {generated_at}\n"
                f"- **Segments:** {len(collected_segments)}\n\n"
                f"---\n\n"
                f"{text}\n"
            )
            md_path = transcript_dir / f"{project_name}_transcript.md"
            md_path.write_text(md_body, encoding="utf-8")
            saved_md_path = str(md_path)
            logger.info(f"📝 Transcript .md saved: {md_path}")

            docx_path = transcript_dir / f"{project_name}_transcript.docx"
            try:
                from docx import Document  # python-docx
                doc = Document()
                doc.add_heading(f"Transcript: {project_name}", level=1)
                meta = doc.add_paragraph()
                meta.add_run(f"Source: {src_path}\n").italic = True
                meta.add_run(f"Model: {model}    ").italic = True
                meta.add_run(f"Language: {language or 'auto'}\n").italic = True
                meta.add_run(f"Generated: {generated_at}    ").italic = True
                meta.add_run(
                    f"Segments: {len(collected_segments)}").italic = True
                doc.add_paragraph("")
                for line in text.splitlines():
                    doc.add_paragraph(line)
                doc.save(str(docx_path))
                saved_docx_path = str(docx_path)
                logger.info(f"📝 Transcript .docx saved: {docx_path}")
            except Exception as docx_exc:
                logger.warning(
                    f"⚠️ Could not save transcript .docx (md saved ok): {docx_exc}")

            saved_msg = f"📝 Transcript saved to {md_path}"
            if saved_docx_path:
                saved_msg += f" (+ .docx)"
            push({"type": "progress", "message": saved_msg})
        except Exception as save_exc:
            save_error = str(save_exc)
            logger.error(
                f"⚠️ Failed to save transcript: {save_exc}", exc_info=True)
            push({"type": "progress",
                  "message": f"⚠️ Failed to save transcript: {save_exc}"})

        transcribe_results[session_id] = {
            "success": True, "text": text, "model": model,
            "saved_md_path": saved_md_path,
            "saved_docx_path": saved_docx_path,
            "save_error": save_error}
        push({"type": "done", "text": text, "model": model,
             "segments": len(collected_segments),
             "saved_md_path": saved_md_path,
             "saved_docx_path": saved_docx_path,
             "save_error": save_error})
    except Exception as e:
        logger.error(f"❌ transcribe worker crash: {e}", exc_info=True)
        push({"type": "error", "error": str(e)})
    finally:
        stop_heartbeat.set()
        _shutil.rmtree(out_dir, ignore_errors=True)


@app.route("/api/transcribe-audio/progress/<session_id>")
def api_transcribe_audio_progress(session_id):
    """SSE stream of transcription events."""
    q = transcribe_streams.get(session_id)
    if q is None:
        return "Session not found", 404

    def generate():
        try:
            while True:
                try:
                    payload = q.get(timeout=60)
                except _queue.Empty:
                    yield ": keepalive\n\n"
                    continue
                yield f"data: {json.dumps(payload)}\n\n"
                if payload.get("type") in ("done", "error"):
                    break
        finally:
            transcribe_streams.pop(session_id, None)

    return Response(generate(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    })


if __name__ == "__main__":
    # Use environment variable for port, default to 8080 for local, 5007 for container
    # v3 defaults to 8082 so the v2 GUI (8080) can run side by side.
    port = int(os.environ.get("PORT", "8082"))

    logger.info("🎬 Starting ScriptCraft v3 Web GUI (MAF hosted agents)...")
    try:
        from linedrive_azure.agents.base_agent_client import agent_backend_summary
        logger.info("🤖 Agents: %s", agent_backend_summary())
    except Exception as _e:
        logger.warning("agent backend summary unavailable: %s", _e)
    logger.info("📦 Version: %s", VERSION)
    logger.info("🚀 Server starting on http://0.0.0.0:%d", port)

    # Save the golden reference script to the cloud (marked reference), once.
    try:
        _seed_golden_reference_to_cloud()
    except Exception as _e:
        logger.warning("golden reference cloud seed skipped: %s", _e)

    if port == 5007:
        logger.info("🐳 Running in Azure Container mode")
    else:
        logger.info("💻 Running in Local mode")

    # threaded=True is REQUIRED: the app uses long-lived SSE progress streams
    # (/progress/<id>). Werkzeug's dev server is single-threaded by default, so an
    # open SSE connection occupies the ONLY worker thread and blocks every other
    # request (e.g. /api/script/polish) until it closes — the browser just spins
    # forever. Threading lets concurrent requests (SSE + polish + polling) be
    # served at once, matching the gunicorn thread pool used in the container.
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
