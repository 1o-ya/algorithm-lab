import argparse
import json
import platform
import random
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from typing import Callable

from experiments.frontier import Point, frontier, frontier_adaptive, frontier_guarded
from experiments.frontier_benchmark import reference
from experiments.metrics4ml_validation import (SOURCE_COMMIT, SOURCE_SHA256,
                                               SOURCE_URL, load_archive, workloads)
from lab import ROOT, ingest

Algorithm = Callable[[list[Point]], list[Point]]
ALGORITHMS: tuple[Algorithm, ...] = (frontier, frontier_adaptive, frontier_guarded)


@dataclass(frozen=True)
class Workload:
    name: str
    points: list[Point]


def synthetic_workloads(seed: int = 20261201) -> list[Workload]:
    rng = random.Random(seed)
    cases: list[Workload] = []
    for size in (500, 2000):
        duplicate = [(rng.randrange(32), rng.randrange(1_000_000))
                     for _ in range(size)]
        unique = [(area, -area) for area in range(size)]
        shuffled = unique.copy()
        rng.shuffle(shuffled)
        cases.extend([
            Workload(f"N={size} high_dup_unsorted", duplicate),
            Workload(f"N={size} unique_sorted", unique),
            Workload(f"N={size} unique_shuffled", shuffled),
            Workload(f"N={size} unique_reverse", list(reversed(unique))),
        ])
    return cases


def real_workloads(archive_path: Path) -> list[Workload]:
    data = load_archive(archive_path)
    cases: list[Workload] = []
    for name in ("asap7", "sky130hd"):
        if name not in data:
            raise ValueError(f"プラットフォームがありません: {name}")
        cases.extend(Workload(f"{name} {order}", points)
                     for order, points in workloads(data[name]))
    return cases


