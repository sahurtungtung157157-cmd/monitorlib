"""Tests for models, snapshot building, detection dispatch and diffing.

Pure tests use small fake backends; the handful of integration tests at the
end of each section exercise the real Windows display APIs and are skipped
only on non-Windows platforms.
"""

from __future__ import annotations

import dataclasses
import sys
import time

import pytest

import monitorlib
from monitorlib import detection
from monitorlib.detection import (
    build_snapshot,
    detect_monitors,
    diff_monitors,
    get_backend,
)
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

VALID_RAW = dict(
    name="Dell U2415",
    width=1920,
    height=1080,
    x=0,
    y=0,
    primary=True,
    refresh_rate=60,
    device_name=r"\\.\DISPLAY1",
)


def raw(**overrides) -> RawMonitor:
    values = dict(VALID_RAW)
    values.update(overrides)
    return RawMonitor(**values)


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


def snapshot_key(monitors: list[Monitor]) -> list[tuple]:
    return [
        (
            m.id,
            m.name,
            m.width,
            m.height,
            m.x,
            m.y,
            m.primary,
            m.refresh_rate,
            m.device_name,
        )
        for m in monitors
    ]


# ---------------------------------------------------------------------------
# Public surface, version and exceptions
# ---------------------------------------------------------------------------
def test_top_level_exports_match_contract():
    assert set(monitorlib.__all__) == EXPECTED_EXPORTS
    assert len(monitorlib.__all__) == len(EXPECTED_EXPORTS)
    for name in EXPECTED_EXPORTS:
        assert hasattr(monitorlib, name), name


def test_top_level_export_kinds():
    classes = {
        "Monitor",
        "MonitorEvent",
        "MonitorEventType",
        "MonitorWatcher",
        "MonitorLibError",
        "MonitorDetectionError",
        "MonitorNotFoundError",
    }
    for name in EXPECTED_EXPORTS:
        value = getattr(monitorlib, name)
        if name in classes:
            assert isinstance(value, type), name
        else:
            assert callable(value), name
            assert not isinstance(value, type), name


def test_version():
    assert monitorlib.__version__ == "1.0.0"


def test_exception_hierarchy():
    assert issubclass(MonitorLibError, Exception)
    assert issubclass(MonitorDetectionError, MonitorLibError)
    assert issubclass(MonitorNotFoundError, MonitorLibError)
    assert not issubclass(MonitorDetectionError, MonitorNotFoundError)
    assert not issubclass(MonitorNotFoundError, MonitorDetectionError)
    assert not issubclass(MonitorLibError, (MonitorDetectionError, MonitorNotFoundError))
    assert isinstance(MonitorLibError("x"), Exception)


def test_monitor_not_found_error_attributes_and_messages():
    error = MonitorNotFoundError(7, "custom message")
    assert error.monitor_id == 7
    assert str(error) == "custom message"

    error = MonitorNotFoundError(5)
    assert error.monitor_id == 5
    assert "5" in str(error)

    error = MonitorNotFoundError()
    assert error.monitor_id is None
    assert str(error)

    assert isinstance(MonitorNotFoundError(1), MonitorLibError)


# ---------------------------------------------------------------------------
# Monitor model
# ---------------------------------------------------------------------------
def test_monitor_properties_and_defaults():
    monitor = Monitor(
        id=3,
        name="Dell U2415",
        width=1920,
        height=1080,
        x=-1920,
        y=-200,
        primary=False,
        refresh_rate=60,
        device_name=r"\\.\DISPLAY2",
    )
    assert monitor.resolution == (1920, 1080)
    assert monitor.position == (-1920, -200)
    assert monitor.bounds == (-1920, -200, 1920, 1080)

    minimal = Monitor(
        id=1, name="Generic", width=800, height=600, x=0, y=0, primary=True
    )
    assert minimal.refresh_rate is None
    assert minimal.device_name == ""
    assert minimal.resolution == (800, 600)
    assert minimal.position == (0, 0)
    assert minimal.bounds == (0, 0, 800, 600)


def test_monitor_is_dataclass_with_defaults():
    assert dataclasses.is_dataclass(Monitor)
    field_names = [f.name for f in dataclasses.fields(Monitor)]
    assert field_names == [
        "id",
        "name",
        "width",
        "height",
        "x",
        "y",
        "primary",
        "refresh_rate",
        "device_name",
    ]


@pytest.mark.parametrize(
    "overrides",
    [
        {"id": 0},
        {"id": -1},
        {"id": True},
        {"id": 1.0},
        {"id": "1"},
        {"id": None},
        {"width": 0},
        {"width": -1},
        {"width": True},
        {"width": 1920.0},
        {"width": "1920"},
        {"width": None},
        {"height": 0},
        {"height": -1},
        {"height": False},
        {"height": 1080.0},
        {"height": "1080"},
        {"height": None},
        {"name": ""},
        {"name": "   "},
        {"name": "\t\n"},
        {"name": None},
        {"name": 123},
    ],
    ids=lambda o: next(iter(o.items())).__repr__(),
)
def test_monitor_validation_errors(overrides):
    with pytest.raises(ValueError):
        make_monitor(**overrides)


def test_monitor_equality_and_hash():
    a = make_monitor()
    b = make_monitor()
    assert a == b
    assert hash(a) == hash(b)
    assert len({a, b}) == 1

    assert a != make_monitor(device_name=r"\\.\DISPLAY9")
    assert a != make_monitor(refresh_rate=None)
    assert a != make_monitor(id=2)
    assert a != make_monitor(width=2560)
    assert len({a, make_monitor(id=2), make_monitor(device_name="")}) == 3
    assert {a: "value"}[b] == "value"


