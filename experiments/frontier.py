
Point = tuple[int, int]


def frontier(points: list[Point]) -> list[Point]:
    best_delay = None
    result = []
    for area, delay in sorted(set(points)):
        if best_delay is None or delay < best_delay:
            result.append((area, delay))
            best_delay = delay
    return result


def frontier_by_area(points: list[Point]) -> list[Point]:
    best_by_area: dict[int, int] = {}
    for area, delay in points:
        best_by_area[area] = min(delay, best_by_area.get(area, delay))
    return frontier(list(best_by_area.items()))


def frontier_adaptive(points: list[Point]) -> list[Point]:
    if not points:
        return []

    best_by_area: dict[int, int] = {}
    previous_area = points[0][0]
    ordered = True
    for area, delay in points:
        if area < previous_area:
            ordered = False
        previous_area = area
        current = best_by_area.get(area)
        if current is None or delay < current:
            best_by_area[area] = delay

    result: list[Point] = []
    best_delay: int | None = None
    areas = best_by_area.keys() if ordered else sorted(best_by_area)
    for area in areas:
        delay = best_by_area[area]
        if best_delay is None or delay < best_delay:
            result.append((area, delay))
            best_delay = delay
    return result


def frontier_guarded(points: list[Point]) -> list[Point]:
    size = len(points)
    if size <= 32:
        return frontier(points)
    if size <= 1024:
        prefix = points[:12]
        if len({area for area, _ in prefix}) == len(prefix):
            return frontier(points)
    return frontier_adaptive(points)


def frontier_size_guard(points: list[Point]) -> list[Point]:
    if len(points) <= 1024:
        return frontier(points)
    return frontier_adaptive(points)
