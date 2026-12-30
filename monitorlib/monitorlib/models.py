"""Data models and exceptions for MonitorLib.

This module contains no platform-specific code.  It defines the immutable
public value objects returned by the library as well as the internal
``RawMonitor`` record produced by monitor backends.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum

__all__ = [
    "Monitor",
    "MonitorDetectionError",
    "MonitorEvent",
    "MonitorEventType",
    "MonitorLibError",
    "MonitorNotFoundError",
]


class MonitorLibError(Exception):
    """Base class for all exceptions raised by MonitorLib."""


class MonitorDetectionError(MonitorLibError):
    """Raised when monitors cannot be detected or monitor data is invalid.

    This includes unsupported platforms, failures reported by the operating
    system, malformed data returned by a backend, and an empty monitor list
    where at least one monitor is required.
    """


class MonitorNotFoundError(MonitorLibError):
    """Raised when a requested monitor ID is not part of the current snapshot.

    Attributes:
        monitor_id: The requested monitor ID, or ``None`` if no ID was given.
    """

    monitor_id: int | None

    def __init__(
        self, monitor_id: int | None = None, message: str | None = None
    ) -> None:
        self.monitor_id = monitor_id
        if message is None:
            if monitor_id is None:
                message = "The requested monitor was not found."
            else:
                message = f"Monitor with ID {monitor_id} was not found."
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class Monitor:
    """An immutable description of a display monitor at snapshot time.

    Attributes:
        id: One-based position of the monitor in the current deterministic
            snapshot.  IDs are snapshot positions, not persistent hardware
            identifiers; connecting or disconnecting monitors may renumber
            existing monitors.
        name: Human-readable monitor or display adapter name.
        width: Width of the monitor in pixels.
        height: Height of the monitor in pixels.
        x: Left edge of the monitor in virtual-screen coordinates.  May be
            negative when the monitor is left of or above the primary monitor.
        y: Top edge of the monitor in virtual-screen coordinates.  May be
            negative.
        primary: Whether this is the primary monitor.
        refresh_rate: Reported refresh rate in hertz, or ``None`` when the
            operating system cannot report it.
        device_name: Stable-within-a-boot Windows device name such as
            ``\\\\.\\DISPLAY1``.  Used as the identity for change detection.
    """

    id: int
    name: str
    width: int
    height: int
    x: int
    y: int
    primary: bool
    refresh_rate: int | None = None
    device_name: str = ""

    def __post_init__(self) -> None:
        if isinstance(self.id, bool) or not isinstance(self.id, int) or self.id < 1:
            raise ValueError(f"id must be an integer >= 1, got {self.id!r}")
        if (
            isinstance(self.width, bool)
            or not isinstance(self.width, int)
            or self.width <= 0
        ):
            raise ValueError(f"width must be a positive integer, got {self.width!r}")
        if (
            isinstance(self.height, bool)
            or not isinstance(self.height, int)
            or self.height <= 0
        ):
            raise ValueError(f"height must be a positive integer, got {self.height!r}")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a non-empty string")

    @property
    def resolution(self) -> tuple[int, int]:
        """Return the monitor resolution as ``(width, height)``."""
        return (self.width, self.height)

    @property
    def position(self) -> tuple[int, int]:
        """Return the monitor's top-left position as ``(x, y)``."""
        return (self.x, self.y)

    @property
    def bounds(self) -> tuple[int, int, int, int]:
        """Return the monitor bounds as ``(x, y, width, height)``."""
        return (self.x, self.y, self.width, self.height)

    def __repr__(self) -> str:
        return (
            f"Monitor(id={self.id!r}, name={self.name!r}, width={self.width!r}, "
            f"height={self.height!r}, x={self.x!r}, y={self.y!r}, "
            f"primary={self.primary!r}, refresh_rate={self.refresh_rate!r})"
        )

    def __str__(self) -> str:
        text = f"#{self.id} {self.name} - {self.width}x{self.height}"
        if self.refresh_rate is not None:
            text += f" @ {self.refresh_rate} Hz"
        text += f" at ({self.x}, {self.y})"
        if self.primary:
            text += " [primary]"
        return text


@dataclass(frozen=True, slots=True)
class RawMonitor:
    """Unidentified monitor data as returned by a platform backend.

    ``RawMonitor`` is an internal backend-to-detection transfer object.  The
    detection layer validates it and turns it into public :class:`Monitor`
    objects with deterministic IDs.
    """

    name: str
    width: int
    height: int
    x: int
    y: int
    primary: bool
    refresh_rate: int | None
    device_name: str


class MonitorEventType(str, Enum):
    """The kind of change represented by a :class:`MonitorEvent`."""

    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    RESOLUTION_CHANGED = "resolution_changed"
    CONFIGURATION_CHANGED = "configuration_changed"


@dataclass(frozen=True, slots=True)
class MonitorEvent:
    """An immutable change event emitted by :class:`MonitorWatcher`.

    Attributes:
        kind: The type of change.
        monitor: The affected monitor.  For ``CONNECTED``, ``RESOLUTION_CHANGED``
            and ``CONFIGURATION_CHANGED`` this is the current monitor record;
            for ``DISCONNECTED`` it is the last-known record of the monitor.
        previous: The previous monitor record for change events.  It is
            ``None`` for connection and disconnection events.
        timestamp: Unix timestamp (seconds since the epoch) when the event was
            created.  All events produced by one diff cycle share a timestamp.
    """

    kind: MonitorEventType
    monitor: Monitor
    previous: Monitor | None = None
    timestamp: float = field(default_factory=time.time)

    @property
    def is_connection(self) -> bool:
        """Return ``True`` if this event is a monitor connection."""
        return self.kind is MonitorEventType.CONNECTED

    @property
    def is_disconnection(self) -> bool:
        """Return ``True`` if this event is a monitor disconnection."""
        return self.kind is MonitorEventType.DISCONNECTED

    @property
    def is_resolution_change(self) -> bool:
        """Return ``True`` if this event reports a resolution change."""
        return self.kind is MonitorEventType.RESOLUTION_CHANGED

    @property
    def is_configuration_change(self) -> bool:
        """Return ``True`` if this event reports a configuration change."""
        return self.kind is MonitorEventType.CONFIGURATION_CHANGED

    def __repr__(self) -> str:
        return (
            f"MonitorEvent(kind={self.kind!r}, monitor={self.monitor!r}, "
            f"previous={self.previous!r}, timestamp={self.timestamp!r})"
        )

    def __str__(self) -> str:
        if self.previous is None:
            return f"{self.kind.value}: {self.monitor}"
        return f"{self.kind.value}: {self.previous} -> {self.monitor}"
