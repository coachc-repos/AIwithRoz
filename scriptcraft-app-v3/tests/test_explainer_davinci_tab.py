"""The explainer viewer has a 🎬 DaVinci tab after Files (the creator, 2026-12-25: run Create DaVinci
Project from the viewer, with the toolbar button's icon, without making the curl commands first).

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_explainer_davinci_tab.py

No Resolve: the check route only counts files and looks for the Resolve process.
"""
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "scriptcraft-app-v3"
sys.path.insert(0, str(APP))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""


def check_page():
    html = (APP / "templates" / "index.html").read_text(encoding="utf-8")
    tabs = html[html.index('<div class="xv-tabs">'):]
    tabs = tabs[:tabs.index("</div>")]
    files_at, dv_at = tabs.index('data-pane="files"'), tabs.index('data-pane="davinci"')
    assert files_at < dv_at, "the DaVinci tab comes right after Files"
    dv_btn = tabs[tabs.rindex("<button", 0, dv_at):tabs.index("</button>", dv_at)]
    assert "davinci_icon.png" in dv_btn and 'id="xvDavinciTab"' in dv_btn, "same icon as the toolbar button"
    toolbar = html[html.index('id="davinciButton"'):]
    assert "davinci_icon.png" in toolbar[:toolbar.index("</button>")]
    assert '<div id="xvPane-davinci" class="xv-pane"></div>' in html
    assert "if (name === 'davinci') xvDavinciLoad();" in html
    # The cloud hides it with the other Resolve buttons.
    cloud = html[html.index("{% if container_mode %}"):]
    cloud = cloud[:cloud.index("{% endif %}")]
    assert "#xvDavinciTab" in cloud
    # The same route and choices as the toolbar button, with the open video's script title.
    fn = html[html.index("async function xvDavinciCreate()"):]
    fn = fn[:fn.index("\n        }\n")]
    assert "fetch('/create_resolve_with_videos'" in fn and "script_title: title" in fn
    assert "use_default_aroll:" in fn and "generate_subtitles: true" in fn
    assert re.search(r"edl_content: sameScript \?", fn), "markers only when Process Script made them for this script"
    load = html[html.index("async function xvDavinciLoad()"):]
    assert "fetch('/check_aroll_videos'" in load[:load.index("\n        }\n")]
    print("PASS page: DaVinci tab after Files, same icon, same route, hidden in the cloud")


def check_route():
    import web_gui
    with tempfile.TemporaryDirectory() as td:
        run = Path(td) / "run"
        (run / "aRoll").mkdir(parents=True)
        (run / "bRoll" / "sub").mkdir(parents=True)
        (run / "images").mkdir()
        for n in ("My Video-Ch1p1.mp4", "My Video-Ch1p2.mp4", "notes.txt"):
            (run / "aRoll" / n).write_bytes(b"x")
        (run / "bRoll" / "a.mp4").write_bytes(b"x")
        (run / "bRoll" / "sub" / "b.mov").write_bytes(b"x")
        (run / "images" / "p.png").write_bytes(b"x")
        keep = web_gui._get_run_output_dir
        web_gui._get_run_output_dir = lambda title, create=True: run
        try:
            d = web_gui.app.test_client().post("/check_aroll_videos", json={"script_title": "My Video: Part 1!"}).get_json()
        finally:
            web_gui._get_run_output_dir = keep
    assert d["success"] and d["video_count"] == 2, d
    assert sorted(d["videos"]) == ["My Video-Ch1p1.mp4", "My Video-Ch1p2.mp4"], d
    assert d["aroll_folder"].endswith("aRoll"), d
    assert d["project_name"] == "My_Video_Part_1", d
    assert d["broll_count"] == 2 and d["image_count"] == 1, d
    assert d["resolve_open"] in (True, False, None), d
    print("PASS route: clips, b-roll, pictures, project name, Resolve open =", d["resolve_open"])


if __name__ == "__main__":
    check_page()
    check_route()
    print("ALL PASS")