def test_monitor_is_frozen():
    monitor = make_monitor()
    with pytest.raises(dataclasses.FrozenInstanceError):
        monitor.id = 2  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        monitor.name = "Other"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        monitor.refresh_rate = None  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        del monitor.width  # type: ignore[misc]
    assert monitor == make_monitor()


def test_monitor_repr_exact():
    monitor = make_monitor(device_name=r"\\.\DISPLAY7")
    assert repr(monitor) == (
        "Monitor(id=1, name='Dell U2415', width=1920, height=1080, "
        "x=0, y=0, primary=True, refresh_rate=60)"
    )
    assert "device_name" not in repr(monitor)
    assert "DISPLAY7" not in repr(monitor)


def test_monitor_repr_without_refresh_rate():
    monitor = make_monitor(refresh_rate=None)
    assert repr(monitor) == (
        "Monitor(id=1, name='Dell U2415', width=1920, height=1080, "
        "x=0, y=0, primary=True, refresh_rate=None)"
    )


def test_monitor_str_exact():
    assert str(make_monitor()) == (
        "#1 Dell U2415 - 1920x1080 @ 60 Hz at (0, 0) [primary]"
    )

    secondary = make_monitor(
        id=2,
        name="Dell P2419H",
        x=1920,
        y=0,
        primary=False,
        refresh_rate=60,
        device_name=r"\\.\DISPLAY2",
    )
    assert str(secondary) == "#2 Dell P2419H - 1920x1080 @ 60 Hz at (1920, 0)"

    no_rate_primary = make_monitor(refresh_rate=None)
    assert str(no_rate_primary) == "#1 Dell U2415 - 1920x1080 at (0, 0) [primary]"

    no_rate_secondary = make_monitor(
        id=3,
        name="Generic PnP Monitor",
        width=1280,
        height=720,
        x=-1920,
        y=-200,
        primary=False,
        refresh_rate=None,
    )
    assert str(no_rate_secondary) == (
        "#3 Generic PnP Monitor - 1280x720 at (-1920, -200)"
    )


# ---------------------------------------------------------------------------
# MonitorEventType / MonitorEvent
# ---------------------------------------------------------------------------
def test_event_type_values():
    assert MonitorEventType.CONNECTED.value == "connected"
    assert MonitorEventType.DISCONNECTED.value == "disconnected"
    assert MonitorEventType.RESOLUTION_CHANGED.value == "resolution_changed"
    assert MonitorEventType.CONFIGURATION_CHANGED.value == "configuration_changed"
    assert [member.name for member in MonitorEventType] == [
        "CONNECTED",
        "DISCONNECTED",
        "RESOLUTION_CHANGED",
        "CONFIGURATION_CHANGED",
    ]
    assert len({member.value for member in MonitorEventType}) == 4
    assert isinstance(MonitorEventType.CONNECTED, str)
    assert MonitorEventType.CONNECTED == "connected"
    assert MonitorEventType.CONNECTED is not MonitorEventType.DISCONNECTED


@pytest.mark.parametrize(
    ("kind", "expected_flag"),
    [
        (MonitorEventType.CONNECTED, "is_connection"),
        (MonitorEventType.DISCONNECTED, "is_disconnection"),
        (MonitorEventType.RESOLUTION_CHANGED, "is_resolution_change"),
        (MonitorEventType.CONFIGURATION_CHANGED, "is_configuration_change"),
    ],
)
def test_event_properties_per_kind(kind, expected_flag):
    monitor = make_monitor()
    previous = make_monitor(width=1280) if "CHANGED" in kind.name else None
    event = MonitorEvent(
        kind=kind, monitor=monitor, previous=previous, timestamp=12.5
    )
    assert event.kind is kind
    assert event.monitor == monitor
    assert event.previous == previous
    assert event.timestamp == 12.5

    flags = {
        "is_connection": event.is_connection,
        "is_disconnection": event.is_disconnection,
        "is_resolution_change": event.is_resolution_change,
        "is_configuration_change": event.is_configuration_change,
    }
    for flag_name, value in flags.items():
        assert value is (flag_name == expected_flag), flag_name
        assert isinstance(value, bool)


def test_event_defaults_and_timestamp():
    monitor = make_monitor()
    before = time.time()
    event = MonitorEvent(kind=MonitorEventType.CONNECTED, monitor=monitor)
    after = time.time()
    assert event.previous is None
    assert isinstance(event.timestamp, float)
    assert before <= event.timestamp <= after


def test_event_is_frozen():
    event = MonitorEvent(kind=MonitorEventType.CONNECTED, monitor=make_monitor())
    with pytest.raises(dataclasses.FrozenInstanceError):
        event.kind = MonitorEventType.DISCONNECTED  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        event.monitor = make_monitor(id=2)  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        event.timestamp = 0.0  # type: ignore[misc]


# ---------------------------------------------------------------------------
# build_snapshot
# ---------------------------------------------------------------------------
def test_build_snapshot_empty_returns_empty_list():
    assert build_snapshot([]) == []
    assert build_snapshot(()) == []
    assert build_snapshot(raw() for _ in range(0)) == []


