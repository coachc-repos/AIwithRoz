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

Temporary render folders (``xv-render-*``), ``*.part`` / ``*.tmp`` files,
and archive snapshots (``*.tgz`` and ``*.tar.gz``, including
``explainer_project.tgz``) are not uploaded or downloaded.

Azure Data Lake directory markers are 0-byte blobs that do not end in ``/``
(``versions``, ``articles``, ``toons``, ``renders``). Those are not
downloaded. If an older sync left one on disk as a regular file, the next
download of a file inside that folder removes the file and creates the
directory.

Downloads of the files that are actually needed run a few at a time. A file
already on disk with the same size, and not older than the blob, is left in
place. Blob errors are retried a few times and then reported; they never
raise to the caller.

The weekly pipeline stores narration once as ``voiceover/full.txt``. After
a restore, each MP3 that has no ``<stem>.txt`` gets a copy, so ElevenLabs
Fix a section can time the words.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

PROJECT_ID_RE = re.compile(r"^\d{8}_\d{6}_[0-9a-f]{4}$")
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
}


def safe_blob_id(value: str) -> str:
    """Same blob-id rules as the script manifest (empty stays empty)."""
    return _ID_SAFE.sub("_", (value or "").strip())


def version_prefix(script_id: str, version_id: str) -> str:
    return f"{safe_blob_id(script_id)}/versions/{safe_blob_id(version_id)}"


def cloud_ids_path(run_dir: Path) -> Path:
    return Path(run_dir) / ".scriptcraft-cloud.json"


