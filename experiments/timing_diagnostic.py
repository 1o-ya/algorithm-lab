import argparse
import gc
import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from statistics import median
from time import perf_counter_ns, process_time_ns
from typing import Any, Callable

from experiments.frontier import Point, frontier, frontier_size_guard
from experiments.frontier_benchmark import reference
from experiments.unique_guard_validation import (result_paths, synthetic_workloads,
                                                 write_result)

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "experiments/timing_diagnostic_contract_2026-12-01.json"
STEM = "timing_diagnostic_2026-12-01"
REPORT_NAME = "timing-diagnostic-2026-12-01.md"
Algorithm = Callable[[list[Point]], list[Point]]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_contract() -> dict[str, Any]:
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    if not isinstance(contract, dict):
        raise ValueError("診断契約はJSONオブジェクトにしてください")
    return contract


def verify_sources(root: Path, frozen: dict[str, str]) -> None:
    for name, expected in frozen.items():
        path = root / name
        if not path.is_file() or digest(path.read_bytes()) != expected:
            raise ValueError(f"凍結ソースのハッシュが不一致: {name}")


def points_digest(points: list[Point]) -> str:
    encoded = json.dumps(points, separators=(",", ":"), ensure_ascii=False)
    return digest(encoded.encode("utf-8"))


def checked_cases(contract: dict[str, Any]) -> list[tuple[str, list[Point]]]:
    cases = {item.name: item.points for item in
             synthetic_workloads(contract["synthetic_seed"])}
    selected: list[tuple[str, list[Point]]] = []
    for spec in contract["workloads"]:
        name = spec["name"]
        points = cases.get(name)
        if (points is None or len(points) != spec["size"]
                or points_digest(points) != spec["points_json_sha256"]):
            raise ValueError(f"凍結入力のハッシュが不一致: {name}")
        selected.append((name, points))
    return selected


def measure_block(algorithm: Algorithm, points: list[Point], calls: int
                 ) -> dict[str, object]:
    gc_before = list(gc.get_count())
    wall_started = perf_counter_ns()
    cpu_started = process_time_ns()
    for _ in range(calls):
        algorithm(points)
    cpu_ns = process_time_ns() - cpu_started
    wall_ns = perf_counter_ns() - wall_started
    gc_after = list(gc.get_count())
    if wall_ns <= 0 or cpu_ns <= 0:
        raise ValueError("計時値が0以下です")
    return {"wall_ns": wall_ns, "cpu_ns": cpu_ns,
            "gc_before": gc_before, "gc_after": gc_after}


def algorithm_order(index: int) -> tuple[str, str]:
    return (("frontier", "frontier_size_guard") if index % 2 == 0 else
            ("frontier_size_guard", "frontier"))


def measure_pair(points: list[Point], index: int, calls: int
                ) -> dict[str, object]:
    order = algorithm_order(index)
    algorithms = {"frontier": frontier, "frontier_size_guard": frontier_size_guard}
    blocks = {name: measure_block(algorithms[name], points, calls) for name in order}
    return {"pair_index": index, "order": list(order), "blocks": blocks}


def checked_block(block: object) -> dict[str, Any]:
    if not isinstance(block, dict):
        raise ValueError("計時ブロックがありません")
    for timer in ("wall_ns", "cpu_ns"):
        if type(block.get(timer)) is not int or block[timer] <= 0:
            raise ValueError(f"計時値が不正です: {timer}")
    for key in ("gc_before", "gc_after"):
        counts = block.get(key)
        if (not isinstance(counts, list) or len(counts) != 3
                or any(type(value) is not int for value in counts)):
            raise ValueError(f"GC計数が不正です: {key}")
    return block


def validate_pairs(pairs: object, expected_count: int) -> list[dict[str, Any]]:
    if not isinstance(pairs, list) or len(pairs) != expected_count:
        raise ValueError("対計時の試料数が不正です")
    checked: list[dict[str, Any]] = []
    for index, pair in enumerate(pairs):
        if not isinstance(pair, dict) or pair.get("pair_index") != index:
            raise ValueError("対計時の番号が不正です")
        expected = list(algorithm_order(index))
        if pair.get("order") != expected or not isinstance(pair.get("blocks"), dict):
            raise ValueError("対計時の実行順が不正です")
        for name in expected:
            checked_block(pair["blocks"].get(name))
        checked.append(pair)
    return checked


