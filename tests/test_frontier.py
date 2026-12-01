import itertools
import random
import unittest

from experiments.frontier import (Point, frontier, frontier_adaptive,
                                  frontier_by_area, frontier_guarded,
                                  frontier_size_guard)


def exhaustive_oracle(points: list[Point]) -> list[Point]:
    candidates = set(points)
    return sorted(
        point for point in candidates
        if not any(other != point and other[0] <= point[0]
                   and other[1] <= point[1] for other in candidates)
    )


class FrontierCorrectnessTests(unittest.TestCase):
    def test_every_short_sequence_of_ties_and_negative_values(self) -> None:
        alphabet = list(itertools.product((-1, 0, 1), repeat=2))
        for length in range(5):
            for sequence in itertools.product(alphabet, repeat=length):
                points = list(sequence)
                expected = exhaustive_oracle(points)
                for algorithm in (frontier, frontier_by_area, frontier_adaptive,
                                  frontier_guarded, frontier_size_guard):
                    self.assertEqual(algorithm(points), expected,
                                     (algorithm.__name__, points))

    def test_guarded_matches_oracle_on_long_mixed_sequences(self) -> None:
        rng = random.Random(20261201)
        for size in (33, 100, 1024, 1025):
            for area_count in (8, size):
                points = [(rng.randrange(area_count), rng.randrange(-100, 100))
                          for _ in range(size)]
                self.assertEqual(frontier_guarded(points), exhaustive_oracle(points))
                self.assertEqual(frontier_size_guard(points), exhaustive_oracle(points))


if __name__ == "__main__":
    unittest.main()
