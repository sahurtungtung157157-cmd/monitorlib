"""MonitorLib: zero-dependency Windows monitor detection and watching.

MonitorLib reports the real displays attached to a Windows system using the
native Win32 APIs through :mod:`ctypes`.  It has no third-party runtime
dependencies and imports safely on non-Windows platforms (where public calls
raise :class:`MonitorDetectionError`).

Monitor IDs returned by this package are one-based positions in a fresh,
deterministically sorted snapshot.  They are not persistent hardware IDs;
connecting or disconnecting displays may renumber existing monitors.
"""

from __future__ import annotations

from .core import (
    MonitorWatcher,
    count,
    geometry,
    get_monitor,
    get_monitors,
    height,
    is_primary,
    names,
    position,
    primary,
    refresh_rate,
    resolution,
    virtual_screen,
    watch,
    width,
)
from .models import (
    Monitor,
    MonitorDetectionError,
    MonitorEvent,
    MonitorEventType,
    MonitorLibError,
    MonitorNotFoundError,
)

__version__ = "1.0.0"

__all__ = [
    "Monitor",
    "MonitorEvent",
    "MonitorEventType",
    "MonitorWatcher",
    "MonitorLibError",
    "MonitorDetectionError",
    "MonitorNotFoundError",
    "get_monitors",
    "count",
    "primary",
    "names",
    "get_monitor",
    "resolution",
    "width",
    "height",
    "refresh_rate",
    "is_primary",
    "position",
    "geometry",
    "virtual_screen",
    "watch",
]
