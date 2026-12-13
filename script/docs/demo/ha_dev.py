"""
Find the development instance the way script/ha does, for the demo scripts.

script/ha runs from the repository root with HA_CONFIG_DIR set to the active environment's
config directory; ha_cli reads both when it is imported, so this module sets them up first.
"""

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
CALLER_DIR = Path.cwd()
"""Where the script was started, for paths given on its command line."""

os.chdir(ROOT)
if "HA_CONFIG_DIR" not in os.environ:
    os.environ["HA_CONFIG_DIR"] = subprocess.run(
        ["bash", "-c", "source script/.lib/output.sh && ha_config_dir"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
sys.path.insert(0, str(ROOT / "script" / ".lib"))

from ha_cli.client import HaError, default_url, read_token, rejected_token  # noqa: E402 - Needs the setup above first.

__all__ = ["CALLER_DIR", "ROOT", "HaError", "default_url", "read_token", "rejected_token"]
