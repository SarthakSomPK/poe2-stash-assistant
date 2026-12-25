"""Where the app keeps its writable data (cache, profile, targets, build library)."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _cache_dir(extra_env: dict) -> Path:
    # app.config decides the folder at import, so each case needs a fresh interpreter.
    env = {k: v for k, v in os.environ.items() if k != "POE2_ASSISTANT_DATA_DIR"}
    env.update(extra_env)
    out = subprocess.run(
        [sys.executable, "-c", "import app.config as c; print(c.CACHE_DIR)"],
        cwd=ROOT, env=env, capture_output=True, text=True, check=True,
    )
    return Path(out.stdout.strip())


def test_data_dir_override_is_used_when_running_from_source(tmp_path):
    target = tmp_path / "data"
    assert _cache_dir({"POE2_ASSISTANT_DATA_DIR": str(target)}) == target
    assert target.is_dir()


def test_without_the_override_the_repo_cache_folder_is_used():
    assert _cache_dir({}) == ROOT / ".cache"
