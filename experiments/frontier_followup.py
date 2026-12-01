import json
import random
from statistics import median
from time import perf_counter

from experiments.frontier import frontier, frontier_adaptive, frontier_by_area
from experiments.frontier_benchmark import reference
from lab import ROOT, ingest


def run() -> str:
    rng = random.Random(681570)
    algorithms = (frontier, frontier_by_area, frontier_adaptive)
    cases = [[], [(0, -1)], [(1, 2), (1, 1), (1, 1)]]
    for _ in range(180):
        case = [(rng.randrange(-80, 81), rng.randrange(-100, 101))
                for _ in range(rng.randrange(250))]
        cases.extend((case, sorted(case), sorted(case, reverse=True)))
    expected = [reference(case) for case in cases]
    distinct = [(i, -i) for i in range(20_000)]
    shuffled = distinct[:]
    rng.shuffle(shuffled)
    workloads = {
        "重複あり・ランダム順": [(rng.randrange(500), rng.randrange(1_000_000))
                               for _ in range(70_000)],
        "全点異なる・整列済み": distinct,
        "全点異なる・ランダム順": shuffled,
    }
    attempts = []
    for algorithm in algorithms:
        correct = sum(algorithm(case) == answer for case, answer in zip(cases, expected))
        attempts.append({"方式": algorithm.__name__, "正解": f"{correct}/{len(cases)}",
                         "correct": correct, "処理時間ms": {}})

    for name, workload in workloads.items():
        for algorithm in algorithms:
            assert algorithm(workload) == frontier(workload)
        samples: list[list[float]] = [[], [], []]
        for repetition in range(12):
            for offset in range(3):
                index = (repetition + offset) % 3
                start = perf_counter()
                algorithms[index](workload)
                samples[index].append((perf_counter() - start) * 1_000)
        for attempt, timings in zip(attempts, samples):
            attempt["処理時間ms"][name] = round(median(timings), 3)

    baseline, previous, candidate = (item["処理時間ms"] for item in attempts)
    duplicate, ordered, unordered = workloads
    all_correct = attempts[2]["correct"] == len(cases)
    score = (
        55
        + 15 * (candidate[duplicate] <= baseline[duplicate] / 1.2)
        + 15 * (candidate[ordered] <= baseline[ordered])
        + 15 * (candidate[unordered] <= baseline[unordered] * 1.1)
    ) if all_correct else 0
    adopt = score >= 75 and all(candidate[key] <= baseline[key] * 1.1 for key in workloads)
    decision = (
        "改良版を公開候補に採用。次は公開EDAの合成ログで入力分布と効果を確認。"
        if adopt else
        "公開候補を保留。次は実データの順序・面積重複率を調べ、条件に応じて方式を切り替える価値を評価する。"
    )
    record = {
        "topic": "EDA面積・遅延パレート前線の自己改善1",
        "demand": "前回の実験で面積がすべて異なると約31%遅くなった。市場需要は今回未検証。",
        "hypothesis": "面積集約と前線抽出の間にあった再ハッシュを省略し、面積順に入力されていれば整列を省略する。",
        "development": "元の整列方式、面積集約方式、整列を必要時だけ行う改良方式を比較した。計時は実行順を交替した12回の中央値。",
        "attempts": attempts,
        "review": "固定シードの543ケースを総当たりオラクルと比較。別のサブエージェントによる評価は未実施。",
        "limitations": "合成入力を使用。55点は全問正解が必須。重複入力で1.2倍以上高速、整列済み入力で基準以下、未整列入力で基準比1.1倍以内に各15点。公開候補は75点以上かつ全ワークロードで基準比1.1倍以内。",
        "decision": decision,
        "score": score,
        "publish_candidate": adopt,
        "parent_run_id": "aa463642a84c4facba91f77941fbfd4d",
    }
    path = ROOT / "experiments/frontier_followup.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ingest(path, ROOT / "experiments/frontier.py")


if __name__ == "__main__":
    print(run())
