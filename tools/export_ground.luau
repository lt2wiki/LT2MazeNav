--[[ Export Lumberland's drivable ground for road / off-road routing: every floor (not just the top one: caves,
tunnels, under the bridge) on a 4-stud grid, with its headroom, slope and what it is (road, bridge deck), the water
surface, the dynamite gates and the ferry's ordered routes.

Run in Studio (Edit mode, HttpService enabled) with a receiver listening on SERVER that saves each POST body to
<path>.json (tools/build_world.py's docstring); then: python tools/build_ground.py <that folder>
Read-only: it only casts rays. Never save the place afterwards.

Cell record (little-endian): u8 layers, i16 water surface (quarter studs; -32768 = none), u8 gate (0 = none, else
1 + index in gates.json), then per layer, top down: i16 floor y (quarter studs), u8 headroom (studs, 255 = open),
u8 normal.y * 255, u8 material code (materials.json), u8 flags (1 = road, 2 = lift bridge deck).
]]
local HS = game:GetService("HttpService")
local SERVER = "http://127.0.0.1:8767"
local X0, X1, Z0, Z1, STEP = -2300, 6000, -3800, 3650, 4
local MAX_LAYERS, LOWEST, TOP = 8, -60, 1000
local ROWS_PER_POST = 48

local SKIP_TOPS = {Region_Test = true, Region_Asia = true, Ad = true, VeryExpressionalSign = true, ["VIP!!!!"] = true,
	["Meshes/toy"] = true, Effects = true, LogModels = true, PlayerModels = true, Camera = true, Water = true}

-- the dynamite gates: boulders that block a way (Swamp, the Taiga cave) or fall across a gap (Mountainside)
local GATES = {workspace.Region_Swamp.BoulderRegen, workspace.Region_Main.BoulderRegen,
	workspace.Region_Mountainside.BoulderRegen}
local lift = workspace.Bridge.VerticalLiftBridge.Lift

local exclude, water = {}, {}
for _, c in ipairs(workspace:GetChildren()) do
	if SKIP_TOPS[c.Name] then table.insert(exclude, c) end
end
table.insert(exclude, workspace.Ferry.Ferry)                       -- the boat moves
for _, g in ipairs(GATES) do table.insert(exclude, g) end
for _, d in ipairs(workspace:GetDescendants()) do
	if d:IsA("BasePart") then
		if d.Material == Enum.Material.Water or d:IsDescendantOf(workspace.Water) then
			table.insert(water, d)
		elseif d.CanCollide and d.Transparency >= 0.95 then
			table.insert(exclude, d)                               -- invisible helpers (NPC roots, bounds)
		end
	elseif d:IsA("Humanoid") and d.Parent then
		table.insert(exclude, d.Parent)                            -- NPCs
	elseif d.Name == "ShopItems" then
		table.insert(exclude, d)
	end
end

local ground = RaycastParams.new()
ground.RespectCanCollide = true
ground.FilterType = Enum.RaycastFilterType.Exclude
ground.FilterDescendantsInstances = exclude
local wparams = RaycastParams.new()
wparams.FilterType = Enum.RaycastFilterType.Include
wparams.FilterDescendantsInstances = water
local gparams = RaycastParams.new()
gparams.FilterType = Enum.RaycastFilterType.Include
gparams.FilterDescendantsInstances = GATES

local DOWN, UP = Vector3.new(0, LOWEST - TOP - 10, 0), Vector3.new(0, 255, 0)
local materials, matIndex = {}, {}
local function matCode(m)
	local c = matIndex[m]
	if not c then
		table.insert(materials, m.Name)
		c = #materials
		matIndex[m] = c
	end
	return c
end
local function q(y) return math.clamp(math.floor(y * 4 + 0.5), -32767, 32767) end

local function post(name, tbl)
	for attempt = 1, 5 do
		local ok, err = pcall(function()
			HS:PostAsync(SERVER .. "/" .. name, HS:JSONEncode(tbl), Enum.HttpContentType.ApplicationJson)
		end)
		if ok then return end
		warn("post " .. name .. " failed: " .. tostring(err))
		task.wait(1)
	end
	error("could not post " .. name)
