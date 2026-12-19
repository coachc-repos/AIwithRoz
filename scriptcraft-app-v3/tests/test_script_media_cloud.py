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


def _put(cc: FakeContainer, name: str, data: bytes) -> None:
    cc.blobs[name] = {"data": data, "metadata": {}, "size": len(data)}


def check_directory_placeholders() -> None:
    """0-byte folder blobs must not become files that hide the slides."""
    pid = "20261219_121346_c809"
    cc = FakeContainer()
    store = media.ContainerBlobStore(cc)
    vid = "v-dirmarker1"
    prefix = media.version_prefix(SID, vid)
    base = f"{prefix}/explainer/{pid}"
    html = b"<section>slide</section>" * 21
    # Marker first, then the file inside it: the order that used to write a
    # 0-byte ``versions`` file and then fail the real slides.
    _put(cc, f"{base}/versions", b"")
    _put(cc, f"{base}/articles", b"")
    _put(cc, f"{base}/toons", b"")
    _put(cc, f"{base}/renders", b"")
    _put(cc, f"{base}/versions/v001.html", html)
    _put(cc, f"{base}/articles/x-card.png", b"PNG-card")
    _put(cc, f"{base}/toons/shot.jpg", b"JPG-shot")
    _put(cc, f"{base}/renders/final.mp4", b"MP4-render")
    _put(cc, f"{base}/project.json", b'{"title":"Markers","current":1}')
    run = _run("markers")
    got = media.restore_script_media(store, SID, vid, run, enabled=True)
    assert got["ok"] and got["errors"] == 0, got
    root = run / "explainer" / pid
    for folder in ("versions", "articles", "toons", "renders"):
        assert root.joinpath(folder).is_dir(), folder
        assert not root.joinpath(folder).is_file(), folder
    assert root.joinpath("versions/v001.html").read_bytes() == html
    assert root.joinpath("articles/x-card.png").read_bytes() == b"PNG-card"
    assert root.joinpath("toons/shot.jpg").read_bytes() == b"JPG-shot"
    assert root.joinpath("renders/final.mp4").read_bytes() == b"MP4-render"
    assert json.loads(root.joinpath("project.json").read_text())["current"] == 1
    for folder in ("versions", "articles", "toons", "renders"):
        assert f"{base}/{folder}" not in cc.downloaded_names, cc.downloaded_names
    again = media.restore_script_media(store, SID, vid, run, enabled=True)
    assert again["downloaded"] == 0 and again["errors"] == 0, again
    assert again["unchanged"] >= 5, again
    assert root.joinpath("versions").is_dir()
    assert root.joinpath("versions/v001.html").read_bytes() == html
    print("ok    directory placeholders are skipped and the slides download")


def check_self_heal() -> None:
    """A 0-byte ``versions`` file left by the previous sync is replaced."""
    pid = "20261219_121346_c809"
    cc = FakeContainer()
    store = media.ContainerBlobStore(cc)
    vid = "v-selfheal1"
    prefix = media.version_prefix(SID, vid)
    base = f"{prefix}/explainer/{pid}"
    html = b"<section>healed slide</section>"
    _put(cc, f"{base}/versions", b"")
    _put(cc, f"{base}/articles", b"")
    _put(cc, f"{base}/toons", b"")
    _put(cc, f"{base}/renders", b"")
    _put(cc, f"{base}/versions/v001.html", html)
    _put(cc, f"{base}/articles/x-card.png", b"PNG")
    _put(cc, f"{base}/toons/shot.jpg", b"JPG")
    _put(cc, f"{base}/renders/review.mp4", b"MP4")
    _put(cc, f"{base}/project.json", b'{"title":"Heal","current":1}')
    run = _run("heal")
    project = run / "explainer" / pid
    project.mkdir(parents=True)
    for folder in ("versions", "articles", "toons", "renders"):
        (project / folder).write_bytes(b"")
        assert (project / folder).is_file()
    got = media.restore_script_media(store, SID, vid, run, enabled=True)
    assert got["ok"] and got["errors"] == 0, got
    for folder in ("versions", "articles", "toons", "renders"):
        assert (project / folder).is_dir(), folder
    assert (project / "versions" / "v001.html").read_bytes() == html
    assert (project / "articles" / "x-card.png").read_bytes() == b"PNG"
    assert (project / "toons" / "shot.jpg").read_bytes() == b"JPG"
    assert (project / "renders" / "review.mp4").read_bytes() == b"MP4"
    print("ok    a leftover versions file is replaced by the folder and the slides")