def summarize_pairs(pairs: list[dict[str, Any]]) -> dict[str, float | int]:
    if not pairs:
        raise ValueError("対計時の試料がありません")
    wall_ratios: list[float] = []
    cpu_ratios: list[float] = []
    wall_baseline: list[int] = []
    wall_candidate: list[int] = []
    for pair in pairs:
        blocks = pair["blocks"]
        baseline = checked_block(blocks["frontier"])
        candidate = checked_block(blocks["frontier_size_guard"])
        wall_baseline.append(baseline["wall_ns"])
        wall_candidate.append(candidate["wall_ns"])
        wall_ratios.append(candidate["wall_ns"] / baseline["wall_ns"])
        cpu_ratios.append(candidate["cpu_ns"] / baseline["cpu_ns"])
    return {"paired_wall_median": median(wall_ratios),
            "paired_cpu_median": median(cpu_ratios),
            "separate_wall_medians_ratio": median(wall_candidate) / median(wall_baseline),
            "wall_ratio_min": min(wall_ratios), "wall_ratio_max": max(wall_ratios),
            "wall_pairs_over_1_10": sum(value > 1.1 for value in wall_ratios)}


def measure_case(name: str, points: list[Point], measurement: dict[str, Any]
                 ) -> dict[str, object]:
    expected = reference(points)
    for algorithm in (frontier, frontier_size_guard):
        if algorithm(points) != expected:
            raise ValueError(f"総当たりオラクル不一致: {name} {algorithm.__name__}")
        for _ in range(measurement["warmups_per_algorithm_per_workload"]):
            algorithm(points)
    pairs = [measure_pair(points, index, measurement["calls_per_algorithm_block"])
             for index in range(measurement["pairs_per_process_per_workload"])]
    return {"workload": name, "size": len(points), "points_json_sha256": points_digest(points),
            "oracle_frontier_points": len(expected), "pairs": pairs,
            "summary": summarize_pairs(pairs)}


def worker(index: int, contract: dict[str, Any]) -> dict[str, object]:
    measurement = contract["measurement"]
    if not 0 <= index < measurement["fresh_processes"]:
        raise ValueError("プロセス番号が不正です")
    verify_sources(ROOT, contract["frozen_sources_sha256"])
    cases = checked_cases(contract)
    if index % 2 == 1:
        cases.reverse()
    attempts = [measure_case(name, points, measurement) for name, points in cases]
    return {"process_index": index, "pid": os.getpid(),
            "environment": {"python": sys.version.split()[0],
                            "platform": platform.platform(), "machine": platform.machine(),
                            "gc_enabled": gc.isenabled()}, "attempts": attempts}


def run_process(index: int) -> dict[str, Any]:
    completed = subprocess.run(
        [sys.executable, "-m", "experiments.timing_diagnostic", "--worker-index", str(index)],
        cwd=ROOT, check=True, capture_output=True, text=True, timeout=120,
    )
    result = json.loads(completed.stdout)
    if not isinstance(result, dict):
        raise ValueError("子プロセスの結果が不正です")
    return result


def validate_processes(processes: list[dict[str, Any]], contract: dict[str, Any]
                       ) -> None:
    measurement = contract["measurement"]
    if len(processes) != measurement["fresh_processes"]:
        raise ValueError("子プロセス数が不正です")
    pids = [process.get("pid") for process in processes]
    if (any(type(pid) is not int or pid <= 0 for pid in pids)
            or len(set(pids)) != len(pids)):
        raise ValueError("子プロセスのPIDが不正または重複しています")
    names = [item["name"] for item in contract["workloads"]]
    for index, process in enumerate(processes):
        if process.get("process_index") != index:
            raise ValueError("子プロセス番号が不正です")
        attempts = process.get("attempts")
        expected = list(reversed(names)) if index % 2 == 1 else names
        if not isinstance(attempts, list) or len(attempts) != len(expected):
            raise ValueError("診断条件が欠けています")
        for name, attempt in zip(expected, attempts):
            if not isinstance(attempt, dict):
                raise ValueError("診断条件の形式が不正です")
            spec = next(item for item in contract["workloads"] if item["name"] == name)
            if (attempt.get("workload") != name or attempt.get("size") != spec["size"]
                    or attempt.get("points_json_sha256") != spec["points_json_sha256"]):
                raise ValueError("診断条件の入力が不正です")
            pairs = validate_pairs(attempt.get("pairs"),
                                   measurement["pairs_per_process_per_workload"])
            attempt["summary"] = summarize_pairs(pairs)


