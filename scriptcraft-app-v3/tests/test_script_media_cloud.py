"""Voiceovers and explainer projects survive a container restart.

They are stored in Azure Blob next to artifacts.json and copied back onto
disk when a cloud script is opened. No network: the blob container is a fake.

    python3 scriptcraft-app-v3/tests/test_script_media_cloud.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="script-media-cloud-"))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""          # off until the web-app checks
os.environ["FINISHED_VIDEOS_BLOB_ACCOUNT"] = "linetest"
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"] = str(_TMP / "idea_generator.json")
os.environ["SCRIPT_MEDIA_UPLOAD_DELAY"] = "0"
(_TMP / "out").mkdir()
(_TMP / "settings.json").write_text(json.dumps({"output_dir": str(_TMP / "out")}), encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scriptcraft-app-v3"))
import script_media_cloud as media  # noqa: E402

SID = "ld-cloudmedia1"
VID = "v-cloudmedia1"
PID = "20261219_153045_ab12"
TITLE = "Cloud Media Episode"


class ResourceNotFoundError(Exception):
    pass


class FakeContainer:
    """The bits of a blob container client the sync uses."""

    def __init__(self):
        self.blobs: dict[str, dict] = {}
        self.uploads = 0
        self.copies = 0
        self.downloads = 0
        self.fail_uploads = 0
        self.fail_lists = 0
        self.download_delay = 0.0
        self.max_in_flight = 0
        self.downloaded_names: list[str] = []
        self._in_flight = 0
        self._lock = threading.Lock()

    def upload_blob(self, name=None, data=None, overwrite=True, content_settings=None,
                    metadata=None, **kwargs):
        if self.fail_uploads:
            self.fail_uploads -= 1
            raise RuntimeError("transient blob outage")
        if hasattr(data, "read"):
            data = data.read()
        if isinstance(data, str):
            data = data.encode("utf-8")
        data = bytes(data)
        self.uploads += 1
        self.blobs[name] = {"data": data, "metadata": dict(metadata or {}), "size": len(data)}

    def delete_blob(self, name, **kwargs):
        if name not in self.blobs:
            raise ResourceNotFoundError(name)
        del self.blobs[name]

    def get_blob_client(self, name):
        box = self

        class Blob:
            def upload_blob_from_url(self, source_url, overwrite=True, metadata=None, **kwargs):
                src = source_url.split("https://example.test/", 1)[1]
                rec = box.blobs[src]
                box.copies += 1
                box.blobs[name] = {"data": rec["data"], "metadata": dict(metadata or {}), "size": rec["size"]}
        return Blob()

    def download_blob(self, name):
        with self._lock:
            self.downloads += 1
            self._in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self._in_flight)
            self.downloaded_names.append(name)
            rec = self.blobs.get(name)
            delay = self.download_delay
        try:
            if delay:
                time.sleep(delay)
            if rec is None:
                raise ResourceNotFoundError(name)
            data = rec["data"]

            class Downloader:
                def readall(self):
                    return data

                def chunks(self):
                    yield data
            return Downloader()
        finally:
            with self._lock:
                self._in_flight -= 1

    def list_blobs(self, name_starts_with=None, include=None):
        if self.fail_lists:
            self.fail_lists -= 1
            raise RuntimeError("transient list outage")
        for name, rec in list(self.blobs.items()):
            if name_starts_with and not name.startswith(name_starts_with):
                continue
            yield type("B", (), {
                "name": name,
                "size": rec["size"],
                "metadata": rec["metadata"],
                "last_modified": None,
            })()


def _run(name: str) -> Path:
    folder = _TMP / name
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir()
    return folder


def _seed_local(run: Path) -> None:
    voice = run / "voiceover"
    voice.mkdir(exist_ok=True)
    (voice / "Episode_elevenlabs_Roz_20261219_120000.mp3").write_bytes(b"ID3voiceover-bytes")
    (voice / "Episode_elevenlabs_Roz_20261219_120000.txt").write_text("Host: hello there.", encoding="utf-8")
    (voice / "Episode_elevenlabs_Roz_20261219_120000.voice.json").write_text(
        json.dumps({"voice_id": "voice123"}), encoding="utf-8")
    fixes = voice / "fixes" / "Episode_elevenlabs_Roz_20261219_120000"
    fixes.mkdir(parents=True, exist_ok=True)
    (fixes / "history.json").write_text("[]", encoding="utf-8")
    project = run / "explainer" / PID
    (project / "versions").mkdir(parents=True, exist_ok=True)
    (project / "articles").mkdir(exist_ok=True)
    (project / "toons").mkdir(exist_ok=True)
    (project / "renders").mkdir(exist_ok=True)
    chunk = project / "xv-render-abc123"
    chunk.mkdir(exist_ok=True)
    (chunk / "chunk_00.mp4").write_bytes(b"temp-chunk-not-for-cloud")
    (project / "project.json").write_text(json.dumps({
        "title": TITLE, "voiceover": "Episode_elevenlabs_Roz_20261219_120000.mp3", "current": 1,
    }), encoding="utf-8")
    (project / "versions" / "v001.html").write_text("<section>slide</section>", encoding="utf-8")
    (project / "narration.m4a").write_bytes(b"narration-audio")
    (project / "articles" / "x-card.png").write_bytes(b"\x89PNG-proof-card")
    (project / "toons" / "shot.jpg").write_bytes(b"\xff\xd8ink-cartoon")
    (project / "renders" / "final.mp4").write_bytes(b"finished-render-mp4")
    (project / "project.json.tmp").write_text("partial", encoding="utf-8")


def _wipe_media(run: Path) -> None:
    for name in ("voiceover", "explainer"):
        folder = run / name
        if folder.exists():
            shutil.rmtree(folder)


def check_module() -> None:
    run = _run("mod")
    _seed_local(run)
    store = media.ContainerBlobStore(FakeContainer())
    cc = store._cc

    skipped = media.persist_script_media(store, "", VID, run, enabled=True, script_title=TITLE)
    assert skipped["skipped"] == "no-script-id" and cc.uploads == 0, skipped
    print("ok    no Script-ID: nothing is uploaded")

    skipped = media.persist_script_media(store, SID, VID, run, enabled=False, script_title=TITLE)
    assert skipped["skipped"] == "unconfigured" and cc.uploads == 0, skipped
    print("ok    storage off: nothing is uploaded")

    first = media.persist_script_media(store, SID, VID, run, enabled=True, script_title=TITLE)
    assert first["ok"] and first["uploaded"] >= 8 and first["errors"] == 0, first
    prefix = media.version_prefix(SID, VID)
    names = set(cc.blobs)
    mp3 = f"{prefix}/voiceover/Episode_elevenlabs_Roz_20261219_120000.mp3"
    assert mp3 in names, names
    assert f"{prefix}/voiceover/fixes/Episode_elevenlabs_Roz_20261219_120000/history.json" in names
    assert f"{prefix}/explainer/{PID}/project.json" in names
    assert f"{prefix}/explainer/{PID}/versions/v001.html" in names
    assert f"{prefix}/explainer/{PID}/narration.m4a" in names
    assert f"{prefix}/explainer/{PID}/articles/x-card.png" in names
    assert f"{prefix}/explainer/{PID}/toons/shot.jpg" in names
    assert f"{prefix}/explainer/{PID}/renders/final.mp4" in names
    assert not any("xv-render-" in name or name.endswith(".tmp") for name in names), names
    manifest = json.loads(cc.blobs[f"{prefix}/artifacts.json"]["data"])
    assert manifest["script_title"] == TITLE
    assert manifest["voiceovers"] and manifest["voiceover"]
    assert manifest["explainers"] and manifest["explainer"]
    assert manifest["explainers"][0]["id"] == PID
    print("ok    generating a voiceover and an explainer uploads both, and skips render chunks")

    uploads_after = cc.uploads
    again = media.persist_script_media(store, SID, VID, run, enabled=True, script_title=TITLE)
    assert again["uploaded"] == 0 and again["unchanged"] >= first["uploaded"], again
    assert cc.uploads == uploads_after, (cc.uploads, uploads_after)
    print("ok    a second save does not upload files that are already current")

    cc.fail_uploads = 1
    (run / "voiceover" / "Episode_elevenlabs_Roz_20261219_120000.mp3").write_bytes(b"ID3voiceover-bytes-v2")
    retried = media.persist_script_media(store, SID, VID, run, enabled=True, script_title=TITLE)
    assert retried["ok"] and retried["uploaded"] == 1 and retried["errors"] == 0, retried
    assert cc.blobs[mp3]["data"] == b"ID3voiceover-bytes-v2"
    print("ok    one transient blob error is retried and the voiceover still lands")

    cc.fail_uploads = 5
    (run / "voiceover" / "Episode_elevenlabs_Roz_20261219_120000.txt").write_text("changed", encoding="utf-8")
    failed = media.persist_script_media(store, SID, VID, run, enabled=True, script_title=TITLE)
    assert failed["errors"] >= 1 and "ok" in failed
    cc.fail_uploads = 0
    print("ok    a blob outage is reported and does not raise")

    _wipe_media(run)
    assert not (run / "voiceover").exists() and not (run / "explainer").exists()
    restored = media.restore_script_media(store, SID, VID, run, enabled=True)
    assert restored["ok"] and restored["downloaded"] >= 8, restored
    assert (run / "voiceover" / "Episode_elevenlabs_Roz_20261219_120000.mp3").read_bytes() == b"ID3voiceover-bytes-v2"
    assert (run / "explainer" / PID / "project.json").is_file()
    assert (run / "explainer" / PID / "articles" / "x-card.png").read_bytes().startswith(b"\x89PNG")
    assert (run / "explainer" / PID / "toons" / "shot.jpg").read_bytes().startswith(b"\xff\xd8")
    assert (run / "explainer" / PID / "renders" / "final.mp4").read_bytes() == b"finished-render-mp4"
    assert not (run / "explainer" / PID / "xv-render-abc123").exists()
    held = (run / "explainer" / PID / "narration.m4a").read_bytes()
    second = media.restore_script_media(store, SID, VID, run, enabled=True)
    assert second["downloaded"] == 0 and second["unchanged"] >= 8, second
    assert (run / "explainer" / PID / "narration.m4a").read_bytes() == held
    print("ok    wiping the disk and loading the script brings the files back, once")

    # A weekly pipeline upload: blobs under the layout, manifest keys in either spelling.
    ext = FakeContainer()
    ext_store = media.ContainerBlobStore(ext)
    ext_vid = "v-external01"
    ext_prefix = media.version_prefix(SID, ext_vid)
    ext_pid = "20261201_090000_c0de"
    ext.upload_blob(f"{ext_prefix}/voiceover/pipeline_voice.mp3", b"external-mp3")
    ext.upload_blob(f"{ext_prefix}/voiceover/pipeline_voice.txt", b"Host: from the pipeline.")
    ext.upload_blob(f"{ext_prefix}/explainer/{ext_pid}/project.json",
                    json.dumps({"title": "External", "current": 1}).encode())
    ext.upload_blob(f"{ext_prefix}/explainer/{ext_pid}/versions/v001.html", b"<section>ext</section>")
    ext.upload_blob(f"{ext_prefix}/explainer/{ext_pid}/articles/x-card.png", b"PNG-ext")
    ext.upload_blob(f"{ext_prefix}/explainer/{ext_pid}/toons/ink.jpg", b"JPG-ext")
    ext.upload_blob(f"{ext_prefix}/explainer/{ext_pid}/xv-render-zz/chunk.mp4", b"nope")
    ext.upload_blob(f"{ext_prefix}/artifacts.json", json.dumps({
        "script_id": SID,
        "version_id": ext_vid,
        "script_title": "External",
        "enhanced_script": "Script-ID: ld-cloudmedia1\n\n# External\n\nHost: from the pipeline.",
        "voiceover": ["pipeline_voice.mp3"],
        "explainers": [{"id": ext_pid}],
    }).encode())
    cited = media.referenced_blob_names(
        json.loads(ext.blobs[f"{ext_prefix}/artifacts.json"]["data"]), ext_prefix)
    assert f"{ext_prefix}/voiceover/pipeline_voice.mp3" in cited, cited
    # The other spellings are read the same way.
    other = media.referenced_blob_names({
        "voiceovers": [{"name": "pipeline_voice.mp3", "blob_name": f"{ext_prefix}/voiceover/pipeline_voice.mp3"}],
        "explainer": {"id": ext_pid, "prefix": f"explainer/{ext_pid}/"},
    }, ext_prefix)
    assert f"{ext_prefix}/voiceover/pipeline_voice.mp3" in other, other
    ext_run = _run("ext")
    got = media.restore_script_media(ext_store, SID, ext_vid, ext_run, enabled=True)
    assert got["downloaded"] >= 5 and got["errors"] == 0, got
    assert (ext_run / "voiceover" / "pipeline_voice.mp3").read_bytes() == b"external-mp3"
    assert json.loads((ext_run / "explainer" / ext_pid / "project.json").read_text())["title"] == "External"
    assert (ext_run / "explainer" / ext_pid / "toons" / "ink.jpg").read_bytes() == b"JPG-ext"
    assert not (ext_run / "explainer" / ext_pid / "xv-render-zz").exists()
    # The script body in the manifest is left as the pipeline wrote it.
    kept = json.loads(ext.blobs[f"{ext_prefix}/artifacts.json"]["data"])
    assert "from the pipeline" in kept["enhanced_script"]
    print("ok    externally uploaded voiceover/ and explainer/<id>/ blobs are recognized")

    off = media.restore_script_media(ext_store, SID, ext_vid, _run("off"), enabled=False)
    assert off["skipped"] == "unconfigured" and off["downloaded"] == 0, off
    print("ok    restore with storage off does nothing")


def check_web_app() -> None:
    os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = "script-artifacts"
    os.environ["FINISHED_VIDEOS_BLOB_ACCOUNT"] = "linetest"
    import web_gui  # noqa: PLC0415

    web_gui.SCRIPT_ARTIFACTS_BLOB_CONTAINER = "script-artifacts"
    web_gui.FINISHED_VIDEOS_BLOB_ACCOUNT = "linetest"
    fake = FakeContainer()
    web_gui._artifacts_container = lambda: fake
    web_gui._artifacts_sas_url = lambda name: "https://example.test/" + name
    web_gui._finished_videos_blob_service = lambda: (_ for _ in ()).throw(
        AssertionError("real blob service"))

    run = Path(os.environ["SCRIPTCRAFT_SETTINGS_FILE"])
    # output_dir is the run folder itself when it is not the Final root.
    out = _TMP / "out"
    _wipe_media(out)
    _seed_local(out)

    summary = web_gui._persist_script_media(TITLE, SID, VID)
    assert summary["uploaded"] >= 8 and summary["errors"] == 0, summary
    prefix = media.version_prefix(SID, VID)
    assert f"{prefix}/voiceover/Episode_elevenlabs_Roz_20261219_120000.mp3" in fake.blobs
    assert not any("xv-render-" in name for name in fake.blobs)
    print("ok    the app's save helper uploads the voiceover and the explainer")

    # A project save (create / update / render records) is the same upload.
    project_dir = out / "explainer" / PID
    project = web_gui._xv.Project(project_dir)
    project.data["script_id"] = SID
    project.data["script_version"] = VID
    project.data["renders"] = [{"kind": "final", "files": [{"path": "renders/final.mp4"}]}]
    project.save()  # project.json changed; the render bytes are already in the cloud
    assert fake.blobs[f"{prefix}/explainer/{PID}/renders/final.mp4"]["data"] == b"finished-render-mp4"
    (project_dir / "renders" / "final.mp4").write_bytes(b"finished-render-mp4-v2")
    project.save()
    saved = fake.blobs[f"{prefix}/explainer/{PID}/renders/final.mp4"]["data"]
    assert saved == b"finished-render-mp4-v2", saved
    print("ok    saving an explainer project uploads the finished render")

    _wipe_media(out)
    client = web_gui.app.test_client()
    loaded = client.get(f"/api/script-artifacts/version?script_id={SID}&version_id={VID}")
    body = loaded.get_json()
    # No script manifest was the only artifacts.json (media-only). found is true.
    assert body["success"] and body["found"], body
    files = client.get("/api/elevenlabs/fix/files?title=" + TITLE.replace(" ", "%20")
                       + f"&script_id={SID}&version_id={VID}")
    names = [item["name"] for item in files.get_json()["files"]]
    assert any(name.endswith(".mp3") for name in names), names
    options = client.get(f"/api/explainer/options?title={TITLE.replace(' ', '%20')}"
                         f"&script_id={SID}&version_id={VID}")
    projects = options.get_json()["projects"]
    assert any(p["id"] == PID for p in projects), projects
    voiceovers = options.get_json()["voiceovers"]
    assert voiceovers and voiceovers[0]["name"].endswith(".mp3"), voiceovers
    print("ok    opening the cloud script, ElevenLabs, and Explainer dialogs restores the files")

    # Save to cloud copies whatever is on disk under the new version.
    _seed_local(out)
    script = f"# {TITLE}\n\nScript-ID: {SID}\nScript-Version: {VID}\n\nHost: Hello from the cloud save.\n"
    saved_script = client.post("/api/script/save-to-cloud", json={
        "script": script, "title": TITLE, "brief": "A short brief.",
        "new_copy": False, "script_id": SID,
    })
    payload = saved_script.get_json()
    assert payload["success"], payload
    new_vid = payload["version_id"]
    new_prefix = media.version_prefix(SID, new_vid)
    manifest = json.loads(fake.blobs[f"{new_prefix}/artifacts.json"]["data"])
    assert "Hello from the cloud save." in manifest["enhanced_script"]
    assert manifest["brief"] == "A short brief."
    assert manifest["voiceovers"] and manifest["explainers"]
    assert f"{new_prefix}/explainer/{PID}/articles/x-card.png" in fake.blobs
    assert f"{new_prefix}/voiceover/Episode_elevenlabs_Roz_20261219_120000.mp3" in fake.blobs
    print("ok    Save to Cloud stores the script and its voiceover and explainer project")

    web_gui.SCRIPT_ARTIFACTS_BLOB_CONTAINER = ""
    quiet = web_gui._persist_script_media(TITLE, SID, VID)
    assert quiet["skipped"] == "unconfigured"
    gone = web_gui._restore_script_media(TITLE, SID, VID)
    assert gone["skipped"] == "unconfigured"
    web_gui.SCRIPT_ARTIFACTS_BLOB_CONTAINER = "script-artifacts"
    print("ok    the app does nothing when cloud storage is not configured")


def check_copies_match() -> None:
    container = ROOT / "scriptcraft-app-v3-container"
    for rel in ("script_media_cloud.py", "web_gui.py", "explainer_video.py", "templates/index.html"):
        a = (ROOT / "scriptcraft-app-v3" / rel).read_bytes()
        b = (container / rel).read_bytes()
        assert a == b, rel
    docker = (container / "Dockerfile").read_text(encoding="utf-8")
    sync = (container / "sync-from-v3.sh").read_text(encoding="utf-8")
    assert "script_media_cloud.py" in docker and "script_media_cloud.py" in sync
    print("ok    v3 and the container image carry the same media sync")




def _tgz(members: dict, links: dict = None) -> bytes:
    """A .tgz of name -> (bytes, mtime), as the weekly pipeline packs a project."""
    import io
    import tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, (data, mtime) in members.items():
            if data is None:
                info = tarfile.TarInfo(name)
                info.type = tarfile.DIRTYPE
                info.mtime = mtime
                tar.addfile(info)
                continue
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = mtime
            tar.addfile(info, io.BytesIO(data))
        for name, target in (links or {}).items():
            info = tarfile.TarInfo(name)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            tar.addfile(info)
    return buf.getvalue()


def check_script_level() -> None:
    """The audio and video belong to the script: pipeline archive, every version, shared folder."""
    # --- The weekly pipeline's shape: loose files, empty folder markers, one archive.
    cc = FakeContainer()
    store = media.ContainerBlobStore(cc)
    vid = "v-pipeline01"
    prefix = media.version_prefix(SID, vid)
    pid = "20261219_121346_c809"
    base = f"{prefix}/explainer/{pid}"
    old, new = 1_797_700_000, 1_797_710_000
    cc.upload_blob(f"{base}/project.json", json.dumps({"title": TITLE, "current": 1}).encode(),
                   metadata={"src_mtime": str(new)})
    cc.upload_blob(f"{base}/narration.m4a", b"narration", metadata={"src_mtime": str(old)})
    for marker in ("renders", "pages", "versions", "undo"):
        cc.upload_blob(f"{base}/{marker}", b"")
    archive = _tgz({
        f"{pid}/": (None, old),
        f"{pid}/renders/": (None, old),
        f"{pid}/project.json": (json.dumps({"title": TITLE, "current": 0}).encode(), old),
        f"{pid}/narration.m4a": (b"narration", old),
        f"{pid}/renders/review_1080p.mp4": (b"the-rendered-video", old),
        f"{pid}/pages/render_v001.html": (b"<html>page</html>", old),
        f"{pid}/versions/v001.html": (b"<section>slide</section>", old),
        f"{pid}/xv-render-zz/chunk.mp4": (b"temp", old),
        f"{pid}/../../escaped.txt": (b"no", old),
        "/abs/escaped.txt": (b"no", old),
    }, links={f"{pid}/renders/link.mp4": "/etc/hosts"})
    cc.upload_blob(f"{base}/{media.ARCHIVE_NAME}", archive, metadata={"src_mtime": str(old)})
    cc.upload_blob(f"{prefix}/voiceover/Cloud_Media_Episode_elevenlabs_Roz_20261219_121330.mp3", b"pipeline-mp3",
                   metadata={"src_mtime": str(old)})

    run = _run("pipe")
    project = run / "explainer" / pid
    # What the first version of the restore left on disk: an empty FILE where each folder belongs.
    project.mkdir(parents=True)
    for marker in ("renders", "pages"):
        (project / marker).write_bytes(b"")
    got = media.restore_script_media(store, SID, vid, run, enabled=True)
    assert got["ok"] and got["errors"] == 0 and got["unpacked"] >= 3, got
    assert (project / "renders").is_dir() and (project / "pages").is_dir(), list(project.iterdir())
    assert (project / "renders" / "review_1080p.mp4").read_bytes() == b"the-rendered-video"
    assert (project / "pages" / "render_v001.html").is_file() and (project / "versions" / "v001.html").is_file()
    assert not (project / "undo").exists(), "an empty marker blob is not a file"
    assert json.loads((project / "project.json").read_text())["current"] == 1, "the loose, newer project.json wins"
    assert not (project / media.ARCHIVE_NAME).exists(), "the archive is not kept once unpacked"
    assert not (project / "xv-render-zz").exists() and not (project / "renders" / "link.mp4").exists()
    assert not (run / "escaped.txt").exists() and not (run.parent / "escaped.txt").exists()
    assert not Path("/abs/escaped.txt").exists()
    print("ok    the pipeline's project archive is unpacked: the rendered video and pages are on disk")

    downloads = cc.downloads
    again = media.restore_script_media(store, SID, vid, run, enabled=True)
    assert again["downloaded"] == 0 and again["unpacked"] == 0, again
    assert cc.downloads == downloads + 2, "only the manifest and the deleted-recordings record are read again"   # both missing
    print("ok    opening the script again downloads nothing (no marker files, no archive)")

    # An edit made here is newer than the archive: it stays when the archive comes again.
    (project / media.UNPACKED_MARK).unlink()
    (project / "versions" / "v001.html").write_bytes(b"<section>edited here</section>")
    media.restore_script_media(store, SID, vid, run, enabled=True)
    assert (project / "versions" / "v001.html").read_bytes() == b"<section>edited here</section>"
    print("ok    a file edited on this computer is not replaced by the archive's older copy")

    # The app never sends the archive or the markers back.
    sent = media.persist_script_media(store, SID, vid, run, enabled=True, script_title=TITLE)
    assert sent["errors"] == 0, sent
    assert cc.blobs[f"{base}/renders/review_1080p.mp4"]["data"] == b"the-rendered-video"
    manifest = json.loads(cc.blobs[f"{prefix}/artifacts.json"]["data"])
    assert manifest["explainers"][0]["id"] == pid

    # --- Every version of the script: a voiceover made before a Refine is still there after it.
    vid2 = "v-pipeline02"
    prefix2 = media.version_prefix(SID, vid2)
    cc.upload_blob(f"{prefix2}/artifacts.json", json.dumps({"script_id": SID, "version_id": vid2}).encode())
    fresh = _run("later")
    got = media.restore_script_media(store, SID, vid2, fresh, enabled=True)
    assert got["errors"] == 0 and got["voiceovers"] == 1 and got["projects"] == 1, got
    assert (fresh / "voiceover" / "Cloud_Media_Episode_elevenlabs_Roz_20261219_121330.mp3").read_bytes() == b"pipeline-mp3"
    assert (fresh / "explainer" / pid / "renders" / "review_1080p.mp4").read_bytes() == b"the-rendered-video"
    print("ok    a later version of the script gets the audio and video of the earlier one")

    # The newer copy wins, whichever version holds it.
    cc.upload_blob(f"{prefix2}/explainer/{pid}/project.json",
                   json.dumps({"title": TITLE, "current": 2}).encode(), metadata={"src_mtime": str(new + 500)})
    other = _run("newest")
    media.restore_script_media(store, SID, vid, other, enabled=True)
    assert json.loads((other / "explainer" / pid / "project.json").read_text())["current"] == 2
    print("ok    of two versions' copies of a file, the newest one is restored")

    # Saving under the new version copies the unchanged files inside the storage account.
    copier = media.ContainerBlobStore(cc, source_url=lambda name: "https://example.test/" + name)
    uploads = cc.uploads
    saved = media.persist_script_media(copier, SID, vid2, fresh, enabled=True, script_title=TITLE)
    assert saved["errors"] == 0 and saved["copied"] >= 3 and cc.copies == saved["copied"], saved
    assert cc.blobs[f"{prefix2}/explainer/{pid}/renders/review_1080p.mp4"]["data"] == b"the-rendered-video"
    assert cc.blobs[f"{prefix2}/voiceover/Cloud_Media_Episode_elevenlabs_Roz_20261219_121330.mp3"]["data"] == b"pipeline-mp3"
    big = [n for n in ("renders/review_1080p.mp4", "narration.m4a")
           if cc.blobs[f"{prefix2}/explainer/{pid}/{n}"]["metadata"].get("src_mtime")]
    assert len(big) == 2, "a copy keeps the file's time, so the next save skips it"
    once_more = media.persist_script_media(copier, SID, vid2, fresh, enabled=True, script_title=TITLE)
    assert once_more["copied"] == 0 and once_more["uploaded"] == 0, once_more
    print(f"ok    a new version takes {saved['copied']} unchanged files by a copy in the cloud, "
          f"{cc.uploads - uploads - 1} by upload")

    # --- One output folder shared by two scripts: each script's upload is its own.
    shared = _run("shared")
    voice = shared / "voiceover"
    voice.mkdir()
    (voice / "Cloud_Media_Episode_elevenlabs_Roz_20261219_120000.mp3").write_bytes(b"mine")
    (voice / "Cloud_Media_Episode_elevenlabs_Roz_20261219_120000.txt").write_text("mine", encoding="utf-8")
    (voice / "What_Is_AI_and_Should_Mom_Avoid_It_elevenlabs_Roz_20261217_181007.mp3").write_bytes(b"other")
    (voice / "What_Is_AI_and_Should_Mom_Avoid_It_elevenlabs_Roz_20261217_181007.txt").write_text("other", encoding="utf-8")
    (voice / "fixes" / "What_Is_AI_and_Should_Mom_Avoid_It_elevenlabs_Roz_20261217_181007").mkdir(parents=True)
    (voice / "fixes" / "What_Is_AI_and_Should_Mom_Avoid_It_elevenlabs_Roz_20261217_181007" / "history.json").write_text("[]")
    (voice / "words.json").write_text("{}", encoding="utf-8")
    mine, theirs = "20261219_100000_aaaa", "20261217_100000_bbbb"
    for folder, title in ((mine, TITLE), (theirs, "What Is AI, and Should Mom Avoid It?")):
        (shared / "explainer" / folder).mkdir(parents=True)
        (shared / "explainer" / folder / "project.json").write_text(json.dumps({"title": title}), encoding="utf-8")
    cc2 = FakeContainer()
    media.persist_script_media(media.ContainerBlobStore(cc2), SID, VID, shared, enabled=True, script_title=TITLE)
    names = "\n".join(cc2.blobs)
    assert "Cloud_Media_Episode_elevenlabs_Roz_20261219_120000.mp3" in names and mine in names, names
    assert "words.json" in names
    assert "What_Is_AI" not in names and theirs not in names, names
    print("ok    in a shared output folder, another script's voiceover and project are not uploaded with this one")
    assert media.voiceover_is_for("Elon_on_AI_This_Week_EU_Approves_Tesla_FSD_Wheel_Stays_elevenlabs_Roz_Professional_Voice_20261219_121330.mp3",
                                  "Elon on AI This Week: EU Approves Tesla FSD, Wheel Stays")
    assert media.voiceover_is_for("Elon_on_AI_This_Week_EU_Approves_Tesla_FSD,_Wheel_Stays_elevenlabs_Roz_20261219_131804.mp3",
                                  "Elon on AI This Week: EU Approves Tesla FSD, Wheel Stays")
    print("ok    the pipeline's and the app's file names both match the script's title")


def check_media_route() -> None:
    """/api/script-media: every voiceover and rendered video of the script, each playable."""
    import web_gui  # noqa: PLC0415
    fake = FakeContainer()
    web_gui._artifacts_container = lambda: fake
    out = _TMP / "out"
    _wipe_media(out)
    title = "Cloud Media Episode"
    pid, vid = "20261219_121346_c809", "v-route01"
    prefix = media.version_prefix(SID, vid)
    base = f"{prefix}/explainer/{pid}"
    stamp = 1_797_700_000
    project = {"title": title, "current": 1, "versions": [{"n": 1, "slides": 3}], "renders": [
        {"kind": "review", "version": 1, "created": stamp, "files": [
            {"kind": "review", "path": "renders/review_1080p.mp4", "seconds": 134.9, "size": 18}]},
        {"kind": "final", "version": 1, "created": stamp + 60, "files": [
            {"kind": "final", "path": "renders/gone_4k.mp4", "seconds": 134.9, "size": 5}]}]}
    fake.upload_blob(f"{base}/project.json", json.dumps(project).encode(), metadata={"src_mtime": str(stamp)})
    fake.upload_blob(f"{base}/renders", b"")
    fake.upload_blob(f"{base}/{media.ARCHIVE_NAME}", _tgz({
        f"{pid}/renders/review_1080p.mp4": (b"the-rendered-video", stamp),
        f"{pid}/project.json": (json.dumps(project).encode(), stamp - 10)}), metadata={"src_mtime": str(stamp)})
    fake.upload_blob(f"{prefix}/voiceover/Cloud_Media_Episode_elevenlabs_Roz_20261219_121330.mp3", b"ID3pipeline-mp3",
                     metadata={"src_mtime": str(stamp)})
    fake.upload_blob(f"{prefix}/artifacts.json", json.dumps({
        "script_id": SID, "version_id": vid, "script_title": title,
        "enhanced_script": f"# {title}\n\nScript-ID: {SID}\nScript-Version: {vid}\n\nHost: Hello.\n"}).encode())
    client = web_gui.app.test_client()
    q = f"title={title.replace(' ', '%20')}&script_id={SID}&version_id={vid}"

    body = client.get("/api/script-media?" + q).get_json()
    assert body["success"] and body["cloud"]["linked"] and not body["cloud"]["restoring"], body
    assert [v["name"] for v in body["voiceovers"]] == ["Cloud_Media_Episode_elevenlabs_Roz_20261219_121330.mp3"]
    assert [v["name"] for v in body["videos"]] == ["review_1080p.mp4"], body["videos"]   # the missing 4K file is not offered
    video = body["videos"][0]
    assert video["label"] == "1080p review" and video["playable"] and video["project"] == pid
    played = client.get(video["url"])
    assert played.status_code == 200 and played.data == b"the-rendered-video"
    heard = client.get(body["voiceovers"][0]["url"])
    assert heard.status_code == 200 and heard.data == b"ID3pipeline-mp3" and heard.mimetype == "audio/mpeg"
    saved = client.get(body["voiceovers"][0]["url"] + "&download=1")
    assert "attachment" in saved.headers.get("Content-Disposition", ""), saved.headers
    print("ok    after a restart, the script's voiceover and its rendered video are listed and play")

    # The Explainer dialog opens the same project: its render plays there too.
    options = client.get("/api/explainer/options?" + q).get_json()
    assert any(p["id"] == pid for p in options["projects"]), options["projects"]
    state = client.get(f"/api/explainer/{pid}/file?{q}&path=renders/review_1080p.mp4")
    assert state.status_code == 200

    # Files only this computer holds are sent up when the script's list is read.
    (out / "voiceover" / "Cloud_Media_Episode_elevenlabs_Roz_20261219_150000.mp3").write_bytes(b"ID3made-here")
    client.get("/api/script-media?" + q)
    assert fake.blobs[f"{prefix}/voiceover/Cloud_Media_Episode_elevenlabs_Roz_20261219_150000.mp3"]["data"] == b"ID3made-here"
    assert fake.blobs[f"{base}/renders/review_1080p.mp4"]["data"] == b"the-rendered-video"
    print("ok    a voiceover made on this computer is sent to the cloud when the script's list is read")

    # Another script in the same output folder: not this script's cloud ids, not its files.
    uploads = fake.uploads
    none = client.get("/api/script-media?title=No%20Such%20Script%20Here").get_json()
    assert none["success"] and not none["cloud"]["linked"], none
    assert none["voiceovers"] == [] and none["videos"] == [], none
    assert fake.uploads == uploads, "nothing of the first script is uploaded under the second"
    assert web_gui._ids_for_title(title) == (SID, vid) and web_gui._ids_for_title("No Such Script Here") == ("", "")
    print("ok    a second script in the same output folder gets none of the first script's audio, video or cloud ids")

    # Delete a recording (user, 2026-12-20: "I should also be able to delete a recording associated with a script"):
    # set aside here, deleted in the cloud under every version, and never sent up or brought back again.
    gone = "Cloud_Media_Episode_elevenlabs_Roz_20261219_150000.mp3"
    older = media.version_prefix(SID, "v-older01")
    fake.upload_blob(f"{older}/voiceover/{gone}", b"ID3made-here", metadata={"src_mtime": str(stamp)})
    fixes = out / "voiceover" / "fixes" / gone[:-4]
    fixes.mkdir(parents=True, exist_ok=True)
    (fixes / "history.json").write_text("[]")
    assert client.post("/api/script-media/delete", json={"title": title, "file": "../x.mp3"}).status_code == 404
    assert client.post("/api/script-media/delete", json={"title": "No Such Script Here", "file": gone}).status_code == 404
    done = client.post("/api/script-media/delete", json={"title": title, "file": gone, "script_id": SID, "version_id": vid}).get_json()
    assert done["success"] and done["removed"] == [gone] and done["cloud_files"] >= 2 and not done["note"], done
    assert not (out / "voiceover" / gone).exists() and not fixes.exists()
    assert (out / "removed" / "voiceover" / gone).read_bytes() == b"ID3made-here", "set aside, not destroyed"
    assert not any(n.endswith("/voiceover/" + gone) for n in fake.blobs), [n for n in fake.blobs if gone in n]
    assert f"voiceover/{gone}" in json.loads(fake.blobs[media.removed_blob(SID)]["data"])["removed"]
    left = client.get("/api/script-media?" + q).get_json()
    assert [v["name"] for v in left["voiceovers"]] == ["Cloud_Media_Episode_elevenlabs_Roz_20261219_121330.mp3"], left["voiceovers"]
    assert [v["name"] for v in left["videos"]] == ["review_1080p.mp4"], "the video stays"
    # another computer still holds the file: it is not sent back, and its copy is set aside
    (out / "voiceover" / gone).write_bytes(b"ID3made-here")
    again = client.get("/api/script-media?" + q).get_json()
    assert gone not in [v["name"] for v in again["voiceovers"]] and not (out / "voiceover" / gone).exists(), again["voiceovers"]
    assert not any(n.endswith("/voiceover/" + gone) for n in fake.blobs)
    # an old version's copy that comes back to the cloud is not brought down
    fake.upload_blob(f"{older}/voiceover/{gone}", b"ID3made-here", metadata={"src_mtime": str(stamp)})
    assert gone not in [v["name"] for v in client.get("/api/script-media?" + q).get_json()["voiceovers"]]
    print("ok    a recording is deleted here (set aside) and in the cloud, and does not come back")

    page = (ROOT / "scriptcraft-app-v3" / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ("/api/script-media?title=", 'id="elSaved"', "scriptMediaBox", "Audio and video made for this script", "async function scriptMediaDelete(btn)", "'/api/script-media/delete'",
                   "Saved voiceovers for this script"):
        assert needle in page, needle
    print("ok    the page lists them under the script and in the audio dialog")


def check_blocking_file_and_parallel() -> None:
    """A leftover folder-marker file is removed, and loose files download together."""
    cc = FakeContainer()
    store = media.ContainerBlobStore(cc)
    vid = "v-parallel1"
    prefix = media.version_prefix(SID, vid)
    pid = "20261219_121346_c809"
    base = f"{prefix}/explainer/{pid}"
    html = b"<section>slide</section>" * 21
    cc.upload_blob(f"{base}/versions", b"")
    cc.upload_blob(f"{base}/articles", b"")
    cc.upload_blob(f"{base}/toons", b"")
    cc.upload_blob(f"{base}/renders", b"")
    cc.upload_blob(f"{base}/versions/v001.html", html)
    cc.upload_blob(f"{base}/articles/x-card.png", b"PNG-card")
    cc.upload_blob(f"{base}/toons/shot.jpg", b"JPG-shot")
    cc.upload_blob(f"{base}/renders/final.mp4", b"MP4-render")
    cc.upload_blob(f"{base}/project.json", b'{"title":"Markers","current":1}')
    cc.upload_blob(f"{base}/explainer_extra.tgz", b"not-this-archive")
    cc.upload_blob(f"{base}/snap.tar.gz", b"not-this-either")
    run = _run("parallel")
    project = run / "explainer" / pid
    project.mkdir(parents=True)
    (project / "versions").write_bytes(b"")
    assert (project / "versions").is_file()
    cc.download_delay = 0.15
    cc.max_in_flight = 0
    got = media.restore_script_media(store, SID, vid, run, enabled=True)
    assert got["ok"] and got["errors"] == 0, got
    assert (project / "versions").is_dir()
    assert (project / "versions" / "v001.html").read_bytes() == html
    assert (project / "articles").is_dir() and (project / "articles" / "x-card.png").read_bytes() == b"PNG-card"
    assert (project / "toons" / "shot.jpg").read_bytes() == b"JPG-shot"
    assert (project / "renders" / "final.mp4").read_bytes() == b"MP4-render"
    assert not (project / "explainer_extra.tgz").exists()
    assert not (project / "snap.tar.gz").exists()
    assert not any(name.endswith(".tgz") or name.endswith(".tar.gz") for name in cc.downloaded_names), cc.downloaded_names
    assert cc.max_in_flight > 1, cc.max_in_flight
    assert cc.max_in_flight <= media._DOWNLOAD_WORKERS, cc.max_in_flight
    cc.download_delay = 0.0
    cc.downloaded_names.clear()
    again = media.restore_script_media(store, SID, vid, run, enabled=True)
    assert again["downloaded"] == 0 and again["errors"] == 0, again
    assert not any("/explainer/" in name or "/voiceover/" in name for name in cc.downloaded_names), cc.downloaded_names
    print("ok    a leftover versions file is replaced, and loose files download together")


def check_voiceover_full_text() -> None:
    """voiceover/full.txt becomes <stem>.txt for MP3s that have none."""
    cc = FakeContainer()
    store = media.ContainerBlobStore(cc)
    vid = "v-fulltxt01"
    prefix = media.version_prefix(SID, vid)
    narration = b"Host: the weekly narration."
    own = b"Host: this one already has its own script."
    cc.upload_blob(f"{prefix}/voiceover/Weekly_episode.mp3", b"ID3weekly")
    cc.upload_blob(f"{prefix}/voiceover/Second_episode.mp3", b"ID3second")
    cc.upload_blob(f"{prefix}/voiceover/Keep_episode.mp3", b"ID3keep")
    cc.upload_blob(f"{prefix}/voiceover/Keep_episode.txt", own)
    cc.upload_blob(f"{prefix}/voiceover/full.txt", narration)
    run = _run("fulltxt")
    got = media.restore_script_media(store, SID, vid, run, enabled=True)
    assert got["ok"] and got["errors"] == 0, got
    voice = run / "voiceover"
    assert (voice / "full.txt").read_bytes() == narration
    assert (voice / "Weekly_episode.txt").read_bytes() == narration
    assert (voice / "Second_episode.txt").read_bytes() == narration
    assert (voice / "Keep_episode.txt").read_bytes() == own
    again = media.restore_script_media(store, SID, vid, run, enabled=True)
    assert again["downloaded"] == 0, again
    assert (voice / "Keep_episode.txt").read_bytes() == own
    print("ok    voiceover/full.txt is copied beside MP3s that have no text file")


def check_voiceover_text_fallback() -> None:
    """Fix a section stays enabled when only voiceover/full.txt is on disk."""
    import web_gui  # noqa: PLC0415

    out = _TMP / "out"
    _wipe_media(out)
    voice = out / "voiceover"
    voice.mkdir(parents=True)
    mp3 = voice / "Weekly_elevenlabs_Roz_20261219_121346.mp3"
    mp3.write_bytes(b"ID3weekly")
    (voice / "full.txt").write_text("Host: weekly narration.", encoding="utf-8")
    assert not mp3.with_suffix(".txt").exists()
    web_gui.SCRIPT_ARTIFACTS_BLOB_CONTAINER = ""
    client = web_gui.app.test_client()
    query = ("/api/elevenlabs/fix/files?title=" + TITLE.replace(" ", "%20")
             + f"&script_id={SID}&version_id={VID}")
    body = client.get(query).get_json()
    assert body["success"], body
    match = [item for item in body["files"] if item["name"] == mp3.name]
    assert match and match[0]["has_text"], body
    try:
        web_gui._eleven_fix_words(TITLE, mp3, "")
    except RuntimeError as exc:
        assert "API key" in str(exc), exc
    else:
        raise AssertionError("the text was found, so the missing key should be what stops it")
    (voice / "full.txt").unlink()
    grey = client.get(query).get_json()
    match = [item for item in grey["files"] if item["name"] == mp3.name]
    assert match and not match[0]["has_text"], grey
    try:
        web_gui._eleven_fix_words(TITLE, mp3, "")
    except RuntimeError as exc:
        assert mp3.with_suffix(".txt").name in str(exc), exc
    else:
        raise AssertionError("missing narration text should be reported")
    web_gui.SCRIPT_ARTIFACTS_BLOB_CONTAINER = "script-artifacts"
    print("ok    Fix a section uses voiceover/full.txt when the MP3 has no text file")


if __name__ == "__main__":
    check_module()
    check_script_level()
    check_blocking_file_and_parallel()
    check_voiceover_full_text()
    check_web_app()
    check_media_route()
    check_voiceover_text_fallback()
    check_copies_match()
    print("\nAll cloud voiceover/explainer checks passed.")
