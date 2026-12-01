import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments import metrics4ml_validation as validation


class MetricsArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.archive = Path(self.temporary.name) / "metrics.tar.gz"

    def write_archive(self) -> None:
        rows = [
            ("asap7", "10.1", "2.345"),
            ("asap7", "10.1", "2.12"),
            ("asap7", "ERR", "N/A"),
            ("sky130hd", "20", "7"),
        ]
        with tarfile.open(self.archive, "w:gz") as archive:
            for index, (platform, area, period) in enumerate(rows):
                record = {
                    "run": {"flow__platform": platform},
                    "finish": {validation.AREA_KEY: area},
                    "globalroute": {validation.PERIOD_KEY: period},
                }
                content = json.dumps(record).encode()
                member = tarfile.TarInfo(f"metrics-{index}.json")
                member.size = len(content)
                archive.addfile(member, io.BytesIO(content))

    def test_invalid_rows_are_counted_and_platforms_stay_separate(self) -> None:
        self.write_archive()
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        with patch.object(validation, "SOURCE_SHA256", digest):
            groups = validation.load_archive(self.archive)
        asap7 = groups["asap7"]
        self.assertEqual(asap7.total, 3)
        self.assertEqual(asap7.rejected["area_and_period_invalid"], 1)
        self.assertEqual(asap7.points, [(101, 2345), (101, 2120)])
        self.assertEqual((asap7.area_scale, asap7.period_scale), (1, 3))
        self.assertEqual(groups["sky130hd"].points, [(20, 7)])

    def test_unexpected_archive_hash_is_rejected(self) -> None:
        self.write_archive()
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            validation.load_archive(self.archive)

    def test_regression_gate_uses_existing_ten_percent_limit(self) -> None:
        attempts = [
            {"platform": "asap7", "order": "sorted", "measurements": [
                {"algorithm": "frontier", "median_ns": 100},
                {"algorithm": "frontier_adaptive", "median_ns": 110},
            ]},
            {"platform": "sky130hd", "order": "shuffled", "measurements": [
                {"algorithm": "frontier", "median_ns": 100},
                {"algorithm": "frontier_adaptive", "median_ns": 111},
            ]},
        ]
        self.assertEqual(validation.regression_failures(attempts),
                         ["sky130hd:shuffled"])


if __name__ == "__main__":
    unittest.main()
