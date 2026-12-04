"""Freeze this checkout on the target machine. Do not copy developer settings or credentials."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
subprocess.run([
    sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", "freehand",
    "--distpath", "desktop/runtime", "--workpath", "desktop/.pyinstaller", "--specpath", "desktop/.pyinstaller",
    "--collect-all", "freehand", "--collect-all", "anthropic", "--collect-all", "prompt_toolkit", "--collect-all",
    "rich", "--hidden-import", "freehand.terminal_child", "--hidden-import", "freehand.__main__",
    "desktop/bundle_entry.py",
], cwd=root, check=True)
binary = root / "desktop/runtime/freehand" / ("freehand.exe" if os.name == "nt" else "freehand")
with tempfile.TemporaryDirectory() as home:
    subprocess.run([binary, "--version"], cwd=home, env={**os.environ, "FREEHAND_HOME": home}, check=True)
