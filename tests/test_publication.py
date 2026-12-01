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
        with self.assertRaisesRegex(ValueError, "既存のURL"):
            publication.record_publication(
                self.run_id, "github", "https://github.com/1o-ya/other/blob/main/report.md"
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


if __name__ == "__main__":
    unittest.main()
