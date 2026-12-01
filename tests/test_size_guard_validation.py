import unittest

from experiments.size_guard_validation import failures, make_record, render_report


class SizeGuardValidationTests(unittest.TestCase):
    def test_regression_is_held_even_when_other_conditions_pass(self) -> None:
        attempts = [
            {"workload": "pass", "measurements": [
                {"algorithm": "frontier", "median_ns": 100},
                {"algorithm": "frontier_size_guard", "median_ns": 110}]},
            {"workload": "fail", "measurements": [
                {"algorithm": "frontier", "median_ns": 100},
                {"algorithm": "frontier_size_guard", "median_ns": 111}]},
        ]
        self.assertEqual(failures(attempts), ["fail"])
        record = make_record(attempts)
        self.assertFalse(record["publish_candidate"])
        self.assertIn("保留", record["decision"])

    def test_all_measured_conditions_still_wait_for_independent_review(self) -> None:
        attempts = [{"workload": "pass", "size": 500, "measurements": [
            {"algorithm": "frontier", "median_ns": 100},
            {"algorithm": "frontier_adaptive", "median_ns": 90},
            {"algorithm": "frontier_size_guard", "median_ns": 100},
        ]}]
        record = make_record(attempts)
        self.assertFalse(record["publish_candidate"])
        self.assertIn("独立評価前", record["decision"])
        self.assertIn("not_run", render_report(record))


if __name__ == "__main__":
    unittest.main()
