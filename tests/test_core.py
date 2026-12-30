"""Tests for the high-level MonitorLib API: queries, validation and watching.

Deterministic tests replace ``monitorlib.core.get_monitors`` with a counting
fake or use a scripted fake backend for the watcher.  A small set of
integration tests runs against the real Windows display configuration and is
skipped only on non-Windows platforms.
"""

from __future__ import annotations

import inspect
import logging
import math
import sys
import threading
import time

import pytest

import monitorlib
from monitorlib import core, detection
from monitorlib.detection import build_snapshot
from monitorlib.models import (
    Monitor,
    MonitorDetectionError,
    MonitorEvent,
    MonitorEventType,
    MonitorLibError,
    MonitorNotFoundError,
    RawMonitor,
)

WINDOWS_ONLY = pytest.mark.skipif(
    sys.platform != "win32", reason="real display integration requires Windows"
)

EXPECTED_EXPORTS = {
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
}

ID_WRAPPERS = [
    "get_monitor",
    "resolution",
    "width",
    "height",
    "refresh_rate",
    "is_primary",
    "position",
    "geometry",
]

CALLBACK_PARAMS = [
    "callback",
    "on_connect",
    "on_disconnect",
    "on_resolution_change",
    "on_configuration_change",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def three_monitors() -> list[Monitor]:
    """Heterogeneous snapshot with a negative virtual-screen origin."""
    return [
        Monitor(
            id=1,
            name="Primary 1440p",
            width=2560,
            height=1440,
            x=0,
            y=0,
            primary=True,
            refresh_rate=144,
            device_name=r"\\.\DISPLAY1",
        ),
        Monitor(
            id=2,
            name="Left 1080p",
            width=1920,
            height=1080,
            x=-1920,
            y=0,
            primary=False,
            refresh_rate=60,
            device_name=r"\\.\DISPLAY2",
        ),
        Monitor(
            id=3,
            name="Above 720p",
            width=1280,
            height=720,
            x=2560,
            y=-200,
            primary=False,
            refresh_rate=None,
            device_name=r"\\.\DISPLAY3",
        ),
    ]


class SnapshotFake:
    """Counting stand-in for ``monitorlib.core.get_monitors``."""

    def __init__(self, monitors: list[Monitor]):
        self.monitors = list(monitors)
        self.calls = 0

    def configure(self, monitors: list[Monitor]) -> None:
        self.monitors = list(monitors)
        self.calls = 0

    def __call__(self) -> list[Monitor]:
        self.calls += 1
        return list(self.monitors)


@pytest.fixture
def snap(monkeypatch):
    fake = SnapshotFake(three_monitors())
    monkeypatch.setattr(core, "get_monitors", fake)
    return fake


def raw_a(**overrides) -> RawMonitor:
    values = dict(
        name="Alpha",
        width=1920,
        height=1080,
        x=0,
        y=0,
        primary=True,
        refresh_rate=60,
        device_name=r"\\.\DISPLAY1",
    )
    values.update(overrides)
    return RawMonitor(**values)


def raw_b(**overrides) -> RawMonitor:
    values = dict(
        name="Beta",
        width=1920,
        height=1080,
        x=1920,
        y=0,
        primary=False,
        refresh_rate=60,
        device_name=r"\\.\DISPLAY2",
    )
    values.update(overrides)
    return RawMonitor(**values)


def raw_c(**overrides) -> RawMonitor:
    values = dict(
        name="Gamma",
        width=1280,
        height=720,
        x=3840,
        y=0,
        primary=False,
        refresh_rate=60,
        device_name=r"\\.\DISPLAY3",
    )
    values.update(overrides)
    return RawMonitor(**values)


def raw_monitor(
    *,
    name: str = "Delta",
    width: int = 1600,
    height: int = 900,
    x: int = 0,
    y: int = 0,
    primary: bool = False,
    refresh_rate: int | None = 60,
    device_name: str = r"\\.\DISPLAY4",
) -> RawMonitor:
    return RawMonitor(
        name=name,
        width=width,
        height=height,
        x=x,
        y=y,
        primary=primary,
        refresh_rate=refresh_rate,
        device_name=device_name,
    )


class ScriptedBackend:
    """Controllable MonitorBackend test double.

    ``list_monitors()`` returns the current monitor state or raises the
    currently configured error.  A condition variable lets tests wait until a
    given number of backend calls has happened without polling with sleeps.
    """

    def __init__(self, monitors=()):
        self._cond = threading.Condition(threading.Lock())
        self._monitors = list(monitors)
        self._error: BaseException | None = None
        self._calls = 0
        self._call_threads: list[threading.Thread] = []

    def set_state(self, monitors) -> None:
        with self._cond:
            self._monitors = list(monitors)
            self._cond.notify_all()

    def set_error(self, error: BaseException | None) -> None:
        with self._cond:
            self._error = error
            self._cond.notify_all()

    def list_monitors(self) -> list[RawMonitor]:
        with self._cond:
            self._calls += 1
            self._call_threads.append(threading.current_thread())
            self._cond.notify_all()
            if self._error is not None:
                raise self._error
            return list(self._monitors)

    @property
    def calls(self) -> int:
        with self._cond:
            return self._calls

    @property
    def call_threads(self) -> list[threading.Thread]:
        with self._cond:
            return list(self._call_threads)

    def wait_for_calls(self, count: int, timeout: float = 3.0) -> bool:
        with self._cond:
            return self._cond.wait_for(lambda: self._calls >= count, timeout=timeout)


class EventLog:
    """Thread-safe ordered record of callback invocations."""

    def __init__(self) -> None:
        self._cond = threading.Condition(threading.Lock())
        self._entries: list[tuple[str, MonitorEvent, threading.Thread]] = []

    def recorder(self, label: str):
        def callback(event: MonitorEvent) -> None:
            with self._cond:
                self._entries.append((label, event, threading.current_thread()))
                self._cond.notify_all()

        return callback

    def wait_for(self, count: int, timeout: float = 3.0) -> bool:
        with self._cond:
            return self._cond.wait_for(
                lambda: len(self._entries) >= count, timeout=timeout
            )

    def snapshot(self):
        with self._cond:
            return list(self._entries)

    def events_snapshot(self) -> list[MonitorEvent]:
        return [event for _, event, _ in self.snapshot()]

    def __len__(self) -> int:
        with self._cond:
            return len(self._entries)


def wait_until(predicate, timeout: float = 3.0, step: float = 0.01) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(step)
    return bool(predicate())


@pytest.fixture
def make_watcher():
    """Factory creating watchers with a short interval that are always stopped."""
    created: list[core.MonitorWatcher] = []

    def _make(*args, **kwargs) -> core.MonitorWatcher:
        kwargs.setdefault("interval", 0.02)
        watcher = core.MonitorWatcher(*args, **kwargs)
        created.append(watcher)
        return watcher

    yield _make
    for watcher in created:
        watcher.stop(2.0)


# ---------------------------------------------------------------------------
# Import surface
# ---------------------------------------------------------------------------
def test_import_surface():
    assert monitorlib.__version__ == "1.0.0"
    assert set(monitorlib.__all__) == EXPECTED_EXPORTS
    assert len(monitorlib.__all__) == len(EXPECTED_EXPORTS)

    for name in EXPECTED_EXPORTS:
        assert hasattr(monitorlib, name), name

    class_names = (
        "Monitor",
        "MonitorEvent",
        "MonitorEventType",
        "MonitorWatcher",
        "MonitorLibError",
        "MonitorDetectionError",
        "MonitorNotFoundError",
    )
    for name in class_names:
        assert isinstance(getattr(monitorlib, name), type), name

    function_names = (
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
    )
    for name in function_names:
        value = getattr(monitorlib, name)
        assert callable(value), name
        assert value is getattr(core, name), name

    assert monitorlib.MonitorWatcher is core.MonitorWatcher
    assert monitorlib.Monitor is Monitor
    assert monitorlib.MonitorEvent is MonitorEvent
    assert monitorlib.MonitorEventType is MonitorEventType
    assert set(core.__all__) == set(function_names) | {"MonitorWatcher"}


# ---------------------------------------------------------------------------
# Snapshot query wrappers (deterministic, counting fake snapshot)
# ---------------------------------------------------------------------------
def test_count(snap):
    assert core.count() == 3
    assert snap.calls == 1


def test_primary(snap):
    result = core.primary()
    assert result is snap.monitors[0]
    assert result.id == 1
    assert result.primary is True
    assert snap.calls == 1


def test_names(snap):
    assert core.names() == ["Primary 1440p", "Left 1080p", "Above 720p"]
    assert snap.calls == 1


@pytest.mark.parametrize("monitor_id", [1, 2, 3])
def test_get_monitor_returns_exact_matching_monitor(snap, monitor_id):
    expected = snap.monitors[monitor_id - 1]
    result = core.get_monitor(monitor_id)
    assert result is expected
    assert result.id == monitor_id
    assert snap.calls == 1


@pytest.mark.parametrize(
    ("monitor_id", "expected"),
    [(1, (2560, 1440)), (2, (1920, 1080)), (3, (1280, 720))],
)
def test_resolution(snap, monitor_id, expected):
    result = core.resolution(monitor_id)
    assert result == expected
    assert isinstance(result, tuple)
    assert snap.calls == 1


@pytest.mark.parametrize(("monitor_id", "expected"), [(1, 2560), (2, 1920), (3, 1280)])
def test_width(snap, monitor_id, expected):
    assert core.width(monitor_id) == expected
    assert snap.calls == 1


@pytest.mark.parametrize(("monitor_id", "expected"), [(1, 1440), (2, 1080), (3, 720)])
def test_height(snap, monitor_id, expected):
    assert core.height(monitor_id) == expected
    assert snap.calls == 1


@pytest.mark.parametrize(("monitor_id", "expected"), [(1, 144), (2, 60), (3, None)])
def test_refresh_rate(snap, monitor_id, expected):
    result = core.refresh_rate(monitor_id)
    assert result == expected
    if expected is None:
        assert result is None
    else:
        assert isinstance(result, int)
    assert snap.calls == 1


@pytest.mark.parametrize(("monitor_id", "expected"), [(1, True), (2, False), (3, False)])
def test_is_primary(snap, monitor_id, expected):
    result = core.is_primary(monitor_id)
    assert result is expected
    assert isinstance(result, bool)
    assert snap.calls == 1


@pytest.mark.parametrize(
    ("monitor_id", "expected"),
    [(1, (0, 0)), (2, (-1920, 0)), (3, (2560, -200))],
)
def test_position(snap, monitor_id, expected):
    result = core.position(monitor_id)
    assert result == expected
    assert isinstance(result, tuple)
    assert snap.calls == 1


@pytest.mark.parametrize(
    ("monitor_id", "expected"),
    [
        (1, (0, 0, 2560, 1440)),
        (2, (-1920, 0, 1920, 1080)),
        (3, (2560, -200, 1280, 720)),
    ],
)
def test_geometry(snap, monitor_id, expected):
    result = core.geometry(monitor_id)
    assert result == expected
    assert isinstance(result, tuple)
    assert snap.calls == 1


def test_virtual_screen_uses_bounding_box_with_negative_origin(snap):
    # x: -1920 .. 3840 (5760), y: -200 .. 1440 (1640)
    assert core.virtual_screen() == (5760, 1640)
    assert snap.calls == 1


def test_virtual_screen_single_monitor(snap):
    snap.configure([three_monitors()[0]])
    assert core.virtual_screen() == (2560, 1440)
    assert snap.calls == 1


def test_virtual_screen_single_monitor_at_negative_origin(snap):
    snap.configure([three_monitors()[1]])
    assert core.virtual_screen() == (1920, 1080)
    assert snap.calls == 1


def test_virtual_screen_empty_snapshot_raises_detection_error(snap):
    snap.configure([])
    with pytest.raises(MonitorDetectionError):
        core.virtual_screen()
    assert snap.calls == 1


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("count", ()),
        ("primary", ()),
        ("names", ()),
        ("get_monitor", (2,)),
        ("resolution", (2,)),
        ("width", (2,)),
        ("height", (2,)),
        ("refresh_rate", (3,)),
        ("is_primary", (2,)),
        ("position", (2,)),
        ("geometry", (2,)),
        ("virtual_screen", ()),
    ],
)
def test_each_wrapper_calls_get_monitors_exactly_once(snap, name, args):
    getattr(core, name)(*args)
    assert snap.calls == 1


