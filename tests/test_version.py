"""The add-on, its server and its integration announce the same version (the dashboard URL and the
integration's update check depend on it)."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "visio"
addon = re.search(r'^version:\s*"([^"]+)"', (ROOT / "config.yaml").read_text(), re.M).group(1)
server = re.search(r'^VERSION\s*=\s*"([^"]+)"', (ROOT / "app/visio/config.py").read_text(), re.M).group(1)
integration = json.loads((ROOT / "app/integration/ha_visio/manifest.json").read_text())["version"]
ok = addon == server == integration
print(f"add-on {addon}, server {server}, integration {integration}:", "VERSION PASSED" if ok else "FAILED")
sys.exit(0 if ok else 1)