def test_build_snapshot_assigns_one_based_ids_and_preserves_fields():
    raws = [
        raw(name="Left", device_name=r"\\.\DISPLAY1", x=-1920, y=0, primary=False, refresh_rate=144),
        raw(name="Primary", device_name=r"\\.\DISPLAY2", x=0, y=0, primary=True, refresh_rate=75),
        raw(name="Above", device_name=r"\\.\DISPLAY3", x=0, y=-1080, primary=False, refresh_rate=None, width=1280, height=1024),
    ]
    snapshot = build_snapshot(raws)
    assert all(isinstance(m, Monitor) for m in snapshot)
    assert [m.id for m in snapshot] == [1, 2, 3]
    assert [(m.name, m.device_name) for m in snapshot] == [
        ("Primary", r"\\.\DISPLAY2"),
        ("Left", r"\\.\DISPLAY1"),
        ("Above", r"\\.\DISPLAY3"),
    ]
    assert snapshot[0].refresh_rate == 75
    assert snapshot[1].refresh_rate == 144
    assert snapshot[2].refresh_rate is None
    assert snapshot[2].width == 1280
    assert snapshot[2].height == 1024
    assert snapshot[2].x == 0
    assert snapshot[2].y == -1080
    assert snapshot[1].primary is False
    assert snapshot[0].primary is True


def test_build_snapshot_does_not_mutate_input():
    raws = [
        raw(name="Left", device_name=r"\\.\DISPLAY1", x=-1920, y=0, primary=False),
        raw(name="Primary", device_name=r"\\.\DISPLAY2", x=0, y=0, primary=True),
    ]
    original = list(raws)
    build_snapshot(raws)
    assert raws == original
    assert all(isinstance(r, RawMonitor) for r in raws)


def test_build_snapshot_primary_comes_first():
    raws = [
        raw(name="A", device_name=r"\\.\DISPLAY1", x=-1920, y=0, primary=False),
        raw(name="B", device_name=r"\\.\DISPLAY2", x=0, y=0, primary=False),
        raw(name="Zeta Primary", device_name=r"\\.\DISPLAY9", x=5000, y=5000, primary=True),
        raw(name="C", device_name=r"\\.\DISPLAY3", x=-3840, y=-100, primary=False),
    ]
    snapshot = build_snapshot(raws)
    assert snapshot[0].primary is True
    assert snapshot[0].device_name == r"\\.\DISPLAY9"
    assert snapshot[0].id == 1
    assert [m.device_name for m in snapshot] == [
        r"\\.\DISPLAY9",
        r"\\.\DISPLAY3",
        r"\\.\DISPLAY1",
        r"\\.\DISPLAY2",
    ]
    assert [m.id for m in snapshot] == [1, 2, 3, 4]


def test_build_snapshot_sorts_by_x_then_y():
    raws = [
        raw(name="M4", device_name=r"\\.\DISPLAY4", x=100, y=0, primary=False),
        raw(name="M3", device_name=r"\\.\DISPLAY3", x=0, y=50, primary=False),
        raw(name="M5", device_name=r"\\.\DISPLAY5", x=100, y=-10, primary=False),
        raw(name="M1", device_name=r"\\.\DISPLAY6", x=-1920, y=0, primary=False),
        raw(name="M2", device_name=r"\\.\DISPLAY7", x=0, y=0, primary=False),
    ]
    snapshot = build_snapshot(raws)
    assert [m.name for m in snapshot] == ["M1", "M2", "M3", "M5", "M4"]
    assert [m.id for m in snapshot] == [1, 2, 3, 4, 5]


def test_build_snapshot_sorts_by_name_casefold_then_device_name():
    raws = [
        raw(name="Zeta", device_name=r"\\.\DISPLAY3", primary=False),
        raw(name="alpha", device_name=r"\\.\DISPLAY4", primary=False),
        raw(name="Alpha", device_name=r"\\.\DISPLAY2", primary=False),
        raw(name="alpha", device_name=r"\\.\DISPLAY1", primary=False),
    ]
    snapshot = build_snapshot(raws)
    # Case-insensitive: "alpha" sorts before "Zeta" (plain ASCII would not).
    # Ties on casefolded name are broken by casefolded device_name.
    assert [(m.name, m.device_name) for m in snapshot] == [
        ("alpha", r"\\.\DISPLAY1"),
        ("Alpha", r"\\.\DISPLAY2"),
        ("alpha", r"\\.\DISPLAY4"),
        ("Zeta", r"\\.\DISPLAY3"),
    ]
    assert [m.id for m in snapshot] == [1, 2, 3, 4]


def test_build_snapshot_strips_whitespace_from_name():
    snapshot = build_snapshot(
        [raw(name="  Dell U2415 \t\n", device_name=r"\\.\DISPLAY4")]
    )
    assert snapshot[0].name == "Dell U2415"
    assert snapshot[0].device_name == r"\\.\DISPLAY4"


def test_build_snapshot_blank_name_falls_back_to_device_name():
    raws = [
        raw(name="", device_name=r"\\.\DISPLAY2"),
        raw(name="   \t", device_name=r"\\.\DISPLAY3"),
    ]
    snapshot = build_snapshot(raws)
    by_device = {m.device_name: m for m in snapshot}
    assert by_device[r"\\.\DISPLAY2"].name == r"\\.\DISPLAY2"
    assert by_device[r"\\.\DISPLAY3"].name == r"\\.\DISPLAY3"
    assert sorted(m.id for m in snapshot) == [1, 2]


def test_build_snapshot_accepts_generator():
    raws = (
        raw(name=f"M{i}", device_name=rf"\\.\DISPLAY{i}", x=i * 100, primary=False)
        for i in (2, 1)
    )
    snapshot = build_snapshot(raws)
    assert [m.name for m in snapshot] == ["M1", "M2"]
    assert [m.id for m in snapshot] == [1, 2]