def test_primary_raises_detection_error_when_no_monitor_is_primary(snap):
    snap.configure(
        [
            Monitor(
                id=1,
                name="A",
                width=1920,
                height=1080,
                x=0,
                y=0,
                primary=False,
                refresh_rate=60,
            ),
            Monitor(
                id=2,
                name="B",
                width=1920,
                height=1080,
                x=1920,
                y=0,
                primary=False,
                refresh_rate=60,
            ),
        ]
    )
    with pytest.raises(MonitorDetectionError):
        core.primary()
    assert snap.calls == 1


def test_primary_empty_snapshot_raises_detection_error(snap):
    snap.configure([])
    with pytest.raises(MonitorDetectionError):
        core.primary()
    assert snap.calls == 1


# ---------------------------------------------------------------------------
# get_monitors delegation
# ---------------------------------------------------------------------------
def test_get_monitors_delegates_to_core_detect_monitors(monkeypatch):
    expected = three_monitors()
    calls = []

    def fake_detect(*args, **kwargs):
        calls.append((args, kwargs))
        return expected

    monkeypatch.setattr(core, "detect_monitors", fake_detect)
    assert monitorlib.get_monitors() == expected
    assert core.get_monitors() == expected
    assert len(calls) == 2
    assert calls == [((), {}), ((), {})]


def test_get_monitors_default_path_delegates_to_detection_module(monkeypatch):
    expected = three_monitors()
    calls = []

    def fake_detect(*args, **kwargs):
        calls.append((args, kwargs))
        return expected

    monkeypatch.setattr(detection, "detect_monitors", fake_detect)
    assert monitorlib.get_monitors() == expected
    assert core.get_monitors() == expected
    assert len(calls) == 2
    assert calls == [((), {}), ((), {})]


def test_get_monitors_returns_fresh_objects_from_detection(monkeypatch):
    first = three_monitors()
    second = three_monitors()
    results = iter([first, second])

    monkeypatch.setattr(core, "detect_monitors", lambda *a, **k: next(results))
    assert monitorlib.get_monitors() == first
    assert monitorlib.get_monitors() == second
    assert monitorlib.get_monitors.__module__ == "monitorlib.core"


