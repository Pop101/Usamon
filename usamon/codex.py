import json
import os
import shutil
import subprocess
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from time import monotonic

from . import __version__
from .config import resolve_path
from .model import Meter, UsageError, number, percent, timestamp
from .transport import PROCESS_FLAGS, TIMEOUT, executable, external_environment


def codex_program(value):
    if value != "codex" or os.name != "nt":
        return executable(value)
    shim = shutil.which("codex.cmd")
    if shim:
        npm = Path(shim).parent / "node_modules" / "@openai" / "codex"
        package = npm / "node_modules" / "@openai"
        for native in (package / "codex-win32-x64", package / "codex-win32-arm64", npm):
            binaries = sorted(native.glob("vendor/*/bin/codex.exe"))
            if not binaries:
                binaries = sorted(native.glob("vendor/*/codex/codex.exe"))
            if binaries:
                return str(binaries[0])
    return executable("codex.exe")


def read_limits(options, base):
    program = codex_program(options.get("executable", "codex"))
    if os.name == "nt" and Path(program).suffix.lower() in (".cmd", ".bat"):
        raise UsageError("Set executable to the path of a native codex.exe.")
    env = external_environment()
    home = options.get("codex_home")
    if home:
        path = resolve_path(home, base)
        if not path.is_dir():
            raise UsageError("The configured Codex profile directory does not exist.")
        env["CODEX_HOME"] = str(path)
    try:
        process = subprocess.Popen(
            [program, "app-server"],
            env=env,
            cwd=base,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
            creationflags=PROCESS_FLAGS,
        )
    except OSError:
        raise UsageError("Could not start the Codex app server.") from None

    messages = Queue()

    def read_replies():
        try:
            with process.stdout as output:
                for line in output:
                    try:
                        message = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    if isinstance(message, dict) and message.get("id") in (1, 2):
                        messages.put(message)
        finally:
            messages.put(None)

    reader = Thread(target=read_replies, daemon=True)
    reader.start()
    deadline = monotonic() + TIMEOUT

    def send(message, expected=None):
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()
        if expected is None:
            return None
        try:
            while True:
                reply = messages.get(timeout=max(0, deadline - monotonic()))
                if reply is None:
                    raise UsageError("Codex closed the app server before returning usage.")
                if reply.get("id") == expected:
                    break
        except Empty:
            raise UsageError("Codex did not return usage in time.") from None
        if "error" in reply:
            error = reply["error"]
            reason = str(error.get("message", "")).lower() if isinstance(error, dict) else ""
            if any(word in reason for word in ("login", "logged", "auth", "api key")):
                raise UsageError("Sign this Codex profile in with a ChatGPT subscription.")
            raise UsageError("Codex could not read rate limits for this profile.")
        return reply.get("result")

    try:
        send(
            {
                "id": 1,
                "method": "initialize",
                "params": {
                    "clientInfo": {"name": "usamon", "title": "Usamon", "version": __version__},
                },
            },
            1,
        )
        send({"method": "initialized"})
        return send({"id": 2, "method": "account/rateLimits/read"}, 2)
    except (BrokenPipeError, OSError):
        raise UsageError("Could not communicate with the Codex app server.") from None
    finally:
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=0.4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        reader.join(timeout=1)


def parse_limits(payload):
    if not isinstance(payload, dict):
        raise UsageError("Codex returned no subscription limits.")
    base = payload.get("rateLimits")
    groups = payload.get("rateLimitsByLimitId")
    groups = groups if isinstance(groups, dict) else {}
    main = groups.get("codex") or base
    entries = [("", main)]
    entries.extend(
        (group.get("limitName") or key, group)
        for key, group in groups.items()
        if key != "codex" and isinstance(group, dict) and group != main
    )
    meters = []
    for group_name, group in entries:
        if not isinstance(group, dict):
            continue
        for field, fallback in (("primary", "Primary"), ("secondary", "Secondary")):
            window = group.get(field)
            if not isinstance(window, dict):
                continue
            minutes = number(window.get("windowDurationMins"))
            label = {300: "5-hour", 1440: "Daily", 10080: "Weekly"}.get(minutes)
            if not label:
                label = f"{minutes:g}-minute" if minutes else fallback
            if group_name:
                label = f"{group_name} · {label}"
            meters.append(Meter(label, percent(window.get("usedPercent")), timestamp(window.get("resetsAt"))))
    if isinstance(main, dict) and isinstance(main.get("credits"), dict):
        balance = number(main["credits"].get("balance"))
        if balance is not None:
            meters.append(Meter("Extra usage", balance=balance))
    if not meters:
        raise UsageError("Codex returned no subscription limits. Check the profile’s sign-in.")
    return tuple(meters)
