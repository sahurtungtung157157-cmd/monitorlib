"""Pure, platform-independent geometry helpers for MonitorLib.

Nothing in this module calls into Windows or any other operating system API;
the functions operate only on rectangles and :class:`~monitorlib.models.Monitor`
values supplied by the caller.
"""

from __future__ import annotations

from typing import Iterable, NamedTuple

from .models import Monitor

__all__ = [
    "Rect",
    "bounding_box",
    "monitors_bounding_box",
    "relative_position",
]


class Rect(NamedTuple):
    """An axis-aligned rectangle in virtual-screen coordinates."""

    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        """Return the x-coordinate of the right edge (exclusive)."""
        return self.x + self.width

    @property
    def bottom(self) -> int:
        """Return the y-coordinate of the bottom edge (exclusive)."""
        return self.y + self.height

    @property
    def area(self) -> int:
        """Return the area of the rectangle in square pixels."""
        return self.width * self.height


def bounding_box(rects: Iterable[Rect]) -> Rect:
    """Return the smallest rectangle enclosing every rectangle in ``rects``.

    Args:
        rects: An iterable of :class:`Rect` objects.  It is consumed once.

    Returns:
        A :class:`Rect` spanning the union of all input rectangles.  The
        origin may be negative.

    Raises:
        ValueError: If ``rects`` is empty.
    """
    iterator = iter(rects)
    try:
        first = next(iterator)
    except StopIteration:
        raise ValueError("bounding_box() requires at least one rectangle") from None

    min_x = first.x
    min_y = first.y
    max_right = first.right
    max_bottom = first.bottom

    for rect in iterator:
        if rect.x < min_x:
            min_x = rect.x
        if rect.y < min_y:
            min_y = rect.y
        if rect.right > max_right:
            max_right = rect.right
        if rect.bottom > max_bottom:
            max_bottom = rect.bottom

    return Rect(min_x, min_y, max_right - min_x, max_bottom - min_y)


def monitors_bounding_box(monitors: Iterable[Monitor]) -> Rect:
    """Return the bounding rectangle of a collection of monitors.

    Args:
        monitors: An iterable of :class:`~monitorlib.models.Monitor` objects.
            It is consumed once.

    Returns:
        The smallest :class:`Rect` enclosing all monitor rectangles.  The
        origin may be negative.

    Raises:
        ValueError: If ``monitors`` is empty.
    """
    iterator = iter(monitors)
    try:
        first = next(iterator)
    except StopIteration:
        raise ValueError("monitors_bounding_box() requires at least one monitor") from None

    min_x = first.x
    min_y = first.y
    max_right = first.x + first.width
    max_bottom = first.y + first.height

    for monitor in iterator:
        right = monitor.x + monitor.width
        bottom = monitor.y + monitor.height
        if monitor.x < min_x:
            min_x = monitor.x
        if monitor.y < min_y:
            min_y = monitor.y
        if right > max_right:
            max_right = right
        if bottom > max_bottom:
            max_bottom = bottom

    return Rect(min_x, min_y, max_right - min_x, max_bottom - min_y)


def relative_position(monitor: Monitor, reference: Monitor) -> tuple[int, int]:
    """Return ``monitor``'s position relative to ``reference``.

    Args:
        monitor: The monitor whose relative position is requested.
        reference: The monitor treated as the origin.

    Returns:
        The offset ``(monitor.x - reference.x, monitor.y - reference.y)``.
    """
    return (monitor.x - reference.x, monitor.y - reference.y)
