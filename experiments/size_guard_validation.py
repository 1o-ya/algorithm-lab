import argparse
import platform
import sys
from pathlib import Path

from experiments.frontier import frontier, frontier_adaptive, frontier_size_guard
from experiments.metrics4ml_validation import SOURCE_SHA256, SOURCE_URL
from experiments.unique_guard_validation import (evaluate, microseconds_text,
                                                 ratio_text, real_workloads,
                                                 result_paths, synthetic_workloads,
                                                 write_result)


def failures(attempts: list[dict[str, object]]) -> list[str]:
    failed: list[str] = []
    for attempt in attempts:
        measurements = attempt["measurements"]
        if not isinstance(measurements, list):
            raise ValueError("計時の形式が不正です")
        times = {item["algorithm"]: item["median_ns"] for item in measurements}
        if times["frontier_size_guard"] * 10 > times["frontier"] * 11:
            failed.append(str(attempt["workload"]))
    return failed


def make_record(attempts: list[dict[str, object]]) -> dict[str, object]:
    failed = failures(attempts)
    decision = ("1.1倍退行上限を超えたため保留: " + ", ".join(failed)
                if failed else "事前14条件で退行上限を満たしたが、独立評価前のため再利用候補は保留。")
    return {
        "topic": "長さ分岐によるパレート前線候補の追試",
        "demand": "市場需要・採用・購入意思・売上はunknown。",
        "hypothesis": "N<=1024は基準法、N>1024はadaptive法へ分岐する。",
        "development": "事前固定した8合成条件と6公開EDA条件で基準・旧候補・長さ分岐を交替計測。各15回の中央値、各回40呼出、ウォームアップ3回。",
        "attempts": attempts,
        "review": "独立AI評価はnot_run。全条件の正解は別実装の総当たりオラクルで照合。",
        "limitations": "ローカルPython計時。N<=1024の重複面積で得た速度改善は放棄。EDA実ワークフロー性能は未確認。",
        "decision": decision,
        "score": None,
        "publish_candidate": False,
        "regression_failures": failed,
        "parent_run_id": "dc58d4c210ca467892c56b9931cc52a3",
        "contract": "experiments/size_guard_contract_2026-12-01.json",
        "source": {"url": SOURCE_URL, "sha256": SOURCE_SHA256, "license": "BSD-3-Clause"},
        "environment": {"python": sys.version.split()[0],
                        "platform": platform.platform(), "machine": platform.machine()},
    }


def render_report(record: dict[str, object]) -> str:
    environment_note = ("計時環境詳細も実験JSONに保存。" if "environment" in record
                        else "計時環境の詳細は初回記録に保存されていない。")
    lines = [
        "# 長さ分岐によるパレート前線候補の追試", "",
        "N<=1024を基準法に戻す分岐を事前固定した14条件で測定。", "",
        "## 方法", "",
        "合成8条件は固定シード20261201。公開EDA6条件はIEEE CEDA DATC Metrics4MLのibex値。",
        f"アーカイブSHA-256: `{SOURCE_SHA256}`。元データはBSD-3-Clauseで本リポジトリには含めない。",
        "総当たりオラクルとの一致を確認。3回ウォームアップ、15回の中央値、各回40呼出、実行順交替。単位はマイクロ秒。", "",
        "再計測: `python3 -m experiments.size_guard_validation work/external/metrics-v212.tar.gz --replay-dir work/replay-size`。凍結結果は上書きしない。", "",
        "| 条件 | 点数 | 基準 | 旧候補 | 長さ分岐 | 新/基準 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    attempts = record["attempts"]
    if not isinstance(attempts, list):
        raise ValueError("試行データがありません")
    for attempt in attempts:
        times = {item["algorithm"]: item["median_ns"]
                 for item in attempt["measurements"]}
        base, prior, new = (times[name] for name in
                            ("frontier", "frontier_adaptive", "frontier_size_guard"))
        lines.append(f"| {attempt['workload']} | {attempt['size']} | "
                     f"{microseconds_text(base)} | {microseconds_text(prior)} | "
                     f"{microseconds_text(new)} | {ratio_text(new, base)} |")
    lines.extend(["", "## 判断と限界", "", str(record["decision"]), "",
                  "N=500の重複面積では旧候補の高速化を失う。独立AI評価はnot_run。",
                  "各方式15回の計時試料は実験JSONに保存。" + environment_note,
                  "実運用性能、需要、採用、購入意思、売上はunknown。", ""])
    return "\n".join(lines)


def run(archive_path: Path, replay_dir: Path | None = None) -> str:
    record_path, report_path = result_paths(
        replay_dir, "size_guard_validation_2026-12-01",
        "size-guard-validation-2026-12-01.md")
    if record_path.exists() or report_path.exists():
        raise FileExistsError("凍結済みの実験記録を上書きできません")
    cases = synthetic_workloads() + real_workloads(archive_path)
    algorithms = (frontier, frontier_adaptive, frontier_size_guard)
    record = make_record(evaluate(cases, algorithms))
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
