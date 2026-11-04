from paxplanner.model.coverage import coverage


def test_more_range_covers_more_houses() -> None:
    small = coverage(10, 3, 3, 7, 4, 4)
    large = coverage(30, 3, 3, 7, 4, 4)
    assert 0 < small.houses < large.houses
    assert large.tiles > small.tiles


def test_zero_range_still_reaches_houses_at_the_building() -> None:
    result = coverage(0, 3, 3, 7, 4, 4)
    assert result.houses >= 1


def test_houses_are_never_inside_the_building() -> None:
    result = coverage(20, 3, 3, 5, 6, 6)
    bx, by, bw, bh = result.building
    for x, y, w, h, _ in result.house_rects:
        assert x + w <= bx or x >= bx + bw or y + h <= by or y >= by + bh
