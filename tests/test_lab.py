import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import lab


class ExportGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        root_patch = patch.object(lab, "ROOT", self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)

    def save_candidate(self) -> str:
        return lab.save(
            {"topic": "検証用", "score": 100, "publish_candidate": True},
            "測定レポート", b"def solve() -> int:\n    return 1\n"
        )

    def update_row(self, run_id: str, sql: str, value: object) -> None:
        with closing(sqlite3.connect(self.root / "lab.sqlite3")) as connection, connection:
            connection.execute(sql, (value, run_id))

    def test_valid_candidate_exports_matching_manifest(self) -> None:
        run_id = self.save_candidate()
        folder = lab.export_run(run_id)
        source = (folder / "algorithm.py").read_bytes()
        report = (folder / "README.md").read_bytes()
        manifest = json.loads((folder / "manifest.json").read_text())
        self.assertEqual(manifest["source_sha256"], hashlib.sha256(source).hexdigest())
        self.assertEqual(manifest["report_sha256"], hashlib.sha256(report).hexdigest())
        self.assertEqual(manifest["status"], "local_publication_candidate")

    def test_existing_database_without_hold_table_still_opens(self) -> None:
        run_id = self.save_candidate()
        with closing(sqlite3.connect(self.root / "lab.sqlite3")) as connection, connection:
            connection.execute("DROP TABLE run_holds")
        self.assertTrue((lab.export_run(run_id) / "algorithm.py").exists())

    def test_legacy_record_without_explicit_flag_is_not_exported(self) -> None:
        run_id = self.save_candidate()
        record = lab.read_run(run_id).record
        del record["publish_candidate"]
        self.update_row(run_id, "UPDATE runs SET record = ? WHERE id = ?", json.dumps(record))
        with self.assertRaisesRegex(ValueError, "明示的な承認"):
            lab.export_run(run_id)
        self.assertFalse((self.root / "public" / run_id).exists())

    def test_tampered_source_is_not_exported(self) -> None:
        run_id = self.save_candidate()
        self.update_row(run_id, "UPDATE runs SET source = ? WHERE id = ?", b"tampered")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            lab.export_run(run_id)

    def test_score_column_mismatch_is_not_exported(self) -> None:
        run_id = self.save_candidate()
        self.update_row(run_id, "UPDATE runs SET score = ? WHERE id = ?", 75)
        with self.assertRaisesRegex(ValueError, "評価点"):
            lab.export_run(run_id)

    def test_later_regression_holds_prior_candidate(self) -> None:
        run_id = self.save_candidate()
        lab.save({"topic": "追試", "hold_run_id": run_id, "publish_candidate": False}, "退行")
        with self.assertRaisesRegex(ValueError, "保留"):
            lab.export_run(run_id)

    def test_invalid_candidate_payload_is_rejected_before_save(self) -> None:
        with self.assertRaisesRegex(ValueError, "75点"):
            lab.save({"topic": "失敗", "score": 74, "publish_candidate": True}, "", b"x")
        with self.assertRaisesRegex(ValueError, "真偽値"):
            lab.save({"topic": "不正", "score": 100, "publish_candidate": 1}, "", b"x")
        self.assertFalse((self.root / "lab.sqlite3").exists())


if __name__ == "__main__":
    unittest.main()