@pytest.mark.parametrize(
    "value",
    [
        object(),
        None,
        42,
        "not a monitor",
        {"name": "Dell"},
        ("Dell", 1920, 1080, 0, 0, True, 60, "dev"),
    ],
    ids=["object", "none", "int", "str", "dict", "tuple"],
)
def test_build_snapshot_rejects_non_raw_monitor(value):
    with pytest.raises(MonitorDetectionError):
        build_snapshot([value])


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("width", 0),
        ("width", -1),
        ("width", True),
        ("width", False),
        ("width", 1920.0),
        ("width", "1920"),
        ("width", None),
        ("height", 0),
        ("height", -1),
        ("height", True),
        ("height", False),
        ("height", 1080.0),
        ("height", "1080"),
        ("height", None),
        ("x", True),
        ("x", False),
        ("x", 1.5),
        ("x", "0"),
        ("x", None),
        ("y", True),
        ("y", False),
        ("y", -0.5),
        ("y", "0"),
        ("y", None),
        ("primary", 1),
        ("primary", 0),
        ("primary", "true"),
        ("primary", None),
        ("refresh_rate", 0),
        ("refresh_rate", -60),
        ("refresh_rate", True),
        ("refresh_rate", False),
        ("refresh_rate", 59.94),
        ("refresh_rate", 60.0),
        ("refresh_rate", "60"),
    ],
    ids=lambda v: repr(v),
)
def test_build_snapshot_rejects_invalid_record(field, value):
    bad = raw(**{field: value})
    with pytest.raises(MonitorDetectionError) as excinfo:
        build_snapshot([bad])
    message = str(excinfo.value)
    assert field in message
    assert "index 0" in message


@pytest.mark.parametrize(
    ("name", "device_name"),
    [
        ("", ""),
        ("   ", ""),
        ("\t\n", ""),
        ("", "   "),
        ("   ", "\t"),
        (None, ""),
        (None, None),
        (123, ""),
        ("", 456),
    ],
    ids=["empty", "spaces", "whitespace", "blank-device", "blank-both", "none-name", "none-both", "int-name", "int-device"],
)
def test_build_snapshot_rejects_missing_name_and_device_name(name, device_name):
    bad = raw(name=name, device_name=device_name)
    with pytest.raises(MonitorDetectionError):
        build_snapshot([bad])


def test_build_snapshot_rejects_non_iterable():
    with pytest.raises(MonitorDetectionError):
        build_snapshot(42)  # type: ignore[arg-type]


def test_build_snapshot_invalid_record_prevents_partial_snapshot():
    raws = [
        raw(name="Valid", device_name=r"\\.\DISPLAY1"),
        raw(name="Broken", width=0, device_name=r"\\.\DISPLAY2"),
    ]
    original = list(raws)
    with pytest.raises(MonitorDetectionError) as excinfo:
        build_snapshot(raws)
    assert "index 1" in str(excinfo.value)
    assert raws == original


# ---------------------------------------------------------------------------
# detect_monitors with fake backends
# ---------------------------------------------------------------------------
class FakeBackend:
    """Minimal MonitorBackend test double."""

    def __init__(self, result=None, error: BaseException | None = None):
        self.result = [] if result is None else result
        self.error = error
        self.calls = 0

    def list_monitors(self):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.result


def test_detect_monitors_success_with_fake_backend():
    backend = FakeBackend(
        [
            raw(name="Second", device_name=r"\\.\DISPLAY2", x=1920, primary=False),
            raw(name="Primary", device_name=r"\\.\DISPLAY1", x=0, primary=True),
        ]
    )
    assert callable(backend.list_monitors)
    snapshot = detect_monitors(backend=backend)
    assert backend.calls == 1
    assert [m.id for m in snapshot] == [1, 2]
    assert [m.name for m in snapshot] == ["Primary", "Second"]
    # Returned list is a fresh snapshot, not the backend's list.
    assert snapshot is not backend.result


def test_detect_monitors_empty_raises_unless_allow_empty():
    backend = FakeBackend([])
    with pytest.raises(MonitorDetectionError):
        detect_monitors(backend=backend)
    assert backend.calls == 1

    assert detect_monitors(backend=backend, allow_empty=True) == []
    assert backend.calls == 2

    backend_tuple = FakeBackend(())
    with pytest.raises(MonitorDetectionError):
        detect_monitors(backend=backend_tuple)
    assert detect_monitors(backend=backend_tuple, allow_empty=True) == []


def test_detect_monitors_allow_empty_is_keyword_only():
    backend = FakeBackend([])
    with pytest.raises(TypeError):
        detect_monitors(backend, True)  # type: ignore[misc]
    assert backend.calls == 0


def test_detect_monitors_wraps_oserror_with_cause():
    cause = OSError("EnumDisplayMonitors failed")
    backend = FakeBackend(error=cause)
    with pytest.raises(MonitorDetectionError) as excinfo:
        detect_monitors(backend=backend)
    error = excinfo.value
    assert isinstance(error, MonitorLibError)
    assert not isinstance(error, OSError)
    assert error.__cause__ is cause
    message = str(error)
    assert "EnumDisplayMonitors failed" in message
    assert "monitor" in message.lower()
    assert backend.calls == 1


def test_detect_monitors_wraps_permission_error_with_cause():
    cause = PermissionError("access denied to display settings")
    backend = FakeBackend(error=cause)
    with pytest.raises(MonitorDetectionError) as excinfo:
        detect_monitors(backend=backend)
    error = excinfo.value
    assert error.__cause__ is cause
    assert isinstance(error.__cause__, PermissionError)
    assert "access denied to display settings" in str(error)
    assert "monitor" in str(error).lower()


