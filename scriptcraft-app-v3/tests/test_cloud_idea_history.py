"""The cloud app keeps the saved idea sets (the Idea Generator's Recent list) across deploys.

User, 2026-12-12 (cloud app): "I don't see the drop down with the previous idea gen runs like the
local version." The sets were a file on the container's disk, which is new at every deploy.

- Every change to the saved sets (a new batch, Clear) is copied to the private settings storage.
- A new container restores the file before the app reads it.
- With storage off (the local app, tests) nothing is uploaded.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_cloud_idea_history.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="cloud-ideas-"))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_SETTINGS_BLOB_CONTAINER"] = ""             # no real storage at import
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"] = str(_TMP / "idea_generator.json")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scriptcraft-app-v3-container"))
import container_app  # noqa: E402
import web_gui  # noqa: E402

STORE: dict = {}


class FakeBlob:
    def __init__(self, name):
        self.name = name

    def download_blob(self):
        from azure.core.exceptions import ResourceNotFoundError
        if self.name not in STORE:
            raise ResourceNotFoundError("no blob")
        data = STORE[self.name]
        return type("D", (), {"readall": lambda self_: data})()


class FakeService:
    def get_blob_client(self, container, name):
        return FakeBlob(name)

    def get_container_client(self, container):
        return type("C", (), {"upload_blob": lambda self_, name, data, overwrite=False: STORE.__setitem__(name, data)})()


def check() -> None:
    path = Path(os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"])
    assert web_gui._IDEAS_HISTORY_PATH == path == container_app._IDEAS_PATH
    assert web_gui._idea_history_saved is container_app._upload_ideas_to_blob
    # Storage off: a save writes the file and uploads nothing.
    web_gui._save_idea_batch("first request", [{"title": "Idea one"}])
    assert json.loads(path.read_text())[0]["request"] == "first request" and STORE == {}
    print("ok    with storage off a save only writes the file")

    container_app._SETTINGS_BLOB_CONTAINER = "app-settings"
    container_app._settings_blob_service = lambda: FakeService()
    web_gui._save_idea_batch("second request", [{"title": "Idea two"}])
    stored = json.loads(STORE["idea_generator.json"])
    assert [b["request"] for b in stored] == ["second request", "first request"], stored
    print("ok    every saved set is copied to the private storage")

    # A new container: no file on its disk; the sets come back before the app reads them.
    path.unlink()
    container_app._restore_ideas_from_blob()
    c = web_gui.app.test_client()
    got = c.get("/api/ideas/history").get_json()["batches"]
    assert [b["request"] for b in got] == ["second request", "first request"], got
    print("ok    a new container restores the Recent list")

    assert c.post("/api/ideas/history/clear").get_json()["success"]
    assert json.loads(STORE["idea_generator.json"]) == [] and c.get("/api/ideas/history").get_json()["batches"] == []
    STORE.clear()
    container_app._restore_ideas_from_blob()                       # nothing stored yet: no file, no error
    assert not path.exists()
    print("ok    Clear empties the stored copy too")


if __name__ == "__main__":
    check()
    print("\nAll cloud idea-history checks passed.")
