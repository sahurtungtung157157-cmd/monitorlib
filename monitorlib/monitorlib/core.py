"""High-level public API for MonitorLib.

Every query in this module takes a fresh snapshot of the currently attached
monitors; nothing is cached between calls.  Monitor IDs are one-based
positions in that deterministic snapshot, not persistent hardware IDs.
"""

from __future__ import annotations

import logging
import math
import threading
from types import TracebackType
from typing import Any, Callable

from . import detection as _detection
from . import geometry as _geometry
from .detection import MonitorBackend, detect_monitors, diff_monitors
from .models import (
    Monitor,
    MonitorDetectionError,
    MonitorEvent,
    MonitorEventType,
    MonitorNotFoundError,
)

__all__ = [
    "MonitorWatcher",
    "count",
    "geometry",
    "get_monitor",
    "get_monitors",
    "height",
    "is_primary",
    "names",
    "position",
    "primary",
    "refresh_rate",
    "resolution",
    "virtual_screen",
    "watch",
    "width",
]

_logger = logging.getLogger(__name__)

MonitorCallback = Callable[[MonitorEvent], Any]
"""Type of a callback accepted by :class:`MonitorWatcher`."""


# Keep references to the original detection entry points so that a
# monkeypatched ``monitorlib.core.detect_monitors`` or
# ``monitorlib.detection.detect_monitors`` is honored consistently.
_ORIGINAL_DETECT_MONITORS = detect_monitors


# ---------------------------------------------------------------------------
# Snapshot queries
# ---------------------------------------------------------------------------
def get_monitors() -> list[Monitor]:
    """Return a fresh snapshot of all currently attached monitors.

    Monitors are sorted by ``(not primary, x, y, name.casefold(),
    device_name.casefold())`` and receive one-based IDs in that order, so
    the primary monitor (when present) is always ID 1.

    Returns:
        A new list of :class:`~monitorlib.models.Monitor` objects.  Mutating
        the returned list does not affect later calls.

    Raises:
        MonitorDetectionError: If the platform is unsupported, monitor
            enumeration fails, or no monitors are detected.

    Note:
        IDs are positions in this snapshot, not persistent hardware IDs.
        Connecting or disconnecting a monitor can renumber existing monitors.
        Use ``Monitor.device_name`` as the identity for tracking a display
        across snapshots.
    """
    if detect_monitors is not _ORIGINAL_DETECT_MONITORS:
        return detect_monitors()
    return _detection.detect_monitors()


_ORIGINAL_GET_MONITORS = get_monitors


def _detect_allowing_empty() -> list[Monitor]:
    """Take a snapshot for the watcher, allowing an empty monitor list."""
    if detect_monitors is not _ORIGINAL_DETECT_MONITORS:
        return detect_monitors(allow_empty=True)
    return _detection.detect_monitors(allow_empty=True)


def count() -> int:
    """Return the number of monitors in a fresh snapshot.

    Raises:
        MonitorDetectionError: If monitors cannot be detected.
    """
    return len(get_monitors())


def primary() -> Monitor:
    """Return the primary monitor from a fresh snapshot.

    Raises:
        MonitorDetectionError: If monitors cannot be detected or none of the
            detected monitors is reported as primary.
    """
    for monitor in get_monitors():
        if monitor.primary:
            return monitor
    raise MonitorDetectionError(
        "No primary monitor was reported. Windows did not mark any detected "
        "monitor as primary."
    )


def names() -> list[str]:
    """Return monitor names in snapshot ID order.

    Raises:
        MonitorDetectionError: If monitors cannot be detected.
    """
    return [monitor.name for monitor in get_monitors()]


def _validate_monitor_id(monitor_id: int) -> None:
    """Validate the type of a public monitor ID argument."""
    if isinstance(monitor_id, bool) or not isinstance(monitor_id, int):
        raise TypeError(
            f"monitor_id must be an int, not {type(monitor_id).__name__}"
        )


def _find_monitor(monitor_id: int) -> Monitor:
    """Validate ``monitor_id`` and return its monitor from a fresh snapshot.

    Raises:
        TypeError: If ``monitor_id`` is a ``bool`` or not an ``int``.
        MonitorNotFoundError: If no monitor in the snapshot has this ID.
        MonitorDetectionError: If monitors cannot be detected.
    """
    _validate_monitor_id(monitor_id)
    monitors = get_monitors()
    for monitor in monitors:
        if monitor.id == monitor_id:
            return monitor

    available = ", ".join(str(monitor.id) for monitor in monitors) or "none"
    raise MonitorNotFoundError(
        monitor_id,
        f"Monitor with ID {monitor_id} was not found. "
        f"Available monitor IDs: {available}.",
    )


