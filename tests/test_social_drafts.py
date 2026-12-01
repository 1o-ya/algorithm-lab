import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import lab
import publication
from scripts.build_social_drafts import build_drafts, render_drafts


class SocialDraftTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        root_patch = patch.object(lab, "ROOT", self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)
        self.record: dict[str, object] = {
            "topic": "公開EDAの追試", "publish_candidate": False,
            "regression_failures": ["sky130hd:archive_member_order"],
            "decision": "退行上限を超えたため保留",
            "review": "独立AI評価は未実施",
            "demand": "需要・採用・有料要望は未確認",
            "attempts": [
                {"platform": "asap7", "order": "archive_member_order",
                 "total": 20, "valid": 18, "measurements": [
                     {"algorithm": "frontier", "median_ns": 100},
                     {"algorithm": "frontier_adaptive", "median_ns": 40}]},
                {"platform": "sky130hd", "order": "archive_member_order",
                 "total": 20, "valid": 10, "measurements": [
                     {"algorithm": "frontier", "median_ns": 100},
                     {"algorithm": "frontier_adaptive", "median_ns": 130}]},
            ],
        }
        self.run_id = lab.save(self.record, "検証済みの実験レポート")
        self.record_path = self.root / "record.json"
        self.record_path.write_text(json.dumps(self.record), encoding="utf-8")
        self.output_path = self.root / "draft.md"
        self.url = "https://github.com/1o-ya/algorithm-lab/blob/main/reports/a.md"
        published = self.root / "reports/a.md"
        published.parent.mkdir()
        published.write_bytes(b"published report")
        remote_patch = patch.object(publication, "fetch_github_report",
                                    return_value=b"published report")
        self.remote = remote_patch.start()
        self.addCleanup(remote_patch.stop)

    def test_draft_uses_published_url_and_recorded_measurements(self) -> None:
        publication.record_publication(self.run_id, "github", self.url)
        build_drafts(self.run_id, self.record_path, self.output_path)
        draft = self.output_path.read_text(encoding="utf-8")
        x_post = draft.split("## X（未投稿）\n\n", 1)[1].split("\n\n## note", 1)[0]
        self.assertLessEqual(len(x_post), 280)
        self.assertIn("asap7は基準比40.00%", x_post)
        self.assertIn("sky130hdは130.00%", x_post)
        self.assertIn("候補は保留", x_post)
        self.assertIn("独立AI評価・採用・売上は未確認", x_post)
        self.assertIn(self.url, draft)
        self.assertIn("SNS原稿と公開記録", draft)

    def test_unpublished_run_cannot_create_draft(self) -> None:
        with self.assertRaisesRegex(ValueError, "GitHub公開記録"):
            build_drafts(self.run_id, self.record_path, self.output_path)
        self.assertFalse(self.output_path.exists())

    def test_changed_experiment_json_is_rejected(self) -> None:
        publication.record_publication(self.run_id, "github", self.url)
        self.record["decision"] = "別の結果"
        self.record_path.write_text(json.dumps(self.record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "一致しません"):
            build_drafts(self.run_id, self.record_path, self.output_path)

    def test_unverified_status_is_rejected(self) -> None:
        self.record["review"] = "独立AI評価済み"
        with self.assertRaisesRegex(ValueError, "独立評価"):
            render_drafts(self.record, self.url)

    def test_draft_rejects_changed_github_body(self) -> None:
        publication.record_publication(self.run_id, "github", self.url)
        self.remote.return_value = b"changed body"
        with self.assertRaisesRegex(ValueError, "公開本文"):
            build_drafts(self.run_id, self.record_path, self.output_path)
        self.assertFalse(self.output_path.exists())

    def test_published_note_is_labeled_with_actual_url(self) -> None:
        publication.record_publication(self.run_id, "github", self.url)
        publication.record_publication(
            self.run_id, "note", "https://note.com/ai_izon/n/nedea0e0f829f"
        )
        build_drafts(self.run_id, self.record_path, self.output_path)
        self.assertIn("## note（公開済み: https://note.com/ai_izon/n/nedea0e0f829f）",
                      self.output_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
