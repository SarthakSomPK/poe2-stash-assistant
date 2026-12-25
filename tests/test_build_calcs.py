"""Phase 7b: optional PoB calculations via LuaJIT (off by default).

Covers the two acceptance-criteria behaviours: the feature is skipped
cleanly when LuaJIT (or the PoB checkout) is missing, and the Lua wrapper's
output is parsed against a fixture. The LuaJIT run itself is mocked; the
Lua script is checked for the pieces it must contain.
"""
import json
import subprocess
from pathlib import Path
from unittest import mock

import pytest

from app.builds import calcs
from app.builds.calcs import CalcsError, availability, calculate, is_enabled, parse_calcs_output
from app.builds.pob import encode_code

FIXTURES_DIR = Path(__file__).parent / "fixtures"
MINIMAL_XML = "<PathOfBuilding2><Build level='1' className='Witch'/></PathOfBuilding2>"


@pytest.fixture(autouse=True)
def no_calcs_env(monkeypatch):
    """The flag and both overrides are off unless a test opts in."""
    for var in (calcs.FLAG_ENV, calcs.LUAJIT_ENV, calcs.POB_DIR_ENV):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def pob_dir(tmp_path):
    """A minimal PoB checkout layout: src/HeadlessWrapper.lua + src/Data."""
    pob = tmp_path / "pob"
    (pob / "src" / "Data").mkdir(parents=True)
    (pob / "src" / "HeadlessWrapper.lua").write_text("-- stub\n", encoding="utf-8")
    return pob


@pytest.fixture
def luajit(tmp_path):
    """A stand-in LuaJIT binary; only its existence is checked."""
    exe = tmp_path / "luajit"
    exe.write_text("", encoding="utf-8")
    return str(exe)


@pytest.fixture
def isolated_resource(monkeypatch, tmp_path):
    """Point RESOURCE_DIR at an empty dir so vendor/ defaults cannot leak in."""
    empty = tmp_path / "resource"
    empty.mkdir()
    monkeypatch.setattr(calcs, "RESOURCE_DIR", empty)
    return empty


def enable(monkeypatch, pob_dir=None, luajit=None):
    monkeypatch.setenv(calcs.FLAG_ENV, "1")
    if pob_dir is not None:
        monkeypatch.setenv(calcs.POB_DIR_ENV, str(pob_dir))
    if luajit is not None:
        monkeypatch.setenv(calcs.LUAJIT_ENV, luajit)


def fixture_output() -> str:
    return (FIXTURES_DIR / "pob_calcs_output.txt").read_text(encoding="utf-8")


def _response(status=200, text=""):
    resp = mock.Mock()
    resp.status_code = status
    resp.text = text
    return resp


# ------------------------------------------------------------ feature flag

def test_flag_is_off_by_default():
    assert is_enabled() is False
    status = availability()
    assert status["enabled"] is False
    assert status["available"] is False
    assert calcs.FLAG_ENV in status["reason"]


@pytest.mark.parametrize("value,expected", [
    ("1", True), ("true", True), ("ON", True), ("yes", True),
    ("", False), ("0", False), ("off", False), ("no", False), ("maybe", False),
])
def test_flag_accepts_only_explicit_true_values(monkeypatch, value, expected):
    monkeypatch.setenv(calcs.FLAG_ENV, value)
    assert is_enabled() is expected


def test_flag_off_probes_nothing(monkeypatch):
    def probe(*args, **kwargs):
        pytest.fail("the disk was probed while the feature flag is off")

    for target, name in ((calcs, "find_luajit"), (calcs, "find_pob_dir"), (calcs.shutil, "which")):
        monkeypatch.setattr(target, name, probe)
    status = availability()
    assert status["luajit"] is None and status["pob_dir"] is None
    assert status["available"] is False and calcs.FLAG_ENV in status["reason"]
    with pytest.raises(CalcsError, match=calcs.FLAG_ENV):
        calculate(MINIMAL_XML)


# ------------------------------------------------------------ skipping when missing

def test_calculate_skipped_cleanly_without_luajit(monkeypatch, pob_dir, tmp_path):
    enable(monkeypatch, pob_dir=pob_dir)  # flag on and PoB present, but no LuaJIT
    monkeypatch.setenv("PATH", str(tmp_path))
    status = availability()
    assert status["enabled"] is True
    assert status["available"] is False
    assert "LuaJIT" in status["reason"]
    with mock.patch("subprocess.run") as run:
        with pytest.raises(CalcsError, match="LuaJIT"):
            calculate(MINIMAL_XML)
    run.assert_not_called()


