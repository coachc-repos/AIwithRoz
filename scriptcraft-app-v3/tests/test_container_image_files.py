"""Every top-level module in the container folder gets into the image.

On 2026-11-29 the cloud image crashed at boot with "No module named
'explainer_imagery'": sync-from-v3.sh copies every explainer_*.py into the
container folder, but the Dockerfile copied only explainer_video.py.

    python3 scriptcraft-app-v3/tests/test_container_image_files.py
"""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path

CONTAINER = Path(__file__).resolve().parents[2] / "scriptcraft-app-v3-container"


def main() -> None:
    copied = []
    for line in (CONTAINER / "Dockerfile").read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*COPY\s+(.+?)\s+\S+\s*$", line)
        if m:
            copied += m.group(1).split()
    modules = sorted(p.name for p in CONTAINER.glob("*.py"))
    missing = [name for name in modules if not any(fnmatch.fnmatch(name, pat) for pat in copied)]
    assert not missing, f"Dockerfile does not copy: {missing}"
    sync = (CONTAINER / "sync-from-v3.sh").read_text(encoding="utf-8")
    for d in re.findall(r'cp -R "\$SRC/(\w+)"', sync) + re.findall(r'"\$SRC/(\w+)"', sync):
        if (CONTAINER / d).is_dir():
            assert f"{d}/" in copied, f"Dockerfile does not copy the synced folder {d}/"
    print(f"ok    the Dockerfile copies all {len(modules)} top-level modules: {', '.join(modules)}")
    print("PASS  container image files")


if __name__ == "__main__":
    main()
