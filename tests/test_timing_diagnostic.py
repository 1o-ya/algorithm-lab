import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments.timing_diagnostic import (checked_cases, digest, load_contract,
                                           make_record, run, summarize_pairs,
                                           validate_pairs, validate_processes,
                                           verify_sources)


def sample_pair(index: int, baseline_wall: int, candidate_wall: int
                ) -> dict[str, object]:
    order = (["frontier", "frontier_size_guard"] if index % 2 == 0 else
             ["frontier_size_guard", "frontier"])
    return {"pair_index": index, "order": order, "blocks": {
        "frontier": {"wall_ns": baseline_wall, "cpu_ns": baseline_wall,
                     "gc_before": [1, 2, 3], "gc_after": [1, 2, 4]},
        "frontier_size_guard": {"wall_ns": candidate_wall,
                                "cpu_ns": candidate_wall, "gc_before": [1, 2, 3],
                                "gc_after": [1, 2, 4]},
    }}


class TimingDiagnosticTests(unittest.TestCase):
    def test_paired_median_differs_from_separate_medians(self) -> None:
        pairs = validate_pairs([sample_pair(0, 100, 90), sample_pair(1, 200, 260)], 2)
        summary = summarize_pairs(pairs)
        self.assertAlmostEqual(summary["paired_wall_median"], 1.1)
        self.assertAlmostEqual(summary["separate_wall_medians_ratio"], 350 / 300)
        self.assertEqual(summary["wall_pairs_over_1_10"], 1)

    def test_pair_validation_rejects_missing_sample_and_wrong_order(self) -> None:
        with self.assertRaisesRegex(ValueError, "試料数"):
            validate_pairs([sample_pair(0, 100, 100)], 2)
        bad = sample_pair(0, 100, 100)
        bad["order"] = ["frontier_size_guard", "frontier"]
        with self.assertRaisesRegex(ValueError, "実行順"):
            validate_pairs([bad], 1)

    def test_frozen_source_and_input_hashes_are_checked(self) -> None:
        contract = load_contract()
        self.assertEqual(len(checked_cases(contract)), 2)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "experiments/frontier.py"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"original")
            verify_sources(root, {"experiments/frontier.py": digest(b"original")})
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "ハッシュ"):
                verify_sources(root, {"experiments/frontier.py": digest(b"original")})

    def test_run_refuses_existing_frozen_record_before_spawn(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "experiments/timing_diagnostic_2026-12-01.json"
            destination.parent.mkdir(parents=True)
            destination.write_text("{}", encoding="utf-8")
            with patch("experiments.timing_diagnostic.run_process") as spawn:
                with self.assertRaises(FileExistsError):
                    run(Path(directory))
                spawn.assert_not_called()

    def test_diagnostic_record_cannot_promote_candidate(self) -> None:
        contract = load_contract()
        contract["measurement"] = dict(contract["measurement"], fresh_processes=1,
                                       pairs_per_process_per_workload=2)
        contract["workloads"] = contract["workloads"][:1]
        spec = contract["workloads"][0]
        pairs = validate_pairs([sample_pair(0, 100, 100),
                                sample_pair(1, 100, 100)], 2)
        process = {"process_index": 0, "pid": 101, "attempts": [{
            "workload": spec["name"], "size": spec["size"],
            "points_json_sha256": spec["points_json_sha256"], "pairs": pairs,
        }]}
        record = make_record([process], contract)
        self.assertIsNone(record["score"])
        self.assertFalse(record["publish_candidate"])
        self.assertIn("保留", record["decision"])

    def test_duplicate_child_pids_are_rejected(self) -> None:
        contract = load_contract()
        contract["measurement"] = dict(contract["measurement"], fresh_processes=2)
        with self.assertRaisesRegex(ValueError, "PID"):
            validate_processes([{"pid": 101}, {"pid": 101}], contract)


if __name__ == "__main__":
    unittest.main()
