"""Optional Path of Building recalculation via LuaJIT (Phase 7b).

Off by default, and the app works fine without it. When the
``POE2_ASSISTANT_POB_CALCS`` flag is on and both a LuaJIT binary and a
Path of Building PoE2 checkout are present, this module shells out to
LuaJIT running ``app/data/pob_calcs.lua`` -- a thin wrapper over PoB's
``src/HeadlessWrapper.lua`` -- to recalculate an imported build and report
DPS, life and resists. When any piece is missing, ``availability()``
explains why and the ``/api/builds/calcs`` route answers 501 with the same
message. Nothing is ever invented: stats PoB did not return come back as
``None``.

The LuaJIT invocation follows Path of Building's own headless convention
(its CI runs ``cd src; luajit HeadlessWrapper.lua``): the subprocess runs
with its working directory set to the PoB ``src`` folder, because
HeadlessWrapper loads ``_SimpleGraphic.def.lua`` and ``Launch.lua`` by
relative path.
"""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.config import RESOURCE_DIR

# Off by default. Set POE2_ASSISTANT_POB_CALCS=1 (or true/on/yes) to enable.
FLAG_ENV = "POE2_ASSISTANT_POB_CALCS"
TRUE_VALUES = {"1", "true", "on", "yes"}

# Optional overrides for the two external pieces.
LUAJIT_ENV = "POE2_ASSISTANT_LUAJIT"  # path to the luajit binary
POB_DIR_ENV = "POE2_ASSISTANT_POB_DIR"  # path to a Path of Building PoE2 checkout

CALCS_TIMEOUT_SECONDS = 60
# The Lua wrapper prints its result on one line with this prefix, so any
# other output PoB or LuaJIT produces cannot corrupt the parse.
MARKER = "__POB_CALCS_JSON__"
SCRIPT_RELPATH = Path("app") / "data" / "pob_calcs.lua"


class CalcsError(RuntimeError):
    """PoB calculations could not run or failed; the message is shown to the user."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def is_enabled() -> bool:
    return os.environ.get(FLAG_ENV, "").strip().lower() in TRUE_VALUES


def find_luajit() -> str | None:
    """Locate a LuaJIT binary: the env override first, then PATH."""
    override = os.environ.get(LUAJIT_ENV, "").strip()
    if override:
        path = Path(override)
        if path.is_file():
            return str(path)
        return None
    return shutil.which("luajit")


def _pob_dir_ok(candidate: Path) -> bool:
    """A usable PoB checkout: the headless wrapper plus its data folder."""
    if not (candidate / "src" / "HeadlessWrapper.lua").is_file():
        return False
    src = candidate / "src"
    try:
        return any(child.is_dir() and child.name.lower() == "data" for child in src.iterdir())
    except OSError:
        return False


def find_pob_dir() -> Path | None:
    """Locate a Path of Building PoE2 checkout (env override, then vendor/)."""
    candidates: list[Path] = []
    override = os.environ.get(POB_DIR_ENV, "").strip()
    if override:
        candidates.append(Path(override))
    candidates += [RESOURCE_DIR / "vendor" / "PathOfBuilding-PoE2", RESOURCE_DIR / "vendor" / "pob2"]
    for candidate in candidates:
        if _pob_dir_ok(candidate):
            return candidate
    return None


def availability() -> dict:
    """What the calc feature can do right now, and why if it cannot."""
    enabled = is_enabled()
    luajit = find_luajit()
    pob_dir = find_pob_dir()
    if not enabled:
        reason = (
            "PoB calculations are off. Set POE2_ASSISTANT_POB_CALCS=1 to enable them "
            "(LuaJIT and a Path of Building checkout must also be present)."
        )
    elif not luajit:
        reason = (
            "LuaJIT was not found. Install LuaJIT (so that luajit is on PATH) or set "
            f"{LUAJIT_ENV} to the binary."
        )
    elif not pob_dir:
        reason = (
            "No Path of Building PoE2 checkout was found. Set "
            f"{POB_DIR_ENV} to its folder (it must contain src/HeadlessWrapper.lua and src/Data), "
            "or place it under vendor/PathOfBuilding-PoE2."
        )
    else:
        reason = None
    return {
        "enabled": enabled,
        "available": enabled and luajit is not None and pob_dir is not None,
        "luajit": luajit,
        "pob_dir": str(pob_dir) if pob_dir else None,
        "reason": reason,
    }


def _num(value):
    """Coerce a JSON value to a number or None; never invent a figure."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def parse_calcs_output(stdout: str, stderr: str = "", returncode: int = 0) -> dict:
    """Parse the Lua wrapper's marker line from its stdout.

    Raises CalcsError when PoB did not produce a result, reported an error,
    or the output is unreadable.
    """
    line = next(
        (ln for ln in reversed((stdout or "").splitlines()) if ln.startswith(MARKER)),
        None,
    )
    if line is None:
        detail = [ln for ln in (stderr or stdout or "").splitlines() if ln.strip()]
        tail = " | ".join(detail[-3:]) if detail else "no output"
        raise CalcsError(f"Path of Building did not return a result (exit {returncode}): {tail}")
    try:
        payload = json.loads(line[len(MARKER):])
    except ValueError:
        raise CalcsError("Path of Building returned an unreadable result.") from None
    if not isinstance(payload, dict):
        raise CalcsError("Path of Building returned an unreadable result.")
    if not payload.get("ok"):
        raise CalcsError(str(payload.get("error") or "Path of Building could not calculate this build."))
    resists = payload.get("resists")
    resists = resists if isinstance(resists, dict) else {}
    return {
        "dps": _num(payload.get("dps")),
        "life": _num(payload.get("life")),
        "combined_dps": _num(payload.get("combined_dps")),
        "full_dps": _num(payload.get("full_dps")),
        "resists": {key: _num(resists.get(key)) for key in ("fire", "cold", "lightning", "chaos")},
    }


def calculate(xml_text: str, timeout: int = CALCS_TIMEOUT_SECONDS) -> dict:
    """Recalculate a build's stats through LuaJIT + PoB.

    ``xml_text`` is the PoB export XML (as decoded from a code or fetched
    from pobb.in). Returns the parsed stats dict; raises CalcsError with a
    user-facing reason when the feature is off, a piece is missing, or the
    run fails.
    """
    status = availability()
    if not status["enabled"] or not status["luajit"] or not status["pob_dir"]:
        raise CalcsError(status["reason"])

    script = RESOURCE_DIR / SCRIPT_RELPATH
    if not script.is_file():
        raise CalcsError("The calculation script (app/data/pob_calcs.lua) is missing from the app.")

    with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as tmp:
        tmp.write(xml_text)
        xml_path = tmp.name
    try:
        try:
            proc = subprocess.run(
                [status["luajit"], str(script), status["pob_dir"], xml_path],
                cwd=str(Path(status["pob_dir"]) / "src"),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            raise CalcsError(f"Path of Building did not finish within {timeout} seconds.") from None
        except OSError as exc:
            raise CalcsError(f"LuaJIT could not be run: {exc}") from None
        return parse_calcs_output(proc.stdout, stderr=proc.stderr, returncode=proc.returncode)
    finally:
        try:
            os.unlink(xml_path)
        except OSError:
            pass