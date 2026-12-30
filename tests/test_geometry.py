"""Pure, platform-independent geometry tests for MonitorLib.

Nothing in this module touches the operating system or real displays.
"""

from __future__ import annotations

import pytest

from monitorlib import Monitor
from monitorlib.geometry import (
    Rect,
    bounding_box,
    monitors_bounding_box,
    relative_position,
)


class OneShotIterable:
    """Iterable that fails the test if it is iterated more than once."""

    def __init__(self, items):
        self._items = list(items)
        self.iter_calls = 0

    def __iter__(self):
        self.iter_calls += 1
        if self.iter_calls > 1:
            raise AssertionError("iterable was iterated more than once")
        return iter(self._items)


def make_monitor(**overrides) -> Monitor:
    values = dict(
        id=1,
        name="Dell U2415",
        width=1920,
        height=1080,
        x=0,
        y=0,
        primary=True,
        refresh_rate=60,
        device_name=r"\\.\DISPLAY1",
    )
    values.update(overrides)
    return Monitor(**values)


# ---------------------------------------------------------------------------
# Rect
# ---------------------------------------------------------------------------
def test_rect_fields_and_tuple_behavior():
    rect = Rect(10, 20, 30, 40)

    assert isinstance(rect, tuple)
    assert rect.x == 10
    assert rect.y == 20
    assert rect.width == 30
    assert rect.height == 40
    assert tuple(rect) == (10, 20, 30, 40)
    assert rect == (10, 20, 30, 40)
    assert rect[0] == 10
    assert list(rect) == [10, 20, 30, 40]
    x, y, width, height = rect
    assert (x, y, width, height) == (10, 20, 30, 40)
    assert Rect._fields == ("x", "y", "width", "height")
    assert rect._replace(x=99).x == 99


def test_rect_right_bottom_and_area():
    rect = Rect(10, 20, 30, 40)
    assert rect.right == 40
    assert rect.bottom == 60
    assert rect.area == 1200

    full_hd = Rect(0, 0, 1920, 1080)
    assert full_hd.right == 1920
    assert full_hd.bottom == 1080
    assert full_hd.area == 2073600


def test_rect_negative_coordinates():
    rect = Rect(-100, -50, 1920, 1080)
    assert rect.right == 1820
    assert rect.bottom == 1030
    assert rect.area == 1920 * 1080

    top_left = Rect(-100, -200, 10, 20)
    assert top_left.right == -90
    assert top_left.bottom == -180
    assert top_left.area == 200


def test_rect_zero_sized_edges_and_area():
    rect = Rect(5, 7, 0, 0)
    assert rect.right == 5
    assert rect.bottom == 7
    assert rect.area == 0


# ---------------------------------------------------------------------------
# bounding_box
# ---------------------------------------------------------------------------
def test_bounding_box_single_rect_is_unchanged():
    rect = Rect(10, 20, 100, 50)
    assert bounding_box([rect]) == rect


def test_bounding_box_multiple_unsorted_rects():
    rects = [
        Rect(100, 200, 50, 50),
        Rect(-50, 10, 80, 40),
        Rect(0, -20, 30, 100),
    ]
    # x: -50 .. 150, y: -20 .. 250
    assert bounding_box(rects) == Rect(-50, -20, 200, 270)


def test_bounding_box_negative_coordinates():
    rects = [
        Rect(-1920, 0, 1920, 1080),
        Rect(0, 0, 2560, 1440),
        Rect(0, -1440, 1920, 1440),
    ]
    # x: -1920 .. 2560, y: -1440 .. 1440
    assert bounding_box(rects) == Rect(-1920, -1440, 4480, 2880)


def test_bounding_box_non_touching_monitors_spans_gaps():
    rects = [Rect(0, 0, 100, 100), Rect(500, 300, 100, 100)]
    box = bounding_box(rects)
    assert box == Rect(0, 0, 600, 400)
    assert box.area == 240000


def test_bounding_box_accepts_generator_consumed_once():
    yielded = []

    def rects():
        for rect in (Rect(10, 10, 100, 100), Rect(-50, 20, 30, 40)):
            yielded.append(rect)
            yield rect

    result = bounding_box(rects())
    # x: -50 .. 110, y: 10 .. 110
    assert result == Rect(-50, 10, 160, 100)
    assert len(yielded) == 2


def test_bounding_box_iterates_one_shot_iterable_only_once():
    source = OneShotIterable([Rect(0, 0, 10, 10), Rect(20, 5, 10, 10)])
    assert bounding_box(source) == Rect(0, 0, 30, 15)
    assert source.iter_calls == 1


