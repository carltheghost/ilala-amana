"""Verify the installable package contains the exact local renderer assets."""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
wheels = list((Path(sys.argv[1]) if len(sys.argv) > 1 else root / "dist").glob("ilala_amana-*.whl"))
assert len(wheels) == 1, f"Expected one application wheel, found {wheels}"
prefix = "supersub_agency/static/desktop/"
with zipfile.ZipFile(wheels[0]) as wheel:
    for name in ("index.html", "app.js", "styles.css"):
        assert wheel.read(prefix + name) == (root / prefix / name).read_bytes(), name
    manifest = json.loads(wheel.read(prefix + "vendor/source-manifest.json"))
    for asset in manifest["files"]:
        data = wheel.read(prefix + "vendor/" + asset["path"])
        assert len(data) == asset["bytes"], asset["path"]
        assert hashlib.sha256(data).hexdigest() == asset["sha256"], asset["path"]
        print(f"Packaged {asset['path']}: {len(data)} exact upstream bytes")
print(f"Verified {wheels[0].name}")
