import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from . import __version__
from .model import UsageError

TIMEOUT = 15
LIMIT = 2_000_000
PROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def request_json(url, headers=None, data=None, form=None, *, timeout=TIMEOUT):
    try:
        parts = urlsplit(url)
        local = parts.hostname in ("127.0.0.1", "::1", "localhost")
        if (
            parts.scheme != "https"
            and not (parts.scheme == "http" and local)
            or not parts.hostname
            or parts.username is not None
        ):
            raise UsageError("Use HTTPS or a local loopback HTTP endpoint.")
        request_headers = {"Accept": "application/json", "User-Agent": f"Usamon/{__version__}"}
        request_headers.update(headers or {})
        body = None
        if data is not None:
            request_headers["Content-Type"] = "application/json"
            body = json.dumps(data).encode()
        if form is not None:
            request_headers["Content-Type"] = "application/x-www-form-urlencoded"
            body = form.encode()
        request = Request(url, headers=request_headers, data=body)
        if local:
            # Loopback services must never go through a configured network proxy.
            opener = build_opener(ProxyHandler({}), NoRedirects())
        else:
            opener = build_opener(NoRedirects())
        with opener.open(request, timeout=timeout) as reply:
            raw = reply.read(LIMIT + 1)
    except HTTPError as exc:
        code = exc.code
        exc.close()
        if code in (401, 403):
            raise UsageError(f"Authorization failed (HTTP {code}). Check this account’s credentials.") from None
        if 300 <= code < 400:
            raise UsageError(f"The endpoint redirected (HTTP {code}). Use the final URL.") from None
        raise UsageError(f"The endpoint returned HTTP {code}.") from None
    except OSError:
        raise UsageError("Could not reach the usage endpoint.") from None
    except (ValueError, TypeError):
        raise UsageError("The usage URL or request settings are invalid.") from None
    return decode_json(raw)


def decode_json(raw):
    if len(raw) > LIMIT:
        raise UsageError("Usage data exceeds the 2 MB limit.")
    try:
        return json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise UsageError("The usage source did not return valid JSON.") from None


def read_json(path, missing="Usage data file does not exist."):
    try:
        with path.open("rb") as stream:
            return decode_json(stream.read(LIMIT + 1))
    except FileNotFoundError:
        raise UsageError(missing) from None
    except OSError:
        raise UsageError("Could not read the usage data file.") from None


def secret(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise UsageError("Use an environment variable name for credentials.")
    value = os.environ.get(name, "").strip()
    if not value:
        raise UsageError(f"Set the {name} environment variable and restart Usamon.")
    return value


def executable(name):
    path = shutil.which(name)
    if not path:
        raise UsageError(f"Could not find {Path(name).name} on PATH.")
    return path


def external_environment():
    env = os.environ.copy()
    if sys.platform.startswith("linux") and getattr(sys, "frozen", False):
        # PyInstaller prepends its runtime libraries to the loader path.
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if original is None:
            env.pop("LD_LIBRARY_PATH", None)
        else:
            env["LD_LIBRARY_PATH"] = original
    return env


def run_command(command, *, cwd=None, env=None, error="The usage command failed."):
    if not isinstance(command, list) or not command or not all(isinstance(arg, str) and arg for arg in command):
        raise UsageError("A command must be a YAML list of executable and arguments.")
    program = executable(command[0])
    if os.name == "nt" and Path(program).suffix.lower() in (".cmd", ".bat"):
        raise UsageError("Use an .exe or call its interpreter explicitly for a Windows command.")
    try:
        result = subprocess.run(
            [program, *command[1:]],
            cwd=cwd,
            env=external_environment() if env is None else env,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=TIMEOUT,
            creationflags=PROCESS_FLAGS,
            check=True,
        )
    except subprocess.TimeoutExpired:
        raise UsageError("The usage command timed out.") from None
    except (OSError, subprocess.CalledProcessError):
        raise UsageError(error) from None
    if len(result.stdout) > LIMIT:
        raise UsageError("Usage command output exceeds the 2 MB limit.")
    return result.stdout
