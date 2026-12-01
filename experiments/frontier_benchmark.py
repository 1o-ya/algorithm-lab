import random
from statistics import median
from time import perf_counter
from typing import Callable

from experiments.frontier import Point, frontier, frontier_by_area

Algorithm = Callable[[list[Point]], list[Point]]


def reference(points: list[Point]) -> list[Point]:
    unique = set(points)
    return sorted(
        (area, delay) for area, delay in unique
        if not any(
            x <= area and y <= delay and (x, y) != (area, delay)
            for x, y in unique
        )
    )


def benchmark(seed: int = 937531) -> list[dict]:
    rng = random.Random(seed)
    cases = [[], [(1, 2), (1, 1), (1, 1)], [(i, -i) for i in range(300)]]
    cases.extend(
        [(rng.randrange(45), rng.randrange(90)) for _ in range(rng.randrange(450))]
        for _ in range(100)
    )
    workloads = [
        [(rng.randrange(500), rng.randrange(1_000_000)) for _ in range(70_000)],
        [(i, -i) for i in range(16_000)],
    ]
    expected = [reference(case) for case in cases]
    measurements = []
    for algorithm in (frontier, frontier_by_area):
        correct = sum(algorithm(case) == answer for case, answer in zip(cases, expected))
        measurements.append({
            "variant": algorithm.__name__,
            "correct": correct,
            "cases": len(cases),
            "repeated_area_ms": elapsed_ms(algorithm, workloads[0]),
            "distinct_area_ms": elapsed_ms(algorithm, workloads[1]),
        })
    baseline = measurements[0]
    for result in measurements:
        speedup = baseline["repeated_area_ms"] / result["repeated_area_ms"]
        overhead = result["distinct_area_ms"] / baseline["distinct_area_ms"]
        result.update(speedup=round(speedup, 3), overhead=round(overhead, 3))
        result["score"] = (
            55 + (30 if speedup >= 1.2 else 0) + (15 if overhead <= 1.5 else 0)
            if result["correct"] == result["cases"] else 0
        )
    return measurements


def elapsed_ms(algorithm: Algorithm, points: list[Point]) -> float:
    samples = []
    for _ in range(7):
        started = perf_counter()
        algorithm(points)
        samples.append((perf_counter() - started) * 1_000)
    return round(median(samples), 4)