def measure(points: list[Point], algorithms: tuple[Algorithm, ...] = ALGORITHMS
            ) -> list[dict[str, object]]:
    expected = reference(points)
    samples: list[list[int]] = [[] for _ in algorithms]
    for algorithm in algorithms:
        if algorithm(points) != expected:
            raise ValueError(f"オラクル不一致: {algorithm.__name__}")
        for _ in range(3):
            algorithm(points)
    for repetition in range(15):
        for offset in range(len(algorithms)):
            index = (repetition + offset) % len(algorithms)
            started = perf_counter_ns()
            for _ in range(40):
                algorithms[index](points)
            samples[index].append((perf_counter_ns() - started) // 40)
    return [
        {"algorithm": algorithm.__name__, "median_ns": int(median(samples[index])),
         "samples_ns": samples[index], "frontier_points": len(expected)}
        for index, algorithm in enumerate(algorithms)
    ]


def evaluate(cases: list[Workload], algorithms: tuple[Algorithm, ...] = ALGORITHMS
             ) -> list[dict[str, object]]:
    return [{"workload": case.name, "size": len(case.points),
             "measurements": measure(case.points, algorithms)} for case in cases]


def failures(attempts: list[dict[str, object]]) -> list[str]:
    failed: list[str] = []
    for attempt in attempts:
        measurements = attempt["measurements"]
        if not isinstance(measurements, list):
            raise ValueError("計時の形式が不正です")
        times = {item["algorithm"]: item["median_ns"] for item in measurements}
        if times["frontier_guarded"] * 10 > times["frontier"] * 11:
            failed.append(str(attempt["workload"]))
    return failed


def make_record(attempts: list[dict[str, object]]) -> dict[str, object]:
    failed = failures(attempts)
    decision = ("1.1倍退行上限を超えたため保留: " + ", ".join(failed)
                if failed else "計測条件内では退行上限を満たした。独立評価前のため再利用候補は保留。")
    return {
        "topic": "中規模の全面積ユニーク入力向け分岐の追試",
        "demand": "市場需要・採用・購入意思・売上はunknown。",
        "hypothesis": "先頭12点で重複面積がなければ小中規模入力を基準法へ戻す。",
        "development": "事前固定した8合成条件と6公開EDA条件で基準・旧候補・新候補を交替計測。各15回の中央値、各回40呼出、ウォームアップ3回。",
        "attempts": attempts,
        "review": "独立AI評価はnot_run。全条件の正解は別実装の総当たりオラクルで照合。",
        "limitations": "ローカルPython計時。EDAの実ワークフローでの高速化は未確認。合成入力と公開EDA測定値の到着順は運用を代表しない。",
        "decision": decision,
        "score": None,
        "publish_candidate": False,
        "regression_failures": failed,
        "parent_run_id": "e1d681e1ed154c5293e824c8ff783184",
        "contract": "experiments/unique_guard_contract_2026-12-01.json",
        "source": {"url": SOURCE_URL, "commit": SOURCE_COMMIT,
                   "sha256": SOURCE_SHA256, "license": "BSD-3-Clause"},
        "environment": {"python": sys.version.split()[0],
                        "platform": platform.platform(), "machine": platform.machine()},
    }


def ratio_text(numerator: int, denominator: int) -> str:
    return f"{(Decimal(numerator) / Decimal(denominator)).quantize(Decimal('0.01'))}x"


def microseconds_text(nanoseconds: int) -> str:
    return str((Decimal(nanoseconds) / Decimal(1000)).quantize(Decimal("0.01")))


def render_report(record: dict[str, object]) -> str:
    rows = [
        "# 中規模の全面積ユニーク入力向け分岐の追試", "",
        "基準法への早期分岐を事前固定した14条件で測定。候補コードは独立評価前のため保留。", "",
        "## 方法", "",
        "合成8条件は固定シード20261201。公開EDA6条件はIEEE CEDA DATC Metrics4MLのibex値。",
        f"元アーカイブSHA-256: `{SOURCE_SHA256}`。元データはBSD-3-Clauseで本リポジトリには含めない。",
        "総当たりオラクルとの一致を確認し、各方式3回ウォームアップ後、15回の中央値を採用。",
        "各回40呼出、方式の実行順は交替。単位はマイクロ秒。", "",
        "再計測: `python3 -m experiments.unique_guard_validation work/external/metrics-v212.tar.gz --replay-dir work/replay-unique`。凍結結果は上書きしない。", "",
        "| 条件 | 点数 | 基準 | 旧候補 | 新候補 | 新/基準 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    attempts = record["attempts"]
    if not isinstance(attempts, list):
        raise ValueError("試行データがありません")
    for attempt in attempts:
        times = {item["algorithm"]: item["median_ns"]
                 for item in attempt["measurements"]}
        base, prior, new = (times[name] for name in
                            ("frontier", "frontier_adaptive", "frontier_guarded"))
        rows.append(f"| {attempt['workload']} | {attempt['size']} | "
                    f"{microseconds_text(base)} | {microseconds_text(prior)} | "
                    f"{microseconds_text(new)} | {ratio_text(new, base)} |")
    rows.extend(["", "## 判定", "", str(record["decision"]), "",
                 "1.1倍の退行上限は事前固定。独立AI評価はnot_run。",
                 "測定環境・各方式15回の計時試料・失敗条件は実験JSONに記録。",
                 "実運用性能、需要、採用、購入意思、売上はunknown。", ""])
    return "\n".join(rows)


def result_paths(replay_dir: Path | None, stem: str, report_name: str
                 ) -> tuple[Path, Path]:
    output_root = replay_dir if replay_dir is not None else ROOT
    return (output_root / "experiments" / f"{stem}.json",
            output_root / "reports" / report_name)


def write_result(record: dict[str, object], report: str, record_path: Path,
                 report_path: Path, replay: bool) -> str:
    if record_path.exists() or report_path.exists():
        raise FileExistsError("凍結済みの実験記録を上書きできません")
    record_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with record_path.open("x", encoding="utf-8") as target:
        target.write(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    with report_path.open("x", encoding="utf-8") as target:
        target.write(report)
    if replay:
        return str(report_path)
    return ingest(record_path, ROOT / "experiments/frontier.py")


def run(archive_path: Path, replay_dir: Path | None = None) -> str:
    record_path, report_path = result_paths(
        replay_dir, "unique_guard_validation_2026-12-01",
        "unique-guard-validation-2026-12-01.md")
    if record_path.exists() or report_path.exists():
        raise FileExistsError("凍結済みの実験記録を上書きできません")
    cases = synthetic_workloads() + real_workloads(archive_path)
    record = make_record(evaluate(cases))
    return write_result(record, render_report(record), record_path,
                        report_path, replay_dir is not None)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("--replay-dir", type=Path)
    args = parser.parse_args()
    print(run(args.archive, args.replay_dir))


if __name__ == "__main__":
    main()
