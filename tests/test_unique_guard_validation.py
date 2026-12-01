import tempfile
import unittest
from pathlib import Path

from experiments.unique_guard_validation import (failures, measure,
                                                 result_paths, synthetic_workloads,
                                                 write_result)


class UniqueGuardValidationTests(unittest.TestCase):
    def test_synthetic_cases_are_fixed_and_cover_eight_conditions(self) -> None:
        first = synthetic_workloads()
        second = synthetic_workloads()
        self.assertEqual(first, second)
        self.assertEqual(len(first), 8)
        self.assertEqual(len(first[0].points), 500)
        self.assertEqual(len(first[4].points), 2000)
        self.assertEqual(len({area for area, _ in first[2].points}), 500)

    def test_regression_gate_uses_predeclared_ten_percent_limit(self) -> None:
        attempts = [{"workload": "sample", "measurements": [
            {"algorithm": "frontier", "median_ns": 100},
            {"algorithm": "frontier_guarded", "median_ns": 111},
        ]}]
        self.assertEqual(failures(attempts), ["sample"])
        attempts[0]["measurements"][1]["median_ns"] = 110
        self.assertEqual(failures(attempts), [])

    def test_measure_preserves_raw_samples(self) -> None:
        measurements = measure([(1, 3), (2, 2), (2, 4), (3, 1)])
        self.assertEqual({item["algorithm"] for item in measurements},
                         {"frontier", "frontier_adaptive", "frontier_guarded"})
        self.assertTrue(all(len(item["samples_ns"]) == 15 for item in measurements))

    def test_replay_writes_new_directory_without_overwriting(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            record_path, report_path = result_paths(
                Path(directory), "replay", "replay.md")
            first = write_result({"topic": "replay"}, "first report",
                                 record_path, report_path, True)
            self.assertEqual(first, str(report_path))
            with self.assertRaisesRegex(FileExistsError, "上書き"):
                write_result({"topic": "changed"}, "changed report",
                             record_path, report_path, True)
            self.assertEqual(report_path.read_text(encoding="utf-8"), "first report")


if __name__ == "__main__":
    unittest.main()
