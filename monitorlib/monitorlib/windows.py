"""Windows monitor enumeration backend implemented with :mod:`ctypes`.

This module is import-safe on non-Windows platforms: all DLL loading, ctypes
structure definitions, and Win32 calls are guarded behind the module-level
:data:`IS_WINDOWS` flag.  On a non-Windows platform :class:`WindowsBackend`
can still be imported for typing and architecture purposes, but calling
``list_monitors()`` raises :class:`MonitorDetectionError`.

The backend returns real data reported by Windows.  It never fabricates a
refresh rate or monitor name: when a value is unavailable, the refresh rate is
``None`` and the monitor name falls back to the device name.
"""

from __future__ import annotations

import ctypes
import sys
import threading
from typing import TYPE_CHECKING, NoReturn

from .models import MonitorDetectionError, RawMonitor

if TYPE_CHECKING:
    from ctypes import wintypes

__all__ = ["IS_WINDOWS", "WindowsBackend"]

IS_WINDOWS: bool = sys.platform == "win32"
"""Whether this interpreter is running on Windows."""


def _require_windows() -> None:
    """Raise a clear error when called on a platform other than Windows."""
    if not IS_WINDOWS:
        raise MonitorDetectionError(
            "MonitorLib's Windows backend is only available on Windows; "
            f"the current platform is {sys.platform!r}."
        )