def test_detect_monitors_wraps_oserror_subclass_with_cause():
    cause = FileNotFoundError("display device vanished")
    backend = FakeBackend(error=cause)
    with pytest.raises(MonitorDetectionError) as excinfo:
        detect_monitors(backend=backend)
    assert excinfo.value.__cause__ is cause


def test_detect_monitors_unexpected_runtime_error_propagates_unchanged():
    cause = RuntimeError("unexpected backend bug")
    backend = FakeBackend(error=cause)
    with pytest.raises(RuntimeError) as excinfo:
        detect_monitors(backend=backend)
    assert excinfo.value is cause
    assert not isinstance(excinfo.value, MonitorLibError)
    assert backend.calls == 1


def test_detect_monitors_unexpected_value_error_propagates_unchanged():
    cause = ValueError("unexpected value bug")
    backend = FakeBackend(error=cause)
    with pytest.raises(ValueError) as excinfo:
        detect_monitors(backend=backend)
    assert excinfo.value is cause


def test_detect_monitors_backend_detection_error_propagates_as_is():
    cause = MonitorDetectionError("backend failed on its own terms")
    backend = FakeBackend(error=cause)
    with pytest.raises(MonitorDetectionError) as excinfo:
        detect_monitors(backend=backend)
    assert excinfo.value is cause
    assert excinfo.value.__cause__ is None
    assert not isinstance(excinfo.value, OSError)


def test_detect_monitors_invalid_raw_data_raises_detection_error():
    backend = FakeBackend([raw(name="Bad", width=0, device_name=r"\\.\DISPLAY1")])
    with pytest.raises(MonitorDetectionError):
        detect_monitors(backend=backend)
    assert backend.calls == 1


def test_detect_monitors_non_raw_items_raise_detection_error():
    backend = FakeBackend([{"name": "NotRaw"}])
    with pytest.raises(MonitorDetectionError):
        detect_monitors(backend=backend)


def test_detect_monitors_non_iterable_backend_result_raises_detection_error():
    backend = FakeBackend(42)
    with pytest.raises(MonitorDetectionError):
        detect_monitors(backend=backend)


def test_detect_monitors_invalid_data_raises_even_with_allow_empty():
    backend = FakeBackend([raw(name="Bad", height=-1, device_name=r"\\.\DISPLAY1")])
    with pytest.raises(MonitorDetectionError):
        detect_monitors(backend=backend, allow_empty=True)


def test_detect_monitors_uses_get_backend_when_backend_is_none(monkeypatch):
    backend = FakeBackend([raw()])
    called = []

    def fake_get_backend():
        called.append(True)
        return backend

    monkeypatch.setattr(detection, "get_backend", fake_get_backend)
    snapshot = detect_monitors()
    assert called == [True]
    assert backend.calls == 1
    assert [m.name for m in snapshot] == ["Dell U2415"]


def test_detect_monitors_propagates_get_backend_error(monkeypatch):
    def failing_get_backend():
        raise MonitorDetectionError("no backend for this platform")

    monkeypatch.setattr(detection, "get_backend", failing_get_backend)
    with pytest.raises(MonitorDetectionError):
        detect_monitors()


def test_detect_monitors_with_explicit_backend_skips_get_backend(monkeypatch):
    def forbidden_get_backend():
        raise AssertionError("get_backend must not be called with a backend")

    monkeypatch.setattr(detection, "get_backend", forbidden_get_backend)
    backend = FakeBackend([raw()])
    assert detect_monitors(backend=backend)[0].name == "Dell U2415"


# ---------------------------------------------------------------------------
# get_backend
# ---------------------------------------------------------------------------
@WINDOWS_ONLY
def test_real_get_backend_returns_working_windows_backend():
    from monitorlib.windows import WindowsBackend

    backend = get_backend()
    assert isinstance(backend, WindowsBackend)
    raws = backend.list_monitors()
    assert isinstance(raws, list) and len(raws) >= 1
    assert all(isinstance(r, RawMonitor) for r in raws)
    snapshot = build_snapshot(raws)
    assert len(snapshot) == len(raws)
    assert [m.id for m in snapshot] == list(range(1, len(snapshot) + 1))
    assert sum(1 for m in snapshot if m.primary) == 1
    assert all(m.device_name for m in snapshot)


@pytest.mark.parametrize("platform", ["linux", "darwin", "freebsd13", "cygwin"])
def test_get_backend_non_windows_raises(monkeypatch, platform):
    monkeypatch.setattr(detection.sys, "platform", platform)
    with pytest.raises(MonitorDetectionError) as excinfo:
        get_backend()
    assert platform in str(excinfo.value)
    assert not isinstance(excinfo.value, OSError)


def test_detect_monitors_default_backend_non_windows_raises(monkeypatch):
    monkeypatch.setattr(detection.sys, "platform", "linux")
    with pytest.raises(MonitorDetectionError):
        detect_monitors()


# ---------------------------------------------------------------------------
# Real Windows detection integration
# ---------------------------------------------------------------------------
@WINDOWS_ONLY
def test_real_detect_monitors_invariants():
    monitors = detect_monitors()
    assert isinstance(monitors, list)
    assert len(monitors) >= 1
    assert all(isinstance(m, Monitor) for m in monitors)
    assert [m.id for m in monitors] == list(range(1, len(monitors) + 1))

    for monitor in monitors:
        assert isinstance(monitor.width, int) and not isinstance(monitor.width, bool)
        assert monitor.width > 0
        assert isinstance(monitor.height, int) and not isinstance(monitor.height, bool)
        assert monitor.height > 0
        assert isinstance(monitor.x, int) and not isinstance(monitor.x, bool)
        assert isinstance(monitor.y, int) and not isinstance(monitor.y, bool)
        assert isinstance(monitor.primary, bool)
        assert isinstance(monitor.name, str) and monitor.name
        assert monitor.name == monitor.name.strip()
        assert isinstance(monitor.device_name, str) and monitor.device_name
        assert monitor.refresh_rate is None or (
            isinstance(monitor.refresh_rate, int)
            and not isinstance(monitor.refresh_rate, bool)
            and monitor.refresh_rate > 1
        )

    primaries = [m for m in monitors if m.primary]
    assert len(primaries) == 1
    assert monitors[0].primary is True
    assert monitors[0] == primaries[0]

    def sort_key(m: Monitor):
        return (not m.primary, m.x, m.y, m.name.casefold(), m.device_name.casefold())

    keys = [sort_key(m) for m in monitors]
    assert keys == sorted(keys)


