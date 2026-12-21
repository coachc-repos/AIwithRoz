"""Voiceovers and explainer projects in the script-artifacts container.

Script text already lives at
``<script_id>/versions/<version_id>/artifacts.json``. ElevenLabs MP3s and
Explainer Video projects are stored beside that manifest so a new container
can put them back on disk:

  <script_id>/versions/<version_id>/voiceover/<file>
  <script_id>/versions/<version_id>/explainer/<project_id>/<file>

``artifacts.json`` records them under both names the weekly pipeline uses
(``voiceover`` / ``voiceovers`` and ``explainer`` / ``explainers``). Files
uploaded under those prefixes are restored even when the manifest entry is
only a filename, a blob path, or a project id.

Temporary render folders (``xv-render-*``) and ``*.part`` / ``*.tmp`` files
are not uploaded or downloaded. A file already on disk with the same size,
and not older than the blob, is left in place. Blob errors are retried a
few times and then reported; they never raise to the caller.

The files belong to the SCRIPT, not to one version of it (user, 2026-12-19:
"you need to be able to associate the audio rendered prior and the video to a
script once loaded from cloud - it should travel with the cloud"):

- A restore reads every version of the script and takes the newest copy of
  each file, so a voiceover made before a Refine is still there after it.
- The weekly pipeline stores a project as one archive,
  ``explainer/<project_id>/explainer_project.tgz``, beside empty blobs named
  after the project's folders (``renders``, ``pages``, ...). The archive is
  unpacked into the project folder; the empty blobs are never written to
  disk, and one left there by an older restore is removed, because it sits
  where a folder belongs.
- When the output folder is shared by several scripts, only this script's
  projects and voiceovers are uploaded under it.
- A file another version already holds is copied inside the storage account
  instead of being uploaded again.

Loose files download a few at a time. The project archive is unpacked after
them, so a file stored on its own stays newer than the copy inside the
archive. Any other ``*.tgz`` or ``*.tar.gz`` snapshot is not uploaded or
downloaded.

The weekly pipeline may store narration once as ``voiceover/full.txt``.
After a restore, each MP3 with no ``<stem>.txt`` gets a copy, so Fix a
section can time the words.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

PROJECT_ID_RE = re.compile(r"^\d{8}_\d{6}_[0-9a-f]{4}$")
ARCHIVE_NAME = "explainer_project.tgz"            # the weekly pipeline's whole-project archive
UNPACKED_MARK = ".explainer_project.unpacked.json"  # which archive this folder was unpacked from
_ID_SAFE = re.compile(r"[^A-Za-z0-9._\-]")
_RETRY_ATTEMPTS = 3
_RETRY_SLEEP = 0.2
_DOWNLOAD_WORKERS = 8
_DEST_PREP_LOCK = threading.Lock()

_CONTENT_TYPES = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".txt": "text/plain; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
}

_EMPTY = {
    "ok": True,
    "skipped": "",
    "uploaded": 0,
    "downloaded": 0,
    "unchanged": 0,
    "voiceovers": 0,
    "projects": 0,
    "files": 0,
    "errors": 0,
    "copied": 0,
    "unpacked": 0,
}


def safe_blob_id(value: str) -> str:
    """Same blob-id rules as the script manifest (empty stays empty)."""
    return _ID_SAFE.sub("_", (value or "").strip())


def version_prefix(script_id: str, version_id: str) -> str:
    return f"{safe_blob_id(script_id)}/versions/{safe_blob_id(version_id)}"


def script_prefix(script_id: str) -> str:
    """Where every version of one script lives."""
    return f"{safe_blob_id(script_id)}/versions"


def title_key(text: str) -> str:
    """Letters and digits only, lower case: how a title is matched to a file name."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def voiceover_is_for(name: str, script_title: str) -> bool:
    """True when this voiceover MP3's name starts with the script's title.

    The app names them ``<title>_elevenlabs_<voice>_<stamp>.mp3``; the weekly
    pipeline drops the punctuation differently, so only letters and digits
    are compared."""
    stem = Path(name).stem
    head = stem.split("_elevenlabs_")[0] if "_elevenlabs_" in stem else stem
    fkey, tkey = title_key(head), title_key(script_title)
    if not fkey or not tkey:
        return False
    return fkey == tkey or (min(len(fkey), len(tkey)) >= 8
                            and (fkey.startswith(tkey) or tkey.startswith(fkey)))


def cloud_ids_path(run_dir: Path) -> Path:
    return Path(run_dir) / ".scriptcraft-cloud.json"