if IS_WINDOWS:
    from ctypes import wintypes

    # ------------------------------------------------------------------
    # Win32 constants
    # ------------------------------------------------------------------
    _CCHDEVICENAME = 32
    _LF_FACESIZE = 32
    _MONITORINFOF_PRIMARY = 0x00000001
    _ENUM_CURRENT_SETTINGS = 0xFFFFFFFF
    _ERROR_ACCESS_DENIED = 5
    _E_ACCESSDENIED = -2147024891  # 0x80070005 as a signed 32-bit HRESULT
    _PROCESS_PER_MONITOR_DPI_AWARE = 2

    # ------------------------------------------------------------------
    # Win32 structures
    # ------------------------------------------------------------------
    class RECT(ctypes.Structure):
        """Win32 ``RECT`` structure."""

        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    class MONITORINFOEXW(ctypes.Structure):
        """Win32 ``MONITORINFOEXW`` structure."""

        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", RECT),
            ("rcWork", RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * _CCHDEVICENAME),
        ]

    class DISPLAY_DEVICEW(ctypes.Structure):
        """Win32 ``DISPLAY_DEVICEW`` structure."""

        _fields_ = [
            ("cb", wintypes.DWORD),
            ("DeviceName", wintypes.WCHAR * 32),
            ("DeviceString", wintypes.WCHAR * 128),
            ("StateFlags", wintypes.DWORD),
            ("DeviceID", wintypes.WCHAR * 128),
            ("DeviceKey", wintypes.WCHAR * 128),
        ]

    class _POINTL(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class _DEVMODE_PRINTER(ctypes.Structure):
        _fields_ = [
            ("dmOrientation", ctypes.c_short),
            ("dmPaperSize", ctypes.c_short),
            ("dmPaperLength", ctypes.c_short),
            ("dmPaperWidth", ctypes.c_short),
            ("dmScale", ctypes.c_short),
            ("dmCopies", ctypes.c_short),
            ("dmDefaultSource", ctypes.c_short),
            ("dmPrintQuality", ctypes.c_short),
        ]

    class _DEVMODE_DISPLAY(ctypes.Structure):
        _fields_ = [
            ("dmPosition", _POINTL),
            ("dmDisplayOrientation", wintypes.DWORD),
            ("dmDisplayFixedOutput", wintypes.DWORD),
        ]

    class _DEVMODE_UNION1(ctypes.Union):
        _fields_ = [
            ("printer", _DEVMODE_PRINTER),
            ("display", _DEVMODE_DISPLAY),
        ]

    class _DEVMODE_UNION2(ctypes.Union):
        _fields_ = [
            ("dmDisplayFlags", wintypes.DWORD),
            ("dmNup", wintypes.DWORD),
        ]

    class DEVMODEW(ctypes.Structure):
        """Full Win32 ``DEVMODEW`` structure (220 bytes on this ctypes ABI).

        The layout mirrors the Windows SDK definition, including both
        anonymous unions, so ``dmDisplayFrequency`` is read from its real
        offset.  ``dmSize`` must be initialized before calling
        ``EnumDisplaySettingsW``.
        """

        _fields_ = [
            ("dmDeviceName", wintypes.WCHAR * _CCHDEVICENAME),
            ("dmSpecVersion", wintypes.WORD),
            ("dmDriverVersion", wintypes.WORD),
            ("dmSize", wintypes.WORD),
            ("dmDriverExtra", wintypes.WORD),
            ("dmFields", wintypes.DWORD),
            ("anonymous1", _DEVMODE_UNION1),
            ("dmColor", ctypes.c_short),
            ("dmDuplex", ctypes.c_short),
            ("dmYResolution", ctypes.c_short),
            ("dmTTOption", ctypes.c_short),
            ("dmCollate", ctypes.c_short),
            ("dmFormName", wintypes.WCHAR * _LF_FACESIZE),
            ("dmLogPixels", wintypes.WORD),
            ("dmBitsPerPel", wintypes.DWORD),
            ("dmPelsWidth", wintypes.DWORD),
            ("dmPelsHeight", wintypes.DWORD),
            ("anonymous2", _DEVMODE_UNION2),
            ("dmDisplayFrequency", wintypes.DWORD),
            ("dmICMMethod", wintypes.DWORD),
            ("dmICMIntent", wintypes.DWORD),
            ("dmMediaType", wintypes.DWORD),
            ("dmDitherType", wintypes.DWORD),
            ("dmReserved1", wintypes.DWORD),
            ("dmReserved2", wintypes.DWORD),
            ("dmPanningWidth", wintypes.DWORD),
            ("dmPanningHeight", wintypes.DWORD),
        ]

    _MONITORENUMPROC = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(RECT),
        wintypes.LPARAM,
    )

    # ------------------------------------------------------------------
    # DLL loading and function prototypes
    # ------------------------------------------------------------------
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        _shcore = ctypes.WinDLL("shcore", use_last_error=True)
    except OSError:
        _shcore = None

    _user32.EnumDisplayMonitors.argtypes = [
        wintypes.HDC,
        ctypes.POINTER(RECT),
        _MONITORENUMPROC,
        wintypes.LPARAM,
    ]
    _user32.EnumDisplayMonitors.restype = wintypes.BOOL

    _user32.GetMonitorInfoW.argtypes = [
        wintypes.HMONITOR,
        ctypes.POINTER(MONITORINFOEXW),
    ]
    _user32.GetMonitorInfoW.restype = wintypes.BOOL

    _user32.EnumDisplayDevicesW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(DISPLAY_DEVICEW),
        wintypes.DWORD,
    ]
    _user32.EnumDisplayDevicesW.restype = wintypes.BOOL

    _user32.EnumDisplaySettingsW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(DEVMODEW),
    ]
    _user32.EnumDisplaySettingsW.restype = wintypes.BOOL

    if hasattr(_user32, "SetProcessDpiAwarenessContext"):
        _set_dpi_context = _user32.SetProcessDpiAwarenessContext
        _set_dpi_context.argtypes = [wintypes.HANDLE]
        _set_dpi_context.restype = wintypes.BOOL
    else:
        _set_dpi_context = None

    _user32.SetProcessDPIAware.argtypes = []
    _user32.SetProcessDPIAware.restype = wintypes.BOOL

    if _shcore is not None and hasattr(_shcore, "SetProcessDpiAwareness"):
        _set_dpi_awareness = _shcore.SetProcessDpiAwareness
        _set_dpi_awareness.argtypes = [ctypes.c_int]
        _set_dpi_awareness.restype = ctypes.c_long
    else:
        _set_dpi_awareness = None

    # ------------------------------------------------------------------
    # DPI awareness
    # ------------------------------------------------------------------
    _dpi_awareness_lock = threading.Lock()
    _dpi_awareness_attempted = False

    def _ensure_dpi_awareness() -> None:
        """Enable per-monitor DPI awareness once, best effort.

        This is a **process-wide** setting.  It attempts, in order:

        1. ``SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)``
           (Windows 10 version 1703 and later).
        2. ``shcore.SetProcessDpiAwareness(PROCESS_PER_MONITOR_DPI_AWARE)``
           (Windows 8.1 and later).
        3. ``user32.SetProcessDPIAware()`` (older Windows).

        Windows does not allow a process to lower or change its awareness once
        it has been set.  If a call reports ``ERROR_ACCESS_DENIED`` /
        ``E_ACCESSDENIED`` because awareness was already established (for
        example by an application manifest or an earlier call), the function
        stops instead of trying weaker fallbacks.  All failures are ignored:
        this is a best-effort setup, never a reason to crash enumeration.
        """
        global _dpi_awareness_attempted

        if _dpi_awareness_attempted:
            return

        with _dpi_awareness_lock:
            if _dpi_awareness_attempted:
                return
            _dpi_awareness_attempted = True

            # PER_MONITOR_AWARE_V2 is the pseudo-handle value -4.
            if _set_dpi_context is not None:
                try:
                    ctypes.set_last_error(0)
                    if _set_dpi_context(wintypes.HANDLE(-4)):
                        return
                    if ctypes.get_last_error() == _ERROR_ACCESS_DENIED:
                        # Awareness was already fixed process-wide.
                        return
                except (OSError, ctypes.ArgumentError):
                    pass

            # PROCESS_PER_MONITOR_DPI_AWARE == 2; HRESULT >= 0 means success.
            if _set_dpi_awareness is not None:
                try:
                    result = int(_set_dpi_awareness(_PROCESS_PER_MONITOR_DPI_AWARE))
                    if result >= 0:
                        return
                    if result == _E_ACCESSDENIED:
                        # Awareness was already fixed process-wide.
                        return
                except (OSError, ctypes.ArgumentError):
                    pass

            # Last-resort fallback for older Windows versions.
            try:
                _user32.SetProcessDPIAware()
            except (OSError, ctypes.ArgumentError):
                pass

    # ------------------------------------------------------------------
    # Win32 enumeration helpers
    # ------------------------------------------------------------------
    def _raise_last_error(api_name: str) -> NoReturn:
        """Raise an ``OSError`` describing the last Win32 error."""
        code = ctypes.get_last_error()
        if code:
            raise OSError(f"{api_name} failed: {ctypes.WinError(code)}") from None
        raise OSError(f"{api_name} failed without reporting a Windows error code")

    def _enum_monitor_handles() -> list[int]:
        """Return the HMONITOR values for all active display monitors."""
        handles: list[int] = []

        def _collect(
            hmonitor: int,
            hdc: int | None,
            lprect: object,
            lparam: int,
        ) -> bool:
            if hmonitor:
                handles.append(int(hmonitor))
            return True

        # Keep the callback referenced until EnumDisplayMonitors returns.
        callback = _MONITORENUMPROC(_collect)
        ctypes.set_last_error(0)
        success = _user32.EnumDisplayMonitors(None, None, callback, 0)
        if not success:
            _raise_last_error("EnumDisplayMonitors")
        return handles

    def _friendly_name(device_name: str) -> str:
        """Return the display device's reported name, or ``device_name``."""
        display_device = DISPLAY_DEVICEW()
        display_device.cb = ctypes.sizeof(DISPLAY_DEVICEW)
        if _user32.EnumDisplayDevicesW(
            device_name, 0, ctypes.byref(display_device), 0
        ):
            friendly = display_device.DeviceString.strip()
            if friendly:
                return friendly
        return device_name

    def _refresh_rate(device_name: str) -> int | None:
        """Return the current refresh rate in Hz, or ``None`` if unavailable."""
        devmode = DEVMODEW()
        devmode.dmSize = ctypes.sizeof(DEVMODEW)
        if not _user32.EnumDisplaySettingsW(
            device_name, _ENUM_CURRENT_SETTINGS, ctypes.byref(devmode)
        ):
            return None
        frequency = int(devmode.dmDisplayFrequency)
        if frequency <= 1:
            return None
        return frequency

    def _query_monitor(handle: int) -> RawMonitor:
        """Read the current properties of one monitor handle."""
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        ctypes.set_last_error(0)
        if not _user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            _raise_last_error(f"GetMonitorInfoW (monitor handle {handle})")

        rect = info.rcMonitor
        device_name = info.szDevice.strip()
        if not device_name:
            raise OSError(
                f"GetMonitorInfoW returned an empty device name for monitor handle {handle}"
            )

        return RawMonitor(
            name=_friendly_name(device_name),
            width=int(rect.right - rect.left),
            height=int(rect.bottom - rect.top),
            x=int(rect.left),
            y=int(rect.top),
            primary=bool(info.dwFlags & _MONITORINFOF_PRIMARY),
            refresh_rate=_refresh_rate(device_name),
            device_name=device_name,
        )

    def _list_monitors_once() -> list[RawMonitor]:
        """Enumerate all monitors once without retrying."""
        return [_query_monitor(handle) for handle in _enum_monitor_handles()]

    def _list_monitors() -> list[RawMonitor]:
        """Enumerate all monitors, retrying once if a handle vanishes."""
        try:
            return _list_monitors_once()
        except OSError:
            # A monitor can disappear between EnumDisplayMonitors and
            # GetMonitorInfoW during a hot-plug event.  Retry the complete
            # enumeration once; a second failure propagates to the caller.
            return _list_monitors_once()


class WindowsBackend:
    """Monitor backend that uses the native Windows display APIs.

    The backend calls ``EnumDisplayMonitors``, ``GetMonitorInfoW``,
    ``EnumDisplayDevicesW`` and ``EnumDisplaySettingsW`` through
    :mod:`ctypes`.  Instances are stateless; every call to
    :meth:`list_monitors` performs a fresh enumeration.
    """

    def list_monitors(self) -> list[RawMonitor]:
        """Return the currently attached monitors as raw Windows data.

        Returns:
            A list of :class:`~monitorlib.models.RawMonitor` objects in the
            order reported by ``EnumDisplayMonitors``.  Friendly names fall
            back to device names and unavailable refresh rates are ``None``.

        Raises:
            MonitorDetectionError: On platforms other than Windows.
            OSError: If a required Win32 display API fails, including a
                failure that persists after one full-enumeration retry.
        """
        _require_windows()
        _ensure_dpi_awareness()
        return _list_monitors()
