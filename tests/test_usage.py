import json
import tempfile
import unittest
from datetime import datetime
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from usamon.codex import parse_limits
from usamon.config import Account, load_settings
from usamon.kimi_cli import parse_cli_usage
from usamon.model import UTC, UsageError, refreshed_age, timestamp, wall_clock
from usamon.providers import fetch, fetch_google_api, parse_glm, parse_kimi
from usamon.snapshots import capture

RESET = "2027-01-01T05:15:00Z"


class UsageTests(unittest.TestCase):
    def test_codex_window_names_follow_duration(self):
        snapshot = {
            "primary": {"windowDurationMins": 10080, "usedPercent": 72, "resetsAt": 1798780500},
            "secondary": {"windowDurationMins": 300, "usedPercent": 0, "resetsAt": 1798780500},
        }
        by_id = {"codex": snapshot, "model": {"limitName": "Other model", "primary": snapshot["secondary"]}}
        result = parse_limits({"rateLimits": snapshot, "rateLimitsByLimitId": by_id})
        self.assertEqual(
            [(m.name, m.used_percent) for m in result], [("Weekly", 72), ("5-hour", 0), ("Other model · 5-hour", 0)]
        )
        self.assertIsNotNone(result[1].reset_at)

    def test_reset_converts_to_local_date_and_time(self):
        value = timestamp(RESET)
        self.assertEqual(value, timestamp(int(value.timestamp()) * 1000))
        self.assertEqual(wall_clock(value, ZoneInfo("America/Los_Angeles"), "12h"), "Thu, Dec 31 · 9:15 PM PST")
        self.assertEqual(wall_clock(value, UTC, "24h"), "Fri, Jan 1 · 05:15 UTC")
        self.assertIsNone(timestamp("2027-01-01T05:15:00"))

    def test_kimi_prefers_larger_usage_when_ratios_lag_counts(self):
        result = parse_kimi(
            {
                "usages": {
                    "limit_5h": {"used_ratio": 0.25, "reset_time": RESET},
                    "limit_7d": {"used_ratio": 0, "reset_time": "2027-01-02T05:15:00Z"},
                },
                "limits": [
                    {
                        "window": {"duration": 300, "timeUnit": "TIME_UNIT_MINUTE"},
                        "detail": {"limit": "100", "remaining": "55", "resetTime": RESET},
                    }
                ],
                "usage": {"used": "100", "limit": "100", "resetTime": "2027-01-02T05:15:00Z"},
            }
        )
        self.assertEqual([(m.name, m.used_percent) for m in result], [("5-hour", 45), ("Weekly", 100)])

    def test_kimi_cli_reads_native_usage_windows(self):
        payload = {
            "data": {
                "kind": "ok",
                "limits": [
                    {"window": {"duration": 5, "unit": "hour"}, "used": 1, "limit": 10, "reset_at": RESET},
                ],
                "summary": {"window": {"duration": 1, "unit": "week"}, "used": 2, "limit": 10, "reset_at": RESET},
            }
        }
        result = parse_cli_usage(payload)
        self.assertEqual([(m.name, m.used_percent) for m in result], [("5-hour", 10), ("Weekly", 20)])
        self.assertEqual(result[0].reset_at, timestamp(RESET))

    def test_google_key_check_reports_pacific_midnight_without_fabricating_usage(self):
        now = datetime(2026, 3, 8, 7, 59, tzinfo=UTC)
        with (
            patch("usamon.providers.credential", return_value="fixture-key"),
            patch("usamon.providers.request_json") as request,
            patch("usamon.providers.datetime", wraps=datetime) as clock,
        ):
            clock.now.return_value = now
            (meter,) = fetch_google_api({}).meters
        self.assertEqual(meter.reset_at.astimezone(UTC), datetime(2026, 3, 8, 8, tzinfo=UTC))
        self.assertIsNone(meter.used_percent)
        self.assertEqual(request.call_args.args[1], {"x-goog-api-key": "fixture-key"})

    def test_glm_reports_both_windows_and_zero_percent(self):
        result = parse_glm(
            {
                "data": {
                    "limits": [
                        {"type": "TOKENS_LIMIT", "unit": 6, "percentage": 72},
                        {
                            "type": "TOKENS_LIMIT",
                            "unit": 3,
                            "number": 5,
                            "percentage": 0,
                            "nextResetTime": 1798780500000,
                        },
                    ]
                }
            }
        )
        self.assertEqual([(m.name, m.used_percent) for m in result], [("5-hour", 0), ("Weekly", 72)])
        self.assertIsNotNone(result[0].reset_at)
        self.assertIsNone(result[1].reset_at)

    def test_multiple_status_profiles_store_only_usage_rows(self):
        inputs = {
            "claude": {"rate_limits": {"five_hour": {"used_percentage": 27, "resets_at": RESET}}},
            "google": {
                "quota": {
                    "gemini-weekly": {"remaining_fraction": 0.75, "reset_time": RESET},
                    "3p-weekly": {"remaining_fraction": 0.1, "disabled": True},
                }
            },
        }
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch("usamon.snapshots.cache_path", side_effect=lambda provider, id: root / provider / f"{id}.json"):
                for provider, doc in inputs.items():
                    doc.update({"email": "private", "transcript_path": "/private"})
                    capture(provider, "same-id", BytesIO(json.dumps(doc).encode()), StringIO())
                    saved = (root / provider / "same-id.json").read_text(encoding="utf-8")
                    self.assertNotIn("private", saved)
                    reading = fetch(Account("same-id", provider, provider, {}), root)
                    self.assertEqual(len(reading.meters), 1)
                    self.assertEqual(reading.meters[0].used_percent, 27 if provider == "claude" else 25)
                    self.assertIsInstance(reading.checked_at, datetime)

    def test_custom_file_balance_and_reset_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "usage.json").write_text(json.dumps({"pools": [{"used": "12", "renews": RESET}]}))
            reading = fetch(
                Account(
                    "test",
                    "Credits",
                    "credits",
                    {
                        "file": "usage.json",
                        "meters": [
                            {"limit": 40, "used_amount_path": "pools.0.used", "reset_at_path": "pools.0.renews"}
                        ],
                    },
                ),
                root,
            )
        (result,) = reading.meters
        self.assertEqual(result.balance, 28)
        self.assertEqual(result.used_percent, 30)
        self.assertEqual(result.reset_at, timestamp(RESET))

    def test_widget_theme_default_override_and_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.yaml"
            path.write_text("accounts: []\n", encoding="utf-8")
            self.assertEqual(load_settings(path).theme, "plum-peach")
            path.write_text("accounts: []\ntheme: glacier\n", encoding="utf-8")
            self.assertEqual(load_settings(path).theme, "glacier")
            path.write_text("accounts: []\ntheme: unknown\n", encoding="utf-8")
            with self.assertRaisesRegex(UsageError, "color scheme"):
                load_settings(path)

    def test_widget_transparency_is_independent_of_title_bar(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.yaml"
            path.write_text("accounts: []\ntitle_bar: true\n", encoding="utf-8")
            settings = load_settings(path)
            self.assertTrue(settings.title_bar)
            self.assertTrue(settings.transparent)
            path.write_text("accounts: []\ntransparent: false\n", encoding="utf-8")
            settings = load_settings(path)
            self.assertFalse(settings.title_bar)
            self.assertFalse(settings.transparent)
            path.write_text("accounts: []\ntransparent: 'false'\n", encoding="utf-8")
            with self.assertRaisesRegex(UsageError, "transparent"):
                load_settings(path)

    def test_refresh_age_uses_compact_units(self):
        cases = [(0, "just now"), (59.9, "just now"), (300, "5m ago"), (3600, "1hr ago"), (86400, "1d ago")]
        for seconds, expected in cases:
            with self.subTest(seconds=seconds):
                self.assertEqual(refreshed_age(seconds), expected)

    def test_widget_opacity_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.yaml"
            path.write_text("accounts: []\nopacity: 1.0\n", encoding="utf-8")
            self.assertEqual(load_settings(path).opacity, 1.0)
            for invalid in ("0", "1.1", "true", ".nan"):
                path.write_text(f"accounts: []\nopacity: {invalid}\n", encoding="utf-8")
                with self.assertRaisesRegex(UsageError, "opacity"):
                    load_settings(path)

    def test_distinct_accounts_and_config_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.yaml"
            doc = "timezone: America/Los_Angeles\naccounts:\n  - id: first\n    provider: codex\n"
            path.write_text(doc + "  - id: second\n    provider: codex\n", encoding="utf-8")
            settings = load_settings(path)
            self.assertEqual(len(settings.accounts), 2)
            self.assertEqual(settings.refresh_seconds, 300)
            self.assertFalse(settings.title_bar)
            self.assertEqual(settings.opacity, 0.88)
            path.write_text(doc + "  - id: FIRST\n    provider: claude\n", encoding="utf-8")
            with self.assertRaisesRegex(UsageError, "duplicate"):
                load_settings(path)
