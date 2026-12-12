"""The in-game HUD's colours (minimap, turn-by-turn box, big map) for each of the app's themes, so the window and
the map over Roblox look like one thing. Colours are (r, g, b, a) floats; a fill may also be a vertical gradient,
("grad", top, bottom), which both painters (mac_overlay, qt_overlay) understand.

Themes: "day" and "night" (glossy Frutiger Aero), "map" (the dark, flat look the GPS was first drawn in) and
"glass" (macOS Liquid Glass: the panels are real system glass, see mac_overlay; elsewhere a translucent fill)."""

THEMES = ("day", "night", "map", "glass")
NAMES = {"day": "Frutiger day", "night": "Frutiger night", "map": "GPS", "glass": "Liquid Glass"}

SYSTEM_DARK = False          # set by the app from the system's appearance (Liquid Glass follows it)


def _g(top, bottom):
    return ("grad", top, bottom)


_DAY = {
    "panel": _g((0.98, 0.995, 1.0, 1), (0.83, 0.93, 0.985, 1)),
    "edge": (1, 1, 1, 0.95),
    "text": (0.05, 0.22, 0.32, 1), "dim": (0.22, 0.40, 0.50, 1),
    "button": _g((1, 1, 1, 1), (0.80, 0.91, 0.98, 1)), "button_edge": (0.42, 0.68, 0.85, 0.95),
    "glyph": (0.07, 0.30, 0.45, 1), "glyph_off": (0.07, 0.30, 0.45, 0.30),
    "accent": _g((0.50, 0.82, 1.0, 1), (0.10, 0.52, 0.88, 1)), "on_accent": (1, 1, 1, 1),
    "puck": (0.10, 0.52, 0.88, 1), "puck_edge": (1, 1, 1, 0.95),
    "chip": (1, 1, 1, 0.82), "chip_text": (0.05, 0.22, 0.32, 1),
    "field": (1, 1, 1, 0.95), "field_edge": (0.42, 0.68, 0.85, 0.95), "field_focus": (0.12, 0.56, 0.84, 1),
    "menu": (0.97, 0.99, 1.0, 0.98), "menu_sel": (0.12, 0.56, 0.84, 1), "menu_sel_text": (1, 1, 1, 1),
    "radius": 16, "label_shadow": (0, 0, 0, 0.7),
}
_NIGHT = {
    "panel": _g((0.13, 0.24, 0.37, 1), (0.04, 0.10, 0.18, 1)),
    "edge": (0.55, 0.80, 1.0, 0.40),
    "text": (0.93, 0.97, 1.0, 1), "dim": (0.64, 0.78, 0.90, 1),
    "button": _g((0.24, 0.38, 0.53, 1), (0.08, 0.17, 0.28, 1)), "button_edge": (0.52, 0.78, 1.0, 0.50),
    "glyph": (0.92, 0.97, 1.0, 1), "glyph_off": (0.92, 0.97, 1.0, 0.30),
    "accent": _g((0.32, 0.72, 1.0, 1), (0.04, 0.40, 0.78, 1)), "on_accent": (1, 1, 1, 1),
    "puck": (0.18, 0.62, 1.0, 1), "puck_edge": (1, 1, 1, 0.95),
    "chip": (0.03, 0.09, 0.16, 0.72), "chip_text": (0.93, 0.97, 1.0, 1),
    "field": (0.03, 0.09, 0.16, 0.85), "field_edge": (0.52, 0.78, 1.0, 0.50), "field_focus": (0.35, 0.75, 1.0, 1),
    "menu": (0.06, 0.13, 0.22, 0.98), "menu_sel": (0.18, 0.55, 0.92, 1), "menu_sel_text": (1, 1, 1, 1),
    "radius": 16, "label_shadow": (0, 0, 0, 0.75),
}
_MAP = {
    "panel": (0.07, 0.08, 0.10, 0.90),
    "edge": (1, 1, 1, 0.16),
    "text": (1, 1, 1, 1), "dim": (0.90, 0.93, 0.96, 1),
    "button": (0.16, 0.17, 0.20, 0.92), "button_edge": (1, 1, 1, 0.32),
    "glyph": (1, 1, 1, 1), "glyph_off": (1, 1, 1, 0.35),
    "accent": (0.10, 0.62, 1.00, 1.0), "on_accent": (1, 1, 1, 1),
    "puck": (0.08, 0.09, 0.11, 0.95), "puck_edge": (1, 1, 1, 0.9),
    "chip": (0, 0, 0, 0.50), "chip_text": (1, 1, 1, 1),
    "field": (0.12, 0.13, 0.16, 0.95), "field_edge": (1, 1, 1, 0.22), "field_focus": (0.10, 0.62, 1.00, 1.0),
    "menu": (0.09, 0.10, 0.12, 0.98), "menu_sel": (0.10, 0.62, 1.00, 1.0), "menu_sel_text": (1, 1, 1, 1),
    "radius": 14, "label_shadow": (0, 0, 0, 0.75),
}
_GLASS_DARK = {
    "panel": (0.10, 0.10, 0.12, 0.55), "glass": True,
    "edge": (1, 1, 1, 0.28),
    "text": (1, 1, 1, 1), "dim": (0.88, 0.90, 0.94, 1),
    "button": (1, 1, 1, 0.16), "button_edge": (1, 1, 1, 0.38),
    "glyph": (1, 1, 1, 1), "glyph_off": (1, 1, 1, 0.35),
    "accent": (0.04, 0.52, 1.0, 0.92), "on_accent": (1, 1, 1, 1),
    "puck": (0.04, 0.52, 1.0, 1), "puck_edge": (1, 1, 1, 0.95),
    "chip": (0, 0, 0, 0.40), "chip_text": (1, 1, 1, 1),
    "field": (1, 1, 1, 0.12), "field_edge": (1, 1, 1, 0.30), "field_focus": (0.25, 0.62, 1.0, 1),
    "menu": (0.13, 0.13, 0.15, 0.96), "menu_sel": (0.04, 0.52, 1.0, 1), "menu_sel_text": (1, 1, 1, 1),
    "radius": 20, "label_shadow": (0, 0, 0, 0.7),
}
_GLASS_LIGHT = dict(_GLASS_DARK, **{
    "panel": (0.96, 0.97, 0.99, 0.60),
    "edge": (1, 1, 1, 0.85),
    "text": (0.08, 0.09, 0.11, 1), "dim": (0.28, 0.30, 0.34, 1),
    "button": (1, 1, 1, 0.55), "button_edge": (1, 1, 1, 0.9),
    "glyph": (0.08, 0.09, 0.11, 1), "glyph_off": (0.08, 0.09, 0.11, 0.30),
    "chip": (1, 1, 1, 0.70), "chip_text": (0.08, 0.09, 0.11, 1),
    "field": (1, 1, 1, 0.55), "field_edge": (1, 1, 1, 0.9), "field_focus": (0.04, 0.48, 0.96, 1),
    "menu": (0.97, 0.97, 0.98, 0.97),
})


def current(settings):
    """The theme the settings pick (Liquid Glass only on macOS; anything unknown is "day")."""
    import sys
    try:
        t = settings.get("theme", "day")
    except AttributeError:
        t = "day"
    if t == "glass" and sys.platform != "darwin":
        t = "day"
    return t if t in THEMES else "day"


def palette(settings):
    t = current(settings)
    if t == "glass":
        return _GLASS_DARK if SYSTEM_DARK else _GLASS_LIGHT
    return {"day": _DAY, "night": _NIGHT, "map": _MAP}[t]


def with_alpha(fill, a):
    """A fill (colour or gradient) at alpha a."""
    if fill and fill[0] == "grad":
        return ("grad", fill[1][:3] + (a,), fill[2][:3] + (a,))
    return fill[:3] + (a,)