def test_bounding_box_empty_raises_value_error():
    with pytest.raises(ValueError):
        bounding_box([])
    with pytest.raises(ValueError):
        bounding_box(())
    with pytest.raises(ValueError):
        bounding_box(iter(()))

    def empty():
        if False:  # pragma: no cover - generator with no items
            yield Rect(0, 0, 1, 1)

    with pytest.raises(ValueError):
        bounding_box(empty())


def test_bounding_box_does_not_mutate_input_list():
    rects = [Rect(5, 5, 10, 10), Rect(-5, 0, 10, 10)]
    original = list(rects)
    bounding_box(rects)
    assert rects == original


# ---------------------------------------------------------------------------
# monitors_bounding_box
# ---------------------------------------------------------------------------
def test_monitors_bounding_box_single_monitor():
    monitor = make_monitor(x=120, y=-40, width=1280, height=720)
    assert monitors_bounding_box([monitor]) == Rect(120, -40, 1280, 720)


def test_monitors_bounding_box_multiple_unsorted_monitors_with_negative_origin():
    monitors = [
        make_monitor(id=3, width=1280, height=720, x=2560, y=-200, primary=False),
        make_monitor(id=2, width=1920, height=1080, x=-1920, y=0, primary=False),
        make_monitor(id=1, width=2560, height=1440, x=0, y=0, primary=True),
    ]
    # x: -1920 .. 3840, y: -200 .. 1440
    box = monitors_bounding_box(monitors)
    assert box == Rect(-1920, -200, 5760, 1640)
    assert bounding_box([Rect(*m.bounds) for m in monitors]) == box


def test_monitors_bounding_box_non_touching_monitors():
    monitors = [
        make_monitor(id=1, x=0, y=0, width=100, height=100),
        make_monitor(id=2, x=500, y=300, width=100, height=100, primary=False),
    ]
    assert monitors_bounding_box(monitors) == Rect(0, 0, 600, 400)


def test_monitors_bounding_box_accepts_generator_consumed_once():
    monitors = (
        make_monitor(id=i, x=x, y=y, width=w, height=h, primary=(i == 1))
        for i, (x, y, w, h) in enumerate(
            [(0, 0, 1920, 1080), (-1920, 0, 1920, 1080), (0, -1080, 1920, 1080)],
            start=1,
        )
    )
    box = monitors_bounding_box(monitors)
    assert box == Rect(-1920, -1080, 3840, 2160)


def test_monitors_bounding_box_iterates_one_shot_iterable_only_once():
    source = OneShotIterable(
        [
            make_monitor(id=1, x=0, y=0, width=1920, height=1080),
            make_monitor(id=2, x=1920, y=0, width=1280, height=1024, primary=False),
        ]
    )
    assert monitors_bounding_box(source) == Rect(0, 0, 3200, 1080)
    assert source.iter_calls == 1


def test_monitors_bounding_box_empty_raises_value_error():
    with pytest.raises(ValueError):
        monitors_bounding_box([])
    with pytest.raises(ValueError):
        monitors_bounding_box(())
    with pytest.raises(ValueError):
        monitors_bounding_box(iter(()))


def test_monitors_bounding_box_does_not_mutate_input_list():
    monitors = [
        make_monitor(id=1, x=0, y=0),
        make_monitor(id=2, x=-1920, y=0, primary=False),
    ]
    original = list(monitors)
    monitors_bounding_box(monitors)
    assert monitors == original


# ---------------------------------------------------------------------------
# relative_position
# ---------------------------------------------------------------------------
def test_relative_position_positive():
    reference = make_monitor(id=1, x=0, y=0, primary=True)
    monitor = make_monitor(id=2, x=1920, y=1080, primary=False)
    assert relative_position(monitor, reference) == (1920, 1080)


def test_relative_position_negative():
    reference = make_monitor(id=1, x=0, y=0, primary=True)
    monitor = make_monitor(id=2, x=-1920, y=-1440, primary=False)
    assert relative_position(monitor, reference) == (-1920, -1440)


def test_relative_position_with_non_origin_reference():
    reference = make_monitor(id=1, x=100, y=50, primary=True)
    monitor = make_monitor(id=2, x=2560, y=-200, primary=False)
    assert relative_position(monitor, reference) == (2460, -250)


def test_relative_position_of_monitor_with_itself_is_zero():
    monitor = make_monitor(id=1, x=-300, y=75)
    assert relative_position(monitor, monitor) == (0, 0)