# ---------------------------------------------------------------------------
# Monitor ID validation
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("wrapper_name", ID_WRAPPERS)
@pytest.mark.parametrize("bad_id", ["1", 1.0, None, True, False, 2.5, b"1", [1]])
def test_invalid_id_types_raise_type_error_before_snapshot(snap, wrapper_name, bad_id):
    wrapper = getattr(core, wrapper_name)
    with pytest.raises(TypeError):
        wrapper(bad_id)
    assert snap.calls == 0


@pytest.mark.parametrize("wrapper_name", ID_WRAPPERS)
@pytest.mark.parametrize("bad_id", [0, -1, 99, 4])
def test_missing_ids_raise_monitor_not_found_with_available_ids(snap, wrapper_name, bad_id):
    wrapper = getattr(core, wrapper_name)
    with pytest.raises(MonitorNotFoundError) as excinfo:
        wrapper(bad_id)
    error = excinfo.value
    assert isinstance(error, MonitorLibError)
    assert not isinstance(error, MonitorDetectionError)
    assert error.monitor_id == bad_id
    message = str(error)
    assert str(bad_id) in message
    for available_id in (1, 2, 3):
        assert str(available_id) in message
    assert snap.calls == 1


# ---------------------------------------------------------------------------
# Real Windows query integration
# ---------------------------------------------------------------------------
def _eventually(check, attempts: int = 4) -> None:
    """Retry a consistency check to tolerate a live display change mid-test."""
    last_error: AssertionError | None = None
    for attempt in range(attempts):
        try:
            check()
            return
        except AssertionError as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(0.05)
    assert last_error is not None
    raise last_error


@WINDOWS_ONLY
def test_real_top_level_api_matches_real_snapshot():
    def check() -> None:
        monitors = monitorlib.get_monitors()
        assert isinstance(monitors, list) and len(monitors) >= 1
        assert [m.id for m in monitors] == list(range(1, len(monitors) + 1))

        assert monitorlib.count() == len(monitors)
        assert monitorlib.names() == [m.name for m in monitors]

        primaries = [m for m in monitors if m.primary]
        assert len(primaries) == 1
        primary_monitor = monitorlib.primary()
        assert primary_monitor == primaries[0]
        assert primary_monitor.id == 1
        assert monitorlib.is_primary(1) is True

        for monitor in monitors:
            assert monitorlib.get_monitor(monitor.id) == monitor
            assert monitorlib.resolution(monitor.id) == (monitor.width, monitor.height)
            assert monitorlib.resolution(monitor.id) == monitor.resolution
            assert monitorlib.width(monitor.id) == monitor.width
            assert monitorlib.height(monitor.id) == monitor.height
            assert monitorlib.refresh_rate(monitor.id) == monitor.refresh_rate
            assert monitorlib.is_primary(monitor.id) is monitor.primary
            assert monitorlib.position(monitor.id) == (monitor.x, monitor.y)
            assert monitorlib.geometry(monitor.id) == (
                monitor.x,
                monitor.y,
                monitor.width,
                monitor.height,
            )
            assert monitor.width > 0 and monitor.height > 0
            assert monitor.refresh_rate is None or (
                isinstance(monitor.refresh_rate, int)
                and not isinstance(monitor.refresh_rate, bool)
                and monitor.refresh_rate > 1
            )

    _eventually(check)


@WINDOWS_ONLY
def test_real_virtual_screen_matches_independent_bounding_box():
    def check() -> None:
        monitors = monitorlib.get_monitors()
        assert monitors
        expected_width = max(m.x + m.width for m in monitors) - min(
            m.x for m in monitors
        )
        expected_height = max(m.y + m.height for m in monitors) - min(
            m.y for m in monitors
        )
        assert monitorlib.virtual_screen() == (expected_width, expected_height)

    _eventually(check)


@WINDOWS_ONLY
def test_real_repeated_snapshots_have_same_ids_and_data():
    previous = monitorlib.get_monitors()
    assert previous
    stable = False
    for _ in range(5):
        current = monitorlib.get_monitors()
        if current == previous:
            stable = True
            break
        previous = current
    assert stable


@WINDOWS_ONLY
def test_real_invalid_and_missing_ids_error_types():
    def check() -> None:
        monitors = monitorlib.get_monitors()
        with pytest.raises(TypeError):
            monitorlib.get_monitor("1")
        with pytest.raises(TypeError):
            monitorlib.get_monitor(True)
        with pytest.raises(MonitorNotFoundError) as excinfo:
            monitorlib.get_monitor(len(monitors) + 123)
        assert excinfo.value.monitor_id == len(monitors) + 123
        assert str(len(monitors) + 123) in str(excinfo.value)

    _eventually(check)


# ---------------------------------------------------------------------------
# MonitorWatcher argument validation and lifecycle without starting
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad_interval", [True, False, "1", None, b"1", [], object()])
def test_watcher_invalid_interval_type_raises_type_error(bad_interval):
    with pytest.raises(TypeError):
        core.MonitorWatcher(interval=bad_interval)


@pytest.mark.parametrize(
    "bad_interval", [0, 0.0, -0.1, -5, math.nan, math.inf, -math.inf]
)
def test_watcher_invalid_interval_value_raises_value_error(bad_interval):
    with pytest.raises(ValueError):
        core.MonitorWatcher(interval=bad_interval)


@pytest.mark.parametrize("param", CALLBACK_PARAMS)
@pytest.mark.parametrize("bad_callback", [1, 0, "callback", object(), [], {}, True])
def test_watcher_invalid_callback_raises_type_error(param, bad_callback):
    with pytest.raises(TypeError):
        core.MonitorWatcher(**{param: bad_callback})


