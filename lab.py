import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TypeAlias
from uuid import uuid4
from zoneinfo import ZoneInfo

from experiments.frontier_benchmark import benchmark

ROOT = Path(__file__).resolve().parent
RunRecord: TypeAlias = dict[str, object]


@dataclass(frozen=True)
class StoredRun:
    score: int | None
    report: str
    source: bytes | None
    record: RunRecord


def prepare_record(record: RunRecord, source: bytes | None) -> RunRecord:
    prepared = record.copy()
    topic = prepared.get("topic")
    if not isinstance(topic, str) or not topic.strip():
        raise ValueError("テーマが必要です")
    score = prepared.get("score")
    if score is not None and (type(score) is not int or not 0 <= score <= 100):
        raise ValueError("点数は0〜100の整数かnullにしてください")
    candidate = prepared.get("publish_candidate", False)
    if type(candidate) is not bool:
        raise ValueError("publish_candidate は真偽値にしてください")
    prepared["publish_candidate"] = candidate
    digest = hashlib.sha256(source).hexdigest() if source is not None else None
    if prepared.get("source_sha256") not in (None, digest):
        raise ValueError("保存ソースのSHA-256が記録と一致しません")
    if digest is not None:
        prepared["source_sha256"] = digest
    if candidate and (score is None or score < 75 or source is None):
        raise ValueError("公開候補には75点以上の評価とソースが必要です")
    hold_run_id = prepared.get("hold_run_id")
    if hold_run_id is not None and (not isinstance(hold_run_id, str) or not hold_run_id):
        raise ValueError("hold_run_id は実験IDにしてください")
    return prepared


def save(record: RunRecord, report: str, source: bytes | None = None) -> str:
    record = prepare_record(record, source)
    run_id = uuid4().hex
    with closing(sqlite3.connect(ROOT / "lab.sqlite3")) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, topic TEXT NOT NULL,
            score INTEGER, record TEXT NOT NULL, report TEXT NOT NULL, source BLOB
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS run_holds (
            run_id TEXT PRIMARY KEY, target_run_id TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS run_holds_target ON run_holds(target_run_id)")
        db.execute(
            "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?)",
            (run_id, datetime.now(ZoneInfo("Asia/Tokyo")).isoformat(),
             record["topic"], record.get("score"),
             json.dumps(record, ensure_ascii=False), report, source),
        )
        if record.get("hold_run_id") is not None:
            db.execute("INSERT INTO run_holds VALUES (?, ?)",
                       (run_id, record["hold_run_id"]))
    return run_id


def pilot() -> str:
    results = benchmark()
    candidate = results[1]
    hypothesis = "同じ面積の設計点が多い場合、面積ごとに最短遅延の点を先に残すと、整列対象を減らせる。"
    development = "全点を整列する基準実装と、面積ごとに集約してから整列する候補を実装。小規模ケースの正解は総当たりで算出。"
    limitations = "合成データによるローカル検証。実EDAデータ・市場需要・独立したAIレビューは未検証。"
    source = (ROOT / "experiments/frontier.py").read_bytes()
    record = {
        "topic": "EDA設計探索・面積と遅延のパレート前線",
        "demand": "市場需要は未検証。合成入力での技術実験のみ。",
        "hypothesis": hypothesis,
        "development": development,
        "attempts": results,
        "score": candidate["score"],
        "limitations": limitations,
        "decision": "実EDAデータに近い点群で再検証する",
        "review": "独立評価は未実施。固定シードの小規模ケースのみ検証。",
        "publish_candidate": False,
        "source_sha256": hashlib.sha256(source).hexdigest(),
    }
    report = f"""# {record['topic']}

## 仮説

{hypothesis}

## 開発

{development}

## 結果

| 方式 | 正解件数 | 面積重複あり | 面積が全て異なる | 点数 |
| --- | --- | --- | --- | --- |
"""
    for result in results:
        report += (
            f"| {result['variant']} | {result['correct']}/{result['cases']} | "
            f"{result['repeated_area_ms']} ms | {result['distinct_area_ms']} ms | "
            f"{result['score']} |\n"
        )
    report += f"""
各計時は7回の中央値。全ケース正解で55点、重複面積で1.2倍以上なら30点、
面積が全て異なるケースで基準の1.5倍以内なら15点。75点以上が技術合格。

## 限界と次の判断

{limitations} 次は{record['decision']}。
"""
    return save(record, report, source)


def read_run(run_id: str) -> StoredRun:
    with closing(sqlite3.connect(ROOT / "lab.sqlite3")) as db:
        row = db.execute(
            "SELECT score, report, source, record FROM runs WHERE id = ?", (run_id,)
        ).fetchone()
    if row is None:
        raise SystemExit("実験IDが見つかりません")
    score, report, source, record_json = row
    record = json.loads(record_json)
    if not isinstance(record, dict):
        raise ValueError("実験記録の形式が不正です")
    return StoredRun(score, report, source, record)


def is_held(run_id: str) -> bool:
    with closing(sqlite3.connect(ROOT / "lab.sqlite3")) as db:
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'run_holds'"
        ).fetchone()
        if exists is None:
            return False
        row = db.execute(
            "SELECT 1 FROM run_holds WHERE target_run_id = ? LIMIT 1", (run_id,)
        ).fetchone()
    return row is not None