def _cloud_ids_data(run_dir: Path) -> dict:
    try:
        data = json.loads(cloud_ids_path(run_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def read_cloud_ids(run_dir: Path, script_title: str = "") -> tuple[str, str]:
    """(script_id, version_id) remembered for this output folder, or ('', '').

    One output folder can hold several scripts, so the ids are kept per title.
    With ``script_title`` only that script's ids are returned: never another
    script's."""
    data = _cloud_ids_data(run_dir)
    key = title_key(script_title)
    if key:
        scripts = data.get("scripts")
        rec = scripts.get(key) if isinstance(scripts, dict) else None
        if not isinstance(rec, dict):
            rec = data if title_key(str(data.get("title") or "")) == key else {}
        return str(rec.get("script_id") or "").strip(), str(rec.get("version_id") or "").strip()
    return str(data.get("script_id") or "").strip(), str(data.get("version_id") or "").strip()


def remember_cloud_ids(run_dir: Path, script_id: str, version_id: str, script_title: str = "") -> None:
    script_id, version_id = (script_id or "").strip(), (version_id or "").strip()
    if not script_id or not version_id:
        return
    try:
        path = cloud_ids_path(run_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = _cloud_ids_data(run_dir)
        scripts = data.get("scripts") if isinstance(data.get("scripts"), dict) else {}
        title = (script_title or "").strip()
        if title_key(title):
            scripts[title_key(title)] = {"script_id": script_id, "version_id": version_id, "title": title}
        new = {"script_id": script_id, "version_id": version_id, "title": title, "scripts": scripts}
        if new != data:
            path.write_text(json.dumps(new), encoding="utf-8")
    except OSError as exc:
        logger.warning("could not remember cloud ids: %s", exc)


def known_titles(run_dir: Path) -> list[str]:
    """Titles of the scripts this output folder is known to hold: the ones
    whose cloud ids were noted here, and the ones its explainer projects name."""
    run_dir = Path(run_dir)
    titles = []
    scripts = _cloud_ids_data(run_dir).get("scripts")
    if isinstance(scripts, dict):
        titles.extend(str(rec.get("title") or "") for rec in scripts.values() if isinstance(rec, dict))
    explainer = run_dir / "explainer"
    try:
        projects = [p for p in explainer.iterdir() if p.is_dir() and PROJECT_ID_RE.match(p.name)] \
            if explainer.is_dir() else []
    except OSError:
        projects = []
    for project in projects:
        try:
            data = json.loads((project / "project.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            titles.append(str(data.get("title") or ""))
    seen, out = set(), []
    for title in titles:
        key = title_key(title)
        if key and key not in seen:
            seen.add(key)
            out.append(title.strip())
    return out


def other_scripts_voiceovers(run_dir: Path, script_title: str) -> set:
    """Stems of the voiceover MP3s here that are ANOTHER script's.

    An output folder can be shared by several scripts (one folder for a weekly
    series). An MP3 is another script's only when its name does not start with
    this script's title and does start with the title of another script the
    folder is known to hold; a name that matches nothing stays with whoever
    asks, as before."""
    voice = Path(run_dir) / "voiceover"
    if not title_key(script_title) or not voice.is_dir():
        return set()
    others = [t for t in known_titles(run_dir) if title_key(t) != title_key(script_title)]
    if not others:
        return set()
    try:
        stems = [p.stem for p in voice.iterdir() if p.is_file() and p.suffix.lower() == ".mp3"]
    except OSError:
        return set()
    return {s for s in stems if not voiceover_is_for(s, script_title)
            and any(voiceover_is_for(s, t) for t in others)}


def _is_transient_dir(name: str) -> bool:
    return (not name or name in {".", "..", "__pycache__"}
            or name.startswith("xv-render-") or name.startswith("."))


def _is_archive_snapshot(name: str) -> bool:
    """A tarball other than the pipeline project archive, which is unpacked."""
    lower = (name or "").lower()
    if not lower or lower == ARCHIVE_NAME:
        return False
    return lower.endswith(".tgz") or lower.endswith(".tar.gz")


def _is_transient_file(name: str) -> bool:
    lower = (name or "").lower()
    return (not lower or lower.startswith(".")
            or lower.endswith((".tmp", ".part", ".partial"))
            or _is_archive_snapshot(lower)
            or ".part." in lower or lower.endswith(".tmp.mp3"))


def _content_type(name: str) -> str:
    return _CONTENT_TYPES.get(Path(name).suffix.lower(), "application/octet-stream")


def _missing(exc: BaseException) -> bool:
    if type(exc).__name__ in {"ResourceNotFoundError", "KeyError", "FileNotFoundError"}:
        return True
    status = getattr(exc, "status_code", None)
    if status == 404:
        return True
    text = str(exc).lower()
    return "blobnotfound" in text or "resource not found" in text or "not found" in text


def _retry(action, what: str):
    last = None
    for attempt in range(_RETRY_ATTEMPTS):
        try:
            return action()
        except Exception as exc:  # noqa: BLE001 - blob calls fail in many shapes
            if _missing(exc):
                raise
            last = exc
            logger.warning("cloud media %s failed (%s/%s): %s",
                           what, attempt + 1, _RETRY_ATTEMPTS, exc)
            if attempt + 1 < _RETRY_ATTEMPTS:
                time.sleep(_RETRY_SLEEP * (attempt + 1))
    raise last  # type: ignore[misc]


def _rel_parts(rel: str) -> Optional[list]:
    rel = (rel or "").replace("\\", "/").strip()
    if not rel or rel.endswith("/"):
        return None
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    if any(_is_transient_dir(p) for p in parts[:-1]) or _is_transient_file(parts[-1]):
        return None
    return parts


def _walk_files(root: Path):
    if not root.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not _is_transient_dir(d)]
        for name in filenames:
            if _is_transient_file(name):
                continue
            path = Path(dirpath) / name
            try:
                if path.is_file() and path.stat().st_size > 0:
                    yield path
            except OSError:
                continue


def _project_is_for(project: Path, script_title: str, script_id: str) -> bool:
    """False only when project.json names another script."""
    if not (script_title or "").strip():
        return True
    try:
        data = json.loads((project / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if not isinstance(data, dict):
        return True
    title = str(data.get("title") or "").strip()
    if not title or title == script_title.strip():
        return True
    return bool(script_id) and str(data.get("script_id") or "").strip() == script_id


def local_media_files(run_dir: Path, script_title: str = "",
                      script_id: str = "") -> list[tuple[Path, str]]:
    """``(local path, path under the version prefix)`` for files worth keeping.

    With ``script_title``, another script's projects and voiceovers in the
    same (shared) output folder are left out."""
    run_dir = Path(run_dir)
    found: list[tuple[Path, str]] = []
    voice = run_dir / "voiceover"
    others = other_scripts_voiceovers(run_dir, script_title)
    for path in _walk_files(voice):
        rel = path.relative_to(voice).as_posix()
        parts = rel.split("/")
        if others and (any(parts[0] == s + ".mp3" or parts[0].startswith(s + ".") for s in others)
                       or (parts[0] == "fixes" and len(parts) > 1 and parts[1] in others)):
            continue
        blob_rel = f"voiceover/{rel}"
        if _rel_parts(blob_rel):
            found.append((path, blob_rel))
    explainer = run_dir / "explainer"
    if explainer.is_dir():
        for project in sorted(explainer.iterdir(), key=lambda p: p.name):
            if not project.is_dir() or not PROJECT_ID_RE.match(project.name):
                continue
            if not _project_is_for(project, script_title, script_id):
                continue
            for path in _walk_files(project):
                if path.parent == project and path.name == ARCHIVE_NAME:
                    continue   # the pipeline's archive is unpacked, never sent back
                rel = path.relative_to(project).as_posix()
                blob_rel = f"explainer/{project.name}/{rel}"
                if _rel_parts(blob_rel):
                    found.append((path, blob_rel))
    return found


def _remote_mtime(blob: dict) -> Optional[int]:
    meta = blob.get("metadata") or {}
    raw = meta.get("src_mtime") or meta.get("mtime")
    if raw not in (None, ""):
        try:
            return int(float(raw))
        except (TypeError, ValueError):
            pass
    stamp = blob.get("last_modified")
    if stamp is None:
        return None
    try:
        return int(stamp.timestamp())
    except (AttributeError, OSError, ValueError, TypeError):
        return None


def _skip_upload(path: Path, remote: Optional[dict]) -> bool:
    if not remote:
        return False
    try:
        st = path.stat()
    except OSError:
        return False
    if int(remote.get("size") or -1) != st.st_size:
        return False
    meta = remote.get("metadata") or {}
    raw = meta.get("src_mtime")
    if raw in (None, ""):
        return True
    try:
        return abs(int(float(raw)) - int(st.st_mtime)) <= 1
    except (TypeError, ValueError):
        return True


def _skip_download(path: Path, size: int, remote_mtime: Optional[int]) -> bool:
    """True when the local file should be kept (present and not older)."""
    try:
        st = path.stat()
    except OSError:
        return False
    if not path.is_file():
        return False
    local_m = int(st.st_mtime)
    if remote_mtime is not None and local_m > remote_mtime + 1 and st.st_size != size:
        return True  # edited locally since this blob was written
    if st.st_size != size:
        return False
    if remote_mtime is None:
        return True
    return local_m + 1 >= remote_mtime


def _blob_name_from_ref(prefix: str, ref, kind: str) -> list[str]:
    """Blob names a manifest value points at (files only, not bare folders)."""
    if isinstance(ref, str):
        text = ref.strip().lstrip("/")
        if not text or text.endswith("/"):
            return []
        if text.startswith(prefix + "/"):
            name = text
        elif text.startswith("voiceover/") or text.startswith("explainer/"):
            name = f"{prefix}/{text}"
        elif kind == "voiceover":
            name = f"{prefix}/voiceover/{Path(text).name}"
        else:
            return []
        rel = name[len(prefix) + 1:] if name.startswith(prefix + "/") else ""
        return [name] if _rel_parts(rel) else []
    if isinstance(ref, dict):
        names: list[str] = []
        for key in ("blob_name", "blob", "path", "file", "filename", "name"):
            if ref.get(key):
                names.extend(_blob_name_from_ref(prefix, str(ref[key]), kind))
                break
        # "files" is a count on the records this app writes, and a list on
        # some pipeline manifests. Only a list names more blobs.
        listed = ref.get("files")
        if isinstance(listed, list):
            for item in listed:
                names.extend(_blob_name_from_ref(prefix, item, kind))
        project = str(ref.get("id") or ref.get("project_id") or "").strip()
        folder = str(ref.get("prefix") or ref.get("blob_prefix") or "").strip().strip("/")
        if project and PROJECT_ID_RE.match(project) and not names:
            # A project id with no file list: the folder listing supplies the files.
            return []
        if folder and not names:
            return []
        return names
    return []


def referenced_blob_names(manifest: Optional[dict], prefix: str) -> list[str]:
    """Blob names cited as voiceover/voiceovers or explainer/explainers."""
    if not isinstance(manifest, dict):
        return []
    names: list[str] = []
    for key in ("voiceovers", "voiceover"):
        names.extend(_refs(manifest.get(key), prefix, "voiceover"))
    for key in ("explainers", "explainer"):
        names.extend(_refs(manifest.get(key), prefix, "explainer"))
    seen, out = set(), []
    for name in names:
        if name not in seen:
            seen.add(name)
            out.append(name)
    return out


def _refs(value, prefix: str, kind: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return _blob_name_from_ref(prefix, value, kind)
    if isinstance(value, list):
        names: list[str] = []
        for item in value:
            names.extend(_refs(item, prefix, kind))
        return names
    if isinstance(value, dict):
        # One file or project record, or a map of name -> path / record.
        if any(k in value for k in (
                "blob_name", "blob", "path", "file", "filename", "name",
                "id", "project_id", "files", "prefix", "blob_prefix")):
            return _blob_name_from_ref(prefix, value, kind)
        names = []
        for key, item in value.items():
            names.extend(_refs(item, prefix, kind))
            names.extend(_refs(str(key), prefix, kind))
        return names
    return []


def _media_fields(prefix: str, blobs: list[dict]) -> dict:
    voice_root = prefix + "/voiceover/"
    explainer_root = prefix + "/explainer/"
    voiceovers = []
    projects: dict[str, dict] = {}
    for blob in blobs:
        name = str(blob.get("name") or "")
        if name.startswith(voice_root):
            rel = name[len(voice_root):]
            if not _rel_parts(f"voiceover/{rel}"):
                continue
            voiceovers.append({
                "name": rel,
                "blob_name": name,
                "size": int(blob.get("size") or 0),
            })
        elif name.startswith(explainer_root):
            rest = name[len(explainer_root):]
            project, _, rel = rest.partition("/")
            if not PROJECT_ID_RE.match(project) or not rel:
                continue
            if not _rel_parts(f"explainer/{project}/{rel}"):
                continue
            rec = projects.setdefault(project, {
                "id": project,
                "prefix": f"{explainer_root}{project}/",
                "files": 0,
                "bytes": 0,
            })
            rec["files"] += 1
            rec["bytes"] += int(blob.get("size") or 0)
    voiceovers.sort(key=lambda item: item["name"])
    explainers = [projects[key] for key in sorted(projects)]
    # Both spellings: the app writes them, and the weekly pipeline reads either.
    return {
        "voiceovers": voiceovers,
        "voiceover": list(voiceovers),
        "explainers": explainers,
        "explainer": list(explainers),
    }


def _result(skipped: str = "", **kw) -> dict:
    out = dict(_EMPTY)
    out["skipped"] = skipped
    out.update(kw)
    return out


def _count(blobs: list[dict], prefix: str) -> tuple[int, int, int]:
    fields = _media_fields(prefix, blobs)
    voice_mp3 = sum(1 for item in fields["voiceovers"] if str(item["name"]).lower().endswith(".mp3"))
    return voice_mp3, len(fields["explainers"]), len(fields["voiceovers"]) + sum(
        item["files"] for item in fields["explainers"])


class ContainerBlobStore:
    """The script-artifacts container client, with the methods the sync uses."""

    def __init__(self, container_client, source_url=None):
        self._cc = container_client
        self._source_url = source_url    # blob name -> a URL the service can read it from

    def copy(self, source: str, name: str, metadata: dict) -> bool:
        """Copy a blob inside the storage account (no upload). False when it cannot."""
        if self._source_url is None or not hasattr(self._cc, "get_blob_client"):
            return False
        try:
            self._cc.get_blob_client(name).upload_blob_from_url(
                self._source_url(source), overwrite=True,
                metadata={str(k): str(v) for k, v in (metadata or {}).items()})
            return True
        except Exception as exc:  # noqa: BLE001 - then the file is uploaded
            logger.info("cloud media copy of %s not possible (%s); uploading it", name, exc)
            return False

    def list(self, prefix: str) -> list[dict]:
        def read():
            try:
                blobs = self._cc.list_blobs(name_starts_with=prefix, include=["metadata"])
            except TypeError:
                blobs = self._cc.list_blobs(name_starts_with=prefix)
            out = []
            for blob in blobs:
                out.append({
                    "name": getattr(blob, "name", "") or "",
                    "size": int(getattr(blob, "size", 0) or 0),
                    "metadata": dict(getattr(blob, "metadata", None) or {}),
                    "last_modified": getattr(blob, "last_modified", None),
                })
            return out
        return _retry(read, f"list {prefix}")

    def upload(self, name: str, path: Path, content_type: str, metadata: dict) -> None:
        def send():
            settings = None
            try:
                from azure.storage.blob import ContentSettings
                settings = ContentSettings(content_type=content_type)
            except Exception:
                settings = None
            with open(path, "rb") as handle:
                kwargs = {
                    "name": name,
                    "data": handle,
                    "overwrite": True,
                    "metadata": {str(k): str(v) for k, v in (metadata or {}).items()},
                }
                if settings is not None:
                    kwargs["content_settings"] = settings
                self._cc.upload_blob(**kwargs)
        _retry(send, f"upload {name}")

    def download(self, name: str, dest: Path) -> None:
        def pull():
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".part")
            try:
                downloader = self._cc.download_blob(name)
                with open(tmp, "wb") as handle:
                    chunks = getattr(downloader, "chunks", None)
                    if callable(chunks):
                        for chunk in chunks():
                            handle.write(chunk)
                    else:
                        handle.write(downloader.readall())
                tmp.replace(dest)
            except Exception:
                tmp.unlink(missing_ok=True)
                raise
        _retry(pull, f"download {name}")

    def delete(self, name: str) -> None:
        try:
            _retry(lambda: self._cc.delete_blob(name), f"delete {name}")
        except Exception as exc:  # noqa: BLE001
            if not _missing(exc):
                raise

    def read_bytes(self, name: str) -> Optional[bytes]:
        try:
            def pull():
                return self._cc.download_blob(name).readall()
            data = _retry(pull, f"read {name}")
        except Exception as exc:  # noqa: BLE001
            if _missing(exc):
                return None
            raise
        return data

    def write_bytes(self, name: str, data: bytes, content_type: str) -> None:
        def send():
            try:
                from azure.storage.blob import ContentSettings
                settings = ContentSettings(content_type=content_type)
            except Exception:
                settings = None
            self._cc.upload_blob(name=name, data=data, overwrite=True, content_settings=settings)
        _retry(send, f"write {name}")


# ---------------------------------------------------------------------------
# A recording the user deleted (user, 2026-12-20: "I should also be able to delete a recording associated with a
# script"). Its blobs are deleted under every version of the script, and the script keeps a record of it beside
# its versions: another computer (or the cloud app) that still holds the file would send it back up otherwise.
# A file with a record is never uploaded or downloaded again, and a copy found on disk is set aside in the
# output folder's "removed" folder (it is not deleted there).
# ---------------------------------------------------------------------------
REMOVED_NAME = "media-removed.json"
REMOVED_DIR = "removed"


def removed_blob(script_id: str) -> str:
    return f"{safe_blob_id(script_id)}/{REMOVED_NAME}"


def _removed_ok(rel: str) -> bool:
    return rel.startswith("voiceover/") and bool(_rel_parts(rel.rstrip("/")))


def read_removed(store, script_id: str) -> set:
    """The paths (under a version) of this script's deleted recordings. A path that ends in "/" is a folder."""
    if store is None or not safe_blob_id(script_id) or not callable(getattr(store, "read_bytes", None)):
        return set()
    try:
        raw = store.read_bytes(removed_blob(script_id))
        data = json.loads(raw.decode("utf-8")) if raw else {}
        return {str(r) for r in (data.get("removed") or {}) if _removed_ok(str(r))}
    except Exception as exc:  # noqa: BLE001
        logger.warning("could not read the deleted recordings of %s: %s", script_id, exc)
        return set()


def is_removed(rel: str, removed) -> bool:
    return any(rel == r or (r.endswith("/") and rel.startswith(r)) for r in removed or ())


def set_aside(run_dir: Path, rel: str) -> bool:
    """Move a deleted recording (or its folder) out of the script's files, into the "removed" folder."""
    parts = _rel_parts(rel.rstrip("/"))
    if not parts:
        return False
    src = Path(run_dir).joinpath(*parts)
    if not src.exists():
        return False
    dest = Path(run_dir) / REMOVED_DIR / Path(*parts)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest = dest.with_name(f"{int(time.time())}_{dest.name}")
    shutil.move(str(src), str(dest))
    return True


def remove_script_media(store, script_id: str, run_dir: Path, rels: list) -> dict:
    """Delete recordings of a script: {"local": set aside here, "cloud": blobs deleted, "errors", "recorded"}."""
    rels = [r for r in dict.fromkeys(str(r) for r in rels or []) if _removed_ok(r)]
    out = {"local": 0, "cloud": 0, "errors": 0, "recorded": False}
    if not rels:
        return out
    linked = store is not None and bool(safe_blob_id(script_id))
    if linked:                       # the record first: an upload already on its way then leaves the file out
        try:
            name = removed_blob(script_id)
            raw = store.read_bytes(name)
            data = json.loads(raw.decode("utf-8")) if raw else {}
            if not isinstance(data, dict) or not isinstance(data.get("removed"), dict):
                data = {"removed": {}}
            for rel in rels:
                data["removed"][rel] = int(time.time())
            store.write_bytes(name, json.dumps(data).encode("utf-8"), "application/json")
            out["recorded"] = True
        except Exception as exc:  # noqa: BLE001
            out["errors"] += 1
            logger.warning("could not record the deleted recordings of %s: %s", script_id, exc)
    for rel in rels:
        try:
            out["local"] += 1 if set_aside(run_dir, rel) else 0
        except OSError as exc:
            out["errors"] += 1
            logger.warning("could not set aside %s: %s", rel, exc)
    if linked and out["recorded"]:
        root_prefix = script_prefix(script_id)
        try:
            for blob in store.list(root_prefix + "/"):
                name = str(blob.get("name") or "")
                _version, rel = _split_version(name, root_prefix)
                if rel and is_removed(rel, rels):
                    try:
                        store.delete(name)
                        out["cloud"] += 1
                    except Exception as exc:  # noqa: BLE001
                        out["errors"] += 1
                        logger.warning("could not delete %s: %s", name, exc)
        except Exception as exc:  # noqa: BLE001
            out["errors"] += 1
            logger.warning("could not list %s to delete recordings: %s", root_prefix, exc)
    return out


def _read_manifest(store, name: str):
    """(dict or None, corrupt). None means the manifest is not there yet."""
    try:
        raw = store.read_bytes(name)
    except Exception as exc:  # noqa: BLE001
        logger.warning("could not read %s: %s", name, exc)
        return None, True
    if raw is None:
        return None, False
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("cloud manifest %s is not JSON (%s); leaving it unchanged", name, exc)
        return None, True
    if not isinstance(data, dict):
        return None, True
    return data, False


def _blobs_by_name(blobs: list[dict]) -> dict:
    return {str(b.get("name") or ""): b for b in blobs if b.get("name")}


def _media_names(prefix: str, blobs: list[dict], manifest: Optional[dict]) -> list[str]:
    """Version blobs under voiceover/ and explainer/<id>/, plus manifest citations."""
    names = []
    voice_root = prefix + "/voiceover/"
    explainer_root = prefix + "/explainer/"
    for blob in blobs:
        name = str(blob.get("name") or "")
        if name.startswith(voice_root) or name.startswith(explainer_root):
            rel = name[len(prefix) + 1:]
            parts = _rel_parts(rel)
            if not parts:
                continue
            if parts[0] == "explainer" and (len(parts) < 3 or not PROJECT_ID_RE.match(parts[1])):
                continue
            names.append(name)
    known = set(names)
    for name in referenced_blob_names(manifest, prefix):
        if name not in known:
            names.append(name)
            known.add(name)
    return names


def _split_version(name: str, root: str) -> tuple[str, str]:
    """('<version>', 'voiceover/x.mp3') for a blob under the script's versions."""
    if not name.startswith(root + "/"):
        return "", ""
    version, _, rel = name[len(root) + 1:].partition("/")
    return version, rel


def _media_rel(rel: str) -> Optional[list]:
    """The path parts when ``rel`` is a voiceover or explainer project file."""
    if not (rel.startswith("voiceover/") or rel.startswith("explainer/")):
        return None
    parts = _rel_parts(rel)
    if not parts:
        return None
    if parts[0] == "explainer" and (len(parts) < 3 or not PROJECT_ID_RE.match(parts[1])):
        return None
    return parts


def _same_file(path: Path, blob: dict) -> bool:
    """The blob is this very file: same size and the same recorded time."""
    try:
        st = path.stat()
    except OSError:
        return False
    if int(blob.get("size") or -1) != st.st_size:
        return False
    raw = (blob.get("metadata") or {}).get("src_mtime")
    try:
        return raw not in (None, "") and abs(int(float(raw)) - int(st.st_mtime)) <= 1
    except (TypeError, ValueError):
        return False


def _mirror_voiceover_script(run_dir: Path) -> int:
    """Copy ``voiceover/full.txt`` onto MP3s that have no ``<stem>.txt``.

    The weekly pipeline uploads one narration for the folder. Fix a section
    looks beside each MP3. A script that already has its own text stays.
    """
    voice = Path(run_dir) / "voiceover"
    full = voice / "full.txt"
    if not full.is_file():
        return 0
    try:
        payload = full.read_bytes()
    except OSError as exc:
        logger.warning("could not read voiceover/full.txt: %s", exc)
        return 0
    if not payload:
        return 0
    written = 0
    try:
        mp3s = sorted(voice.glob("*.mp3"))
    except OSError:
        return 0
    for mp3 in mp3s:
        if not mp3.is_file():
            continue
        side = mp3.with_suffix(".txt")
        try:
            if side.resolve() == full.resolve():
                continue
            if side.is_file() and side.stat().st_size > 0:
                continue
            side.write_bytes(payload)
            written += 1
        except OSError as exc:
            logger.warning("could not copy voiceover text for %s: %s", mp3.name, exc)
    return written


def _make_room(root: Path, dest: Path) -> None:
    """Make dest's folders. An empty FILE in the way (the pipeline's folder
    marker, written by an older restore) is removed; anything else stays."""
    root = Path(root)
    try:
        parts = dest.parent.relative_to(root).parts
    except ValueError:
        parts = ()
    here = root
    for part in parts:
        here = here / part
        try:
            if here.is_file() and here.stat().st_size == 0:
                here.unlink()
        except OSError:
            pass
    dest.parent.mkdir(parents=True, exist_ok=True)


def unpack_project_archive(archive: Path, project_dir: Path) -> int:
    """Unpack the pipeline's project archive into the project folder.

    Only plain files, only inside the folder. A file already on disk that is
    not older than the archive's copy stays as it is (an edit made here wins).
    Returns how many files were written."""
    import tarfile
    project_dir = Path(project_dir)
    written = 0
    with tarfile.open(archive, "r:*") as tar:
        for member in tar:
            if not member.isfile():
                continue
            parts = [p for p in member.name.replace("\\", "/").split("/") if p not in ("", ".")]
            if parts and PROJECT_ID_RE.match(parts[0]):
                parts = parts[1:]
            if not parts or any(p == ".." for p in parts):
                continue
            if any(_is_transient_dir(p) for p in parts[:-1]) or _is_transient_file(parts[-1]):
                continue
            if len(parts) == 1 and parts[0] == ARCHIVE_NAME:
                continue
            dest = project_dir.joinpath(*parts)
            try:
                dest.resolve().relative_to(project_dir.resolve())
            except (OSError, ValueError):
                continue
            _make_room(project_dir, dest)
            try:
                st = dest.stat() if dest.is_file() else None
            except OSError:
                st = None
            if st is not None and st.st_size > 0 and int(st.st_mtime) + 1 >= int(member.mtime or 0):
                continue
            source = tar.extractfile(member)
            if source is None:
                continue
            tmp = dest.with_name(dest.name + ".part")
            try:
                with open(tmp, "wb") as handle:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)
                tmp.replace(dest)
            except OSError:
                tmp.unlink(missing_ok=True)
                raise
            if member.mtime:
                os.utime(dest, (member.mtime, member.mtime))
            written += 1
    return written


def _archive_mark(project_dir: Path) -> dict:
    try:
        data = json.loads((Path(project_dir) / UNPACKED_MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _restore_archive(store, name: str, blob: Optional[dict], run_dir: Path, parts: list) -> tuple[int, bool]:
    """Bring a project's archive down (once) and unpack it. (files written, did work)."""
    project_dir = run_dir.joinpath(*parts[:-1])
    size = int(blob.get("size") or 0) if blob else 0
    stamp = _remote_mtime(blob) if blob else None
    mark = _archive_mark(project_dir)
    if size and mark.get("size") == size and mark.get("mtime") == stamp:
        return 0, False
    archive = project_dir / ARCHIVE_NAME
    _make_room(run_dir, archive)
    try:
        have = archive.is_file() and size and archive.stat().st_size == size
    except OSError:
        have = False
    if not have:
        store.download(name, archive)
    written = unpack_project_archive(archive, project_dir)
    (project_dir / UNPACKED_MARK).write_text(
        json.dumps({"size": size or archive.stat().st_size, "mtime": stamp, "files": written}),
        encoding="utf-8")
    archive.unlink(missing_ok=True)   # everything in it is on disk now
    return written, True


def persist_script_media(store, script_id: str, version_id: str, run_dir: Path, *,
                         enabled: bool = True, script_title: str = "") -> dict:
    """Upload voiceover and explainer files for one script version.

    No script id, or storage turned off, is a clean no-op. Never raises.
    """
    script_id, version_id = (script_id or "").strip(), (version_id or "").strip()
    if not enabled or store is None:
        return _result("unconfigured")
    if not script_id or not version_id or not safe_blob_id(script_id) or not safe_blob_id(version_id):
        return _result("no-script-id")
    run_dir = Path(run_dir)
    try:
        remember_cloud_ids(run_dir, script_id, version_id, script_title)
        prefix = version_prefix(script_id, version_id)
        root = script_prefix(script_id)
        manifest_name = f"{prefix}/artifacts.json"
        try:
            everything = store.list(root + "/")
        except Exception as exc:  # noqa: BLE001
            logger.warning("cloud media list failed for %s: %s", prefix, exc)
            return _result(ok=False, errors=1)
        remote = _blobs_by_name([b for b in everything
                                 if str(b.get("name") or "").startswith(prefix + "/")])
        # The same file under another version of this script: copied, not sent again.
        twins: dict[str, list] = {}
        for blob in everything:
            name = str(blob.get("name") or "")
            if name.startswith(prefix + "/"):
                continue
            _version, rel = _split_version(name, root)
            if rel and _media_rel(rel) and int(blob.get("size") or 0) > 0:
                twins.setdefault(rel, []).append(blob)
        uploaded = unchanged = copied = errors = 0
        removed = read_removed(store, script_id)
        for path, rel in local_media_files(run_dir, script_title, script_id):
            blob_name = f"{prefix}/{rel}"
            if is_removed(rel, removed):          # deleted by the user: never sent again
                continue
            try:
                if _skip_upload(path, remote.get(blob_name)):
                    unchanged += 1
                    continue
                st = path.stat()
                meta = {"src_mtime": str(int(st.st_mtime)), "src_size": str(st.st_size)}
                twin = next((b for b in twins.get(rel, []) if _same_file(path, b)), None)
                copy = getattr(store, "copy", None)
                if twin is not None and callable(copy) and copy(str(twin["name"]), blob_name, meta):
                    copied += 1
                    continue
                store.upload(blob_name, path, _content_type(path.name), meta)
                uploaded += 1
            except Exception as exc:  # noqa: BLE001
                errors += 1
                logger.warning("cloud media upload failed for %s: %s", blob_name, exc)
        try:
            blobs = store.list(prefix + "/")
        except Exception as exc:  # noqa: BLE001
            logger.warning("cloud media list-after-upload failed for %s: %s", prefix, exc)
            voice_n, project_n, file_n = 0, 0, uploaded + copied
            return _result(ok=errors == 0, uploaded=uploaded, unchanged=unchanged, copied=copied,
                           voiceovers=voice_n, projects=project_n, files=file_n, errors=errors + 1)
        blobs = [b for b in blobs if int(b.get("size") or 0) > 0
                 or not str(b.get("name") or "").startswith((prefix + "/voiceover/", prefix + "/explainer/"))]
        fields = _media_fields(prefix, blobs)
        manifest, corrupt = _read_manifest(store, manifest_name)
        changed = manifest is None and (fields["voiceovers"] or fields["explainers"])
        if isinstance(manifest, dict):
            changed = any(manifest.get(key) != fields.get(key)
                          for key in ("voiceovers", "voiceover", "explainers", "explainer"))
        if not corrupt and changed:
            if manifest is None:
                manifest = {
                    "script_id": safe_blob_id(script_id),
                    "version_id": safe_blob_id(version_id),
                }
                if (script_title or "").strip():
                    manifest["script_title"] = script_title.strip()
            manifest.update(fields)
            try:
                store.write_bytes(manifest_name, json.dumps(manifest).encode("utf-8"), "application/json")
            except Exception as exc:  # noqa: BLE001
                errors += 1
                logger.warning("cloud media manifest update failed for %s: %s", manifest_name, exc)
        voice_n, project_n, file_n = _count(blobs, prefix)
        if uploaded or copied:
            logger.info("cloud media saved %s file(s) under %s (%s sent, %s copied from an earlier "
                        "version; %s voiceover mp3, %s explainer project(s))",
                        uploaded + copied, prefix, uploaded, copied, voice_n, project_n)
        return _result(ok=errors == 0, uploaded=uploaded, unchanged=unchanged, copied=copied,
                       voiceovers=voice_n, projects=project_n, files=file_n, errors=errors)
    except Exception as exc:  # noqa: BLE001
        logger.warning("cloud media save failed: %s", exc)
        return _result(ok=False, errors=1)


def _newest_per_file(everything: list[dict], root: str, prefix: str) -> dict:
    """``rel -> blob``: of each file's copies across the script's versions, the newest.

    The opened version wins a tie. Empty blobs (folder markers) are left out."""
    best: dict[str, dict] = {}
    for blob in everything:
        name = str(blob.get("name") or "")
        _version, rel = _split_version(name, root)
        if not rel or not _media_rel(rel) or int(blob.get("size") or 0) <= 0:
            continue
        stamp = _remote_mtime(blob) or 0
        mine = name.startswith(prefix + "/")
        old = best.get(rel)
        if old is None or (stamp, mine) > (old["_stamp"], old["_mine"]):
            best[rel] = dict(blob, _stamp=stamp, _mine=mine)
    return best


def restore_script_media(store, script_id: str, version_id: str, run_dir: Path, *,
                         enabled: bool = True, script_title: str = "") -> dict:
    """Copy missing or older voiceover and explainer blobs back onto ``run_dir``.

    Reads every version of the script (the newest copy of each file), the
    opened version's manifest references (``voiceover`` / ``voiceovers``,
    ``explainer`` / ``explainers``), and unpacks a project archive.
    Loose files download a few at a time; the archive is unpacked after them.
    Never raises.
    """
    script_id, version_id = (script_id or "").strip(), (version_id or "").strip()
    if not enabled or store is None:
        return _result("unconfigured")
    if not script_id or not version_id or not safe_blob_id(script_id) or not safe_blob_id(version_id):
        return _result("no-script-id")
    run_dir = Path(run_dir)
    try:
        remember_cloud_ids(run_dir, script_id, version_id, script_title)
        prefix = version_prefix(script_id, version_id)
        root = script_prefix(script_id)
        manifest_name = f"{prefix}/artifacts.json"
        try:
            everything = store.list(root + "/")
        except Exception as exc:  # noqa: BLE001
            logger.warning("cloud media list failed for %s: %s", prefix, exc)
            return _result(ok=False, errors=1)
        best = _newest_per_file(everything, root, prefix)
        removed = read_removed(store, script_id)
        if removed:                               # deleted by the user (maybe on another computer)
            best = {rel: blob for rel, blob in best.items() if not is_removed(rel, removed)}
            for gone in removed:
                try:
                    set_aside(run_dir, gone)
                except OSError as exc:
                    logger.warning("could not set aside %s: %s", gone, exc)
        work: list[tuple[str, Optional[dict], list]] = [
            (str(blob["name"]), blob, _media_rel(rel)) for rel, blob in best.items()]
        known = {name for name, _blob, _parts in work}
        listed = _blobs_by_name(everything)
        manifest, _corrupt = _read_manifest(store, manifest_name)
        for name in referenced_blob_names(manifest if isinstance(manifest, dict) else None, prefix):
            rel = name[len(prefix) + 1:] if name.startswith(prefix + "/") else ""
            parts = _media_rel(rel)
            if name in known or not parts or rel in best or is_removed(rel, removed):
                continue
            blob = listed.get(name)
            if blob is not None and int(blob.get("size") or 0) <= 0:
                continue
            work.append((name, blob, parts))
            known.add(name)
        # Loose files first, archives last: a file stored on its own is the newer one.
        work.sort(key=lambda item: (item[2][-1] == ARCHIVE_NAME and item[2][0] == "explainer", item[0]))
        downloaded = unchanged = unpacked = errors = 0
        pending = []
        archives = []
        for name, blob, parts in work:
            dest = run_dir.joinpath(*parts)
            try:
                dest.resolve().relative_to(run_dir.resolve())
            except (OSError, ValueError):
                errors += 1
                continue
            if parts[0] == "explainer" and len(parts) == 3 and parts[2] == ARCHIVE_NAME:
                archives.append((name, blob, parts))
                continue
            size = int(blob.get("size") or 0) if blob else 0
            remote_m = _remote_mtime(blob) if blob else None
            if size and _skip_download(dest, size, remote_m):
                unchanged += 1
                continue
            pending.append((name, dest, remote_m))

        def _pull(item):
            pull_name, dest, remote_m = item
            with _DEST_PREP_LOCK:
                _make_room(run_dir, dest)
            store.download(pull_name, dest)
            if remote_m:
                try:
                    os.utime(dest, (remote_m, remote_m))
                except OSError as exc:
                    logger.warning("could not set mtime on %s: %s", dest, exc)

        if pending:
            workers = max(1, min(_DOWNLOAD_WORKERS, len(pending)))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(_pull, item): item[0] for item in pending}
                for fut in as_completed(futures):
                    name = futures[fut]
                    try:
                        fut.result()
                    except Exception as exc:  # noqa: BLE001
                        errors += 1
                        logger.warning("cloud media download failed for %s: %s", name, exc)
                    else:
                        downloaded += 1
        for name, blob, parts in archives:
            try:
                written, worked = _restore_archive(store, name, blob, run_dir, parts)
                unpacked += written
                if worked:
                    downloaded += 1
                else:
                    unchanged += 1
            except Exception as exc:  # noqa: BLE001
                errors += 1
                logger.warning("cloud media download failed for %s: %s", name, exc)
        copied = _mirror_voiceover_script(run_dir)
        if copied:
            logger.info("copied voiceover/full.txt onto %s voiceover(s) with no text file", copied)
        voice_n = sum(1 for rel in best if rel.startswith("voiceover/") and rel.lower().endswith(".mp3")
                      and "/" not in rel[len("voiceover/"):])
        project_n = len({rel.split("/")[1] for rel in best if rel.startswith("explainer/")})
        file_n = len(best)
        if downloaded or unpacked:
            logger.info("cloud media restored %s file(s) into %s (%s unpacked from a project archive; "
                        "%s voiceover mp3, %s explainer project(s))",
                        downloaded, run_dir, unpacked, voice_n, project_n)
        return _result(ok=errors == 0, downloaded=downloaded, unchanged=unchanged, unpacked=unpacked,
                       voiceovers=voice_n, projects=project_n, files=file_n or downloaded,
                       errors=errors)
    except Exception as exc:  # noqa: BLE001
        logger.warning("cloud media restore failed: %s", exc)
        return _result(ok=False, errors=1)
