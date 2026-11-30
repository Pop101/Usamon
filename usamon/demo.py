from datetime import datetime, timedelta

from .config import Account, Settings
from .model import UTC, Meter, Reading


def demo_settings(base):
    return Settings(
        tuple(
            Account(provider, name, provider, {})
            for provider, name in (
                ("codex", "Codex"),
                ("claude", "Claude Max"),
                ("kimi", "Kimi Code"),
                ("glm", "GLM Coding Plan"),
                ("google", "Google Antigravity"),
                ("openrouter", "OpenRouter"),
            )
        ),
        base,
    )


def demo_reading(account):
    now = datetime.now(UTC)
    short = now.replace(minute=35, second=0, microsecond=0) + timedelta(hours=2)
    weekly = now.replace(hour=17, minute=0, second=0, microsecond=0) + timedelta(days=4)
    meters = {
        "codex": (Meter("5-hour", 28, short), Meter("Weekly", 64, weekly)),
        "claude": (Meter("5-hour", 14, short + timedelta(hours=1)), Meter("Weekly", 48, weekly)),
        "kimi": (Meter("5-hour", 51, short), Meter("Monthly", 37, weekly + timedelta(days=12))),
        "glm": (Meter("5-hour", 82, short), Meter("Weekly", 48, weekly)),
        "google": (Meter("Gemini · 5-hour", 32, short), Meter("Gemini · Weekly", 16, weekly)),
        "openrouter": (Meter("Credit balance", 36, balance=32, unit="USD"),),
    }
    return Reading(meters[account.provider], now, "Sample data")