def check_voiceover_full_text() -> None:
    """voiceover/full.txt becomes <stem>.txt for MP3s that have none."""
    cc = FakeContainer()
    store = media.ContainerBlobStore(cc)
    vid = "v-fulltxt01"
    prefix = media.version_prefix(SID, vid)
    narration = b"Host: the weekly narration."
    own = b"Host: this one already has its own script."
    _put(cc, f"{prefix}/voiceover/Weekly_episode.mp3", b"ID3weekly")
    _put(cc, f"{prefix}/voiceover/Second_episode.mp3", b"ID3second")
    _put(cc, f"{prefix}/voiceover/Keep_episode.mp3", b"ID3keep")
    _put(cc, f"{prefix}/voiceover/Keep_episode.txt", own)
    _put(cc, f"{prefix}/voiceover/full.txt", narration)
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
    assert (voice / "Weekly_episode.txt").read_bytes() == narration
    print("ok    voiceover/full.txt is copied beside MP3s that have no text file")


def check_archives_and_parallel() -> None:
    """Archives are never stored, and the files that are needed download together."""
    cc = FakeContainer()
    store = media.ContainerBlobStore(cc)
    run = _run("parallel")
    project = run / "explainer" / PID
    (project / "versions").mkdir(parents=True)
    for i in range(4):
        (project / f"part{i}.json").write_bytes(f"body-{i}".encode())
    (project / "explainer_project.tgz").write_bytes(b"do-not-upload-tgz")
    (project / "snap.tar.gz").write_bytes(b"do-not-upload-tar")
    saved = media.persist_script_media(store, SID, VID, run, enabled=True, script_title=TITLE)
    assert saved["ok"] and saved["errors"] == 0, saved
    assert saved["uploaded"] == 4, saved
    assert not any(name.endswith(".tgz") or name.endswith(".tar.gz") for name in cc.blobs), list(cc.blobs)
    prefix = media.version_prefix(SID, VID)
    base = f"{prefix}/explainer/{PID}"
    _put(cc, f"{base}/explainer_project.tgz", b"pipeline-archive-tgz")
    _put(cc, f"{base}/bundle.tar.gz", b"pipeline-archive-tar")
    _wipe_media(run)
    cc.download_delay = 0.15
    cc.max_in_flight = 0
    cc.downloaded_names.clear()
    got = media.restore_script_media(store, SID, VID, run, enabled=True)
    assert got["ok"] and got["errors"] == 0, got
    assert got["downloaded"] == 4, got
    root = run / "explainer" / PID
    for i in range(4):
        assert (root / f"part{i}.json").read_bytes() == f"body-{i}".encode()
    assert not (root / "explainer_project.tgz").exists()
    assert not (root / "bundle.tar.gz").exists()
    assert not (root / "snap.tar.gz").exists()
    assert not any(name.endswith(".tgz") or name.endswith(".tar.gz") for name in cc.downloaded_names), cc.downloaded_names
    assert cc.max_in_flight > 1, cc.max_in_flight
    assert cc.max_in_flight <= media._DOWNLOAD_WORKERS, cc.max_in_flight
    cc.download_delay = 0.0
    cc.downloaded_names.clear()
    again = media.restore_script_media(store, SID, VID, run, enabled=True)
    assert again["downloaded"] == 0 and again["errors"] == 0, again
    assert again["unchanged"] >= 4, again
    assert not any(name.endswith(".tgz") or name.endswith(".tar.gz")
                   or "/explainer/" in name or "/voiceover/" in name
                   for name in cc.downloaded_names), cc.downloaded_names
    print("ok    archives are skipped and needed files download together")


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


if __name__ == "__main__":
    check_module()
    check_directory_placeholders()
    check_self_heal()
    check_voiceover_full_text()
    check_archives_and_parallel()
    check_web_app()
    check_voiceover_text_fallback()
    check_copies_match()
    print("\nAll cloud voiceover/explainer checks passed.")
