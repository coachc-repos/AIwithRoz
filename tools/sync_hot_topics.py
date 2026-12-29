#!/usr/bin/env python3
"""Upload the box's hot-topics files to Azure Blob Storage.

Reads ``/workspace/yt-research/hot_topics/`` (or ``--dir``) and uploads:

- ``latest.json`` -> ``script-artifacts/hot_topics/latest.json``
- ``hot_topics_<today>.json`` -> ``script-artifacts/hot_topics/hot_topics_<today>.json``

``today`` is the date in America/Chicago, the same clock ScriptCraft uses to
decide the list is fresh. Uploads overwrite, so running it again is safe.
Auth is DefaultAzureCredential (managed identity, or ``az login``). This file
has no secrets.

    python tools/sync_hot_topics.py
    python tools/sync_hot_topics.py --dir /workspace/yt-research/hot_topics
    python tools/sync_hot_topics.py --dry-run
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ACCOUNT = "linedrivestorage"
CONTAINER = "script-artifacts"
PREFIX = "hot_topics/"
DEFAULT_DIR = Path("/workspace/yt-research/hot_topics")
CHICAGO = ZoneInfo("America/Chicago")


def chicago_today(now: datetime | None = None) -> date:
    moment = now or datetime.now(CHICAGO)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=CHICAGO)
    return moment.astimezone(CHICAGO).date()


def files_to_upload(directory: Path, today: date) -> list[tuple[Path, str]]:
    """(local path, blob name) for latest.json and today's dated JSON, when each exists."""
    latest = directory / "latest.json"
    dated_name = f"hot_topics_{today.isoformat()}.json"
    dated = directory / dated_name
    pairs = []
    if latest.is_file():
        pairs.append((latest, PREFIX + "latest.json"))
    if dated.is_file():
        pairs.append((dated, PREFIX + dated_name))
    return pairs


def upload_files(pairs: list[tuple[Path, str]], container) -> list[str]:
    """Overwrite each blob with the local file. Returns the blob names written."""
    try:
        from azure.storage.blob import ContentSettings
        settings = ContentSettings(content_type="application/json")
    except Exception:
        settings = None
    written = []
    for path, name in pairs:
        data = path.read_bytes()
        kwargs = {"name": name, "data": data, "overwrite": True}
        if settings is not None:
            kwargs["content_settings"] = settings
        container.upload_blob(**kwargs)
        written.append(name)
    return written


def container_client():
    """The script-artifacts container, using DefaultAzureCredential."""
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import BlobServiceClient
    service = BlobServiceClient(
        account_url=f"https://{ACCOUNT}.blob.core.windows.net",
        credential=DefaultAzureCredential(),
    )
    client = service.get_container_client(CONTAINER)
    try:
        client.create_container()
    except Exception:
        pass
    return client


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Upload today's hot topics to Azure Blob Storage.")
    parser.add_argument("--dir", default=str(DEFAULT_DIR), help="Folder that holds latest.json")
    parser.add_argument("--dry-run", action="store_true", help="Print the plan and do not upload")
    args = parser.parse_args(argv)
    directory = Path(args.dir).expanduser()
    today = chicago_today()
    pairs = files_to_upload(directory, today)
    latest = [name for _, name in pairs if name.endswith("/latest.json") or name == PREFIX + "latest.json"]
    if not latest:
        print(f"latest.json not found in {directory}", file=sys.stderr)
        return 1
    dated_name = f"hot_topics_{today.isoformat()}.json"
    if not any(path.name == dated_name for path, _ in pairs):
        print(f"note: {dated_name} is not in {directory}; uploading latest.json only")
    for path, name in pairs:
        print(f"{path} -> {CONTAINER}/{name}")
    if args.dry_run:
        return 0
    written = upload_files(pairs, container_client())
    print(f"uploaded {len(written)} blob(s) to {ACCOUNT}/{CONTAINER}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
