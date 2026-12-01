import hashlib
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import lab
from publication import Publication
from scripts.publish_x import (BillingCheck, checked_body, checked_github_url,
                               oauth_post, publish, reserve_post)

URL = "https://github.com/1o-ya/algorithm-lab/blob/main/reports/timing-diagnostic-2026-12-01.md"
JST = ZoneInfo("Asia/Tokyo")
NOW = datetime(2026, 12, 2, 1, 0, tzinfo=JST)
VALID = BillingCheck(Decimal("0.25"), Decimal("0.00"), Decimal("3.91"), True,
                     Decimal("159.75"))


def publication_row() -> Publication:
    report_hash = hashlib.sha256(b"report").hexdigest()
    return Publication("run-a", "github", URL, report_hash, "public-hash", NOW.isoformat())


class PublishXTests(unittest.TestCase):
    def test_billing_gate_rejects_unlimited_or_auto_recharge(self) -> None:
        with self.assertRaises(ValueError):
            BillingCheck(Decimal("1"), Decimal("0"), Decimal("3.91"), True,
                         Decimal("159.75")).validate()
        with self.assertRaises(ValueError):
            BillingCheck(Decimal("0.25"), Decimal("0"), Decimal("3.91"), False,
                         Decimal("159.75")).validate()
        with self.assertRaises(ValueError):
            BillingCheck(Decimal("0.25"), Decimal("0.10"), Decimal("3.91"), True,
                         Decimal("159.75")).validate()
        with self.assertRaisesRegex(ValueError, "暦月100円"):
            BillingCheck(Decimal("0.25"), Decimal("0"), Decimal("3.91"), True,
                         Decimal("201")).validate()

    def test_oauth_account_mismatch_never_calls_create(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            env_path.write_text("TWITTER_API_KEY=a\nTWITTER_API_SECRET=b\n"
                                "TWITTER_ACCESS_TOKEN=c\nTWITTER_ACCESS_SECRET=d\n",
                                encoding="utf-8")

            class WrongAccount:
                def get_me(self, user_auth: bool) -> SimpleNamespace:
                    return SimpleNamespace(data=SimpleNamespace(username="wrong"))

                def create_tweet(self, **_kwargs: object) -> None:
                    raise AssertionError("wrong account must not post")

            client = WrongAccount()
            with patch.dict(sys.modules, {"tweepy": SimpleNamespace(Client=lambda **_: client)}):
                with self.assertRaisesRegex(ValueError, "アカウント"):
                    oauth_post("body", env_path)

    def test_body_must_include_verified_report_and_fit(self) -> None:
        self.assertEqual(checked_body("結果: " + URL, URL), "結果: " + URL)
        with self.assertRaises(ValueError):
            checked_body("別のURLだけ", URL)
        with self.assertRaises(ValueError):
            checked_body("あ" * 130 + URL, URL)
        with self.assertRaisesRegex(ValueError, "追加のURL"):
            checked_body("https://x.co " + URL, URL)

    def test_report_hash_must_match_sqlite_before_posting(self) -> None:
        with patch("scripts.publish_x.publication.list_publications", return_value=[publication_row()]), \
             patch("scripts.publish_x.lab.read_run", return_value=SimpleNamespace(report="changed")):
            with self.assertRaisesRegex(ValueError, "SQLiteレポート"):
                checked_github_url("run-a")

    def test_monthly_reservation_blocks_second_post(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.object(lab, "ROOT", Path(directory)):
            reserve_post("run-a", NOW)
            with self.assertRaisesRegex(ValueError, "暦月"):
                reserve_post("run-b", NOW)
            with closing(sqlite3.connect(Path(directory) / "lab.sqlite3")) as db:
                row = db.execute("SELECT month_jst, reserved_jpy, state FROM x_post_attempts").fetchone()
            self.assertEqual(row, ("2026-12", 100, "pending"))

    def test_success_records_publication_and_marks_posted(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.object(lab, "ROOT", Path(directory)):
            with patch("scripts.publish_x.publication.list_publications", return_value=[publication_row()]), \
                 patch("scripts.publish_x.publication.verify_github_report", return_value="public-hash"), \
                 patch("scripts.publish_x.lab.read_run", return_value=SimpleNamespace(report="report")), \
                 patch("scripts.publish_x.publication.record_publication") as record:
                url = publish("run-a", "結果: " + URL, Path("unused"), VALID,
                              sender=lambda _body, _env: "12345", now=NOW)
            self.assertEqual(url, "https://x.com/llm_izon/status/12345")
            record.assert_called_once_with("run-a", "x", url)
            with closing(sqlite3.connect(Path(directory) / "lab.sqlite3")) as db:
                row = db.execute("SELECT state, url FROM x_post_attempts").fetchone()
            self.assertEqual(row, ("posted", url))

    def test_unknown_result_is_reserved_and_never_retried(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.object(lab, "ROOT", Path(directory)):
            with patch("scripts.publish_x.publication.list_publications", return_value=[publication_row()]), \
                 patch("scripts.publish_x.publication.verify_github_report", return_value="public-hash"), \
                 patch("scripts.publish_x.lab.read_run", return_value=SimpleNamespace(report="report")):
                calls = 0

                def failing_sender(_body: str, _env: Path) -> str:
                    nonlocal calls
                    calls += 1
                    raise OSError("network outcome unknown")

                with self.assertRaises(RuntimeError):
                    publish("run-a", "結果: " + URL, Path("unused"), VALID,
                            sender=failing_sender, now=NOW)
                with self.assertRaisesRegex(ValueError, "暦月"):
                    publish("run-a", "結果: " + URL, Path("unused"), VALID,
                            sender=failing_sender, now=NOW)
            self.assertEqual(calls, 1)
            with closing(sqlite3.connect(Path(directory) / "lab.sqlite3")) as db:
                self.assertEqual(db.execute("SELECT state FROM x_post_attempts").fetchone()[0],
                                 "unknown")


if __name__ == "__main__":
    unittest.main()