def get_monitor(monitor_id: int) -> Monitor:
    """Return the monitor with the given snapshot ID.

    Args:
        monitor_id: One-based monitor ID from the current snapshot.  IDs are
            snapshot positions, not persistent hardware IDs.

    Returns:
        The matching :class:`~monitorlib.models.Monitor`.

    Raises:
        TypeError: If ``monitor_id`` is a ``bool`` or not an ``int``.
        MonitorNotFoundError: If the ID is not present in the current
            snapshot.  The exception carries the requested ID in its
            ``monitor_id`` attribute.
        MonitorDetectionError: If monitors cannot be detected.
    """
    return _find_monitor(monitor_id)


def resolution(monitor_id: int) -> tuple[int, int]:
    """Return ``(width, height)`` of the monitor with the given ID.

    Args:
        monitor_id: One-based monitor ID from the current snapshot.

    Raises:
        TypeError: If ``monitor_id`` is a ``bool`` or not an ``int``.
        MonitorNotFoundError: If the ID is not present in the current snapshot.
        MonitorDetectionError: If monitors cannot be detected.
    """
    return _find_monitor(monitor_id).resolution


def width(monitor_id: int) -> int:
    """Return the width in pixels of the monitor with the given ID.

    Args:
        monitor_id: One-based monitor ID from the current snapshot.

    Raises:
        TypeError: If ``monitor_id`` is a ``bool`` or not an ``int``.
        MonitorNotFoundError: If the ID is not present in the current snapshot.
        MonitorDetectionError: If monitors cannot be detected.
    """
    return _find_monitor(monitor_id).width


def height(monitor_id: int) -> int:
    """Return the height in pixels of the monitor with the given ID.

    Args:
        monitor_id: One-based monitor ID from the current snapshot.

    Raises:
        TypeError: If ``monitor_id`` is a ``bool`` or not an ``int``.
        MonitorNotFoundError: If the ID is not present in the current snapshot.
        MonitorDetectionError: If monitors cannot be detected.
    """
    return _find_monitor(monitor_id).height


def refresh_rate(monitor_id: int) -> int | None:
    """Return the reported refresh rate in Hz, or ``None`` if unavailable.

    Windows can fail to report a current display mode for a monitor.  In that
    case, or when Windows reports a non-positive/placeholder frequency, this
    function returns ``None`` rather than inventing a value.

    Args:
        monitor_id: One-based monitor ID from the current snapshot.

    Raises:
        TypeError: If ``monitor_id`` is a ``bool`` or not an ``int``.
        MonitorNotFoundError: If the ID is not present in the current snapshot.
        MonitorDetectionError: If monitors cannot be detected.
    """
    return _find_monitor(monitor_id).refresh_rate


def is_primary(monitor_id: int) -> bool:
    """Return whether the monitor with the given ID is the primary monitor.

    Args:
        monitor_id: One-based monitor ID from the current snapshot.

    Raises:
        TypeError: If ``monitor_id`` is a ``bool`` or not an ``int``.
        MonitorNotFoundError: If the ID is not present in the current snapshot.
        MonitorDetectionError: If monitors cannot be detected.
    """
    return _find_monitor(monitor_id).primary


def position(monitor_id: int) -> tuple[int, int]:
    """Return the top-left ``(x, y)`` position of the monitor with the given ID.

    Coordinates are in the virtual desktop and may be negative.

    Args:
        monitor_id: One-based monitor ID from the current snapshot.

    Raises:
        TypeError: If ``monitor_id`` is a ``bool`` or not an ``int``.
        MonitorNotFoundError: If the ID is not present in the current snapshot.
        MonitorDetectionError: If monitors cannot be detected.
    """
    return _find_monitor(monitor_id).position


