-- -----------------------------------------------------
-- Custom overrides (nouven) — loaded last, not overwritten on update
-- -----------------------------------------------------

-- Autostart additions
hl.on("hyprland.start", function()
	hl.exec_cmd("fcitx5 &") -- Vietnamese input method
	hl.exec_cmd("swayosd-server") -- brightness/volume OSD
	hl.exec_cmd("hyprctl setcursor ArcStarry-cursors 24") -- custom cursor (override Bibata)
end)

-- Behaviour
hl.config({
	binds = {
		workspace_back_and_forth = true,
	},
	general = {
		gaps_out = 4,
		gaps_in = 5,
	},
	decoration = {
		blur = {
			size = 0,
			passes = 0,
		},
	},
	-- Auto HDR on fullscreen (Chrome) blanks and dims the SDR laptop panel
	render = {
		cm_auto_hdr = 0,
	},
})

-- Spotify window transparency
hl.window_rule({
	name = "spotify-opacity",
	match = { class = "Spotify" },
	opacity = "0.85 0.80",
})

-- Window group styling
hl.config({
	group = {
		col = {
			border_active = primary,
			border_inactive = surface_variant,
		},
		groupbar = {
			enabled = true,
			font_family = "JetBrains Mono Nerd Font",
			font_size = 11,
			height = 16,
			gaps_out = 0,
			keep_upper_gap = false,
			render_titles = true,
			scrolling = true,
			text_color = on_primary_container,
			col = {
				active = primary_container,
				inactive = surface_container,
			},
		},
	},
})

-- Workspace switch animation
hl.animation({ leaf = "workspaces", enabled = true, speed = 7, bezier = "menu_decel", style = "slidefade 20%" })
hl.animation({ leaf = "specialWorkspace", enabled = true, speed = 4, bezier = "menu_decel", style = "slidefadevert 20%" })

-- Special workspace: distinct border so it is not mistaken for a normal workspace
hl.window_rule({
	name = "special-border",
	match = { workspace = "s[true]" },
	border_color = "rgba(ff6b35ff)",
})
