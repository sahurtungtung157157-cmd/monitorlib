"""Platform dispatch and monitor snapshot logic for MonitorLib.

The detection layer is deliberately independent of any concrete operating
system API.  A backend only has to implement :class:`MonitorBackend`; this
module validates its output, assigns deterministic IDs, and computes change
events between consecutive snapshots.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Iterable, Sequence
from typing import Protocol

from .models import (
    Monitor,
    MonitorDetectionError,
    MonitorEvent,
    MonitorEventType,
    RawMonitor,
)

__all__ = [
    "MonitorBackend",
    "build_snapshot",
    "detect_monitors",
    "diff_monitors",
    "get_backend",
]


class MonitorBackend(Protocol):
    """Protocol implemented by platform monitor enumeration backends.

    A backend reports raw, unidentified monitor records.  Adding support for a
    new operating system only requires implementing this protocol and
    returning it from :func:`get_backend`.
    """

    def list_monitors(self) -> list[RawMonitor]:
        """Return the monitors currently attached to the system."""
        ...


def get_backend() -> MonitorBackend:
    """Return the monitor backend for the current platform.

    Windows is the only supported platform in this release.  The Windows
    backend is imported lazily so that importing MonitorLib on another
    platform does not attempt to load Windows DLLs.

    Returns:
        A :class:`MonitorBackend` for the current platform.

    Raises:
        MonitorDetectionError: If the current platform is not supported.
    """
    if sys.platform == "win32":
        from .windows import WindowsBackend

        return WindowsBackend()

    raise MonitorDetectionError(
        "MonitorLib currently supports Windows only; "
        f"the current platform is {sys.platform!r}."
    )


def _snapshot_sort_key(
    item: tuple[RawMonitor, str, str, int | None],
) -> tuple[bool, int, int, str, str]:
    """Return the deterministic ordering key for normalized raw monitor data."""
    raw, name, device_name, _refresh_rate = item
    return (
        not raw.primary,
        raw.x,
        raw.y,
        name.casefold(),
        device_name.casefold(),
    )


def build_snapshot(raw_monitors: Iterable[RawMonitor]) -> list[Monitor]:
    """Validate raw backend records and build an ordered monitor snapshot.

    Monitors are sorted by ``(not primary, x, y, name.casefold(),
    device_name.casefold())`` and receive one-based IDs in that order.  The
    primary monitor is therefore ID 1 whenever a primary monitor is present.

    Args:
        raw_monitors: Raw records returned by a backend.  The iterable is
            consumed once.

    Returns:
        A new list of :class:`~monitorlib.models.Monitor` objects, or an empty
        list when ``raw_monitors`` is empty.

    Raises:
        MonitorDetectionError: If a raw record contains invalid data, such as
            non-positive dimensions or no usable name.
    """
    normalized: list[tuple[RawMonitor, str, str, int | None]] = []

    try:
        raw_iterator = iter(raw_monitors)
    except TypeError as exc:
        raise MonitorDetectionError(
            "Invalid monitor data: expected an iterable of RawMonitor records, "
            f"got {type(raw_monitors).__name__}."
        ) from exc

    for index, raw in enumerate(raw_iterator):
        if not isinstance(raw, RawMonitor):
            raise MonitorDetectionError(
                "Invalid monitor record at index "
                f"{index}: expected RawMonitor, got {type(raw).__name__}."
            )

        if (
            isinstance(raw.width, bool)
            or not isinstance(raw.width, int)
            or raw.width <= 0
        ):
            raise MonitorDetectionError(
                f"Invalid monitor record at index {index}: "
                f"width must be a positive integer, got {raw.width!r}."
            )
        if (
            isinstance(raw.height, bool)
            or not isinstance(raw.height, int)
            or raw.height <= 0
        ):
            raise MonitorDetectionError(
                f"Invalid monitor record at index {index}: "
                f"height must be a positive integer, got {raw.height!r}."
            )
        if isinstance(raw.x, bool) or not isinstance(raw.x, int):
            raise MonitorDetectionError(
                f"Invalid monitor record at index {index}: "
                f"x must be an integer, got {raw.x!r}."
            )
        if isinstance(raw.y, bool) or not isinstance(raw.y, int):
            raise MonitorDetectionError(
                f"Invalid monitor record at index {index}: "
                f"y must be an integer, got {raw.y!r}."
            )
        if not isinstance(raw.primary, bool):
            raise MonitorDetectionError(
                f"Invalid monitor record at index {index}: "
                f"primary must be a bool, got {raw.primary!r}."
            )

        device_name = raw.device_name if isinstance(raw.device_name, str) else ""
        raw_name = raw.name.strip() if isinstance(raw.name, str) else ""
        name = raw_name or device_name.strip()
        if not name:
            raise MonitorDetectionError(
                f"Invalid monitor record at index {index}: "
                "the monitor has neither a name nor a device name."
            )

        refresh_rate = raw.refresh_rate
        if refresh_rate is not None and (
            isinstance(refresh_rate, bool)
            or not isinstance(refresh_rate, int)
            or refresh_rate <= 0
        ):
            raise MonitorDetectionError(
                f"Invalid monitor record at index {index}: "
                f"refresh_rate must be a positive integer or None, got {refresh_rate!r}."
            )

        normalized.append((raw, name, device_name, refresh_rate))

    normalized.sort(key=_snapshot_sort_key)

    snapshot: list[Monitor] = []
    for monitor_id, (raw, name, device_name, refresh_rate) in enumerate(
        normalized, start=1
    ):
        try:
            snapshot.append(
                Monitor(
                    id=monitor_id,
                    name=name,
                    width=raw.width,
                    height=raw.height,
                    x=raw.x,
                    y=raw.y,
                    primary=raw.primary,
                    refresh_rate=refresh_rate,
                    device_name=device_name,
                )
            )
        except ValueError as exc:
            raise MonitorDetectionError(
                f"Invalid monitor data for snapshot ID {monitor_id}: {exc}"
            ) from exc

    return snapshot


def detect_monitors(
    backend: MonitorBackend | None = None, *, allow_empty: bool = False
) -> list[Monitor]:
    """Detect monitors and return a fresh deterministic snapshot.

    Args:
        backend: Optional backend to use instead of :func:`get_backend`.  This
            is primarily useful for custom integrations and testing.
        allow_empty: If ``True``, return ``[]`` when the backend reports no
            monitors.  If ``False`` (the default), treat an empty result as an
            error.

    Returns:
        A new list of :class:`~monitorlib.models.Monitor` objects sorted in
        snapshot order with one-based IDs.

    Raises:
        MonitorDetectionError: If the platform is unsupported, the backend
            raises an :class:`OSError` (including ``PermissionError``), raw
            monitor data is invalid, or no monitors are found while
            ``allow_empty`` is ``False``.
    """
    try:
        active_backend = backend if backend is not None else get_backend()
        raw_monitors = active_backend.list_monitors()
    except OSError as exc:
        raise MonitorDetectionError(
            f"Failed to enumerate monitors using the system API: {exc}"
        ) from exc

    snapshot = build_snapshot(raw_monitors)

    if not snapshot and not allow_empty:
        raise MonitorDetectionError(
            "No monitors were detected. Ensure at least one display is "
            "connected and active, then try again."
        )

    return snapshot


def _monitor_key(monitor: Monitor) -> str:
    """Return the identity key used to match monitors across snapshots."""
    return monitor.device_name or f"{monitor.name}@{monitor.x},{monitor.y}"


def diff_monitors(
    previous: Sequence[Monitor],
    current: Sequence[Monitor],
    *,
    timestamp: float | None = None,
) -> list[MonitorEvent]:
    """Compute monitor change events between two snapshots.

    Monitors are matched by ``device_name`` when available, falling back to
    ``"{name}@{x},{y}"`` when ``device_name`` is empty.  This function is pure
    and does not read or write any global state.

    Event ordering is deterministic:

    1. ``CONNECTED`` events for added monitors, in ``current`` order.
    2. ``DISCONNECTED`` events for removed monitors, in ``previous`` order.
    3. For common monitors, in ``current`` order: ``RESOLUTION_CHANGED`` when
       width or height differs, followed by ``CONFIGURATION_CHANGED`` when
       name, x, y, primary, or refresh rate differs.  Both events are emitted
       for a monitor when both aspects changed.

    Args:
        previous: The earlier monitor snapshot.
        current: The newer monitor snapshot.
        timestamp: Unix timestamp to assign to every emitted event.  When
            ``None``, :func:`time.time` is called once and the same value is
            used for all events.

    Returns:
        A list of :class:`~monitorlib.models.MonitorEvent` objects.  The list
        is empty when the snapshots are equivalent.
    """
    event_time = time.time() if timestamp is None else timestamp

    previous_by_key = {_monitor_key(monitor): monitor for monitor in previous}
    current_by_key = {_monitor_key(monitor): monitor for monitor in current}

    events: list[MonitorEvent] = []

    # Additions: current order.
    for key, monitor in current_by_key.items():
        if key not in previous_by_key:
            events.append(
                MonitorEvent(
                    kind=MonitorEventType.CONNECTED,
                    monitor=monitor,
                    previous=None,
                    timestamp=event_time,
                )
            )

    # Removals: previous order; the event carries the last-known monitor.
    for key, monitor in previous_by_key.items():
        if key not in current_by_key:
            events.append(
                MonitorEvent(
                    kind=MonitorEventType.DISCONNECTED,
                    monitor=monitor,
                    previous=None,
                    timestamp=event_time,
                )
            )

    # Changes to monitors present in both snapshots: current order.
    for key, new_monitor in current_by_key.items():
        old_monitor = previous_by_key.get(key)
        if old_monitor is None:
            continue

        if (
            new_monitor.width != old_monitor.width
            or new_monitor.height != old_monitor.height
        ):
            events.append(
                MonitorEvent(
                    kind=MonitorEventType.RESOLUTION_CHANGED,
                    monitor=new_monitor,
                    previous=old_monitor,
                    timestamp=event_time,
                )
            )

        if (
            new_monitor.name != old_monitor.name
            or new_monitor.x != old_monitor.x
            or new_monitor.y != old_monitor.y
            or new_monitor.primary != old_monitor.primary
            or new_monitor.refresh_rate != old_monitor.refresh_rate
        ):
            events.append(
                MonitorEvent(
                    kind=MonitorEventType.CONFIGURATION_CHANGED,
                    monitor=new_monitor,
                    previous=old_monitor,
                    timestamp=event_time,
                )
            )

    return events