def geometry(monitor_id: int) -> tuple[int, int, int, int]:
    """Return ``(x, y, width, height)`` of the monitor with the given ID.

    Args:
        monitor_id: One-based monitor ID from the current snapshot.

    Raises:
        TypeError: If ``monitor_id`` is a ``bool`` or not an ``int``.
        MonitorNotFoundError: If the ID is not present in the current snapshot.
        MonitorDetectionError: If monitors cannot be detected.
    """
    return _find_monitor(monitor_id).bounds


def virtual_screen() -> tuple[int, int]:
    """Return the size ``(width, height)`` of the virtual desktop.

    The size is the bounding box of all current monitor rectangles.  The
    virtual desktop origin is not returned and may be negative.

    Raises:
        MonitorDetectionError: If monitors cannot be detected or no monitors
            are present.
    """
    monitors = get_monitors()
    if not monitors:
        raise MonitorDetectionError(
            "No monitors were detected; the virtual screen size is undefined."
        )
    box = _geometry.monitors_bounding_box(monitors)
    return (box.width, box.height)


# ---------------------------------------------------------------------------
# Polling watcher
# ---------------------------------------------------------------------------
def _validate_callback(name: str, callback: MonitorCallback | None) -> None:
    """Validate that an optional callback argument is callable."""
    if callback is not None and not callable(callback):
        raise TypeError(
            f"{name} must be callable or None, not {type(callback).__name__}"
        )