@WINDOWS_ONLY
def test_real_detect_monitors_repeated_calls_consistent():
    keys = [snapshot_key(detect_monitors()) for _ in range(3)]
    if len({tuple(k) for k in keys}) == 1:
        return
    # Tolerate a live display configuration change mid-test: detection must
    # settle quickly on a stable snapshot.
    keys = [snapshot_key(detect_monitors()) for _ in range(4)]
    assert any(tuple(keys[i]) == tuple(keys[i + 1]) for i in range(len(keys) - 1))


@WINDOWS_ONLY
def test_real_detection_does_not_import_gui_toolkits():
    gui_modules = (
        "tkinter",
        "_tkinter",
        "PyQt5",
        "PyQt6",
        "PySide2",
        "PySide6",
        "wx",
        "pyautogui",
    )
    before = {name for name in gui_modules if name in sys.modules}
    assert detect_monitors()
    assert monitorlib.get_monitors()
    imported = {
        name for name in gui_modules if name in sys.modules and name not in before
    }
    assert imported == set()


# ---------------------------------------------------------------------------
# diff_monitors
# ---------------------------------------------------------------------------
def test_diff_identical_snapshots_produce_no_events():
    monitors = [
        make_monitor(id=1, name="Primary", device_name=r"\\.\DISPLAY1", primary=True),
        make_monitor(
            id=2,
            name="Secondary",
            device_name=r"\\.\DISPLAY2",
            x=1920,
            primary=False,
            refresh_rate=144,
        ),
    ]
    assert diff_monitors(monitors, list(monitors)) == []
    assert diff_monitors(monitors, list(monitors), timestamp=99.5) == []
    assert diff_monitors([], []) == []


def test_diff_timestamp_shared_and_custom_timestamp_used_verbatim():
    old = make_monitor()
    new = dataclasses.replace(old, width=2560, height=1440, x=10)
    events = diff_monitors([old], [new], timestamp=1234.5)
    assert [e.kind for e in events] == [
        MonitorEventType.RESOLUTION_CHANGED,
        MonitorEventType.CONFIGURATION_CHANGED,
    ]
    assert all(e.timestamp == 1234.5 for e in events)

    # Zero is a valid explicit timestamp and must not be replaced by time.time().
    events = diff_monitors([old], [new], timestamp=0.0)
    assert all(e.timestamp == 0.0 for e in events)

    # Without an explicit timestamp, every event of the call shares one value.
    before = time.time()
    events = diff_monitors([old], [new])
    after = time.time()
    assert len(events) == 2
    assert events[0].timestamp == events[1].timestamp
    assert before <= events[0].timestamp <= after


def test_diff_connect_event_payload():
    a = make_monitor(id=1, name="A", device_name=r"\\.\DISPLAY1", x=0, primary=True)
    b = make_monitor(
        id=2, name="B", device_name=r"\\.\DISPLAY2", x=1920, primary=False
    )
    events = diff_monitors([a], [a, b], timestamp=10.0)
    assert len(events) == 1
    event = events[0]
    assert event.kind is MonitorEventType.CONNECTED
    assert event.monitor == b
    assert event.previous is None
    assert event.timestamp == 10.0
    assert event.is_connection is True
    assert event.is_disconnection is False
    assert event.is_resolution_change is False
    assert event.is_configuration_change is False


def test_diff_disconnect_event_payload_uses_old_monitor():
    a = make_monitor(id=1, name="A", device_name=r"\\.\DISPLAY1", x=0, primary=True)
    b_old = make_monitor(
        id=2,
        name="B",
        device_name=r"\\.\DISPLAY2",
        x=1920,
        primary=False,
        refresh_rate=144,
    )
    events = diff_monitors([a, b_old], [a], timestamp=20.0)
    assert len(events) == 1
    event = events[0]
    assert event.kind is MonitorEventType.DISCONNECTED
    assert event.monitor == b_old
    assert event.monitor.id == 2
    assert event.monitor.refresh_rate == 144
    assert event.previous is None
    assert event.timestamp == 20.0
    assert event.is_disconnection is True
    assert event.is_connection is False
    assert event.is_resolution_change is False
    assert event.is_configuration_change is False


@pytest.mark.parametrize(
    ("new_width", "new_height"),
    [(2560, 1080), (1920, 1200), (2560, 1440)],
    ids=["width-only", "height-only", "both"],
)
def test_diff_resolution_change_only(new_width, new_height):
    old = make_monitor()
    new = dataclasses.replace(old, width=new_width, height=new_height)
    events = diff_monitors([old], [new], timestamp=1.0)
    assert [e.kind for e in events] == [MonitorEventType.RESOLUTION_CHANGED]
    event = events[0]
    assert event.monitor == new
    assert event.previous == old
    assert event.monitor.width == new_width
    assert event.monitor.height == new_height
    assert event.previous.width == 1920
    assert event.previous.height == 1080
    assert event.is_resolution_change is True
    assert event.is_configuration_change is False


