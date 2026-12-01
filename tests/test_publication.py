import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import lab
import publication


class PublicationLedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root_patch = patch.object(lab, "ROOT", Path(self.temporary.name))
        root_patch.start()
        self.addCleanup(root_patch.stop)
        self.run_id = lab.save({"topic": "公開テスト"}, "検証レポート")
        self.url = "https://github.com/1o-ya/algorithm-lab/blob/main/reports/test.md"
        report = lab.ROOT / "reports/test.md"
        report.parent.mkdir()
        report.write_bytes(b"published report")
        remote_patch = patch.object(publication, "fetch_github_report",
                                    return_value=b"published report")
        self.remote = remote_patch.start()
        self.addCleanup(remote_patch.stop)

    def test_same_publication_is_idempotent(self) -> None:
        first = publication.record_publication(self.run_id, "github", self.url)
        second = publication.record_publication(self.run_id, "github", self.url)
        self.assertEqual(first, second)
        self.assertEqual(publication.list_publications(self.run_id), [first])
        with closing(sqlite3.connect(lab.ROOT / "lab.sqlite3")) as db:
            count = db.execute("SELECT COUNT(*) FROM publications").fetchone()[0]
        self.assertEqual(count, 1)

    def test_different_url_for_same_run_and_channel_is_rejected(self) -> None:
        publication.record_publication(self.run_id, "github", self.url)
        (lab.ROOT / "reports/other.md").write_bytes(b"published report")
        with self.assertRaisesRegex(ValueError, "既存のURL"):
            publication.record_publication(
                self.run_id, "github",
                "https://github.com/1o-ya/algorithm-lab/blob/main/reports/other.md"
            )

    def test_changed_report_cannot_reuse_old_publication_record(self) -> None:
        publication.record_publication(self.run_id, "github", self.url)
        with closing(sqlite3.connect(lab.ROOT / "lab.sqlite3")) as db, db:
            db.execute("UPDATE runs SET report = ? WHERE id = ?", ("改変", self.run_id))
        with self.assertRaisesRegex(ValueError, "レポート"):
            publication.record_publication(self.run_id, "github", self.url)

    def test_wrong_host_and_non_https_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            publication.record_publication(self.run_id, "github", "http://github.com/x/y")
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            publication.record_publication(self.run_id, "x", self.url)
        self.assertEqual(publication.list_publications(), [])

    def test_remote_body_must_match_local_report(self) -> None:
        self.remote.return_value = b"different report"
        with self.assertRaisesRegex(ValueError, "公開本文"):
            publication.record_publication(self.run_id, "github", self.url)
        self.assertEqual(publication.list_publications(), [])

    def test_unavailable_github_report_does_not_create_record(self) -> None:
        self.remote.side_effect = ValueError("GitHubレポートを取得できません")
        with self.assertRaisesRegex(ValueError, "取得できません"):
            publication.record_publication(self.run_id, "github", self.url)
        self.assertEqual(publication.list_publications(), [])

    def test_existing_publication_detects_remote_change(self) -> None:
        publication.record_publication(self.run_id, "github", self.url)
        self.remote.return_value = b"changed report"
        with self.assertRaisesRegex(ValueError, "公開本文"):
            publication.record_publication(self.run_id, "github", self.url)

    def test_legacy_row_gains_published_digest(self) -> None:
        with closing(sqlite3.connect(lab.ROOT / "lab.sqlite3")) as db, db:
            db.execute("CREATE TABLE publications (run_id TEXT, channel TEXT, url TEXT, "
                       "report_sha256 TEXT, created_at TEXT, PRIMARY KEY (run_id, channel))")
            db.execute("INSERT INTO publications VALUES (?, ?, ?, ?, ?)",
                       (self.run_id, "github", self.url,
                        publication.hashlib.sha256("検証レポート".encode()).hexdigest(),
                        "2026-12-01T00:00:00+09:00"))
        saved = publication.record_publication(self.run_id, "github", self.url)
        self.assertEqual(saved.published_sha256,
                         publication.hashlib.sha256(b"published report").hexdigest())


if __name__ == "__main__":
    unittest.main()
