import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from .model import UsageError
from .themes import DEFAULT_THEME, THEMES

PROVIDERS = {
    "codex": "Codex",
    "claude": "Claude",
    "kimi": "Kimi Code",
    "glm": "GLM",
    "google": "Google",
    "openrouter": "OpenRouter",
    "credits": "Credits",
    "json": "JSON",
    "manual": "Manual",
}
DEFAULT_REFRESH_SECONDS = 300
WIDGET_OPACITY = 0.88
ACCOUNT_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\Z")
DEFAULT_YAML = f"""refresh_seconds: {DEFAULT_REFRESH_SECONDS}
timezone: local
clock: 12h
always_on_top: true
title_bar: false
transparent: true
opacity: {WIDGET_OPACITY}
theme: {DEFAULT_THEME}

accounts:
  - id: personal-codex
    name: Codex
    provider: codex
"""


@dataclass(frozen=True)
class Account:
    id: str
    name: str
    provider: str
    options: dict


@dataclass(frozen=True)
class Settings:
    accounts: tuple[Account, ...]
    base: Path
    refresh_seconds: int = DEFAULT_REFRESH_SECONDS
    zone: ZoneInfo | None = None
    clock: str = "12h"
    always_on_top: bool = True
    title_bar: bool = False
    opacity: float = WIDGET_OPACITY
    theme: str = DEFAULT_THEME
    transparent: bool = True


def config_dir():
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "Usamon"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "usamon"


def config_path():
    return Path(os.environ.get("USAMON_CONFIG") or config_dir() / "config.yaml").expanduser()


def cache_path(provider, account_id):
    if not ACCOUNT_ID.fullmatch(account_id):
        raise UsageError("Account ID must contain at most 64 letters, numbers, underscores or hyphens.")
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Usamon"
    else:
        root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "usamon"
    return root / provider / (account_id + ".json")


def resolve_path(value, base):
    path = Path(os.path.expandvars(value)).expanduser()
    return path if path.is_absolute() else base / path


def create_config(path):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            stream.write(DEFAULT_YAML)
    except FileExistsError:
        pass


def load_settings(path):
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" on line {mark.line + 1}" if mark else ""
        raise UsageError(f"Invalid YAML{where}.") from None
    except OSError:
        raise UsageError("Could not read the configuration file.") from None

    if not isinstance(doc, dict) or not isinstance(doc.get("accounts"), list):
        raise UsageError("The configuration must contain an accounts list.")
    seconds = doc.get("refresh_seconds", DEFAULT_REFRESH_SECONDS)
    if type(seconds) is not int or not 15 <= seconds <= 86400:
        raise UsageError("refresh_seconds must be an integer from 15 to 86400.")
    clock = doc.get("clock", "12h")
    if clock not in ("12h", "24h"):
        raise UsageError("clock must be 12h or 24h.")
    pin = doc.get("always_on_top", True)
    if type(pin) is not bool:
        raise UsageError("always_on_top must be true or false.")
    title_bar = doc.get("title_bar", False)
    if type(title_bar) is not bool:
        raise UsageError("title_bar must be true or false.")
    transparent = doc.get("transparent", True)
    if type(transparent) is not bool:
        raise UsageError("transparent must be true or false.")
    opacity = doc.get("opacity", WIDGET_OPACITY)
    if type(opacity) not in (int, float) or not 0 < opacity <= 1:
        raise UsageError("opacity must be a number greater than 0 and at most 1.")
    theme = doc.get("theme", DEFAULT_THEME)
    if not isinstance(theme, str) or theme not in THEMES:
        raise UsageError("Unknown color scheme. See the Palette menu or config.example.yaml.")
    zone = doc.get("timezone", "local")
    try:
        zone = None if zone == "local" else ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise UsageError("timezone must be local or an IANA name such as America/Los_Angeles.") from None

    accounts = []
    seen = set()
    for index, entry in enumerate(doc["accounts"], start=1):
        if not isinstance(entry, dict):
            raise UsageError(f"Account {index} must be a mapping.")
        account_id, provider = entry.get("id"), entry.get("provider")
        if not isinstance(account_id, str) or not ACCOUNT_ID.fullmatch(account_id):
            raise UsageError(f"Account {index} needs a valid id.")
        if not isinstance(provider, str) or provider not in PROVIDERS:
            raise UsageError(f"Account {index} has an unknown provider.")
        if account_id.lower() in seen:
            raise UsageError(f"Account {index} has a duplicate id.")
        name = entry.get("name", PROVIDERS[provider])
        if not isinstance(name, str) or not name.strip():
            raise UsageError(f"Account {index} needs a nonempty name.")
        seen.add(account_id.lower())
        accounts.append(Account(account_id, name.strip(), provider, entry.copy()))
    return Settings(
        accounts=tuple(accounts),
        base=path.parent,
        refresh_seconds=seconds,
        zone=zone,
        clock=clock,
        always_on_top=pin,
        title_bar=title_bar,
        opacity=opacity,
        theme=theme,
        transparent=transparent,
    )
