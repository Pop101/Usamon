import math
from dataclasses import dataclass
from datetime import date, datetime, timezone, tzinfo

UTC = timezone.utc


class UsageError(Exception):
    """A message that can be shown without exposing credentials or payloads."""


@dataclass(frozen=True)
class Meter:
    name: str
    used_percent: float | None = None
    reset_at: datetime | None = None
    balance: float | None = None
    unit: str = "credits"
    value_caption: str = ""


@dataclass(frozen=True)
class Reading:
    meters: tuple[Meter, ...]
    checked_at: datetime | None = None
    note: str = ""


def number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def timestamp(value):
    if isinstance(value, date) and not isinstance(value, datetime):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo and value.utcoffset() is not None else None
    numeric = number(value)
    try:
        if numeric is not None:
            if abs(numeric) >= 100_000_000_000:
                numeric /= 1000  # Unix milliseconds
            return datetime.fromtimestamp(numeric, UTC) if numeric > 0 else None
        if isinstance(value, str):
            return timestamp(datetime.fromisoformat(value.strip().replace("Z", "+00:00")))
    except (ValueError, OverflowError, OSError):
        pass
    return None


def ratio(used, total):
    used, total = number(used), number(total)
    if used is not None and total is not None and total > 0:
        return (used / total) * 100
    return None


def percent(value):
    n = number(value)
    return min(100.0, max(0.0, n)) if n is not None else None


def refreshed_age(seconds: float) -> str:
    minutes = int(seconds // 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}hr ago"
    return f"{hours // 24}d ago"


def wall_clock(value: datetime, zone: tzinfo | None, clock: str) -> str:
    local = value.astimezone(zone)
    day = local.strftime("%a, %b") + f" {local.day}"
    time = local.strftime("%H:%M") if clock == "24h" else local.strftime("%I:%M %p").lstrip("0")
    zone_label = local.tzname() or local.strftime("%z")
    return f"{day} · {time} {zone_label}"


def meter_value(meter):
    if meter.value_caption:
        return meter.value_caption
    if meter.balance is not None:
        amount = f"{meter.balance:,.2f}".rstrip("0").rstrip(".")
        if meter.unit == "USD":
            return f"${amount} left"
        if meter.unit:
            return f"{amount} {meter.unit} left"
        return f"{amount} left"
    if meter.used_percent is not None:
        return f"{meter.used_percent:.1f}".rstrip("0").rstrip(".") + "% used"
    return "Usage unavailable"


def meter_reset(meter, zone, clock):
    if meter.reset_at is not None:
        label = "Reset passed" if meter.reset_at <= datetime.now(UTC) else "Resets"
        return f"{label} {wall_clock(meter.reset_at, zone, clock)}"
    return "Reset time unavailable" if meter.balance is None else ""
