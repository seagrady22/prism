"""Local research on bindings between observable behavior and language interfaces."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / ".prism_hub" / "cartography"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run_program(cmd, text):
    return subprocess.run(cmd, input=text, text=True, capture_output=True,
                          check=True, timeout=30).stdout


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def write_new(path, text):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


def run_dir(parent, label):
    """Each run has its own owner-only directory, including on a shared filesystem."""
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Path(tempfile.mkdtemp(prefix=f"{label}-{stamp}-", dir=parent))
