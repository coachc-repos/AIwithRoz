"""🎛️ The avatar model of the presenter clips is set by the app, not by the template (user, 2026-12-19:
"can we control the avatar version from code as the templates are not saving on the server? I want to make
sure we are using avatar v6"). No HeyGen call is made: the two reads are stand-ins.

    SCRIPT_ARTIFACTS_BLOB_CONTAINER='' venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_heygen_engine.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
V3 = HERE.parent
sys.path.insert(0, str(V3))
tmp = Path(tempfile.mkdtemp(prefix="hg-engine-"))
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")

import web_gui as w  # noqa: E402

ALL = ["avatar_v", "avatar_iv", "avatar_iii", "heygen-avatar-6", "heygen-avatar-6-turbo"]
state = {"template_engine": "avatar_v", "supported": ALL}


class R:
    def __init__(self, data):
        self.status_code, self._d = 200, data

    def json(self):
        return {"data": self._d}


def fake_get(url, **kw):
    if "/v3/templates/" in url:
        return R({"name": "Pink", "aspect_ratio": "16:9", "composition": {"scenes": [
            {"elements": [{"type": "avatar", "avatar_id": "look1", "engine": state["template_engine"]}]}]}})
    return R({"name": "Roz", "avatar_type": "digital_twin", "supported_api_engines": state["supported"]})


w.requests.get = fake_get
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f" ({detail})" if detail and not ok else ""))
    if not ok:
        fails.append(name)


a = w._heygen_template_avatar("k", "tpl123456")
check("with nothing saved the clips render with Avatar 6, whatever the template says",
      a["engine"] == "heygen-avatar-6" and a["engine_name"] == "Avatar 6" and a["template_engine"] == "avatar_v", str(a))
a = w._heygen_template_avatar("k", "tpl123456", "avatar_iii")
check("a picked model is the one sent", a["engine"] == "avatar_iii")
a = w._heygen_template_avatar("k", "tpl123456", "avatar_v")
check("a retired model is not sent; Avatar 6 is used instead",
      a["engine"] == "heygen-avatar-6" and a["engine"].casefold() not in ("avatar_iv", "avatar_v"), str(a))
state["template_engine"] = "avatar_vi"
a = w._heygen_template_avatar("k", "tpl123456", "template")
check("'What the template says': a template's avatar_vi is sent as heygen-avatar-6 (it was sent as nothing: Avatar IV)",
      a["engine"] == "heygen-avatar-6", str(a["engine"]))
state["template_engine"] = "AVATAR_V"
a = w._heygen_template_avatar("k", "tpl123456", "template")
check("a template's retired Avatar V is sent as Avatar 6, not avatar_v",
      a["engine"] == "heygen-avatar-6" and "retired" in a["engine_note"].lower(), str(a))
state.update(template_engine="avatar_iv", supported=["avatar_iv", "avatar_iii"])
a = w._heygen_template_avatar("k", "tpl123456", "heygen-avatar-6")
check("an avatar that cannot use Avatar 6 says so and does not fall back to retired Avatar IV",
      a["engine"] == "avatar_iii" and "cannot use Avatar 6" in a["engine_note"]
      and a["engine"].casefold() not in ("avatar_iv", "avatar_v"), str(a))
state["supported"] = []
a = w._heygen_template_avatar("k", "tpl123456", "heygen-avatar-6")
check("when HeyGen does not list the avatar's models the choice is still sent", a["engine"] == "heygen-avatar-6" and not a["engine_note"])
s = w._load_scriptcraft_settings(); s["heygen_engine"] = "heygen-avatar-6-turbo"; w._save_scriptcraft_settings(s)
state["supported"] = ALL
check("the saved choice is used by every clip maker (new slides, the pipeline)",
      w._heygen_template_avatar("k", "tpl123456")["engine"] == "heygen-avatar-6-turbo")
check("an unknown saved or given value falls back to the saved one, then Avatar 6",
      w._heygen_engine_choice("nonsense") == "heygen-avatar-6-turbo")

src = (V3 / "web_gui.py").read_text()
check("the request carries the chosen engine after retired ones are dropped",
      'body["engine"] = {"type": engine}' in src and "_heygen_usable_engine(avatar.get(\"engine\"))" in src)
page = (V3 / "templates" / "index.html").read_text()
check("the panel has the model menu and sends the choice",
      'id="xvMkEngine"' in page and "engine: m.engine, upscale: up" in page and "renders with" in page)
for f in ("web_gui.py", "templates/index.html"):
    check(f"the cloud copy of {f} is the same",
          (V3 / f).read_bytes() == (V3.parent / "scriptcraft-app-v3-container" / f).read_bytes())
print("\nALL PASS" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)
