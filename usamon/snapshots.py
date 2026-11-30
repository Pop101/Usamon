import json
import os
import sys
import tempfile
from dataclasses import asdict
from datetime import datetime

from .config import cache_path, resolve_path
from .model import (
    UTC,
    Meter,
    Reading,
    UsageError,
    meter_value,
    number,
    percent,
    timestamp,
)
from .transport import LIMIT, decode_json, read_json

SOURCE_NAMES = {"claude": "Claude Code", "google": "Antigravity CLI"}


def parse_claude(doc):
    rates = doc.get("rate_limits")
    if not isinstance(rates, dict):
        return ()
    meters = []
    for key, name in (("five_hour", "5-hour"), ("seven_day", "Weekly"), ("spend_limit", "Spend limit")):
        window = rates.get(key)
        if not isinstance(window, dict):
            continue
        used = percent(window.get("used_percentage"))
        reset = timestamp(window.get("resets_at"))
        used_usd, limit_usd = number(window.get("used_usd")), number(window.get("limit_usd"))
        balance = limit_usd - used_usd if None not in (used_usd, limit_usd) else None
        if used is not None or reset is not None or balance is not None:
            meters.append(Meter(name, used, reset, balance, "USD"))
    return tuple(meters)


def parse_antigravity(doc):
    quota = doc.get("quota")
    if not isinstance(quota, dict):
        return ()
    meters = []
    for key, bucket in quota.items():
        if not isinstance(bucket, dict) or bucket.get("disabled"):
            continue
        group, _, window = key.rpartition("-")
        label = {"weekly": "Weekly", "5h": "5-hour", "hourly": "Hourly", "daily": "Daily"}.get(window)
        if label:
            display = {"3p": "Claude / GPT", "gemini": "Gemini"}.get(group, group.replace("-", " ").title())
            name = f"{display} · {label}" if display else label
        else:
            name = key.replace("-", " ").title()
        remaining = number(bucket.get("remaining_fraction"))
        used = percent(100 - 100 * remaining) if remaining is not None else None
        balance = number(bucket.get("remaining_amount")) if used is None else None
        reset = timestamp(bucket.get("reset_time"))
        if used is not None or reset is not None or balance is not None:
            unit = "credits" if "credit" in key.casefold() else ""
            meters.append(Meter(name, used, reset, balance, unit))
    return tuple(meters)


PARSERS = {"claude": parse_claude, "google": parse_antigravity}


def capture(provider, account_id, stream=None, output=None):
    stream = sys.stdin.buffer if stream is None else stream
    output = sys.stdout if output is None else output
    path = cache_path(provider, account_id)
    doc = decode_json(stream.read(LIMIT + 1))
    meters = PARSERS[provider](doc) if isinstance(doc, dict) else ()
    if not meters:
        return
    rows = []
    for meter in meters:
        row = asdict(meter)
        if meter.reset_at is not None:
            row["reset_at"] = meter.reset_at.isoformat()
        rows.append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, encoding="utf-8", mode="w", delete=False) as file:
            temporary = file.name
            json.dump({"captured_at": datetime.now(UTC).isoformat(), "meters": rows}, file)
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)
    print("  |  ".join(f"{meter.name}: {meter_value(meter)}" for meter in meters), file=output)


def fetch(account, base):
    provider = account.provider
    configured = account.options.get("status_file")
    path = resolve_path(configured, base) if configured else cache_path(provider, account.id)
    source = SOURCE_NAMES[provider]
    doc = read_json(path, f"Waiting for a {source} status-line sample.")
    if not isinstance(doc, dict):
        raise UsageError(f"The {source} status-line sample is invalid.")
    if isinstance(doc.get("meters"), list):
        meters = tuple(
            Meter(
                row["name"],
                percent(row.get("used_percent")),
                timestamp(row.get("reset_at")),
                number(row.get("balance")),
                row.get("unit", "credits"),
            )
            for row in doc["meters"]
            if isinstance(row, dict) and isinstance(row.get("name"), str)
        )
    else:
        meters = PARSERS[provider](doc)
    if not meters:
        raise UsageError(f"Waiting for {source} to report subscription limits.")
    capture_time = timestamp(doc.get("captured_at"))
    if capture_time is None:
        try:
            capture_time = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        except OSError:
            raise UsageError(f"Could not read the {source} sample time.") from None
    return Reading(meters, capture_time, f"{source} snapshot")