@pytest.mark.parametrize(
    ("base_overrides", "changes"),
    [
        ({}, {"name": "Renamed Display"}),
        ({}, {"x": 123}),
        ({}, {"y": -456}),
        ({}, {"primary": False}),
        ({}, {"refresh_rate": 144}),
        ({}, {"refresh_rate": None}),
        ({"refresh_rate": None}, {"refresh_rate": 60}),
    ],
    ids=[
        "name",
        "x",
        "y",
        "primary",
        "refresh_60_to_144",
        "refresh_60_to_none",
        "refresh_none_to_60",
    ],
)
def test_diff_each_configuration_field_only(base_overrides, changes):
    old = make_monitor(**base_overrides)
    new = dataclasses.replace(old, **changes)
    events = diff_monitors([old], [new], timestamp=2.0)
    assert [e.kind for e in events] == [MonitorEventType.CONFIGURATION_CHANGED]
    event = events[0]
    assert event.monitor == new
    assert event.previous == old
    assert event.is_configuration_change is True
    assert event.is_resolution_change is False
    for field, value in changes.items():
        assert getattr(event.monitor, field) == value
        assert getattr(event.previous, field) == getattr(old, field)


def test_diff_resolution_and_configuration_emit_two_events_in_order():
    old = make_monitor(refresh_rate=60)
    new = dataclasses.replace(
        old, width=3840, height=2160, x=100, y=50, refresh_rate=144
    )
    events = diff_monitors([old], [new], timestamp=7.0)
    assert [e.kind for e in events] == [
        MonitorEventType.RESOLUTION_CHANGED,
        MonitorEventType.CONFIGURATION_CHANGED,
    ]
    for event in events:
        assert event.monitor == new
        assert event.previous == old
        assert event.timestamp == 7.0


def test_diff_combined_changes_follow_deterministic_order():
    # Previous snapshot order: a, b, c, old_d, old_f
    # Devices are deliberately not in list order or sorted order.
    a_old = make_monitor(id=1, name="A", device_name=r"\\.\DISPLAY1", x=0, y=0, primary=True)
    b_old = make_monitor(
        id=2, name="B", device_name=r"\\.\DISPLAY2", x=1920, y=0, primary=False
    )
    c_old = make_monitor(
        id=3, name="C", device_name=r"\\.\DISPLAY3", x=-1920, y=0, primary=False
    )
    d_old = make_monitor(
        id=4, name="OldD", device_name=r"\\.\DISPLAY8", x=3840, y=0, primary=False
    )
    f_old = make_monitor(
        id=5,
        name="OldF",
        device_name=r"\\.\DISPLAY0",
        x=5760,
        y=0,
        primary=False,
        width=800,
        height=600,
    )
    previous = [a_old, b_old, c_old, d_old, f_old]

    # Current snapshot order: new_g, c, a', new_e, b'
    g_new = make_monitor(
        id=1, name="NewG", device_name=r"\\.\DISPLAY7", x=0, y=1080, primary=False
    )
    c_new = dataclasses.replace(c_old, id=2)
    a_new = dataclasses.replace(
        a_old, id=3, width=2560, height=1440, x=50, refresh_rate=144
    )
    e_new = make_monitor(
        id=4, name="NewE", device_name=r"\\.\DISPLAY6", x=-1280, y=0, primary=False
    )
    b_new = dataclasses.replace(b_old, id=5, refresh_rate=144)
    current = [g_new, c_new, a_new, e_new, b_new]

    events = diff_monitors(previous, current, timestamp=42.0)
    assert [e.kind for e in events] == [
        MonitorEventType.CONNECTED,
        MonitorEventType.CONNECTED,
        MonitorEventType.DISCONNECTED,
        MonitorEventType.DISCONNECTED,
        MonitorEventType.RESOLUTION_CHANGED,
        MonitorEventType.CONFIGURATION_CHANGED,
        MonitorEventType.CONFIGURATION_CHANGED,
    ]
    assert events[0].monitor == g_new and events[0].previous is None
    assert events[1].monitor == e_new and events[1].previous is None
    assert events[2].monitor == d_old and events[2].previous is None
    assert events[3].monitor == f_old and events[3].previous is None
    assert events[4].monitor == a_new and events[4].previous == a_old
    assert events[5].monitor == a_new and events[5].previous == a_old
    assert events[6].monitor == b_new and events[6].previous == b_old
    assert all(e.timestamp == 42.0 for e in events)


def test_diff_matches_by_device_name_despite_id_renumbering():
    x_old = make_monitor(
        id=1,
        name="X",
        device_name=r"\\.\DISPLAY2",
        x=0,
        y=0,
        primary=True,
        refresh_rate=60,
    )
    y_old = make_monitor(
        id=2,
        name="Y",
        device_name=r"\\.\DISPLAY1",
        x=-1920,
        y=0,
        primary=False,
        refresh_rate=60,
    )
    # Y becomes primary and gets renumbered to ID 1; IDs alone must not cause
    # connect/disconnect events.
    y_new = make_monitor(
        id=1,
        name="Y",
        device_name=r"\\.\DISPLAY1",
        x=0,
        y=0,
        primary=True,
        refresh_rate=60,
    )
    x_new = make_monitor(
        id=2,
        name="X",
        device_name=r"\\.\DISPLAY2",
        x=-1920,
        y=0,
        primary=False,
        refresh_rate=60,
    )
    events = diff_monitors([x_old, y_old], [y_new, x_new], timestamp=3.0)
    assert [e.kind for e in events] == [
        MonitorEventType.CONFIGURATION_CHANGED,
        MonitorEventType.CONFIGURATION_CHANGED,
    ]
    # Common monitors are reported in current order: Y (device DISPLAY1) then X.
    assert events[0].monitor == y_new
    assert events[0].previous == y_old
    assert events[0].monitor.device_name == events[0].previous.device_name
    assert events[1].monitor == x_new
    assert events[1].previous == x_old
    assert events[1].monitor.device_name == events[1].previous.device_name
    assert not any(
        e.kind in (MonitorEventType.CONNECTED, MonitorEventType.DISCONNECTED)
        for e in events
    )


