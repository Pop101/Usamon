from datetime import datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

from . import codex, kimi_cli, snapshots
from .config import Account, resolve_path
from .demo import demo_reading
from .model import UTC, Meter, Reading, UsageError, number, percent, ratio, timestamp
from .secrets import credential
from .transport import decode_json, read_json, request_json, run_command, secret

GOOGLE_QUOTAS_URL = "https://aistudio.google.com/rate-limit"
MAX_PARALLEL_ACCOUNTS = 6


def mapping(value):
    return value if isinstance(value, dict) else {}


def array(value):
    return value if isinstance(value, list) else []


def bearer(token):
    return {"Authorization": "Bearer " + token}


def parse_kimi(payload):
    doc = mapping(mapping(payload).get("data", payload))
    usages = mapping(doc.get("usages")) or doc
    labels = (
        ("limit5h", "limit_5h", "5-hour"),
        ("limit7d", "limit_7d", "Weekly"),
        ("monthTotal", "month_total", "Monthly"),
        ("monthCode", "month_code", "Monthly code"),
    )
    meters = {}
    for camel, snake, label in labels:
        item = mapping(usages.get(camel) or usages.get(snake))
        used = percent(ratio(item.get("usedRatio", item.get("used_ratio")), 1))
        reset = timestamp(item.get("resetAt") or item.get("resetTime") or item.get("reset_time"))
        if used is not None or reset is not None:
            meters[label] = Meter(label, used, reset)

    def add_detail(label, detail):
        detail = mapping(detail)
        used, remaining, total = (number(detail.get(key)) for key in ("used", "remaining", "limit"))
        if used is None and None not in (remaining, total):
            used = total - remaining
        used = percent(ratio(used, total))
        reset = timestamp(detail.get("resetTime") or detail.get("reset_time"))
        existing = meters.get(label)
        if existing:
            if reset and existing.reset_at and abs((reset - existing.reset_at).total_seconds()) > 90:
                return  # The two values describe different cycles.
            candidates = [n for n in (used, existing.used_percent) if n is not None]
            used = max(candidates, default=None)
            reset = reset or existing.reset_at
        if used is not None or reset is not None:
            meters[label] = Meter(label, used, reset)

    for item in array(doc.get("limits")):
        item = mapping(item)
        window = mapping(item.get("window"))
        unit = str(window.get("timeUnit", "")).upper().replace("TIME_UNIT_", "").rstrip("S")
        duration = number(window.get("duration"))
        minutes = {"MINUTE": 1, "HOUR": 60, "DAY": 1440}.get(unit)
        if duration is not None and minutes is not None:
            label = {300: "5-hour", 10080: "Weekly"}.get(duration * minutes)
            if label:
                add_detail(label, item.get("detail"))
    overall = mapping(doc.get("usage"))
    overall_reset = timestamp(overall.get("resetTime") or overall.get("reset_time"))
    label = "Plan quota"
    if overall_reset:
        for key, meter in meters.items():
            if meter.reset_at and abs((overall_reset - meter.reset_at).total_seconds()) <= 90:
                label = key
                break
    if overall:
        add_detail(label, overall)
    order = ("5-hour", "Weekly", "Monthly", "Monthly code", "Plan quota")
    return tuple(meters[key] for key in order if key in meters)


def fetch_kimi(options, base):
    source = options.get("source", "api")
    if source == "cli":
        return kimi_cli.parse_cli_usage(kimi_cli.fetch_cli(options, base)) or ()
    if source == "local":
        url = options.get("url", "http://127.0.0.1:58627/api/v1/oauth/usage")
        if urlsplit(url).hostname not in ("127.0.0.1", "::1", "localhost"):
            raise UsageError("The Kimi local source must use a loopback URL.")
        token = credential(options, "KIMI_WEB_TOKEN")
    elif source == "api":
        host = {"global": "api.kimi.ai", "china": "api.kimi.com"}.get(options.get("region", "global"))
        if host is None:
            raise UsageError("Kimi region must be global or china.")
        url = f"https://{host}/coding/v1/usages"
        token = credential(options, "KIMI_API_KEY")
    else:
        raise UsageError("Kimi source must be api, cli, or local.")
    payload = request_json(url, bearer(token))
    native = kimi_cli.parse_cli_usage(payload) if source == "local" else None
    return parse_kimi(payload) if native is None else native


