import argparse
import hashlib
import json
import platform
import random
import sys
import tarfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from typing import Callable

from experiments.frontier import Point, frontier, frontier_adaptive, frontier_by_area
from experiments.frontier_benchmark import reference
from lab import ROOT, ingest

SOURCE_COMMIT = "86a603b558d5aeb4ce80788aadd5fc5723ad81f4"
SOURCE_SHA256 = "59fa0cccf057ba0e9929e2ccd9e26a17b3c701bf09d6f55ac3875a9fca203eeb"
SOURCE_URL = (
    "https://raw.githubusercontent.com/ieee-ceda-datc/datc-rdf-Metrics4ML/"
    f"{SOURCE_COMMIT}/experiments/asap7_sky130hd__ibex_core__"
    "util_versus_place_density_v2.1.2/metrics/metrics.tar.gz"
)
AREA_KEY = "design__instance__area"
PERIOD_KEY = "timing__clock__period"
Algorithm = Callable[[list[Point]], list[Point]]


@dataclass(frozen=True)
class PlatformData:
    name: str
    points: list[Point]
    total: int
    rejected: Counter[str]
    area_scale: int
    period_scale: int


def positive_decimal(raw: object) -> Decimal | None:
    if isinstance(raw, bool):
        return None
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, TypeError):
        return None
    return value if value.is_finite() and value > 0 else None


def metric_pair(row: dict[str, object]) -> tuple[Decimal | None, Decimal | None]:
    finish = row.get("finish")
    route = row.get("globalroute")
    area = finish.get(AREA_KEY) if isinstance(finish, dict) else None
    period = route.get(PERIOD_KEY) if isinstance(route, dict) else None
    return positive_decimal(area), positive_decimal(period)


def scale_points(name: str, values: list[tuple[Decimal, Decimal]],
                 total: int, rejected: Counter[str]) -> PlatformData:
    if not values:
        raise ValueError(f"有効な測定値がありません: {name}")
    area_scale = max(0, *(-area.as_tuple().exponent for area, _ in values))
    period_scale = max(0, *(-period.as_tuple().exponent for _, period in values))
    points = [
        (int(area.scaleb(area_scale)), int(period.scaleb(period_scale)))
        for area, period in values
    ]
    return PlatformData(name, points, total, rejected, area_scale, period_scale)