def test_diff_equivalent_snapshots_with_renumbered_ids_produce_no_events():
    previous = [
        make_monitor(id=1, name="Alpha", device_name=r"\\.\DISPLAY1", primary=True, x=0, y=0),
        make_monitor(
            id=2,
            name="Beta",
            device_name=r"\\.\DISPLAY2",
            primary=False,
            x=1920,
            y=0,
            refresh_rate=144,
        ),
        make_monitor(
            id=3,
            name="Gamma",
            device_name=r"\\.\DISPLAY3",
            primary=False,
            x=-1280,
            y=0,
            width=1280,
            height=1024,
            refresh_rate=None,
        ),
    ]
    current = [
        make_monitor(
            id=1,
            name="Gamma",
            device_name=r"\\.\DISPLAY3",
            primary=False,
            x=-1280,
            y=0,
            width=1280,
            height=1024,
            refresh_rate=None,
        ),
        make_monitor(id=2, name="Alpha", device_name=r"\\.\DISPLAY1", primary=True, x=0, y=0),
        make_monitor(
            id=3,
            name="Beta",
            device_name=r"\\.\DISPLAY2",
            primary=False,
            x=1920,
            y=0,
            refresh_rate=144,
        ),
    ]
    assert diff_monitors(previous, current) == []


def test_diff_id_change_alone_is_not_an_event():
    old = make_monitor(id=1)
    new = dataclasses.replace(old, id=2)
    assert diff_monitors([old], [new]) == []


def test_diff_fallback_key_when_device_name_empty():
    old = make_monitor(
        id=1,
        name="Fallback",
        x=10,
        y=20,
        primary=True,
        refresh_rate=60,
        device_name="",
    )

    # Same name and position -> same identity; only a config change.
    new = dataclasses.replace(old, refresh_rate=144)
    events = diff_monitors([old], [new], timestamp=1.0)
    assert [e.kind for e in events] == [MonitorEventType.CONFIGURATION_CHANGED]
    assert events[0].monitor == new
    assert events[0].previous == old

    # Moving the monitor changes its fallback key: old key disappears, new appears.
    moved = dataclasses.replace(old, x=110)
    events = diff_monitors([old], [moved], timestamp=1.0)
    assert [e.kind for e in events] == [
        MonitorEventType.CONNECTED,
        MonitorEventType.DISCONNECTED,
    ]
    assert events[0].monitor == moved and events[0].previous is None
    assert events[1].monitor == old and events[1].previous is None

    # Renaming the monitor also changes its fallback key.
    renamed = dataclasses.replace(old, name="Other Name")
    events = diff_monitors([old], [renamed], timestamp=1.0)
    assert [e.kind for e in events] == [
        MonitorEventType.CONNECTED,
        MonitorEventType.DISCONNECTED,
    ]
    assert events[0].monitor == renamed and events[0].previous is None
    assert events[1].monitor == old and events[1].previous is None

    # Same name at the same position is still the same monitor on resize.
    resized = dataclasses.replace(old, width=2560, height=1440)
    events = diff_monitors([old], [resized], timestamp=1.0)
    assert [e.kind for e in events] == [MonitorEventType.RESOLUTION_CHANGED]
    assert events[0].monitor == resized and events[0].previous == old


def test_diff_empty_previous_reports_all_connected_in_current_order():
    b = make_monitor(id=1, name="B", device_name=r"\\.\DISPLAY9", x=100, primary=False)
    a = make_monitor(id=2, name="A", device_name=r"\\.\DISPLAY1", x=0, primary=True)
    events = diff_monitors([], [b, a], timestamp=5.0)
    assert [e.kind for e in events] == [
        MonitorEventType.CONNECTED,
        MonitorEventType.CONNECTED,
    ]
    assert [e.monitor for e in events] == [b, a]
    assert all(e.previous is None for e in events)


def test_diff_all_disconnected_reports_in_previous_order():
    b = make_monitor(id=1, name="B", device_name=r"\\.\DISPLAY9", x=100, primary=False)
    a = make_monitor(id=2, name="A", device_name=r"\\.\DISPLAY1", x=0, primary=True)
    events = diff_monitors([b, a], [], timestamp=6.0)
    assert [e.kind for e in events] == [
        MonitorEventType.DISCONNECTED,
        MonitorEventType.DISCONNECTED,
    ]
    assert [e.monitor for e in events] == [b, a]
    assert all(e.previous is None for e in events)
    assert all(e.timestamp == 6.0 for e in events)


def test_diff_does_not_mutate_snapshots_and_returns_fresh_list():
    old = make_monitor()
    new = dataclasses.replace(old, refresh_rate=144)
    previous = [old]
    current = [new]
    events = diff_monitors(previous, current)
    assert previous == [old]
    assert current == [new]
    assert events is not diff_monitors(previous, current)
    assert [e.kind for e in events] == [MonitorEventType.CONFIGURATION_CHANGED]

    assert previous == [old]
    assert current == [new]