def make_record(processes: list[dict[str, Any]], contract: dict[str, Any]
                ) -> dict[str, object]:
    validate_processes(processes, contract)
    return {
        "topic": contract["topic"], "demand": "市場需要・採用・購入意思・売上はunknown。",
        "hypothesis": contract["hypothesis"],
        "development": "凍結した合成2条件を3つの新規プロセスで対計時。各方式3回ウォームアップ、30対×40呼出。AB/BAを交替し、壁時計・CPU時間・GC計数を全件保存。",
        "attempts": processes, "review": "独立AI評価はnot_run。総当たりオラクルと両方式の結果一致を各プロセスで検査。",
        "limitations": "合成2条件のローカル計時。CPU・壁時計の差だけで原因は特定できない。実EDAワークフロー性能と需要は未確認。",
        "decision": contract["decision"], "score": None, "publish_candidate": False,
        "parent_run_id": contract["parent_run_id"],
        "contract": "experiments/timing_diagnostic_contract_2026-12-01.json",
        "contract_sha256": digest(CONTRACT.read_bytes()),
        "runner_sha256": digest(Path(__file__).read_bytes()),
        "frozen_sources_sha256": contract["frozen_sources_sha256"],
        "prior_regression_limit": contract["prior_regression_limit"],
    }


def render_report(record: dict[str, object]) -> str:
    lines = ["# 長さ分岐の計時ばらつき診断", "",
             "事前固定した合成2条件を3つの新規プロセスで対計時。候補の合格判定ではありません。", "",
             "## 方法", "",
             "各プロセスで3回ウォームアップ後、30対を各方式40呼出で計測。偶数対は基準→分岐、奇数対は逆順。",
             "`perf_counter_ns`と`process_time_ns`の生値、GC計数、入力・ソースハッシュは実験JSONに保存。",
             "再実行: `python3 -m experiments.timing_diagnostic --replay-dir work/replay-timing`。凍結結果は上書きしない。", "",
             "| 条件 | プロセス | 対の壁時計比中央値 | 対のCPU比中央値 | 方式別壁時計中央値比 | 1.1倍超の対 |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    attempts = record["attempts"]
    if not isinstance(attempts, list):
        raise ValueError("診断結果がありません")
    for process in attempts:
        for attempt in process["attempts"]:
            summary = attempt["summary"]
            lines.append(f"| {attempt['workload']} | {process['process_index']} | "
                         f"{summary['paired_wall_median']:.4f} | "
                         f"{summary['paired_cpu_median']:.4f} | "
                         f"{summary['separate_wall_medians_ratio']:.4f} | "
                         f"{summary['wall_pairs_over_1_10']}/30 |")
    lines.extend(["", "## 判断と限界", "", str(record["decision"]), "",
                  "旧来の1.1倍上限は変更していません。長さ分岐は再計測で上限超過のため保留です。",
                  "壁時計とCPU時間の差は計時要因の手掛かりであり、OSやCPU負荷を原因と断定しません。",
                  "独立AI評価はnot_run。実運用性能、需要、採用、購入意思、売上はunknown。", ""])
    return "\n".join(lines)


def run(replay_dir: Path | None = None) -> str:
    record_path, report_path = result_paths(replay_dir, STEM, REPORT_NAME)
    if record_path.exists() or report_path.exists():
        raise FileExistsError("凍結済みの診断記録を上書きできません")
    contract = load_contract()
    verify_sources(ROOT, contract["frozen_sources_sha256"])
    checked_cases(contract)
    processes = [run_process(index) for index in
                 range(contract["measurement"]["fresh_processes"])]
    record = make_record(processes, contract)
    return write_result(record, render_report(record), record_path,
                        report_path, replay_dir is not None)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker-index", type=int)
    parser.add_argument("--replay-dir", type=Path)
    args = parser.parse_args()
    if args.worker_index is None:
        print(run(args.replay_dir))
    else:
        print(json.dumps(worker(args.worker_index, load_contract()), ensure_ascii=False))


if __name__ == "__main__":
    main()
