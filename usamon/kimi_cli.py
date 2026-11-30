import os
import re
import shutil
import subprocess
from pathlib import Path
from time import monotonic, sleep, time_ns
from urllib.parse import urlencode

from .config import resolve_path
from .model import Meter, UsageError, number, percent, ratio, timestamp
from .transport import PROCESS_FLAGS, TIMEOUT, executable, external_environment, read_json, request_json

LOOPBACK = "127.0.0.1"


def kimi_program(program, base):
    if os.name == "nt" and program == "kimi":
        shim = shutil.which("kimi.cmd")
        if shim:
            root = Path(shim).parent
            entry = root / "node_modules/@moonshot-ai/kimi-code/dist/main.mjs"
            if entry.is_file():
                node = root / "node.exe"
                return [str(node) if node.is_file() else executable("node"), str(entry)]
        return [executable("kimi.exe")]
    if Path(program).suffix.lower() == ".mjs":
        return [executable("node"), str(resolve_path(program, base))]
    resolved = executable(program)
    if os.name == "nt" and Path(resolved).suffix.lower() in (".cmd", ".bat"):
        raise UsageError("Set the Kimi executable to kimi.exe or its main.mjs entry point.")
    return [resolved]


def local_port(directory, pid, started_ms):
    for record in directory.glob("*.json"):
        try:
            doc = read_json(record)
        except UsageError:
            continue
        if (
            isinstance(doc, dict)
            and doc.get("pid") == pid
            and doc.get("host") == LOOPBACK
            and type(doc.get("started_at")) is int
            and doc["started_at"] >= started_ms
        ):
            port = doc.get("port")
            if type(port) is int and 0 < port <= 65535:
                return port
    return None


def fetch_cli(options, base):
    home = resolve_path(options.get("kimi_home") or os.environ.get("KIMI_CODE_HOME") or "~/.kimi-code", base)
    if not home.is_dir():
        raise UsageError("Kimi Code’s profile directory is missing. Sign in with kimi login.")
    program = kimi_program(options.get("executable", "kimi"), base)
    env = external_environment()
    env.update({"KIMI_CODE_HOME": str(home), "KIMI_DISABLE_TELEMETRY": "1"})
    started_ms = time_ns() // 1_000_000
    try:
        server = subprocess.Popen(
            [*program, "web", "--host", LOOPBACK, "--port", "0", "--no-open"],
            env=env,
            cwd=base,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=PROCESS_FLAGS,
        )
    except OSError:
        raise UsageError("Could not start the Kimi Code usage reader.") from None

    origin = None
    headers = None
    try:
        deadline = monotonic() + TIMEOUT
        while monotonic() < deadline and server.poll() is None:
            port = local_port(home / "server/instances", server.pid, started_ms)
            if port:
                origin = f"http://{LOOPBACK}:{port}/api/v1"
                break
            sleep(0.1)
        if not origin:
            raise UsageError("Kimi Code’s local server did not start. Check that Kimi Code CLI is current.")
        token = (home / "server.token").read_text(encoding="utf-8").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{24,128}", token):
            raise UsageError("Kimi Code returned an invalid local server credential.")
        headers = {"Authorization": f"Bearer {token}"}
        endpoint = origin + "/oauth/usage"
        if options.get("kimi_provider"):
            endpoint += "?" + urlencode({"provider": options["kimi_provider"]})
        return request_json(endpoint, headers)
    except OSError:
        raise UsageError("Could not read Kimi Code’s local server credential.") from None
    finally:
        if origin and headers and server.poll() is None:
            try:
                request_json(origin + "/shutdown", headers, {}, timeout=1)
            except UsageError:
                pass
        try:
            server.wait(timeout=2)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


def parse_cli_usage(payload):
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or data.get("kind") not in ("ok", "error"):
        return None  # Remote API layouts are handled by the Kimi API adapter.
    if data["kind"] == "error":
        status = data.get("status")
        if status in (401, 403):
            raise UsageError("Kimi Code’s saved sign-in was rejected. Run kimi login.")
        if type(status) is int and 100 <= status <= 599:
            raise UsageError(f"Kimi Code could not read usage (HTTP {status}).")
        message = str(data.get("message", "")).casefold()
        if any(word in message for word in ("credential", "log in", "login", "token")):
            raise UsageError("Kimi Code’s saved sign-in is unavailable. Run kimi login.")
        raise UsageError("Kimi Code could not read usage for the signed-in profile.")
    raw_limits = data.get("limits")
    rows = list(raw_limits) if isinstance(raw_limits, list) else []
    rows.append(data.get("summary"))
    meters = []
    names = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = row.get("name")
        window = row.get("window")
        if not isinstance(label, str) or not label:
            label = "Plan quota"
            if isinstance(window, dict):
                duration, unit = number(window.get("duration")), window.get("unit")
                if duration == 1 and unit == "week":
                    label = "Weekly"
                elif duration == 1 and unit == "month":
                    label = "Monthly"
                elif duration is not None and unit in ("minute", "hour", "day", "week", "month"):
                    label = f"{duration:g}-{unit}"
        if label in names:
            continue
        used = percent(ratio(row.get("used"), row.get("limit")))
        reset = timestamp(row.get("reset_at"))
        if used is not None or reset is not None:
            meters.append(Meter(label, used, reset))
            names.add(label)
    extra = data.get("extra_usage")
    if isinstance(extra, dict):
        balance = number(extra.get("balance_cents"))
        if balance is not None:
            meters.append(Meter("Extra usage", balance=balance / 100, unit=extra.get("currency") or "credits"))
    return tuple(meters)
