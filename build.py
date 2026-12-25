"""Build a standalone executable for the current OS with PyInstaller.

    pip install -r requirements.txt pyinstaller==6.22.3
    python build.py

Output: dist/poe2-stash-assistant (.exe on Windows). PyInstaller can't
cross-compile, so run this on each target OS (CI does it: see
.github/workflows/build.yml).
"""
import os
import subprocess
import sys

sep = os.pathsep  # ';' on Windows, ':' elsewhere (PyInstaller --add-data format)
cmd = [
    sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile",
    "--name", "poe2-stash-assistant",
    "--add-data", f"static{sep}static",
    "--add-data", f"app/data{sep}app/data",
    "run.py",
]
sys.exit(subprocess.call(cmd, cwd=os.path.dirname(os.path.abspath(__file__))))