def read_cloud_ids(run_dir: Path) -> tuple[str, str]:
    """(script_id, version_id) remembered for this output folder, or ('', '')."""
    try:
        data = json.loads(cloud_ids_path(run_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return "", ""
    if not isinstance(data, dict):
        return "", ""
    return str(data.get("script_id") or "").strip(), str(data.get("version_id") or "").strip()


def remember_cloud_ids(run_dir: Path, script_id: str, version_id: str) -> None:
    script_id, version_id = (script_id or "").strip(), (version_id or "").strip()
    if not script_id or not version_id:
        return
    try:
        path = cloud_ids_path(run_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(
            {"script_id": script_id, "version_id": version_id}), encoding="utf-8")
    except OSError as exc:
        logger.warning("could not remember cloud ids: %s", exc)


def _is_transient_dir(name: str) -> bool:
    return (not name or name in {".", "..", "__pycache__"}
            or name.startswith("xv-render-") or name.startswith("."))


def _is_archive_name(name: str) -> bool:
    """Project snapshots. ``explainer_project.tgz`` is never extracted."""
    lower = (name or "").lower()
    return lower.endswith(".tgz") or lower.endswith(".tar.gz")


def _is_transient_file(name: str) -> bool:
    lower = (name or "").lower()
    return (not lower or lower.startswith(".")
            or lower.endswith((".tmp", ".part", ".partial"))
            or _is_archive_name(lower)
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


def _ancestor_names(blobs: list[dict]) -> set[str]:
    """Every parent path of a listed blob.

    A hierarchical-namespace directory marker is its own blob, usually with
    no trailing slash (``.../explainer/<id>/versions``). It is a parent of
    the real files underneath it.
    """
    ancestors: set[str] = set()
    for blob in blobs:
        name = str(blob.get("name") or "").strip().rstrip("/")
        while "/" in name:
            name = name.rsplit("/", 1)[0]
            if name:
                ancestors.add(name)
    return ancestors


def _blob_size(blob: Optional[dict]) -> int:
    if not blob:
        return 0
    try:
        return int(blob.get("size") or 0)
    except (TypeError, ValueError):
        return 0


def _is_directory_marker(name: str, blob: Optional[dict], ancestors: set[str]) -> bool:
    """True for an ADLS directory placeholder, not a file we should write.

    Markers show up as 0-byte blobs named like a folder (``versions``,
    ``articles``, ``toons``, ``renders``) and as any blob that is a parent
    of another blob. Writing one as a regular file makes the nested
    download fail.
    """
    bare = (name or "").strip().rstrip("/")
    if not bare or (name or "").endswith("/"):
        return True
    if bare in ancestors or name in ancestors:
        return True
    meta = (blob or {}).get("metadata") or {}
    if str(meta.get("hdi_isfolder") or meta.get("is_directory") or "").lower() in {"true", "1", "yes"}:
        return True
    # A 0-byte blob with no file extension is a folder placeholder even
    # when this listing did not include the files inside it.
    if blob is not None and _blob_size(blob) == 0 and not Path(bare).suffix:
        return True
    return False


def _skip_restore_blob(name: str, blob: Optional[dict], ancestors: set[str]) -> bool:
    leaf = (name or "").rstrip("/").rsplit("/", 1)[-1]
    if _is_transient_file(leaf) or _is_archive_name(name):
        return True
    return _is_directory_marker(name, blob, ancestors)


def _remove_blocking_files(dest: Path) -> None:
    """Remove regular files that occupy a parent of ``dest``.

    An older sync saved a directory marker as a 0-byte file named
    ``versions``. ``versions/v001.html`` cannot be written until that file
    is gone and ``versions`` is a directory. The next open heals it.
    """
    blocked = []
    cursor = dest.parent
    for _ in range(64):
        if cursor.is_symlink() and cursor.is_dir():
            break
        if cursor.is_symlink() or cursor.is_file():
            blocked.append(cursor)
        elif cursor.exists():
            break
        parent = cursor.parent
        if parent == cursor:
            break
        cursor = parent
    for path in blocked:
        try:
            if path.is_symlink() or (path.exists() and not path.is_dir()):
                path.unlink()
                logger.info("removed a file that was blocking a media folder: %s", path)
        except OSError as exc:
            logger.warning("could not remove blocking file %s: %s", path, exc)


def _mirror_voiceover_script(run_dir: Path) -> int:
    """Copy ``voiceover/full.txt`` onto MP3s that have no ``<stem>.txt``.

    The weekly pipeline uploads one narration file for the folder. Fix a
    section looks beside each MP3. Existing per-file text is left alone.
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


def local_media_files(run_dir: Path) -> list[tuple[Path, str]]:
    """``(local path, path under the version prefix)`` for files worth keeping."""
    run_dir = Path(run_dir)
    found: list[tuple[Path, str]] = []
    voice = run_dir / "voiceover"
    for path in _walk_files(voice):
        rel = path.relative_to(voice).as_posix()
        blob_rel = f"voiceover/{rel}"
        if _rel_parts(blob_rel):
            found.append((path, blob_rel))
    explainer = run_dir / "explainer"
    if explainer.is_dir():
        for project in sorted(explainer.iterdir(), key=lambda p: p.name):
            if not project.is_dir() or not PROJECT_ID_RE.match(project.name):
                continue
            for path in _walk_files(project):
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
    ancestors = _ancestor_names(blobs)
    voiceovers = []
    projects: dict[str, dict] = {}
    for blob in blobs:
        name = str(blob.get("name") or "")
        if _skip_restore_blob(name, blob, ancestors):
            continue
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

    def __init__(self, container_client):
        self._cc = container_client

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
            # A leftover 0-byte ``versions`` file (or any parent that is a
            # file) makes mkdir raise FileExistsError and open() raise
            # NotADirectoryError. Remove it before creating the folder.
            with _DEST_PREP_LOCK:
                _remove_blocking_files(dest)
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
    ancestors = _ancestor_names(blobs)
    by_name = _blobs_by_name(blobs)
    for blob in blobs:
        name = str(blob.get("name") or "")
        if not (name.startswith(voice_root) or name.startswith(explainer_root)):
            continue
        if _skip_restore_blob(name, blob, ancestors):
            continue
        rel = name[len(prefix) + 1:]
        parts = _rel_parts(rel)
        if not parts:
            continue
        if parts[0] == "explainer" and (len(parts) < 3 or not PROJECT_ID_RE.match(parts[1])):
            continue
        names.append(name)
    known = set(names)
    for name in referenced_blob_names(manifest, prefix):
        if name in known or _skip_restore_blob(name, by_name.get(name), ancestors):
            continue
        names.append(name)
        known.add(name)
    return names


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
        remember_cloud_ids(run_dir, script_id, version_id)
        prefix = version_prefix(script_id, version_id)
        manifest_name = f"{prefix}/artifacts.json"
        try:
            blobs = store.list(prefix + "/")
        except Exception as exc:  # noqa: BLE001
            logger.warning("cloud media list failed for %s: %s", prefix, exc)
            return _result(ok=False, errors=1)
        remote = _blobs_by_name(blobs)
        uploaded = unchanged = errors = 0
        for path, rel in local_media_files(run_dir):
            blob_name = f"{prefix}/{rel}"
            try:
                if _skip_upload(path, remote.get(blob_name)):
                    unchanged += 1
                    continue
                st = path.stat()
                store.upload(blob_name, path, _content_type(path.name), {
                    "src_mtime": str(int(st.st_mtime)),
                    "src_size": str(st.st_size),
                })
                uploaded += 1
            except Exception as exc:  # noqa: BLE001
                errors += 1
                logger.warning("cloud media upload failed for %s: %s", blob_name, exc)
        try:
            blobs = store.list(prefix + "/")
        except Exception as exc:  # noqa: BLE001
            logger.warning("cloud media list-after-upload failed for %s: %s", prefix, exc)
            voice_n, project_n, file_n = 0, 0, uploaded
            return _result(ok=errors == 0, uploaded=uploaded, unchanged=unchanged,
                           voiceovers=voice_n, projects=project_n, files=file_n, errors=errors + 1)
        remote = _blobs_by_name(blobs)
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
        if uploaded:
            logger.info("cloud media saved %s file(s) under %s (%s voiceover mp3, %s explainer project(s))",
                        uploaded, prefix, voice_n, project_n)
        return _result(ok=errors == 0, uploaded=uploaded, unchanged=unchanged,
                       voiceovers=voice_n, projects=project_n, files=file_n, errors=errors)
    except Exception as exc:  # noqa: BLE001
        logger.warning("cloud media save failed: %s", exc)
        return _result(ok=False, errors=1)


def restore_script_media(store, script_id: str, version_id: str, run_dir: Path, *,
                         enabled: bool = True) -> dict:
    """Copy missing or older voiceover and explainer blobs back onto ``run_dir``.

    Recognizes blobs under the version's ``voiceover/`` and
    ``explainer/<project_id>/`` prefixes and the manifest references
    (``voiceover`` / ``voiceovers``, ``explainer`` / ``explainers``).
    Directory markers and archive snapshots are skipped. Needed files
    download a few at a time. Never raises.
    """
    script_id, version_id = (script_id or "").strip(), (version_id or "").strip()
    if not enabled or store is None:
        return _result("unconfigured")
    if not script_id or not version_id or not safe_blob_id(script_id) or not safe_blob_id(version_id):
        return _result("no-script-id")
    run_dir = Path(run_dir)
    try:
        remember_cloud_ids(run_dir, script_id, version_id)
        prefix = version_prefix(script_id, version_id)
        manifest_name = f"{prefix}/artifacts.json"
        try:
            blobs = store.list(prefix + "/")
        except Exception as exc:  # noqa: BLE001
            logger.warning("cloud media list failed for %s: %s", prefix, exc)
            return _result(ok=False, errors=1)
        remote = _blobs_by_name(blobs)
        ancestors = _ancestor_names(blobs)
        manifest, _corrupt = _read_manifest(store, manifest_name)
        names = _media_names(prefix, blobs, manifest if isinstance(manifest, dict) else None)
        downloaded = unchanged = errors = 0
        pending = []
        for name in names:
            rel = name[len(prefix) + 1:] if name.startswith(prefix + "/") else ""
            parts = _rel_parts(rel)
            if not parts or _skip_restore_blob(name, remote.get(name), ancestors):
                continue
            dest = run_dir.joinpath(*parts)
            try:
                dest.resolve().relative_to(run_dir.resolve())
            except (OSError, ValueError):
                errors += 1
                continue
            blob = remote.get(name)
            size = _blob_size(blob) if blob else 0
            remote_m = _remote_mtime(blob) if blob else None
            # Same size and not older than the blob: keep the local file.
            # A directory marker is already excluded, so this never treats
            # the leftover 0-byte ``versions`` file as the slides.
            if size and _skip_download(dest, size, remote_m):
                unchanged += 1
                continue
            pending.append((name, dest, remote_m))

        def _pull(item):
            name, dest, remote_m = item
            store.download(name, dest)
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
        copied = _mirror_voiceover_script(run_dir)
        if copied:
            logger.info("copied voiceover/full.txt onto %s voiceover(s) with no text file", copied)
        voice_n, project_n, file_n = _count(list(remote.values()), prefix)
        # Citations that were not in the first list still count once they land.
        if downloaded:
            voice_n = sum(1 for p in (run_dir / "voiceover").glob("*.mp3")
                          if p.is_file()) if (run_dir / "voiceover").is_dir() else voice_n
            projects = [p for p in (run_dir / "explainer").iterdir()
                        if p.is_dir() and PROJECT_ID_RE.match(p.name) and (p / "project.json").is_file()
                        ] if (run_dir / "explainer").is_dir() else []
            project_n = max(project_n, len(projects))
            logger.info("cloud media restored %s file(s) into %s (%s voiceover mp3, %s explainer project(s))",
                        downloaded, run_dir, voice_n, project_n)
        return _result(ok=errors == 0, downloaded=downloaded, unchanged=unchanged,
                       voiceovers=voice_n, projects=project_n, files=file_n or downloaded,
                       errors=errors)
    except Exception as exc:  # noqa: BLE001
        logger.warning("cloud media restore failed: %s", exc)
        return _result(ok=False, errors=1)
