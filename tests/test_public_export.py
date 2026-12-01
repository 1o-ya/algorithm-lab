import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.export_public import ROOT_FILES, export_snapshot


class PublicExportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.source = root / "source"
        self.target = root / "target"
        for name in ROOT_FILES:
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"sample: {name}\n", encoding="utf-8")
        report = self.source / "reports/result.md"
        report.parent.mkdir(parents=True)
        report.write_text("# Result\n", encoding="utf-8")

    def test_only_allowed_files_are_copied_with_hash_manifest(self) -> None:
        for name in ("lab.sqlite3", "work/raw.json", "public/held/algorithm.py"):
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("private", encoding="utf-8")
        manifest = export_snapshot(self.source, self.target)
        self.assertEqual(len(manifest), len(ROOT_FILES) + 1)
        self.assertFalse((self.target / "lab.sqlite3").exists())
        self.assertFalse((self.target / "work/raw.json").exists())
        self.assertFalse((self.target / "public/held/algorithm.py").exists())
        public_report = (self.target / "reports/result.md").read_bytes()
        published = json.loads((self.target / "PUBLICATION_MANIFEST.json").read_text())
        self.assertEqual(published["reports/result.md"],
                         hashlib.sha256(public_report).hexdigest())

    def test_sensitive_path_blocks_all_copying(self) -> None:
        (self.source / "README.md").write_text("/" + "Users/example/private", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "個人パス"):
            export_snapshot(self.source, self.target)
        self.assertFalse(self.target.exists())


if __name__ == "__main__":
    unittest.main()