def test_calculate_skipped_cleanly_without_pob_dir(monkeypatch, luajit, isolated_resource):
    enable(monkeypatch, luajit=luajit)  # flag on and LuaJIT present, but no PoB checkout
    status = availability()
    assert status["available"] is False
    assert "Path of Building" in status["reason"]
    with mock.patch("subprocess.run") as run:
        with pytest.raises(CalcsError, match="Path of Building"):
            calculate(MINIMAL_XML)
    run.assert_not_called()


def test_calculate_skipped_cleanly_when_flag_off():
    # The autouse fixture removed the flag: nothing is found or run.
    with mock.patch("subprocess.run") as run:
        with pytest.raises(CalcsError, match=calcs.FLAG_ENV):
            calculate(MINIMAL_XML)
    run.assert_not_called()


def test_vendor_checkout_is_found_by_default(monkeypatch, tmp_path):
    vendor = tmp_path / "vendor" / "PathOfBuilding-PoE2"
    (vendor / "src" / "Data").mkdir(parents=True)
    (vendor / "src" / "HeadlessWrapper.lua").write_text("-- stub\n", encoding="utf-8")
    monkeypatch.setattr(calcs, "RESOURCE_DIR", tmp_path)
    assert calcs.find_pob_dir() == vendor


def test_pob_dir_without_data_is_rejected(monkeypatch, tmp_path):
    pob = tmp_path / "pob"
    (pob / "src").mkdir(parents=True)
    (pob / "src" / "HeadlessWrapper.lua").write_text("-- stub\n", encoding="utf-8")
    monkeypatch.setenv(calcs.POB_DIR_ENV, str(pob))
    assert calcs.find_pob_dir() is None


# ------------------------------------------------------------ output parsing

def test_parse_output_against_fixture():
    assert parse_calcs_output(fixture_output()) == {
        "dps": 1250000.5,
        "life": 4500,
        "combined_dps": 999999.0,
        "full_dps": 888888.0,
        "resists": {"fire": 75, "cold": 75, "lightning": 76, "chaos": -20},
    }


def test_parse_output_finds_the_marker_among_pob_noise():
    noisy = "PoB log line\nanother line\n" + fixture_output() + "\ntrailing line\n"
    assert parse_calcs_output(noisy)["dps"] == 1250000.5


def test_parse_output_missing_marker_is_an_error():
    with pytest.raises(CalcsError, match="did not return a result"):
        parse_calcs_output("just some log output", stderr="lua: boom", returncode=1)


def test_parse_output_pob_error_is_reported():
    payload = calcs.MARKER + json.dumps({"ok": False, "error": "the build could not be imported"})
    with pytest.raises(CalcsError, match="could not be imported"):
        parse_calcs_output(payload)


def test_parse_output_malformed_json_is_an_error():
    with pytest.raises(CalcsError, match="unreadable"):
        parse_calcs_output(calcs.MARKER + "{not json")


def test_missing_stats_are_null_not_invented():
    stats = parse_calcs_output(calcs.MARKER + json.dumps({"ok": True}))
    assert stats["dps"] is None and stats["life"] is None
    assert stats["resists"] == {"fire": None, "cold": None, "lightning": None, "chaos": None}


def test_non_numeric_values_are_null():
    payload = calcs.MARKER + json.dumps({"ok": True, "dps": "lots", "life": True, "resists": {"fire": "75%"}})
    stats = parse_calcs_output(payload)
    assert stats["dps"] is None and stats["life"] is None and stats["resists"]["fire"] is None


# ------------------------------------------------------------ full run (LuaJIT mocked)

def test_calculate_runs_luajit_and_parses_output(monkeypatch, pob_dir, luajit):
    enable(monkeypatch, pob_dir=pob_dir, luajit=luajit)
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"], seen["kwargs"] = cmd, kwargs
        seen["xml"] = Path(cmd[3]).read_text(encoding="utf-8")  # the build XML, as a temp file
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout=fixture_output(), stderr="")

    with mock.patch("subprocess.run", side_effect=fake_run):
        stats = calculate(MINIMAL_XML)

    assert seen["xml"] == MINIMAL_XML
    assert not Path(seen["cmd"][3]).exists()  # the temp file is cleaned up
    assert seen["cmd"][0] == luajit
    assert Path(seen["cmd"][1]).name == "pob_calcs.lua"
    assert Path(seen["cmd"][2]) == pob_dir
    assert seen["kwargs"]["cwd"] == str(pob_dir / "src")  # PoB's own headless convention
    assert seen["kwargs"]["timeout"] == calcs.CALCS_TIMEOUT_SECONDS
    assert seen["kwargs"]["stdin"] == subprocess.DEVNULL  # never block on a PoB prompt
    assert stats["dps"] == 1250000.5 and stats["resists"]["chaos"] == -20