def ingest(record_path: Path, source_path: Path | None) -> str:
    record = json.loads(record_path.read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ValueError("実験記録はJSONオブジェクトにしてください")
    fields = {
        "topic": "テーマ",
        "demand": "需要の根拠",
        "hypothesis": "仮説",
        "development": "開発",
        "attempts": "試行と測定結果",
        "review": "独立評価",
        "limitations": "限界",
        "decision": "次の判断",
    }
    for field in fields:
        if not record.get(field):
            raise ValueError(f"不足している項目: {field}")
    source = source_path.read_bytes() if source_path else None
    record = prepare_record(record, source)
    score = record.get("score")
    report = f"# {record['topic']}\n\n技術評価 **{score if score is not None else '未採点'}**\n"
    for field, title in list(fields.items())[1:]:
        value = record[field]
        if not isinstance(value, str):
            value = "\x60\x60\x60json\n" + json.dumps(value, ensure_ascii=False, indent=2) + "\n\x60\x60\x60"
        report += f"\n## {title}\n\n{value}\n"
    return save(record, report, source)


def export_run(run_id: str) -> Path:
    stored = read_run(run_id)
    record = stored.record
    source = stored.source
    score = stored.score
    if record.get("publish_candidate") is not True:
        raise ValueError("公開候補の明示的な承認がありません")
    if is_held(run_id):
        raise ValueError("後続の実験で公開候補が保留されています")
    if (type(score) is not int or score < 75
            or type(record.get("score")) is not int or record["score"] != score):
        raise ValueError("保存された評価点が一致しません")
    if source is None or record.get("source_sha256") != hashlib.sha256(source).hexdigest():
        raise ValueError("保存ソースのSHA-256が記録と一致しません")
    folder = ROOT / "public" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "algorithm.py").write_bytes(source)
    (folder / "README.md").write_text(stored.report, encoding="utf-8")
    manifest = {
        "run_id": run_id,
        "status": "local_publication_candidate",
        "source_sha256": record["source_sha256"],
        "report_sha256": hashlib.sha256(stored.report.encode()).hexdigest(),
    }
    (folder / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return folder


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("pilot", "list", "report", "export", "ingest"))
    parser.add_argument("run_id", nargs="?")
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    if args.action == "ingest":
        if not args.run_id:
            parser.error("記録するJSONのパスが必要です")
        try:
            print(ingest(Path(args.run_id), args.source))
        except ValueError as exc:
            parser.error(str(exc))
        return
    if args.action == "pilot":
        print(pilot())
        return
    if args.action == "list":
        with closing(sqlite3.connect(ROOT / "lab.sqlite3")) as db:
            for row in db.execute("SELECT id, created_at, topic, score FROM runs ORDER BY created_at DESC"):
                print(*row, sep="\t")
        return
    if not args.run_id:
        parser.error("実験IDが必要です")
    stored = read_run(args.run_id)
    if args.action == "report":
        print(stored.report)
        return
    try:
        print(export_run(args.run_id))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
