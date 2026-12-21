-- Optional Path of Building recalculation (Phase 7b of poe2-stash-assistant).
--
-- Usage:  luajit pob_calcs.lua <pob_dir> <build_xml_path>
--         Run with the working directory set to <pob_dir>/src, because
--         HeadlessWrapper loads _SimpleGraphic.def.lua and Launch.lua by
--         relative path. app/builds/calcs.py does this; it matches PoB's own
--         headless convention (its CI runs "cd src; luajit HeadlessWrapper.lua").
--
-- Loads PoB's src/HeadlessWrapper.lua, imports the build XML, recalculates,
-- and prints ONE line on stdout:
--   __POB_CALCS_JSON__{"ok":true,"dps":N,"life":N,"combined_dps":N,
--                      "full_dps":N,"resists":{"fire":N,"cold":N,
--                      "lightning":N,"chaos":N}}
-- or __POB_CALCS_JSON__{"ok":false,"error":"..."} (exit code 1) when anything
-- goes wrong. Stats PoB did not produce stay null: we never invent a number.
--
-- Stat names follow PoB's own output table (build.calcsTab.mainOutput), the
-- same names PoB writes into export codes as PlayerStat.

local pob_dir, xml_path = arg[1], arg[2]

local function escape(s)
	s = tostring(s)
	s = s:gsub("\\", "\\\\"):gsub('"', '\\"'):gsub("\n", "\\n"):gsub("\r", "\\r"):gsub("\t", "\\t")
	s = s:gsub("%c", function(c) return string.format("\\u%04x", c:byte()) end)
	return s
end

local function num(v)
	if type(v) == "number" and v == v and v ~= math.huge and v ~= -math.huge then
		return string.format("%.14g", v)
	end
	return "null"
end

local function fail(msg)
	io.write('__POB_CALCS_JSON__{"ok":false,"error":"' .. escape(msg) .. '"}\n')
	os.exit(1)
end

if not pob_dir or not xml_path then
	fail("usage: luajit pob_calcs.lua <pob_dir> <build_xml_path>")
end

-- 1. Read the build XML from disk (a file path avoids command-line limits).
local file, open_err = io.open(xml_path, "rb")
if not file then
	fail("cannot read the build file: " .. tostring(open_err))
end
local xml = file:read("*a")
file:close()
if not xml or xml == "" then
	fail("the build file is empty")
end

-- 2. Start PoB headlessly.
local wrapper = pob_dir .. "/src/HeadlessWrapper.lua"
local check = io.open(wrapper, "rb")
if not check then
	fail("Path of Building was not found at: " .. pob_dir .. " (expected src/HeadlessWrapper.lua)")
end
check:close()

local started, start_err = pcall(dofile, wrapper)
if not started then
	fail("Path of Building failed to start: " .. tostring(start_err))
end
if type(build) ~= "table" then
	fail("Path of Building did not start (its output should say why)")
end

-- 3. Import the build and recalculate (loadBuildFromXML runs a frame).
local loaded, load_err = pcall(loadBuildFromXML, xml, "poe2-stash-assistant")
if not loaded then
	fail("the build could not be imported: " .. tostring(load_err))
end

-- 4. Read the results.
local calcs_tab = build.calcsTab
local output = calcs_tab and calcs_tab.mainOutput
if type(output) ~= "table" then
	fail("Path of Building produced no calculations for this build")
end

-- 5. Print the stats we promised: DPS, life, resists.
io.write('__POB_CALCS_JSON__{"ok":true,"dps":' .. num(output.TotalDPS or output.CombinedDPS or output.FullDPS)
	.. ',"life":' .. num(output.Life or output.MaxLife)
	.. ',"combined_dps":' .. num(output.CombinedDPS)
	.. ',"full_dps":' .. num(output.FullDPS)
	.. ',"resists":{"fire":' .. num(output.FireResist)
	.. ',"cold":' .. num(output.ColdResist)
	.. ',"lightning":' .. num(output.LightningResist)
	.. ',"chaos":' .. num(output.ChaosResist) .. '}}\n')