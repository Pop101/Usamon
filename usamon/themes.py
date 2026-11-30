from dataclasses import dataclass

DEFAULT_THEME = "plum-peach"


@dataclass(frozen=True)
class Palette:
    name: str
    backdrop: str
    panel: str
    hover: str
    text: str
    muted: str
    accent: str
    warning: str
    critical: str
    track: str


THEMES = {
    "plum-peach": Palette(
        name="Plum & Peach",
        backdrop="#291d2e",
        panel="#3a293f",
        hover="#685064",
        text="#fff2e9",
        muted="#ddc8d2",
        accent="#ffba9d",
        warning="#f9ce83",
        critical="#ffa6bb",
        track="#5a425b",
    ),
    "ember": Palette(
        name="Ember",
        backdrop="#291412",
        panel="#3d201b",
        hover="#5b3027",
        text="#fff3e8",
        muted="#efc8b8",
        accent="#ffad73",
        warning="#ffd27d",
        critical="#ff9ba1",
        track="#654238",
    ),
    "pine": Palette(
        name="Pine",
        backdrop="#13251e",
        panel="#20372c",
        hover="#344a3c",
        text="#f3f8ea",
        muted="#c8dccc",
        accent="#a8df9c",
        warning="#f7d68b",
        critical="#ffb5aa",
        track="#425b49",
    ),
    "deep-sea": Palette(
        name="Deep Sea",
        backdrop="#0c232d",
        panel="#153744",
        hover="#2b505b",
        text="#ecfcff",
        muted="#bad9e0",
        accent="#78e6da",
        warning="#f8d68a",
        critical="#ffaaba",
        track="#3b626a",
    ),
    "graphite": Palette(
        name="Graphite",
        backdrop="#171817",
        panel="#272927",
        hover="#434643",
        text="#f9fbf4",
        muted="#cbd3c9",
        accent="#c7ddc8",
        warning="#f6cf7f",
        critical="#ffadb1",
        track="#484e49",
    ),
    "amethyst": Palette(
        name="Amethyst",
        backdrop="#211a3a",
        panel="#312752",
        hover="#4a4172",
        text="#f9f5ff",
        muted="#ded5f4",
        accent="#c4b7ff",
        warning="#ffdb8f",
        critical="#ffadc9",
        track="#594b80",
    ),
    "rosewood": Palette(
        name="Rosewood",
        backdrop="#2f1723",
        panel="#472132",
        hover="#663148",
        text="#fff3f6",
        muted="#edcad8",
        accent="#ffb0cb",
        warning="#ffd292",
        critical="#ffaaa7",
        track="#703e52",
    ),
    "solar-gold": Palette(
        name="Solar Gold",
        backdrop="#29200f",
        panel="#3e3016",
        hover="#58451f",
        text="#fff8e4",
        muted="#e3d5aa",
        accent="#ffd373",
        warning="#ffbf82",
        critical="#ffaba4",
        track="#614e28",
    ),
    "paper": Palette(
        name="Paper",
        backdrop="#ded0b8",
        panel="#faf0de",
        hover="#ebd8b6",
        text="#2f261a",
        muted="#514131",
        accent="#843623",
        warning="#684600",
        critical="#921f41",
        track="#dbc7a6",
    ),
    "glacier": Palette(
        name="Glacier",
        backdrop="#c5dce7",
        panel="#eaf7fc",
        hover="#cce7f0",
        text="#182b38",
        muted="#3b4c58",
        accent="#045771",
        warning="#745000",
        critical="#8b2356",
        track="#b8d9e5",
    ),
    "mint": Palette(
        name="Mint",
        backdrop="#c2dbc3",
        panel="#ebf5e8",
        hover="#cbe5ce",
        text="#1e2f24",
        muted="#3e5144",
        accent="#176242",
        warning="#6d4900",
        critical="#92263b",
        track="#bad7bd",
    ),
    "high-contrast": Palette(
        name="High Contrast",
        backdrop="#080808",
        panel="#111111",
        hover="#343434",
        text="#ffffff",
        muted="#f2f2f2",
        accent="#bfffa6",
        warning="#ffe26b",
        critical="#ffb2bc",
        track="#565656",
    ),
}