end

local nx = math.floor((X1 - X0) / STEP)
local nz = math.floor((Z1 - Z0) / STEP)

local function scanRow(z, b, at)
	for i = 0, nx - 1 do
		local x = X0 + (i + 0.5) * STEP
		local nAt = at
		buffer.writeu8(b, at, 0)
		local w = workspace:Raycast(Vector3.new(x, TOP, z), DOWN, wparams)
		buffer.writei16(b, at + 1, w and q(w.Position.Y) or -32768)
		local gh = workspace:Raycast(Vector3.new(x, TOP, z), DOWN, gparams)
		local gate = 0
		if gh then
			for k, g in ipairs(GATES) do
				if gh.Instance:IsDescendantOf(g) then gate = k end
			end
		end
		buffer.writeu8(b, at + 3, gate)
		at += 4
		local y, n = TOP, 0
		while n < MAX_LAYERS do
			local r = workspace:Raycast(Vector3.new(x, y, z), Vector3.new(0, LOWEST - y, 0), ground)
			if not r then break end
			local fy = r.Position.Y
			local up = workspace:Raycast(Vector3.new(x, fy + 0.2, z), UP, ground)
			local head = up and math.clamp(math.floor(up.Position.Y - fy), 0, 254) or 255
			local inst = r.Instance
			local flags = (inst.Name == "Road" and 1 or 0) + (inst:IsDescendantOf(lift) and 2 or 0)
			buffer.writei16(b, at, q(fy))
			buffer.writeu8(b, at + 2, head)
			buffer.writeu8(b, at + 3, math.clamp(math.floor(r.Normal.Y * 255 + 0.5), 0, 255))
			buffer.writeu8(b, at + 4, matCode(r.Material))
			buffer.writeu8(b, at + 5, flags)
			at += 6
			n += 1
			y = fy - 0.05            -- a ray that starts inside a part doesn't hit it: the next floor down
		end
		buffer.writeu8(b, nAt, n)
	end
	return at
end

local function run()
	local t0 = os.clock()
	local row = 0
	while row < nz do
		local rows = math.min(ROWS_PER_POST, nz - row)
		local b = buffer.create(rows * nx * (4 + 6 * MAX_LAYERS))
		local at = 0
		for k = 0, rows - 1 do
			at = scanRow(Z0 + (row + k + 0.5) * STEP, b, at)
			if k % 8 == 7 then task.wait() end
		end
		local out = buffer.create(at)
		buffer.copy(out, 0, b, 0, at)
		post(("ground_%05d"):format(row), {row0 = row, rows = rows, data = out})
		row += rows
	end
	-- gates, ferry routes (ordered by their Num values, as FerryMaster does), materials, grid
	local gates = {}
	for k, g in ipairs(GATES) do
		local p = g.Boulder
		gates[k] = {name = g:GetFullName(), regen = g:GetAttribute("RegenTime"), c = {p.Position.X, p.Position.Y, p.Position.Z},
			s = {p.Size.X, p.Size.Y, p.Size.Z}, cf = {p.CFrame:GetComponents()}}
	end
	local function trip(m)
		local pts = {}
		for _, v in ipairs(m:GetChildren()) do
			if v:FindFirstChild("Num") and v:IsA("BasePart") then
				table.insert(pts, {n = v.Num.Value, p = {v.Position.X, v.Position.Y, v.Position.Z}})
			end
		end
		table.sort(pts, function(a, b2) return a.n < b2.n end)
		return pts
	end
	post("meta", {x0 = X0, z0 = Z0, step = STEP, nx = nx, nz = nz, materials = materials, gates = gates,
		ferry = {TripOver = trip(workspace.Ferry.TripOver), TripBack = trip(workspace.Ferry.TripBack)},
		seconds = os.clock() - t0})
end

task.spawn(function()
	local ok, err = pcall(run)
	if not ok then post("error", {err = tostring(err)}) end
end)
return ("scanning %d x %d cells in the background"):format(nx, nz)