class MonitorWatcher:
    """Polling watcher that reports monitor changes through callbacks.

    The watcher owns one background daemon thread.  Every ``interval``
    seconds it takes a fresh, real monitor snapshot and diffs it against the
    previous good snapshot.  All callbacks run on the worker thread and
    receive a single :class:`~monitorlib.models.MonitorEvent` argument.

    For each event, the general ``callback`` is invoked first (when set),
    followed by the matching kind-specific callback (when set).  Exceptions
    raised by a callback are logged and contained: they never terminate the
    watcher and never prevent the other callbacks for that event from
    running.

    Args:
        callback: Optional callback invoked for every event.
        on_connect: Optional callback for ``CONNECTED`` events.
        on_disconnect: Optional callback for ``DISCONNECTED`` events.
        on_resolution_change: Optional callback for ``RESOLUTION_CHANGED``
            events.
        on_configuration_change: Optional callback for
            ``CONFIGURATION_CHANGED`` events.
        interval: Polling interval in seconds.  Must be a finite number
            greater than zero.  Defaults to ``0.5``.
        backend: Optional custom backend.  When ``None``, the platform
            backend from :func:`monitorlib.detection.get_backend` is used
            for every snapshot.

    Raises:
        TypeError: If a callback is neither callable nor ``None``, or if
            ``interval`` is a ``bool`` or not an ``int``/``float``.
        ValueError: If ``interval`` is not finite or not greater than zero.

    Note:
        The watcher polls; it does not install a hidden window or hook into
        Windows display notifications.  Changes are therefore reported within
        roughly ``interval`` seconds, and a monitor that connects and
        disconnects between two polls is not observed.
    """

    def __init__(
        self,
        callback: MonitorCallback | None = None,
        *,
        on_connect: MonitorCallback | None = None,
        on_disconnect: MonitorCallback | None = None,
        on_resolution_change: MonitorCallback | None = None,
        on_configuration_change: MonitorCallback | None = None,
        interval: float = 0.5,
        backend: MonitorBackend | None = None,
    ) -> None:
        if isinstance(interval, bool) or not isinstance(interval, (int, float)):
            raise TypeError(
                "interval must be an int or float greater than 0, "
                f"not {type(interval).__name__}"
            )
        numeric_interval = float(interval)
        if not math.isfinite(numeric_interval) or numeric_interval <= 0:
            raise ValueError(
                f"interval must be finite and greater than 0, got {interval!r}"
            )

        _validate_callback("callback", callback)
        _validate_callback("on_connect", on_connect)
        _validate_callback("on_disconnect", on_disconnect)
        _validate_callback("on_resolution_change", on_resolution_change)
        _validate_callback("on_configuration_change", on_configuration_change)

        self._callback = callback
        self._on_connect = on_connect
        self._on_disconnect = on_disconnect
        self._on_resolution_change = on_resolution_change
        self._on_configuration_change = on_configuration_change
        self._interval = numeric_interval
        self._backend = backend

        self._state_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def interval(self) -> float:
        """Return the polling interval in seconds."""
        return self._interval

    @property
    def is_running(self) -> bool:
        """Return ``True`` while a worker is active and not stopping."""
        with self._state_lock:
            return (
                self._thread is not None
                and self._thread.is_alive()
                and not self._stop_event.is_set()
            )

    def _take_snapshot(self) -> list[Monitor]:
        """Take one watcher snapshot, honoring the configured backend."""
        if self._backend is not None:
            if detect_monitors is not _ORIGINAL_DETECT_MONITORS:
                return detect_monitors(
                    backend=self._backend, allow_empty=True
                )
            return _detection.detect_monitors(
                backend=self._backend, allow_empty=True
            )
        if get_monitors is not _ORIGINAL_GET_MONITORS:
            return list(get_monitors())
        return _detect_allowing_empty()

    def _launch_locked(self, baseline: list[Monitor]) -> None:
        """Create and start a worker thread.  The state lock must be held."""
        stop_event = threading.Event()
        thread = threading.Thread(
            target=self._run,
            args=(baseline, stop_event),
            name="MonitorLib-MonitorWatcher",
            daemon=True,
        )
        self._stop_event = stop_event
        self._thread = thread
        try:
            thread.start()
        except BaseException:
            self._thread = None
            raise

    def start(self) -> MonitorWatcher:
        """Take a baseline snapshot and start the background worker.

        Calling ``start()`` while the watcher is already running is a no-op
        that returns ``self`` without taking another baseline snapshot.  A
        stopped watcher may be started again; the restarted watcher takes a
        fresh baseline and uses a new thread.

        The baseline snapshot is taken synchronously, before any worker
        thread starts, using ``detect_monitors(backend=..., allow_empty=True)``.
        An empty baseline is valid and allows the watcher to report the first
        monitor that later connects.

        Returns:
            ``self``, so ``watcher.start()`` can be chained.

        Raises:
            MonitorDetectionError: If the baseline snapshot cannot be taken,
                including when the backend reports an ``OSError``.
        """
        while True:
            with self._state_lock:
                thread = self._thread
                stop_event = self._stop_event

                if thread is None or not thread.is_alive():
                    self._thread = None
                    baseline = self._take_snapshot()
                    self._launch_locked(baseline)
                    return self

                if not stop_event.is_set():
                    # Already running: idempotent.
                    return self

                if thread is threading.current_thread():
                    # stop() was called from this worker's callback and the
                    # same callback is now restarting the watcher.  We cannot
                    # join ourselves; the old worker exits after the callback
                    # returns, while a fresh run starts immediately.
                    baseline = self._take_snapshot()
                    self._launch_locked(baseline)
                    return self

            # A previous worker is still winding down after stop().  Wait for
            # it outside the lock so its callbacks can still use this object.
            thread.join()

    def stop(self, timeout: float | None = 5.0) -> None:
        """Request the worker to stop and wait for it to finish.

        This method is idempotent and safe to call before ``start()`` or
        multiple times.  When called from the watcher's own worker thread
        (for example, inside a callback), it signals the stop event and wakes
        the worker without trying to join the current thread.

        Args:
            timeout: Maximum seconds to wait for the worker thread to exit,
                or ``None`` to wait indefinitely.  The default is 5 seconds.
                If the timeout expires, the thread keeps running until it
                notices the stop request or finishes its current callback.
        """
        with self._state_lock:
            thread = self._thread
            stop_event = self._stop_event
            stop_event.set()

        if thread is None or thread is threading.current_thread():
            return

        thread.join(timeout)
        if not thread.is_alive():
            with self._state_lock:
                if self._thread is thread:
                    self._thread = None

    def join(self, timeout: float | None = None) -> None:
        """Wait for the worker thread to finish.

        Args:
            timeout: Maximum seconds to wait, or ``None`` to wait indefinitely.

        This does not request a stop; call :meth:`stop` first if the watcher
        is running.  Calling ``join()`` from the worker thread itself (inside
        a callback) returns immediately instead of raising a runtime error.
        """
        with self._state_lock:
            thread = self._thread
        if thread is None or thread is threading.current_thread():
            return

        thread.join(timeout)
        if not thread.is_alive():
            with self._state_lock:
                if self._thread is thread:
                    self._thread = None

    def _run(
        self, last_snapshot: list[Monitor], stop_event: threading.Event
    ) -> None:
        """Worker loop: poll, diff, dispatch, and sleep on the stop event."""
        last = last_snapshot
        try:
            while not stop_event.wait(self._interval):
                try:
                    current = self._take_snapshot()
                except Exception as exc:
                    # Keep the last good snapshot; the next poll may succeed.
                    _logger.warning(
                        "Monitor detection failed during watch cycle; keeping "
                        "the last good snapshot and retrying in %.3f seconds: %s",
                        self._interval,
                        exc,
                    )
                    continue

                if stop_event.is_set():
                    break

                events = diff_monitors(last, current)
                last = current

                for event in events:
                    if stop_event.is_set():
                        break
                    self._dispatch(event)
        finally:
            # Forget this thread when it exits, unless a newer run (for
            # example, a restart from inside this worker's callback) has
            # already replaced it.
            with self._state_lock:
                if self._thread is threading.current_thread():
                    self._thread = None

    def _dispatch(self, event: MonitorEvent) -> None:
        """Invoke the general and kind-specific callbacks for one event."""
        conditional: MonitorCallback | None
        conditional_name: str
        if event.kind is MonitorEventType.CONNECTED:
            conditional_name, conditional = "on_connect", self._on_connect
        elif event.kind is MonitorEventType.DISCONNECTED:
            conditional_name, conditional = "on_disconnect", self._on_disconnect
        elif event.kind is MonitorEventType.RESOLUTION_CHANGED:
            conditional_name, conditional = (
                "on_resolution_change",
                self._on_resolution_change,
            )
        elif event.kind is MonitorEventType.CONFIGURATION_CHANGED:
            conditional_name, conditional = (
                "on_configuration_change",
                self._on_configuration_change,
            )
        else:  # pragma: no cover - defensive against future enum members
            conditional_name, conditional = "kind-specific callback", None

        callbacks: list[tuple[str, MonitorCallback]] = []
        if self._callback is not None:
            callbacks.append(("callback", self._callback))
        if conditional is not None:
            callbacks.append((conditional_name, conditional))

        for label, callback in callbacks:
            try:
                callback(event)
            except Exception:
                _logger.exception(
                    "MonitorWatcher %s raised an exception while handling "
                    "%s event for %s",
                    label,
                    event.kind.value,
                    event.monitor.device_name or event.monitor.name,
                )

    def __enter__(self) -> MonitorWatcher:
        """Start the watcher and return it for use in a ``with`` block."""
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Stop the watcher.  Exceptions from the ``with`` body propagate."""
        self.stop()


def watch(
    callback: MonitorCallback | None = None,
    *,
    on_connect: MonitorCallback | None = None,
    on_disconnect: MonitorCallback | None = None,
    on_resolution_change: MonitorCallback | None = None,
    on_configuration_change: MonitorCallback | None = None,
    interval: float = 0.5,
) -> MonitorWatcher:
    """Create and start a :class:`MonitorWatcher`.

    This is a convenience wrapper around ``MonitorWatcher(...).start()``.
    The baseline snapshot is taken synchronously, so initial detection
    failures raise before this function returns.

    Args:
        callback: Optional callback invoked for every event.
        on_connect: Optional callback for ``CONNECTED`` events.
        on_disconnect: Optional callback for ``DISCONNECTED`` events.
        on_resolution_change: Optional callback for ``RESOLUTION_CHANGED``
            events.
        on_configuration_change: Optional callback for
            ``CONFIGURATION_CHANGED`` events.
        interval: Polling interval in seconds (finite and greater than zero).

    Returns:
        A running :class:`MonitorWatcher`.  Call ``stop()`` on it (or use it
        as a context manager) when finished.

    Raises:
        TypeError: If a callback is invalid or ``interval`` has the wrong type.
        ValueError: If ``interval`` is not finite or not greater than zero.
        MonitorDetectionError: If the initial baseline snapshot fails.

    Example:
        >>> import monitorlib
        >>> def on_change(event):
        ...     print(event)
        >>> watcher = monitorlib.watch(on_change, interval=1.0)
        >>> try:
        ...     ...  # application runs here
        ... finally:
        ...     watcher.stop()
    """
    watcher = MonitorWatcher(
        callback,
        on_connect=on_connect,
        on_disconnect=on_disconnect,
        on_resolution_change=on_resolution_change,
        on_configuration_change=on_configuration_change,
        interval=interval,
    )
    return watcher.start()
