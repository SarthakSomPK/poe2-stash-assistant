"""Phase 3: PoB decoding, pobb.in fetch, profile persistence and routes."""
import base64
import json
import zlib
from unittest import mock

import pytest
import requests

from app import profile as profile_store
from app.builds import pob
from app.builds.pob import BuildImportError, decode_code, encode_code, import_input, parse_item_text

# Modelled on the PoB-PoE2 export (Modules/Build.lua, ItemsTab.lua, SkillsTab.lua, PassiveSpec.lua).
FIXTURE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
  <Build level="92" targetVersion="0_1" className="Sorceress" ascendClassName="Stormweaver" mainSocketGroup="2" viewMode="TREE">
    <PlayerStat stat="Life" value="1450"/>
    <PlayerStat stat="EnergyShield" value="5120"/>
    <PlayerStat stat="FireResist" value="75"/>
    <PlayerStat stat="ColdResist" value="75"/>
    <PlayerStat stat="LightningResist" value="76"/>
    <PlayerStat stat="ChaosResist" value="-20"/>
    <PlayerStat stat="Str" value="45"/>
    <PlayerStat stat="Dex" value="60"/>
    <PlayerStat stat="Int" value="310"/>
    <PlayerStat stat="TotalDPS" value="1250000.5"/>
  </Build>
  <Skills activeSkillSet="1">
    <SkillSet id="1">
      <Skill enabled="true" label="Defence" slot="Body Armour">
        <Gem nameSpec="Spark" skillId="SparkPlayer" level="20" quality="0" enabled="true"/>
      </Skill>
      <Skill enabled="true" label="Main" slot="Weapon 1">
        <Gem nameSpec="Lightning Conduit" skillId="LightningConduitPlayer" level="20" quality="20" enabled="true"/>
        <Gem nameSpec="Chain I Support" skillId="SupportChainPlayer" level="1" quality="0" enabled="true"/>
      </Skill>
    </SkillSet>
  </Skills>
  <Tree activeSpec="1">
    <Spec title="Bossing" treeVersion="0_3" classId="3" ascendClassId="1" nodes="100,200,300" masteryEffects="{1,2}">
      <URL>https://example.invalid/tree</URL>
    </Spec>
  </Tree>
  <Items activeItemSet="1">
    <Item id="1">Rarity: RARE
Doom Crown
Hunter Hood
Unique ID: abc123
Item Level: 82
Quality: 10
LevelReq: 65
Implicits: 1
{tags:life}+40 to maximum Life
{range:0.5}+110 to maximum Energy Shield
{crafted}+12% to Fire Resistance
10% increased Cast Speed</Item>
    <Item id="2">Rarity: UNIQUE
Atziri's Disfavour
Vaal Cleaver
Item Level: 75
Implicits: 0
+30% to Critical Damage Bonus</Item>
    <ItemSet id="1" useSecondWeaponSet="false">
      <Slot name="Helmet" itemId="1"/>
      <Slot name="Weapon 1" itemId="2"/>
      <Slot name="Body Armour" itemId="0"/>
    </ItemSet>
  </Items>
