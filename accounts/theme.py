"""Per-user accent colour: the exact colour the user picks, plus matching shades and a readable text colour on top."""

import re

DEFAULT_ACCENT = "#2b4f8a"
ACCENT_PRESETS = [
    ("Azul tinta", DEFAULT_ACCENT),
    ("Verde jade", "#1f7a62"),
    ("Granate", "#8c2a3c"),
    ("Bermellón", "#d23c24"),
    ("Ámbar", "#9a6a12"),
    ("Sakura", "#b44d6e"),
    ("Grafito", "#3d4451"),
]
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# Light-mode card colour, used to tint the soft accent background.
LIGHT_SURFACE = (255, 253, 247)


def _rgb(hex_color: str) -> tuple[int, int, int]:
    return tuple(int(hex_color[i : i + 2], 16) for i in (1, 3, 5))


def _hex(rgb) -> str:
    return "#" + "".join(f"{round(c):02x}" for c in rgb)


def _luminance(rgb) -> float:
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _mix(rgb, target, amount: float):
    return tuple(c + (t - c) * amount for c, t in zip(rgb, target, strict=True))


def _on(rgb) -> str:
    return "#ffffff" if contrast(rgb, (255, 255, 255)) >= contrast(rgb, (11, 11, 13)) else "#0b0b0d"


def accent_css(hex_color: str) -> str:
    """CSS overriding the accent variables of app.css with the user's exact colour, in both colour schemes."""
    if not hex_color or not HEX_RE.match(hex_color):
        return ""
    c = _rgb(hex_color)
    exact = _hex(c)
    on = _on(c)
    light_vars = (
        f"--accent:{exact};--accent-2:{_hex(_mix(c, (0, 0, 0), .15))};"
        f"--accent-soft:{_hex(_mix(LIGHT_SURFACE, c, .14))};--on-accent:{on};"
    )
    r, g, b = c
    dark_vars = (
        f"--accent:{exact};--accent-2:{_hex(_mix(c, (255, 255, 255), .15))};"
        f"--accent-soft:rgba({r},{g},{b},.18);--on-accent:{on};"
    )
    return (
        f":root{{{light_vars}}}"
        f"@media (prefers-color-scheme: dark){{:root:not([data-theme=\"light\"]){{{dark_vars}}}}}"
        f":root[data-theme=\"dark\"]{{{dark_vars}}}"
    )