def parse_glm(payload):
    meters = []
    for raw in array(mapping(mapping(payload).get("data")).get("limits")):
        item = mapping(raw)
        kind, unit, duration = item.get("type"), number(item.get("unit")), number(item.get("number"))
        if kind == "TOKENS_LIMIT":
            label = {3: "5-hour" if duration in (None, 5) else f"{duration:g}-hour", 6: "Weekly"}.get(
                unit, "Coding quota"
            )
        elif kind == "TIME_LIMIT":
            label = "MCP" if unit != 5 else "MCP · Monthly"
        else:
            continue
        usage = percent(item.get("percentage"))
        if usage is None:
            usage = percent(ratio(item.get("currentValue"), item.get("usage")))
        reset = timestamp(item.get("nextResetTime"))
        if usage is not None or reset is not None:
            meters.append(Meter(label, usage, reset))
    order = {"5-hour": 0, "Weekly": 1}
    return tuple(sorted(meters, key=lambda meter: order.get(meter.name, 2)))


def fetch_glm(options):
    region = options.get("region", "global")
    host = {"global": "api.z.ai", "china": "open.bigmodel.cn"}.get(region)
    if host is None:
        raise UsageError("GLM region must be global or china.")
    key = credential(options, "ZAI_API_KEY")
    return parse_glm(request_json(f"https://{host}/api/monitor/usage/quota/limit", {"Authorization": key}))


def google_token(options, base):
    if "token_env" in options or "token_secret" in options:
        return credential(options, "GOOGLE_CLOUD_ACCESS_TOKEN")
    if "token_command" in options:
        result = run_command(options["token_command"], cwd=base, error="The Google token command failed.")
        return token_output(result.decode("utf-8", errors="replace"))
    if "refresh_token_env" in options:
        form = {
            "grant_type": "refresh_token",
            "refresh_token": secret(options["refresh_token_env"]),
            "client_id": secret(options.get("client_id_env", "GOOGLE_OAUTH_CLIENT_ID")),
        }
        if options.get("client_secret_env"):
            form["client_secret"] = secret(options["client_secret_env"])
        result = request_json("https://oauth2.googleapis.com/token", form=urlencode(form))
        return token_output(mapping(result).get("access_token"))

    raise UsageError("Configure an OAuth token source for Google Code Assist.")


def token_output(value):
    token = value.strip() if isinstance(value, str) else ""
    if not token or not token.isascii() or any(character.isspace() for character in token):
        raise UsageError("The Google token source did not return a single access token.")
    return token


def parse_google(payload):
    meters = []
    for raw in array(mapping(payload).get("buckets")):
        bucket = mapping(raw)
        name = bucket.get("modelId") or bucket.get("bucketId")
        if not isinstance(name, str) or not name:
            continue
        token_type = bucket.get("tokenType")
        if token_type and token_type != "REQUESTS":
            name += f" · {token_type}"
        remaining = number(bucket.get("remainingFraction"))
        used = percent(100 - 100 * remaining) if remaining is not None else None
        reset = timestamp(bucket.get("resetTime"))
        balance = number(bucket.get("remainingAmount")) if used is None else None
        if used is not None or reset is not None or balance is not None:
            meters.append(Meter(name, used, reset, balance, "requests"))
    return tuple(meters)


def fetch_google(options, base):
    headers = bearer(google_token(options, base))
    root = "https://cloudcode-pa.googleapis.com/v1internal:"
    project = options.get("project")
    if not project:
        response = mapping(
            request_json(
                root + "loadCodeAssist",
                headers,
                {
                    "metadata": {"ideType": "GEMINI_CLI", "pluginType": "GEMINI"},
                },
            )
        )
        project = response.get("cloudaicompanionProject")
        if isinstance(project, dict):
            project = project.get("id")
    return parse_google(request_json(root + "retrieveUserQuota", headers, {"project": project} if project else {}))


def fetch_google_api(options):
    key = credential(options, "GEMINI_API_KEY")
    request_json("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1", {"x-goog-api-key": key})
    now = datetime.now(UTC)
    pacific = ZoneInfo("America/Los_Angeles")
    tomorrow = now.astimezone(pacific).date() + timedelta(days=1)
    reset = datetime.combine(tomorrow, time.min, pacific)
    meter = Meter("Daily quota", reset_at=reset, value_caption="Project limit")
    return Reading((meter,), now, "Key verified · Open AI Studio for usage.")