def test_watcher_signature_has_expected_parameters():
    params = inspect.signature(core.MonitorWatcher).parameters
    assert list(params) == [
        "callback",
        "on_connect",
        "on_disconnect",
        "on_resolution_change",
        "on_configuration_change",
        "interval",
        "backend",
    ]
    assert params["callback"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert params["callback"].default is None
    for name in (
        "on_connect",
        "on_disconnect",
        "on_resolution_change",
        "on_configuration_change",
        "interval",
        "backend",
    ):
        assert params[name].kind is inspect.Parameter.KEYWORD_ONLY, name
    for name in (
        "on_connect",
        "on_disconnect",
        "on_resolution_change",
        "on_configuration_change",
        "backend",
    ):
        assert params[name].default is None, name
    assert params["interval"].default == 0.5
    # Callback options are keyword-only (no second positional argument).
    with pytest.raises(TypeError):
        core.MonitorWatcher(None, None)  # type: ignore[misc]


def test_watcher_valid_construction_does_not_start():
    fake = ScriptedBackend([raw_a()])
    watcher = core.MonitorWatcher(backend=fake)
    assert watcher.is_running is False
    assert watcher.interval == 0.5
    assert fake.calls == 0
    assert watcher.stop() is None
    assert watcher.is_running is False
    assert fake.calls == 0


@pytest.mark.parametrize("interval", [1, 0.5, 0.02, 3])
def test_watcher_valid_intervals_and_callbacks_accepted(interval):
    def callback(event):
        pass

    class CallableObject:
        def __call__(self, event):
            pass

    watcher = core.MonitorWatcher(
        callback,
        on_connect=callback,
        on_disconnect=CallableObject(),
        on_resolution_change=callback,
        on_configuration_change=callback,
        interval=interval,
    )
    try:
        assert watcher.interval == float(interval)
        assert watcher.is_running is False
    finally:
        watcher.stop()


def test_watcher_stop_and_join_before_start_are_safe():
    fake = ScriptedBackend([raw_a()])
    watcher = core.MonitorWatcher(backend=fake)
    watcher.stop()
    watcher.stop()
    watcher.join()
    watcher.join(0.01)
    assert watcher.is_running is False
    assert fake.calls == 0

    # A pre-start stop must not poison the first start().
    try:
        assert watcher.start() is watcher
        assert watcher.is_running is True
        assert fake.wait_for_calls(1, 1.0)
    finally:
        watcher.stop()
    assert watcher.is_running is False


# ---------------------------------------------------------------------------
# Deterministic MonitorWatcher tests with a scripted backend
# ---------------------------------------------------------------------------
def test_start_returns_self_runs_baseline_once_and_is_idempotent(make_watcher):
    fake = ScriptedBackend([raw_a()])
    watcher = make_watcher(backend=fake, interval=5.0)
    assert watcher.is_running is False
    assert watcher.start() is watcher
    assert watcher.is_running is True
    # Baseline is taken synchronously on the calling thread; no poll yet.
    assert fake.calls == 1
    assert fake.call_threads == [threading.current_thread()]
    # Calling start() while running is a no-op and does not retake a baseline.
    assert watcher.start() is watcher
    assert fake.calls == 1
    assert watcher.is_running is True
    watcher.stop(1.0)
    assert watcher.is_running is False


def test_running_start_is_noop_and_events_run_on_same_worker_thread(make_watcher):
    fake = ScriptedBackend([raw_a()])
    log = EventLog()
    watcher = make_watcher(log.recorder("general"), backend=fake)
    assert watcher.start() is watcher
    fake.set_state([raw_a(), raw_b()])
    assert log.wait_for(1)
    first = log.snapshot()[0]
    assert first[0] == "general"
    assert first[2] is not threading.current_thread()
    assert first[1].kind is MonitorEventType.CONNECTED
    assert watcher.start() is watcher  # no-op while running
    fake.set_state([raw_a(), raw_b(), raw_c()])
    assert log.wait_for(2)
    time.sleep(0.12)
    entries = log.snapshot()
    assert len(entries) == 2
    assert entries[1][2] is first[2]  # same worker thread
    assert entries[1][1].monitor.device_name == r"\\.\DISPLAY3"
    assert all(thread is not threading.current_thread() for _, _, thread in entries)
    assert watcher.is_running is True


def test_restart_after_stop_takes_fresh_baseline(make_watcher):
    fake = ScriptedBackend([raw_a()])
    log = EventLog()
    watcher = make_watcher(log.recorder("general"), backend=fake)
    assert watcher.start() is watcher
    assert watcher.is_running is True
    assert fake.wait_for_calls(2)
    watcher.stop(2.0)
    assert watcher.is_running is False
    calls_at_stop = fake.calls
    time.sleep(0.08)
    assert fake.calls == calls_at_stop  # stopped worker no longer polls

    # The restarted watcher takes a fresh baseline: the new state produces no
    # events (no DISCONNECTED for Alpha, no CONNECTED for Alpha).
    fake.set_state([raw_b()])
    assert watcher.start() is watcher
    assert watcher.is_running is True
    assert fake.calls == calls_at_stop + 1  # synchronous baseline only
    time.sleep(0.08)
    assert len(log) == 0  # baseline produced no events

    fake.set_state([raw_b(), raw_c()])
    assert log.wait_for(1)
    time.sleep(0.12)
    entries = log.snapshot()
    assert len(entries) == 1
    event = entries[0][1]
    assert event.kind is MonitorEventType.CONNECTED
    assert event.monitor.device_name == r"\\.\DISPLAY3"
    assert event.previous is None
    assert watcher.is_running is True

    watcher.stop(2.0)
    assert watcher.is_running is False
    watcher.stop(2.0)
    assert watcher.is_running is False


def test_connect_dispatches_general_then_specific(make_watcher):
    fake = ScriptedBackend([raw_a()])
    log = EventLog()
    watcher = make_watcher(
        log.recorder("general"),
        on_connect=log.recorder("on_connect"),
        on_disconnect=log.recorder("on_disconnect"),
        on_resolution_change=log.recorder("on_resolution_change"),
        on_configuration_change=log.recorder("on_configuration_change"),
        backend=fake,
    )
    assert watcher.start() is watcher
    fake.set_state([raw_a(), raw_b()])
    assert log.wait_for(2)
    time.sleep(0.15)
    entries = log.snapshot()
    assert [label for label, _, _ in entries] == ["general", "on_connect"]
    assert entries[0][1] is entries[1][1]
    event = entries[1][1]

    expected = build_snapshot([raw_a(), raw_b()])[1]
    assert event.kind is MonitorEventType.CONNECTED
    assert event.monitor == expected
    assert event.monitor.id == 2
    assert event.monitor.device_name == r"\\.\DISPLAY2"
    assert event.previous is None
    assert isinstance(event.timestamp, float) and event.timestamp > 0
    assert event.is_connection is True
    assert event.is_disconnection is False
    assert event.is_resolution_change is False
    assert event.is_configuration_change is False
    assert all(thread is not threading.current_thread() for _, _, thread in entries)


def test_disconnect_event_carries_old_monitor(make_watcher):
    fake = ScriptedBackend([raw_a(), raw_b()])
    log = EventLog()
    watcher = make_watcher(
        log.recorder("general"),
        on_disconnect=log.recorder("on_disconnect"),
        on_connect=log.recorder("on_connect"),
        backend=fake,
    )
    watcher.start()
    old_b = build_snapshot([raw_a(), raw_b()])[1]
    fake.set_state([raw_a()])
    assert log.wait_for(2)
    time.sleep(0.15)
    entries = log.snapshot()
    assert [label for label, _, _ in entries] == ["general", "on_disconnect"]
    assert entries[0][1] is entries[1][1]
    event = entries[1][1]
    assert event.kind is MonitorEventType.DISCONNECTED
    assert event.monitor == old_b
    assert event.monitor.id == 2
    assert event.monitor.refresh_rate == 60
    assert event.previous is None
    assert event.is_disconnection is True
    assert event.is_connection is False
    assert watcher.is_running is True


def test_resolution_change_event_and_no_configuration_event(make_watcher):
    fake = ScriptedBackend([raw_a(width=1920, height=1080)])
    log = EventLog()
    watcher = make_watcher(
        log.recorder("general"),
        on_resolution_change=log.recorder("on_resolution_change"),
        on_configuration_change=log.recorder("on_configuration_change"),
        backend=fake,
    )
    watcher.start()
    old = build_snapshot([raw_a()])[0]
    fake.set_state([raw_a(width=2560, height=1440)])
    assert log.wait_for(2)
    time.sleep(0.15)
    entries = log.snapshot()
    assert [label for label, _, _ in entries] == ["general", "on_resolution_change"]
    assert entries[0][1] is entries[1][1]
    new = build_snapshot([raw_a(width=2560, height=1440)])[0]
    event = entries[1][1]
    assert event.kind is MonitorEventType.RESOLUTION_CHANGED
    assert event.monitor == new
    assert event.previous == old
    assert (event.monitor.width, event.monitor.height) == (2560, 1440)
    assert (event.previous.width, event.previous.height) == (1920, 1080)
    assert event.monitor.id == 1
    assert event.previous.id == 1
    assert event.is_resolution_change is True
    assert event.is_configuration_change is False

    # Height-only change also reports exactly one resolution event.
    fake.set_state([raw_a(width=2560, height=1600)])
    assert log.wait_for(4)
    time.sleep(0.15)
    entries = log.snapshot()
    assert [label for label, _, _ in entries] == [
        "general",
        "on_resolution_change",
        "general",
        "on_resolution_change",
    ]
    event2 = entries[3][1]
    assert event2.kind is MonitorEventType.RESOLUTION_CHANGED
    assert (event2.previous.width, event2.previous.height) == (2560, 1440)
    assert (event2.monitor.width, event2.monitor.height) == (2560, 1600)


def test_configuration_change_position_refresh_rate_and_name(make_watcher):
    fake = ScriptedBackend([raw_a(x=0, y=0, refresh_rate=60)])
    log = EventLog()
    watcher = make_watcher(
        log.recorder("general"),
        on_configuration_change=log.recorder("on_configuration_change"),
        on_resolution_change=log.recorder("on_resolution_change"),
        backend=fake,
    )
    watcher.start()
    old = build_snapshot([raw_a()])[0]
    fake.set_state([raw_a(x=100, y=-50, refresh_rate=144)])
    assert log.wait_for(2)
    time.sleep(0.15)
    entries = log.snapshot()
    assert [label for label, _, _ in entries] == [
        "general",
        "on_configuration_change",
    ]
    assert entries[0][1] is entries[1][1]
    new = build_snapshot([raw_a(x=100, y=-50, refresh_rate=144)])[0]
    event = entries[1][1]
    assert event.kind is MonitorEventType.CONFIGURATION_CHANGED
    assert event.monitor == new
    assert event.previous == old
    assert (event.monitor.x, event.monitor.y, event.monitor.refresh_rate) == (
        100,
        -50,
        144,
    )
    assert (event.previous.x, event.previous.y, event.previous.refresh_rate) == (
        0,
        0,
        60,
    )
    assert (event.monitor.width, event.monitor.height) == (1920, 1080)
    assert event.monitor.device_name == event.previous.device_name == r"\\.\DISPLAY1"
    assert event.is_configuration_change is True
    assert event.is_resolution_change is False

    # A name change is also a configuration change (same device_name identity).
    fake.set_state([raw_a(name="Renamed Alpha", x=100, y=-50, refresh_rate=144)])
    assert log.wait_for(4)
    time.sleep(0.15)
    entries = log.snapshot()
    assert [label for label, _, _ in entries] == [
        "general",
        "on_configuration_change",
        "general",
        "on_configuration_change",
    ]
    event2 = entries[3][1]
    assert event2.kind is MonitorEventType.CONFIGURATION_CHANGED
    assert event2.monitor.name == "Renamed Alpha"
    assert event2.previous.name == "Alpha"
    assert event2.monitor.device_name == event2.previous.device_name == r"\\.\DISPLAY1"
    assert event2.monitor.id == event2.previous.id == 1


def test_primary_change_reorders_ids_and_reports_configuration_by_device(make_watcher):
    initial = [
        raw_a(name="Alpha", primary=True, x=0, y=0),
        raw_b(name="Beta", primary=False, x=1920, y=0),
    ]
    fake = ScriptedBackend(initial)
    log = EventLog()
    watcher = make_watcher(
        log.recorder("general"),
        on_configuration_change=log.recorder("on_configuration_change"),
        on_connect=log.recorder("on_connect"),
        on_disconnect=log.recorder("on_disconnect"),
        on_resolution_change=log.recorder("on_resolution_change"),
        backend=fake,
    )
    watcher.start()
    old = build_snapshot(initial)
    assert [(m.id, m.device_name, m.primary) for m in old] == [
        (1, r"\\.\DISPLAY1", True),
        (2, r"\\.\DISPLAY2", False),
    ]

    new_raw = [
        raw_a(name="Alpha", primary=False, x=0, y=0),
        raw_b(name="Beta", primary=True, x=1920, y=0),
    ]
    fake.set_state(new_raw)
    assert log.wait_for(4)
    time.sleep(0.15)
    entries = log.snapshot()
    assert [label for label, _, _ in entries] == [
        "general",
        "on_configuration_change",
        "general",
        "on_configuration_change",
    ]
    first, second = entries[1][1], entries[3][1]
    assert entries[0][1] is first
    assert entries[2][1] is second

    expected_new = build_snapshot(new_raw)
    assert [(m.id, m.device_name, m.primary) for m in expected_new] == [
        (1, r"\\.\DISPLAY2", True),
        (2, r"\\.\DISPLAY1", False),
    ]
    assert first.kind is MonitorEventType.CONFIGURATION_CHANGED
    assert second.kind is MonitorEventType.CONFIGURATION_CHANGED

    # Current order: Beta (new primary, ID 1) first, then Alpha (ID 2).
    assert first.monitor == expected_new[0]
    assert first.monitor.device_name == r"\\.\DISPLAY2"
    assert first.monitor.id == 1 and first.monitor.primary is True
    assert first.previous.device_name == r"\\.\DISPLAY2"
    assert first.previous.id == 2 and first.previous.primary is False

    assert second.monitor == expected_new[1]
    assert second.monitor.device_name == r"\\.\DISPLAY1"
    assert second.monitor.id == 2 and second.monitor.primary is False
    assert second.previous.device_name == r"\\.\DISPLAY1"
    assert second.previous.id == 1 and second.previous.primary is True
    assert len(log) == 4  # no connect/disconnect/resolution events fired


def test_callbacks_fire_per_kind_with_general_first(make_watcher):
    s0 = [
        raw_a(name="Alpha", width=1920, height=1080, x=0, y=0, primary=True, refresh_rate=60),
        raw_b(name="Beta", width=1920, height=1080, x=1920, y=0, primary=False, refresh_rate=60),
        raw_c(name="Gamma", width=1280, height=720, x=3840, y=0, primary=False, refresh_rate=60),
    ]
    s1 = [
        # Alpha: resolution change only.
        raw_a(name="Alpha", width=2560, height=1440, x=0, y=0, primary=True, refresh_rate=60),
        # Beta: refresh-rate (configuration) change only.
        raw_b(name="Beta", width=1920, height=1080, x=1920, y=0, primary=False, refresh_rate=75),
        # Gamma disappears; Delta connects.
        raw_monitor(
            name="Delta",
            width=1600,
            height=900,
            x=3840,
            y=720,
            primary=False,
            refresh_rate=60,
            device_name=r"\\.\DISPLAY4",
        ),
    ]
    fake = ScriptedBackend(s0)
    log = EventLog()
    rec = log.recorder
    watcher = make_watcher(
        rec("general"),
        on_connect=rec("on_connect"),
        on_disconnect=rec("on_disconnect"),
        on_resolution_change=rec("on_resolution_change"),
        on_configuration_change=rec("on_configuration_change"),
        backend=fake,
    )
    watcher.start()
    expected_old = build_snapshot(s0)
    expected_new = build_snapshot(s1)

    fake.set_state(s1)
    assert log.wait_for(8)
    time.sleep(0.15)
    entries = log.snapshot()
    assert [label for label, _, _ in entries] == [
        "general",
        "on_connect",  # CONNECTED Delta
        "general",
        "on_disconnect",  # DISCONNECTED Gamma
        "general",
        "on_resolution_change",  # Alpha resolution change
        "general",
        "on_configuration_change",  # Beta configuration change
    ]
    events = []
    for index in range(0, 8, 2):
        assert entries[index][1] is entries[index + 1][1]
        assert entries[index][2] is entries[index + 1][2]
        events.append(entries[index][1])
    assert [event.kind for event in events] == [
        MonitorEventType.CONNECTED,
        MonitorEventType.DISCONNECTED,
        MonitorEventType.RESOLUTION_CHANGED,
        MonitorEventType.CONFIGURATION_CHANGED,
    ]

    delta_new = next(m for m in expected_new if m.device_name == r"\\.\DISPLAY4")
    assert events[0].monitor == delta_new and events[0].previous is None

    gamma_old = next(m for m in expected_old if m.device_name == r"\\.\DISPLAY3")
    assert events[1].monitor == gamma_old and events[1].previous is None

    alpha_old = next(m for m in expected_old if m.device_name == r"\\.\DISPLAY1")
    alpha_new = next(m for m in expected_new if m.device_name == r"\\.\DISPLAY1")
    assert events[2].monitor == alpha_new and events[2].previous == alpha_old

    beta_old = next(m for m in expected_old if m.device_name == r"\\.\DISPLAY2")
    beta_new = next(m for m in expected_new if m.device_name == r"\\.\DISPLAY2")
    assert events[3].monitor == beta_new and events[3].previous == beta_old
    assert watcher.is_running is True


def test_unset_callbacks_are_optional_and_specific_only_fires_for_its_kind(make_watcher):
    fake = ScriptedBackend([raw_a()])
    log = EventLog()
    # Only on_connect is set: other event kinds are silently ignored.
    watcher = make_watcher(on_connect=log.recorder("on_connect"), backend=fake)
    watcher.start()
    fake.set_state([raw_a(), raw_b()])
    assert log.wait_for(1)
    time.sleep(0.08)
    entries = log.snapshot()
    assert [label for label, _, _ in entries] == ["on_connect"]
    assert entries[0][1].monitor == build_snapshot([raw_a(), raw_b()])[1]
    assert watcher.is_running is True

    # A disconnect with no on_disconnect/callback must not crash anything;
    # the next connection is still delivered afterwards.
    fake.set_state([raw_a()])
    fake.set_state([raw_a(), raw_c()])
    assert log.wait_for(2)
    time.sleep(0.15)
    entries = log.snapshot()
    assert [label for label, _, _ in entries] == ["on_connect", "on_connect"]
    assert entries[1][1].kind is MonitorEventType.CONNECTED
    assert entries[1][1].monitor.device_name == r"\\.\DISPLAY3"
    assert watcher.is_running is True


def test_watcher_with_no_callbacks_runs_and_stops(make_watcher):
    fake = ScriptedBackend([raw_a()])
    watcher = make_watcher(backend=fake)
    watcher.start()
    fake.set_state([raw_a(), raw_b()])
    assert fake.wait_for_calls(3)
    time.sleep(0.08)
    assert watcher.is_running is True
    fake.set_state([raw_b()])
    assert fake.wait_for_calls(5)
    time.sleep(0.05)
    assert watcher.is_running is True
    watcher.stop()
    assert watcher.is_running is False


def test_general_callback_exception_is_isolated_and_logged(make_watcher, caplog):
    caplog.set_level(logging.ERROR, logger="monitorlib.core")
    fake = ScriptedBackend([raw_a()])
    general_calls = []
    log = EventLog()

    def bad_general(event):
        general_calls.append(event)
        raise RuntimeError("general callback boom")

    watcher = make_watcher(
        bad_general,
        on_connect=log.recorder("on_connect"),
        on_configuration_change=log.recorder("on_configuration_change"),
        backend=fake,
    )
    watcher.start()
    fake.set_state([raw_a(), raw_b()])
    assert log.wait_for(1)  # kind-specific callback still ran
    time.sleep(0.15)
    assert len(general_calls) == 1
    assert len(log) == 1
    assert log.snapshot()[0][0] == "on_connect"
    connect_event = log.snapshot()[0][1]
    assert connect_event.kind is MonitorEventType.CONNECTED
    assert watcher.is_running is True

    error_records = [
        record
        for record in caplog.records
        if record.name == "monitorlib.core" and record.levelno == logging.ERROR
    ]
    assert len(error_records) == 1
    record = error_records[0]
    assert record.exc_info is not None
    assert record.exc_info[0] is RuntimeError
    assert "general callback boom" in str(record.exc_info[1])
    assert record.exc_info[2] is not None  # traceback attached
    assert "Traceback (most recent call last)" in caplog.text
    assert "RuntimeError: general callback boom" in caplog.text

    # The watcher keeps running and delivers the next event.
    fake.set_state([raw_a(), raw_b(x=2000)])
    assert log.wait_for(2)
    time.sleep(0.15)
    assert len(general_calls) == 2
    assert len(log) == 2
    assert log.snapshot()[1][0] == "on_configuration_change"
    config_event = log.snapshot()[1][1]
    assert config_event.kind is MonitorEventType.CONFIGURATION_CHANGED
    assert config_event.previous.x == 1920
    assert config_event.monitor.x == 2000
    assert watcher.is_running is True
    error_records = [
        record
        for record in caplog.records
        if record.name == "monitorlib.core" and record.levelno == logging.ERROR
    ]
    assert len(error_records) == 2


def test_specific_callback_exception_is_isolated_and_logged(make_watcher, caplog):
    caplog.set_level(logging.ERROR, logger="monitorlib.core")
    fake = ScriptedBackend([raw_a()])
    general_log = EventLog()
    raising_calls = []

    def bad_connect(event):
        raising_calls.append(event)
        raise ValueError("on_connect boom")

    watcher = make_watcher(
        general_log.recorder("general"), on_connect=bad_connect, backend=fake
    )
    watcher.start()
    fake.set_state([raw_a(), raw_b()])
    assert general_log.wait_for(1)
    assert wait_until(lambda: len(raising_calls) == 1)
    # General ran first and was unaffected by the specific callback raising.
    assert general_log.snapshot()[0][1].kind is MonitorEventType.CONNECTED
    assert wait_until(
        lambda: sum(
            1
            for record in caplog.records
            if record.name == "monitorlib.core" and record.levelno == logging.ERROR
        )
        == 1
    )

    # The next event is still delivered to both callbacks.
    fake.set_state([raw_a(), raw_b(), raw_c()])
    assert general_log.wait_for(2)
    assert wait_until(lambda: len(raising_calls) == 2)
    time.sleep(0.15)
    events = general_log.events_snapshot()
    assert len(events) == 2
    assert [event.kind for event in events] == [
        MonitorEventType.CONNECTED,
        MonitorEventType.CONNECTED,
    ]
    assert events[0].monitor.device_name == r"\\.\DISPLAY2"
    assert events[1].monitor.device_name == r"\\.\DISPLAY3"
    assert watcher.is_running is True
    error_records = [
        record
        for record in caplog.records
        if record.name == "monitorlib.core" and record.levelno == logging.ERROR
    ]
    assert len(error_records) == 2
    for record in error_records:
        assert record.exc_info is not None
        assert record.exc_info[0] is ValueError
        assert "on_connect boom" in str(record.exc_info[1])


def test_stop_from_inside_callback_is_safe_and_halts_events(make_watcher, caplog):
    caplog.set_level(logging.ERROR, logger="monitorlib.core")
    fake = ScriptedBackend([raw_a()])
    invoked: list[MonitorEvent] = []
    stop_errors: list[BaseException] = []
    first_called = threading.Event()
    watcher = None

    def on_event(event):
        invoked.append(event)
        try:
            watcher.stop()
        except BaseException as exc:  # must not raise RuntimeError from join()
            stop_errors.append(exc)
        first_called.set()

    watcher = make_watcher(on_event, backend=fake)
    watcher.start()
    # Alpha is replaced by three monitors that are all new -> three CONNECTED
    # events plus one DISCONNECTED event in the same diff cycle.
    fake.set_state(
        [
            raw_b(),
            raw_c(),
            raw_monitor(name="Delta", x=5760, device_name=r"\\.\DISPLAY4", primary=False),
        ]
    )
    assert first_called.wait(3.0)
    watcher.join(3.0)
    assert stop_errors == []
    assert watcher.is_running is False
    assert len(invoked) == 1
    assert invoked[0].kind is MonitorEventType.CONNECTED
    time.sleep(0.15)
    assert len(invoked) == 1
    calls_after_stop = fake.calls
    assert calls_after_stop >= 2
    time.sleep(0.1)
    assert fake.calls == calls_after_stop  # worker really exited
    assert not [
        record
        for record in caplog.records
        if record.name == "monitorlib.core" and record.levelno >= logging.ERROR
    ]


def test_join_from_inside_callback_returns_without_error(make_watcher):
    fake = ScriptedBackend([raw_a()])
    log = EventLog()
    record = log.recorder("general")
    join_errors: list[BaseException] = []
    joined = threading.Event()
    watcher = None

    def on_event(event):
        record(event)
        try:
            watcher.join(1.0)
        except BaseException as exc:
            join_errors.append(exc)
        joined.set()

    watcher = make_watcher(on_event, backend=fake)
    watcher.start()
    fake.set_state([raw_a(), raw_b()])
    assert joined.wait(3.0)
    assert join_errors == []
    assert watcher.is_running is True
    fake.set_state([raw_a(), raw_b(), raw_c()])
    assert log.wait_for(2)
    time.sleep(0.12)
    assert len(log) == 2
    assert watcher.is_running is True


@pytest.mark.parametrize(
    "error_factory",
    [
        lambda message: OSError(message),
        lambda message: PermissionError(message),
        lambda message: MonitorDetectionError(message),
    ],
    ids=["oserror", "permission_error", "detection_error"],
)
def test_polling_error_logs_warning_and_recovers(make_watcher, caplog, error_factory):
    caplog.set_level(logging.WARNING, logger="monitorlib.core")
    fake = ScriptedBackend([raw_a()])
    log = EventLog()
    watcher = make_watcher(log.recorder("general"), backend=fake)
    watcher.start()
    assert fake.calls == 1

    fake.set_error(error_factory("transient display API failure"))

    def warning_records():
        return [
            record
            for record in caplog.records
            if record.name == "monitorlib.core" and record.levelno == logging.WARNING
        ]

    assert wait_until(lambda: len(warning_records()) >= 1)
    assert any(
        "transient display API failure" in record.getMessage()
        for record in warning_records()
    )
    assert all(record.exc_info is None for record in warning_records())
    assert watcher.is_running is True
    assert len(log) == 0
    assert fake.calls >= 2

    # Recovery: the last good snapshot (Alpha) is kept, so Beta is a connect.
    fake.set_error(None)
    fake.set_state([raw_a(), raw_b()])
    assert log.wait_for(1)
    time.sleep(0.15)
    entries = log.snapshot()
    assert len(entries) == 1
    event = entries[0][1]
    assert event.kind is MonitorEventType.CONNECTED
    assert event.monitor == build_snapshot([raw_a(), raw_b()])[1]
    assert event.previous is None
    assert watcher.is_running is True

    # Still watching after the error: a later change is delivered too.
    fake.set_state([raw_a(), raw_b(), raw_c()])
    assert log.wait_for(2)
    time.sleep(0.15)
    events = log.events_snapshot()
    assert [e.kind for e in events] == [
        MonitorEventType.CONNECTED,
        MonitorEventType.CONNECTED,
    ]
    assert events[1].monitor.device_name == r"\\.\DISPLAY3"
    assert watcher.is_running is True


@pytest.mark.parametrize(
    "error",
    [
        OSError("no display access"),
        PermissionError("access denied"),
        MonitorDetectionError("backend unavailable"),
    ],
    ids=["oserror", "permission_error", "detection_error"],
)
def test_baseline_failure_raises_and_watcher_is_not_running(error):
    fake = ScriptedBackend([])
    fake.set_error(error)
    log = EventLog()
    watcher = core.MonitorWatcher(log.recorder("general"), interval=0.02, backend=fake)
    try:
        with pytest.raises(MonitorDetectionError) as excinfo:
            watcher.start()
        assert watcher.is_running is False
        assert fake.calls == 1
        assert len(log) == 0
        if isinstance(error, OSError):
            assert excinfo.value.__cause__ is error
        else:
            assert excinfo.value is error
        watcher.stop()  # safe after a failed start
        assert watcher.is_running is False
        time.sleep(0.05)
        assert fake.calls == 1  # no worker thread was started
        assert len(log) == 0
    finally:
        watcher.stop()


def test_baseline_invalid_raw_data_raises_detection_error():
    fake = ScriptedBackend([raw_a(width=0)])
    log = EventLog()
    watcher = core.MonitorWatcher(log.recorder("general"), interval=0.02, backend=fake)
    try:
        with pytest.raises(MonitorDetectionError):
            watcher.start()
        assert watcher.is_running is False
        assert len(log) == 0
        time.sleep(0.05)
        assert fake.calls == 1
    finally:
        watcher.stop()


def test_empty_baseline_then_first_monitor_produces_connected(make_watcher):
    fake = ScriptedBackend([])
    log = EventLog()
    watcher = make_watcher(
        log.recorder("general"),
        on_connect=log.recorder("on_connect"),
        backend=fake,
    )
    assert watcher.start() is watcher
    assert watcher.is_running is True
    assert fake.calls == 1
    assert fake.wait_for_calls(3)  # several empty polls happen
    time.sleep(0.05)
    assert len(log) == 0

    fake.set_state([raw_a()])
    assert log.wait_for(2)
    time.sleep(0.15)
    entries = log.snapshot()
    assert [label for label, _, _ in entries] == ["general", "on_connect"]
    assert entries[0][1] is entries[1][1]
    event = entries[1][1]
    assert event.kind is MonitorEventType.CONNECTED
    assert event.monitor == build_snapshot([raw_a()])[0]
    assert event.monitor.id == 1
    assert event.previous is None
    assert watcher.is_running is True


def test_context_manager_starts_and_stops(make_watcher):
    fake = ScriptedBackend([raw_a()])
    watcher = make_watcher(backend=fake)
    assert watcher.is_running is False
    with watcher as entered:
        assert entered is watcher
        assert watcher.is_running is True
        assert fake.calls == 1
        assert fake.wait_for_calls(2)
    assert watcher.is_running is False
    calls_after = fake.calls
    time.sleep(0.08)
    assert fake.calls == calls_after
    watcher.stop()  # extra stop after context exit is safe
    assert watcher.is_running is False


def test_context_manager_propagates_body_exception_and_stops(make_watcher):
    fake = ScriptedBackend([raw_a()])
    log = EventLog()
    watcher = make_watcher(log.recorder("general"), backend=fake)
    exc = ValueError("body failure")
    with pytest.raises(ValueError) as excinfo:
        with watcher as entered:
            assert entered is watcher
            assert watcher.is_running is True
            fake.set_state([raw_a(), raw_b()])
            assert log.wait_for(1)
            raise exc
    assert excinfo.value is exc
    assert watcher.is_running is False
    calls_after = fake.calls
    time.sleep(0.08)
    assert fake.calls == calls_after
    assert len(log) == 1


def test_context_manager_enter_baseline_failure_propagates(make_watcher):
    fake = ScriptedBackend([])
    fake.set_error(OSError("no baseline"))
    watcher = make_watcher(backend=fake)
    with pytest.raises(MonitorDetectionError):
        with watcher:
            pytest.fail("body must not run when start() fails")
    assert watcher.is_running is False


# ---------------------------------------------------------------------------
# watch() convenience factory
# ---------------------------------------------------------------------------
def test_watch_signature_has_no_backend_and_expected_defaults():
    params = inspect.signature(core.watch).parameters
    assert list(params) == [
        "callback",
        "on_connect",
        "on_disconnect",
        "on_resolution_change",
        "on_configuration_change",
        "interval",
    ]
    assert "backend" not in params
    assert params["callback"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert params["callback"].default is None
    for name in (
        "on_connect",
        "on_disconnect",
        "on_resolution_change",
        "on_configuration_change",
        "interval",
    ):
        assert params[name].kind is inspect.Parameter.KEYWORD_ONLY, name
    for name in (
        "on_connect",
        "on_disconnect",
        "on_resolution_change",
        "on_configuration_change",
    ):
        assert params[name].default is None, name
    assert params["interval"].default == 0.5
    with pytest.raises(TypeError):
        core.watch(backend=None)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        core.watch(None, None)  # type: ignore[misc]


def test_watch_invalid_arguments_raise_before_detection(monkeypatch):
    def forbidden_detect(*args, **kwargs):
        raise AssertionError("detection must not run for invalid arguments")

    monkeypatch.setattr(core, "detect_monitors", forbidden_detect)

    for bad_interval in (True, False, "1", None, b"1", [], object()):
        with pytest.raises(TypeError):
            monitorlib.watch(interval=bad_interval)
    for bad_interval in (0, 0.0, -0.1, math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError):
            monitorlib.watch(interval=bad_interval)
    for param in CALLBACK_PARAMS:
        with pytest.raises(TypeError):
            monitorlib.watch(**{param: "not callable"})
        with pytest.raises(TypeError):
            monitorlib.watch(**{param: 123})


def test_watch_propagates_baseline_failure(monkeypatch):
    error = MonitorDetectionError("no baseline available")

    def failing_detect(*args, **kwargs):
        raise error

    monkeypatch.setattr(core, "detect_monitors", failing_detect)
    with pytest.raises(MonitorDetectionError) as excinfo:
        monitorlib.watch(interval=0.02)
    assert excinfo.value is error


def test_watch_starts_automatically_and_wires_callbacks(monkeypatch):
    state = {"monitors": build_snapshot([raw_a()])}
    calls = []

    def fake_detect(*args, **kwargs):
        calls.append((args, dict(kwargs)))
        return list(state["monitors"])

    monkeypatch.setattr(core, "detect_monitors", fake_detect)
    log = EventLog()
    rec = log.recorder
    watcher = monitorlib.watch(
        rec("general"),
        on_connect=rec("on_connect"),
        on_disconnect=rec("on_disconnect"),
        on_resolution_change=rec("on_resolution_change"),
        on_configuration_change=rec("on_configuration_change"),
        interval=0.02,
    )
    try:
        assert isinstance(watcher, core.MonitorWatcher)
        assert watcher.is_running is True
        # Baseline was taken synchronously through the patched detector.
        assert len(calls) == 1
        assert calls[0][0] == ()
        assert calls[0][1].get("allow_empty") is True
        assert len(log) == 0

        state["monitors"] = build_snapshot([raw_a(), raw_b()])
        assert log.wait_for(2)
        time.sleep(0.12)
        entries = log.snapshot()
        assert [label for label, _, _ in entries] == ["general", "on_connect"]
        assert entries[0][1] is entries[1][1]
        event = entries[1][1]
        assert event.kind is MonitorEventType.CONNECTED
        assert event.monitor == build_snapshot([raw_a(), raw_b()])[1]

        state["monitors"] = build_snapshot([raw_b()])
        assert log.wait_for(4)
        time.sleep(0.12)
        entries = log.snapshot()
        assert [label for label, _, _ in entries] == [
            "general",
            "on_connect",
            "general",
            "on_disconnect",
        ]
        disconnect_event = entries[3][1]
        assert entries[2][1] is disconnect_event
        assert disconnect_event.kind is MonitorEventType.DISCONNECTED
        assert disconnect_event.monitor == build_snapshot([raw_a(), raw_b()])[0]
        assert disconnect_event.previous is None
        assert watcher.is_running is True
        assert len(calls) >= 3
    finally:
        watcher.stop(2.0)
    assert watcher.is_running is False


# ---------------------------------------------------------------------------
# Real Windows watcher lifecycle
# ---------------------------------------------------------------------------
@WINDOWS_ONLY
def test_real_watch_lifecycle_runs_and_stops():
    events: list[MonitorEvent] = []
    watcher = monitorlib.watch(lambda event: events.append(event), interval=0.05)
    try:
        assert isinstance(watcher, core.MonitorWatcher)
        assert watcher.is_running is True
        time.sleep(0.12)
        assert watcher.is_running is True
    finally:
        watcher.stop()
    assert watcher.is_running is False
    watcher.join(timeout=1.0)
    watcher.stop()  # repeated stop is safe
    assert watcher.is_running is False
    watcher.stop(timeout=None)
    assert watcher.is_running is False
    # The display configuration is stable during this short test.
    assert events == []


@WINDOWS_ONLY
def test_real_watch_context_manager_lifecycle():
    with monitorlib.watch(interval=0.05) as watcher:
        assert isinstance(watcher, core.MonitorWatcher)
        assert watcher.is_running is True
        time.sleep(0.06)
        assert watcher.is_running is True
    assert watcher.is_running is False


@WINDOWS_ONLY
def test_real_monitor_watcher_manual_start_stop_and_restart():
    watcher = core.MonitorWatcher(interval=0.05)
    assert watcher.is_running is False
    try:
        assert watcher.start() is watcher
        assert watcher.is_running is True
        time.sleep(0.12)
        assert watcher.is_running is True
        assert watcher.start() is watcher  # idempotent while running
        assert watcher.is_running is True
    finally:
        watcher.stop()
    assert watcher.is_running is False

    # Restart after stop takes a fresh baseline and runs again.
    assert watcher.start() is watcher
    try:
        assert watcher.is_running is True
        assert fake_sleep_until_running(watcher)
    finally:
        watcher.stop()
    assert watcher.is_running is False


def fake_sleep_until_running(watcher, timeout: float = 1.0) -> bool:
    """Let the real worker take at least one poll, then confirm it is running."""
    time.sleep(0.08)
    return watcher.is_running is True