def load_archive(path: Path) -> dict[str, PlatformData]:
    if hashlib.sha256(path.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError("入力アーカイブのSHA-256が一致しません")
    values: dict[str, list[tuple[Decimal, Decimal]]] = defaultdict(list)
    totals: Counter[str] = Counter()
    rejected: dict[str, Counter[str]] = defaultdict(Counter)
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            if not member.isfile() or not member.name.endswith(".json"):
                continue
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError(f"JSONを読み込めません: {member.name}")
            row = json.load(stream)
            if not isinstance(row, dict) or not isinstance(row.get("run"), dict):
                raise ValueError(f"実験メタデータが不正です: {member.name}")
            run = row["run"]
            name = str(run.get("flow__platform", "unknown"))
            totals[name] += 1
            area, period = metric_pair(row)
            if area is None or period is None:
                reason = ("area_and_period_invalid" if area is None and period is None
                          else "area_invalid" if area is None else "period_invalid")
                rejected[name][reason] += 1
                continue
            values[name].append((area, period))
    return {
        name: scale_points(name, values[name], total, rejected[name])
        for name, total in totals.items()
    }


def workloads(data: PlatformData) -> list[tuple[str, list[Point]]]:
    shuffled = data.points.copy()
    random.Random(20261201).shuffle(shuffled)
    return [
        ("archive_member_order", data.points),
        ("area_sorted", sorted(data.points)),
        ("seeded_shuffle", shuffled),
    ]


def measure(points: list[Point]) -> list[dict[str, object]]:
    algorithms: tuple[Algorithm, ...] = (frontier, frontier_by_area, frontier_adaptive)
    expected = reference(points)
    samples: list[list[int]] = [[] for _ in algorithms]
    for algorithm in algorithms:
        if algorithm(points) != expected:
            raise ValueError(f"正解が一致しません: {algorithm.__name__}")
        algorithm(points)
    for repetition in range(11):
        for offset in range(len(algorithms)):
            index = (repetition + offset) % len(algorithms)
            started = perf_counter_ns()
            for _ in range(40):
                algorithms[index](points)
            samples[index].append((perf_counter_ns() - started) // 40)
    return [
        {"algorithm": algorithm.__name__, "median_ns": median(samples[index]),
         "sample_ns": samples[index], "frontier_points": len(expected)}
        for index, algorithm in enumerate(algorithms)
    ]


def regression_failures(attempts: list[dict[str, object]]) -> list[str]:
    failures: list[str] = []
    for attempt in attempts:
        measurements = attempt["measurements"]
        if not isinstance(measurements, list):
            raise ValueError("計時データの形式が不正です")
        times = {item["algorithm"]: item["median_ns"] for item in measurements}
        if times["frontier_adaptive"] * 10 > times["frontier"] * 11:
            failures.append(f"{attempt['platform']}:{attempt['order']}")
    return failures


def make_record(data: dict[str, PlatformData]) -> dict[str, object]:
    attempts: list[dict[str, object]] = []
    for name, platform_data in sorted(data.items()):
        unique_areas = len({area for area, _ in platform_data.points})
        for order, points in workloads(platform_data):
            attempts.append({
                "platform": name, "order": order, "total": platform_data.total,
                "valid": len(points), "rejected": dict(platform_data.rejected),
                "unique_areas": unique_areas,
                "area_scale": platform_data.area_scale,
                "period_scale": platform_data.period_scale,
                "measurements": measure(points),
            })
    failures = regression_failures(attempts)
    decision = (
        "事前の1.1倍退行上限を超えたため公開候補を保留。該当条件: "
        + ", ".join(failures) if failures else
        "このデータでは退行上限内。独立評価と実ワークフローでの検証を続ける。"
    )
    return {
        "topic": "公開EDA測定値によるパレート前線候補の追試",
        "demand": "市場需要・採用・有料要望は未確認。公開EDAデータは入力分布の検証材料。",
        "hypothesis": "面積重複の多い実測点では集約が効き、重複の少ない実測点では退行の有無が判明する。",
        "development": "IEEE CEDA DATCのibex実験をプラットフォーム別に抽出。総当たりオラクルで正解を確認し、実測値の順序を3条件で比較。11回の交替順・各40回反復で計時。",
        "attempts": attempts,
        "review": "独立AI評価は未実施。総当たりオラクルは同じリポジトリ内の別実装。",
        "limitations": "アーカイブ順は実際の設計探索の到着順を表さない。2つの工程の面積と周期を組にした。小規模入力のローカル計時であり、EDA実運用の高速化を示さない。",
        "decision": decision,
        "score": None,
        "publish_candidate": False,
        "regression_failures": failures,
        "hold_run_id": "8716ac3590894a92ac74c1ab9d711321" if failures else None,
        "source": {"url": SOURCE_URL, "commit": SOURCE_COMMIT,
                   "sha256": SOURCE_SHA256, "license": "BSD-3-Clause",
                   "area_metric": f"finish.{AREA_KEY}",
                   "period_metric": f"globalroute.{PERIOD_KEY}"},
        "parent_run_id": "8716ac3590894a92ac74c1ab9d711321",
        "environment": {"python": sys.version.split()[0], "platform": platform.platform(),
                        "machine": platform.machine()},
    }


def run(path: Path) -> str:
    record = make_record(load_archive(path))
    output = ROOT / "experiments/metrics4ml_validation.json"
    output.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ingest(output, ROOT / "experiments/frontier.py")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    print(run(args.archive))


if __name__ == "__main__":
    main()
