#!/usr/bin/env python3
"""Post one pre-built idea to a running ScriptCraft and wait for the script.

The app must already be running (local ``python web_gui.py``, default port 8082,
or the Azure Container App URL). This tool does not start the app and does not
generate ideas. It POSTs the JSON file to ``/api/script/from-idea``.

Auth is the app's existing gate. When the server has ``APP_AUTH_TOKEN`` set,
pass the same value in the environment variable ``SCRIPTCRAFT_APP_TOKEN`` or
``--token``. It is sent as the ``X-App-Token`` header. When the server has no
token, the call needs nothing else. Do not commit the token.

    python tools/script_from_idea.py --idea-file take.json
    python tools/script_from_idea.py --idea-file take.json --server http://127.0.0.1:8082
    python tools/script_from_idea.py --idea-file take.json --server https://<app> --brief-only

The idea file is either the idea object or ``{"idea": {...}}``. It needs a
title and an angle or a summary. A placeholder hook is fine. See
``linedrive_azure/idea_take.py`` for the full shape.

Prints the job id immediately, then the script id and version when the run
finishes (or the brief, with ``--brief-only``).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def load_idea_file(path: Path) -> dict:
    """The idea object from a file. Accepts the object itself or {"idea": {...}}."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("idea"), dict):
        return data["idea"]
    if isinstance(data, dict):
        return data
    raise ValueError("The file must be one idea object, or {\"idea\": {...}}.")


def request_headers(token: str) -> dict:
    """Headers for the app. The token is the server's APP_AUTH_TOKEN, or empty."""
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["X-App-Token"] = token
    return headers


def _request(url: str, headers: dict, body: bytes | None = None, method: str = "GET") -> tuple[int, dict]:
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
            status = resp.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        status = exc.code
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        payload = {"error": raw[:300]}
    return status, payload if isinstance(payload, dict) else {"error": "The server did not return JSON."}


def post_idea(server: str, idea: dict, token: str, brief_only: bool, *,
              target_minutes: float = 10, shorten: bool = False, shorten_percent: str = "25",
              auto_pick: bool = True, hook: str = "") -> tuple[int, dict]:
    url = server.rstrip("/") + "/api/script/from-idea"
    payload = {
        "idea": idea,
        "brief_only": brief_only,
        "target_minutes": target_minutes,
        "shorten": shorten,
        "shorten_percent": shorten_percent,
        "auto_pick": auto_pick,
    }
    if hook:
        payload["hook"] = hook
    body = json.dumps(payload).encode("utf-8")
    return _request(url, request_headers(token), body, "POST")


def poll_result(server: str, session_id: str, token: str, wait_s: float = 2700, every_s: float = 5) -> dict:
    """Wait until the run has a result. Raises TimeoutError or RuntimeError."""
    base = server.rstrip("/")
    headers = request_headers(token)
    deadline = time.time() + wait_s
    last_error = ""
    while time.time() < deadline:
        status, state = _request(f"{base}/api/progress/{session_id}/state", headers)
        if status == 401:
            raise RuntimeError("Unauthorized. Set SCRIPTCRAFT_APP_TOKEN to the server's APP_AUTH_TOKEN.")
        if status == 404:
            raise RuntimeError("This run is not on the server any more.")
        if state.get("done"):
            code, result = _request(f"{base}/result/{session_id}", headers)
            if code == 200 and isinstance(result, dict):
                return result
            last_error = result.get("error") or f"result HTTP {code}"
        time.sleep(every_s)
    raise TimeoutError(last_error or "The run did not finish in time.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send one idea JSON to ScriptCraft and wait for the script.")
    parser.add_argument("--idea-file", required=True, help="Path to the idea JSON")
    parser.add_argument("--server", default=os.environ.get("SCRIPTCRAFT_URL", "http://127.0.0.1:8082"),
                        help="Running ScriptCraft base URL (default http://127.0.0.1:8082 or SCRIPTCRAFT_URL)")
    parser.add_argument("--token", default="", help="APP_AUTH_TOKEN. Prefer the SCRIPTCRAFT_APP_TOKEN env var.")
    parser.add_argument("--brief-only", action="store_true", help="Write the creative brief and do not start the script")
    parser.add_argument("--minutes", type=float, default=10, help="Target length in minutes (Create Script's duration; default 10)")
    parser.add_argument("--shorten", action="store_true", help="Also run Create Script's shorten step")
    parser.add_argument("--shorten-percent", default="25", help="Percent to cut when --shorten is set (default 25)")
    parser.add_argument("--auto-pick", action=argparse.BooleanOptionalAction, default=True,
                        help="Do not wait for the hook/title pick (default). --no-auto-pick waits, as the page does.")
    parser.add_argument("--hook", default="", help="Use this hook and do not wait for a pick. A placeholder is ignored.")
    parser.add_argument("--host-only", action="store_true", help="After the run, print only the title and Host lines")
    parser.add_argument("--wait", type=float, default=2700, help="Seconds to wait for the run (default 45 minutes)")
    args = parser.parse_args(argv)
    token = (args.token or os.environ.get("SCRIPTCRAFT_APP_TOKEN") or "").strip()
    try:
        idea = load_idea_file(Path(args.idea_file).expanduser())
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Could not read the idea file: {exc}", file=sys.stderr)
        return 1
    try:
        status, started = post_idea(
            args.server, idea, token, args.brief_only,
            target_minutes=args.minutes, shorten=args.shorten, shorten_percent=args.shorten_percent,
            auto_pick=args.auto_pick, hook=args.hook,
        )
    except urllib.error.URLError as exc:
        print(f"Could not reach {args.server}: {exc.reason}", file=sys.stderr)
        return 1
    if status == 401:
        print("Unauthorized. Set SCRIPTCRAFT_APP_TOKEN to the server's APP_AUTH_TOKEN.", file=sys.stderr)
        return 1
    if status != 200 or not started.get("success"):
        print(started.get("error") or f"The server returned HTTP {status}.", file=sys.stderr)
        return 1
    job = started.get("session_id") or started.get("job")
    print(f"job {job}")
    try:
        result = poll_result(args.server, job, token, wait_s=args.wait)
    except (TimeoutError, RuntimeError, urllib.error.URLError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not result.get("success", True) and result.get("error"):
        print(result["error"], file=sys.stderr)
        return 1
    if result.get("brief_only"):
        print("brief ready")
        text = result.get("description") or ""
        if text:
            print(text)
        return 0
    script_id = result.get("script_id") or ""
    version = result.get("script_version") or ""
    print(f"script_id {script_id}")
    if version:
        print(f"script_version {version}")
    if result.get("script_title"):
        print(f"title {result['script_title']}")
    if args.host_only and script_id:
        code, host = _request(
            args.server.rstrip("/") + "/api/script/" + script_id + "/host-text",
            request_headers(token),
        )
        if code == 200 and host.get("host_text"):
            print(host["host_text"])
        else:
            print(host.get("error") or "Host lines were not available.", file=sys.stderr)
            return 1
    return 0 if script_id else 1


if __name__ == "__main__":
    raise SystemExit(main())
