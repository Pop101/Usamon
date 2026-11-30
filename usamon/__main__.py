import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__, secrets, snapshots
from .config import config_path, create_config, load_settings
from .demo import demo_settings
from .model import UsageError, meter_reset, meter_value, wall_clock
from .providers import MAX_PARALLEL_ACCOUNTS, read_account
from .windowing import enable_dpi_awareness


def print_usage(settings, demo):
    failed = False
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_ACCOUNTS) as pool:
        pending = [(account, pool.submit(read_account, account, settings.base, demo)) for account in settings.accounts]
        for account, future in pending:
            result, error = future.result()
            print(account.name)
            if error:
                print(f"  {error}")
                failed = True
                continue
            for meter in result.meters:
                reset = meter_reset(meter, settings.zone, settings.clock)
                detail = f"  |  {reset}" if reset else ""
                print(f"  {meter.name}: {meter_value(meter)}{detail}")
            if result.note:
                observed = wall_clock(result.checked_at, settings.zone, settings.clock)
                print(f"  {result.note} · {observed}")
    return int(failed)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="usamon", description="Desktop monitor for AI subscription usage")
    parser.add_argument("--version", action="version", version=f"Usamon {__version__}")
    parser.add_argument("--config", type=Path, help="Path to the YAML configuration")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--once", action="store_true", help="Print usage without opening the widget")
    modes.add_argument("--claude-status", metavar="ACCOUNT_ID", help="Capture Claude Code status-line JSON from stdin")
    modes.add_argument(
        "--google-status", metavar="ACCOUNT_ID", help="Capture Antigravity CLI status-line JSON from stdin"
    )
    modes.add_argument("--set-secret", metavar="NAME", help="Save a credential to the OS keyring")
    parser.add_argument("--demo", action="store_true", help="Display sample data")
    args = parser.parse_args(argv)
    if sys.stdout and hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    if args.set_secret:
        try:
            secrets.store_from_input(args.set_secret)
        except UsageError as error:
            print(error, file=sys.stderr)
            return 1
        return 0
    if args.claude_status or args.google_status:
        provider = "claude" if args.claude_status else "google"
        try:
            snapshots.capture(provider, args.claude_status or args.google_status)
        except (UsageError, OSError) as error:
            detail = str(error) if isinstance(error, UsageError) else "Could not save the status-line sample."
            print(detail, file=sys.stderr)
            return 1
        return 0
    path = (args.config or config_path()).expanduser().resolve()
    if args.once:
        try:
            if args.demo:
                settings = demo_settings(path.parent)
            else:
                if not args.config:
                    create_config(path)
                settings = load_settings(path)
            return print_usage(settings, args.demo)
        except (UsageError, OSError) as error:
            message = str(error) if isinstance(error, UsageError) else "Could not create the configuration file."
            print(message, file=sys.stderr)
            return 1

    try:
        import tkinter as tk

        from .widget import Widget
    except ImportError:
        print("Tkinter is required for the widget. See the README for installation.", file=sys.stderr)
        return 1
    try:
        enable_dpi_awareness()
        root = tk.Tk()
    except tk.TclError:
        print("Could not open a desktop display. Use --once for terminal output.", file=sys.stderr)
        return 1
    if not args.demo and not args.config:
        try:
            create_config(path)
        except OSError:
            pass  # The window reports the configuration error.
    Widget(root, path, args.demo).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