def test_calculate_timeout_is_reported(monkeypatch, pob_dir, luajit):
    enable(monkeypatch, pob_dir=pob_dir, luajit=luajit)
    with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="luajit", timeout=60)):
        with pytest.raises(CalcsError, match="did not finish"):
            calculate(MINIMAL_XML, timeout=60)


def test_calculate_os_error_is_reported(monkeypatch, pob_dir, luajit):
    enable(monkeypatch, pob_dir=pob_dir, luajit=luajit)
    with mock.patch("subprocess.run", side_effect=OSError("nope")):
        with pytest.raises(CalcsError, match="could not be run"):
            calculate(MINIMAL_XML)


# ------------------------------------------------------------ the bundled Lua script

def test_lua_script_is_bundled_with_the_app():
    script = Path(calcs.__file__).resolve().parent.parent / "data" / "pob_calcs.lua"
    assert script.is_file()
    text = script.read_text(encoding="utf-8")
    assert "HeadlessWrapper" in text
    assert "loadBuildFromXML" in text
    assert "calcsTab" in text
    assert calcs.MARKER in text


# ------------------------------------------------------------ routes

@pytest.fixture
def client():
    from app.main import app
    return app.test_client()


def code():
    return encode_code(MINIMAL_XML)


def test_route_calcs_status_reports_disabled(client):
    body = client.get("/api/builds/calcs-status").get_json()
    assert body["enabled"] is False
    assert body["available"] is False
    assert calcs.FLAG_ENV in body["reason"]


def test_route_calcs_status_available(client, monkeypatch, pob_dir, luajit):
    enable(monkeypatch, pob_dir=pob_dir, luajit=luajit)
    body = client.get("/api/builds/calcs-status").get_json()
    assert body["available"] is True
    assert body["reason"] is None


def test_route_calcs_is_gated_and_does_no_work(client):
    # Disabled: 501 with the reason, and no decode or network call at all.
    with mock.patch("app.builds.pob.requests.get") as get:
        resp = client.post("/api/builds/calcs", json={"input": "https://pobb.in/AbC123"})
    assert resp.status_code == 501
    body = resp.get_json()
    assert calcs.FLAG_ENV in body["error"]
    assert body["enabled"] is False
    get.assert_not_called()


def test_route_calcs_requires_input(client):
    assert client.post("/api/builds/calcs", json={}).status_code == 400


def test_route_calcs_success(client, monkeypatch, pob_dir, luajit):
    enable(monkeypatch, pob_dir=pob_dir, luajit=luajit)
    done = subprocess.CompletedProcess(args=[], returncode=0, stdout=fixture_output(), stderr="")
    with mock.patch("subprocess.run", return_value=done):
        resp = client.post("/api/builds/calcs", json={"input": code()})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["dps"] == 1250000.5 and body["life"] == 4500
    assert body["resists"] == {"fire": 75, "cold": 75, "lightning": 76, "chaos": -20}


def test_route_calcs_accepts_pobbin_link(client, monkeypatch, pob_dir, luajit):
    enable(monkeypatch, pob_dir=pob_dir, luajit=luajit)
    done = subprocess.CompletedProcess(args=[], returncode=0, stdout=fixture_output(), stderr="")
    with mock.patch("app.builds.pob.requests.get", return_value=_response(200, code())), \
            mock.patch("subprocess.run", return_value=done):
        resp = client.post("/api/builds/calcs", json={"input": "https://pobb.in/AbC123"})
    assert resp.status_code == 200
    assert resp.get_json()["dps"] == 1250000.5


def test_route_calcs_bad_input(client, monkeypatch, pob_dir, luajit):
    enable(monkeypatch, pob_dir=pob_dir, luajit=luajit)
    resp = client.post("/api/builds/calcs", json={"input": "garbage!!"})
    assert resp.status_code == 400
    assert "base64" in resp.get_json()["error"]


def test_route_calcs_calc_error_is_502(client, monkeypatch, pob_dir, luajit):
    enable(monkeypatch, pob_dir=pob_dir, luajit=luajit)
    with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="luajit", timeout=60)):
        resp = client.post("/api/builds/calcs", json={"input": code()})
    assert resp.status_code == 502
    assert "did not finish" in resp.get_json()["error"]