def fetch_openrouter(options):
    key = credential(options, "OPENROUTER_MANAGEMENT_KEY")
    data = mapping(mapping(request_json("https://openrouter.ai/api/v1/credits", bearer(key))).get("data"))
    total, used = number(data.get("total_credits")), number(data.get("total_usage"))
    if None in (total, used):
        return ()
    return (Meter("Credit balance", percent(ratio(used, total)), balance=total - used, unit="USD"),)


def lookup(payload, path):
    if not isinstance(path, str) or not path:
        return None
    for key in path.split("."):
        if isinstance(payload, dict):
            payload = payload.get(key)
        elif isinstance(payload, list) and key.isascii() and key.isdecimal() and len(key) < 9:
            index = int(key)
            payload = payload[index] if index < len(payload) else None
        else:
            return None
    return payload


def mapped_meters(specs, payload=None):
    if not isinstance(specs, list) or not specs:
        raise UsageError("Configure at least one meter for this account.")
    meters = []
    for spec in specs:
        if not isinstance(spec, dict):
            raise UsageError("Each meter must be a mapping.")
        name, unit = spec.get("name", "Credit balance"), spec.get("unit", "credits")
        if not isinstance(name, str) or not isinstance(unit, str):
            raise UsageError("Meter names and units must be strings.")

        keys = ("used_percent", "remaining_fraction", "balance", "used_amount", "limit", "reset_at")
        values = {key: lookup(payload, spec[key + "_path"]) if key + "_path" in spec else spec.get(key) for key in keys}
        used = percent(values["used_percent"])
        remaining_fraction = number(values["remaining_fraction"])
        balance = number(values["balance"])
        used_amount, limit = number(values["used_amount"]), number(values["limit"])
        if balance is None and None not in (used_amount, limit):
            balance = limit - used_amount
        if used is None and remaining_fraction is not None:
            used = percent(100 - remaining_fraction * 100)
        if used is None and balance is not None and limit is not None:
            used = percent(ratio(limit - balance, limit))
        reset = timestamp(values["reset_at"])
        if used is not None or balance is not None or reset is not None:
            meters.append(Meter(name, used, reset, balance, unit))
    return tuple(meters)


def fetch_custom(options, base, manual=False):
    payload = None
    if not manual:
        sources = [key for key in ("url", "file", "command") if key in options]
        if len(sources) != 1:
            raise UsageError("Configure exactly one usage source: url, file, or command.")
        source = sources[0]
        if source == "file":
            payload = read_json(resolve_path(options["file"], base))
        elif source == "command":
            payload = decode_json(run_command(options["command"], cwd=base))
        else:
            headers = {}
            if "token_env" in options or "token_secret" in options:
                token = credential(options, "USAMON_API_KEY")
                auth_header = options.get("auth_header", "Authorization")
                prefix = options.get("auth_prefix", "Bearer " if auth_header.lower() == "authorization" else "")
                headers[auth_header] = prefix + token
            payload = request_json(options["url"], headers, options.get("request_json"))
    return mapped_meters(options.get("meters"), payload)


def fetch(account: Account, base: Path) -> Reading:
    provider, options = account.provider, account.options
    if provider in ("claude", "google"):
        source = options.get("source", "statusline")
        if source == "statusline":
            return snapshots.fetch(account, base)
        if provider == "google" and source == "gemini_api":
            return fetch_google_api(options)
        if provider != "google" or source != "code_assist":
            raise UsageError("Unknown status source for this account.")
    if provider == "codex":
        meters = codex.parse_limits(codex.read_limits(options, base))
    elif provider == "kimi":
        meters = fetch_kimi(options, base)
    elif provider == "glm":
        meters = fetch_glm(options)
    elif provider == "google":
        meters = fetch_google(options, base)
    elif provider == "openrouter":
        meters = fetch_openrouter(options)
    else:
        meters = fetch_custom(options, base, manual=provider == "manual")
    if not meters:
        raise UsageError("The source returned no usage matching this account.")
    return Reading(meters, datetime.now(UTC), "Manual entry" if provider == "manual" else "")


def read_account(account: Account, base: Path, demo: bool = False) -> tuple[Reading | None, str]:
    try:
        result = demo_reading(account) if demo else fetch(account, base)
        return result, ""
    except UsageError as error:
        return None, str(error)
    except (ValueError, TypeError, OSError, RecursionError):
        return None, "Invalid account settings or unexpected usage data."