</PathOfBuilding2>
"""


@pytest.fixture
def code():
    return encode_code(FIXTURE_XML)


def test_round_trip_reads_character_skills_items_tree(code):
    build = import_input(code).to_dict()
    assert build["class"] == "Sorceress"
    assert build["ascendancy"] == "Stormweaver"
    assert build["level"] == 92
    assert build["main_skill"] == "Lightning Conduit"
    assert build["name"] == "Bossing"
    assert build["source"] == {"type": "code", "ref": ""}

    assert [s["label"] for s in build["skills"]] == ["Defence", "Main"]
    gems = build["skills"][1]["gems"]
    assert gems[0] == {"name": "Lightning Conduit", "level": 20, "quality": 20, "support": False}
    assert gems[1]["support"] is True

    assert build["tree"]["version"] == "0_3"
    assert build["tree"]["nodes"] == [100, 200, 300]

    slots = {i["slot"]: i for i in build["items"]}
    assert set(slots) == {"Helmet", "Weapon 1"}  # itemId 0 is an empty slot
    helm = slots["Helmet"]
    assert (helm["rarity"], helm["name"], helm["base"], helm["item_level"]) == ("Rare", "Doom Crown", "Hunter Hood", 82)
    assert helm["implicits"] == ["+40 to maximum Life"]
    assert helm["explicits"] == ["+110 to maximum Energy Shield", "+12% to Fire Resistance", "10% increased Cast Speed"]
    assert slots["Weapon 1"]["rarity"] == "Unique"


def test_stats_and_requirements_come_from_export(code):
    build = import_input(code).to_dict()
    assert build["stats"]["Life"] == 1450
    assert build["stats"]["TotalDPS"] == 1250000.5
    assert build["requirements"]["int"] == 310
    assert build["requirements"]["resists"]["chaos"] == -20
    assert any("not recalculated" in u for u in build["unsupported"])
    assert any("Passive node names" in u for u in build["unsupported"])


def test_missing_stats_are_marked_unsupported_not_invented():
    xml = FIXTURE_XML.replace('<PlayerStat stat="Life" value="1450"/>', "")
    stripped = "\n".join(line for line in xml.splitlines() if "PlayerStat" not in line)
    build = import_input(encode_code(stripped)).to_dict()
    assert build["stats"] == {}
    assert build["requirements"] == {}
    assert any("re-export" in u for u in build["unsupported"])


def test_decode_tolerates_missing_padding_and_whitespace(code):
    messy = "\n  " + code.rstrip("=") + "  \r\n"
    assert decode_code(messy) == FIXTURE_XML


def test_decode_accepts_standard_base64_alphabet():
    xml = "<PathOfBuilding2><Build level='1'/></PathOfBuilding2>"
    std = base64.b64encode(zlib.compress(xml.encode())).decode()
    assert decode_code(std) == xml


@pytest.mark.parametrize("bad", [
    "", "   ", "not base64 !!!", base64.b64encode(b"plain text not zlib").decode(),
])
def test_malformed_codes_raise_clear_error(bad):
    with pytest.raises(BuildImportError):
        import_input(bad)


def test_truncated_code_raises(code):
    with pytest.raises(BuildImportError):
        import_input(code[: len(code) // 2])


def test_non_pob_xml_is_rejected():
    with pytest.raises(BuildImportError, match="not a Path of Building build"):
        import_input(encode_code("<html><body/></html>"))
    with pytest.raises(BuildImportError, match="not Path of Building XML"):
        import_input(encode_code("<<<not xml"))


def test_parse_item_text_magic_and_normal():
    magic = parse_item_text("Rarity: MAGIC\nSturdy Ring of Fire\nItem Level: 40\nImplicits: 0\n+10% to Fire Resistance", "Ring 1")
    assert (magic.rarity, magic.name, magic.base, magic.item_level) == ("Magic", "Sturdy Ring of Fire", "", 40)
    assert magic.explicits == ["+10% to Fire Resistance"]
    normal = parse_item_text("Rarity: NORMAL\nHunter Hood\nItem Level: 10", "Helmet")
    assert normal.base == "Hunter Hood"


# ------------------------------------------------------------ pobb.in

def _response(status=200, text=""):
    resp = mock.Mock()
    resp.status_code = status
    resp.text = text
    return resp


@pytest.mark.parametrize("url,raw", [
    ("https://pobb.in/AbC123", "https://pobb.in/AbC123/raw"),
    ("https://pobb.in/AbC123/", "https://pobb.in/AbC123/raw"),
    ("http://www.pobb.in/AbC123/raw", "https://pobb.in/AbC123/raw"),
    ("https://pobb.in/u/someone/AbC123", "https://pobb.in/u/someone/AbC123/raw"),
])
def test_pobbin_url_parsing(url, raw):
    assert pob._pobb_raw_url(url) == raw


def test_pobbin_fetch_uses_raw_endpoint_user_agent_and_timeout(code):
    with mock.patch("app.builds.pob.requests.get", return_value=_response(200, code)) as get:
        build = import_input("https://pobb.in/AbC123")
    args, kwargs = get.call_args
    assert args[0] == "https://pobb.in/AbC123/raw"
    assert kwargs["headers"]["User-Agent"] == "poe2-stash-assistant"
    assert kwargs["timeout"] > 0
    assert build.source == {"type": "pobb.in", "ref": "https://pobb.in/AbC123"}


@pytest.mark.parametrize("url", [
    "https://maxroll.gg/poe2/build-guides/some-build",
    "https://mobalytics.gg/poe-2/builds/x",
    "https://evil.example/pobb.in/AbC123",
    "https://pobb.in.evil.example/AbC123",
    "https://pobb.in/a/b/c/d",
    "ftp://pobb.in/AbC123",
])
def test_other_sites_are_rejected_without_network(url):
    with mock.patch("app.builds.pob.requests.get") as get:
        with pytest.raises(BuildImportError, match="copy its Path of Building code"):
            import_input(url)
    get.assert_not_called()


def test_pobbin_errors_are_clear():
    with mock.patch("app.builds.pob.requests.get", return_value=_response(404)):
        with pytest.raises(BuildImportError, match="no build"):
            import_input("https://pobb.in/zzz")
    with mock.patch("app.builds.pob.requests.get", return_value=_response(500)):
        with pytest.raises(BuildImportError, match="500"):
            import_input("https://pobb.in/zzz")
    with mock.patch("app.builds.pob.requests.get", side_effect=requests.ConnectionError("down")):
        with pytest.raises(BuildImportError, match="Could not reach pobb.in"):
            import_input("https://pobb.in/zzz")


# ------------------------------------------------------------ profile

@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(profile_store, "CACHE_DIR", tmp_path)
    return tmp_path


def valid_profile(**over):
    base = {"account": "Name#1234", "league": "Standard", "class": "Witch", "ascendancy": "Infernalist",
            "level": 80, "budget_chaos": 150.5, "build": None}
    base.update(over)
    return base


def test_profile_default_when_missing(data_dir):
    assert profile_store.load_profile() == profile_store.default_profile()


def test_profile_persists_round_trip(data_dir):
    build = {"source": {"type": "custom", "ref": ""}, "name": "Mine", "main_skill": "Spark"}
    saved = profile_store.save_profile(valid_profile(build=build))
    assert (data_dir / "profile.json").exists()
    assert profile_store.load_profile() == saved
    assert saved["build"]["main_skill"] == "Spark"


def test_corrupt_profile_file_falls_back_to_default(data_dir):
    (data_dir / "profile.json").write_text("{nope", encoding="utf-8")
    assert profile_store.load_profile() == profile_store.default_profile()


@pytest.mark.parametrize("over,msg", [
    ({"class": "Necromancer"}, "Unknown class"),
    ({"ascendancy": "Titan"}, "not an ascendancy of Witch"),
    ({"class": "", "ascendancy": "Titan"}, "Choose a class"),
    ({"level": 0}, "Level"),
    ({"level": 101}, "Level"),
    ({"level": "80"}, "Level"),
    ({"level": True}, "Level"),
    ({"budget_chaos": -1}, "Budget"),
    ({"budget_chaos": "lots"}, "Budget"),
    ({"build": "x"}, "build"),
    ({"build": {"source": {"type": "scraped"}}}, "source type"),
    ({"account": 5}, "account"),
])
def test_profile_validation(data_dir, over, msg):
    with pytest.raises(profile_store.ProfileError, match=msg):
        profile_store.save_profile(valid_profile(**over))
    assert not (data_dir / "profile.json").exists()


def test_profile_allows_zero_budget_and_empty_class(data_dir):
    saved = profile_store.save_profile({"class": "", "level": 1, "budget_chaos": 0})
    assert saved["budget_chaos"] == 0 and saved["class"] == ""


# ------------------------------------------------------------ routes

@pytest.fixture
def client(data_dir):
    from app.main import app
    return app.test_client()


def test_route_profile_get_put(client):
    assert client.get("/api/profile").get_json()["level"] == 1
    resp = client.put("/api/profile", json=valid_profile())
    assert resp.status_code == 200
    assert client.get("/api/profile").get_json()["class"] == "Witch"


def test_route_profile_put_rejects_bad_input(client):
    resp = client.put("/api/profile", json=valid_profile(level=500))
    assert resp.status_code == 400 and "Level" in resp.get_json()["error"]
    assert client.put("/api/profile", data="not json").status_code == 400


def test_route_import_code(client, code):
    resp = client.post("/api/builds/import", json={"input": code})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["class"] == "Sorceress" and body["main_skill"] == "Lightning Conduit"


def test_route_import_errors(client):
    assert client.post("/api/builds/import", json={"input": "garbage!!"}).status_code == 400
    assert client.post("/api/builds/import", json={}).status_code == 400
    resp = client.post("/api/builds/import", json={"input": "https://maxroll.gg/poe2/x"})
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "Open the guide, copy its Path of Building code and paste it here."


def test_route_import_pobbin_mocked(client, code):
    with mock.patch("app.builds.pob.requests.get", return_value=_response(200, code)):
        resp = client.post("/api/builds/import", json={"input": "https://pobb.in/AbC123"})
    assert resp.status_code == 200
    assert resp.get_json()["source"]["type"] == "pobb.in"


def test_imported_build_can_be_stored_in_profile(client, code):
    build = client.post("/api/builds/import", json={"input": code}).get_json()
    build["source"] = {"type": "import", "ref": ""}
    assert client.put("/api/profile", json=valid_profile(build=build)).status_code == 200
    assert json.dumps(client.get("/api/profile").get_json()["build"]["tree"]["nodes"]) == "[100, 200, 300]"
