"""Zero-dependency PC Dashboard + Stream Deck HTTP/SSE server for Windows."""

from __future__ import annotations

import argparse
import atexit
import base64
import ctypes
from ctypes import wintypes
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
from typing import Any
import uuid

_NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# shortcut: LAN-only without auth token, add a shared secret header if used on untrusted networks

APP_DIR = Path(__file__).resolve().parent

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1

BUTTONS: list[dict[str, Any]] = [
    {"id": "media_prev", "label": "Prev Track", "icon": "⏮", "color": "#FF2A85", "group": "Media", "kind": "vk", "payload": [0xB1]},
    {"id": "media_play", "label": "Play / Pause", "icon": "⏯", "color": "#FF2A85", "group": "Media", "kind": "vk", "payload": [0xB3]},
    {"id": "media_next", "label": "Next Track", "icon": "⏭", "color": "#FF2A85", "group": "Media", "kind": "vk", "payload": [0xB0]},
    {"id": "discord_mute", "label": "Discord Mute", "icon": "🎧", "color": "#5865F2", "group": "Mic", "kind": "vk", "payload": [0x11, 0x10, 0x4D]},
    {"id": "ram_clean", "label": "Clean RAM", "icon": "🧹", "color": "#05CD99", "group": "Dashboard", "kind": "ram_clean", "payload": None},
    {"id": "vol_down", "label": "Vol -", "icon": "🔉", "color": "#A855F7", "group": "Media", "kind": "volume", "payload": "down"},
    {"id": "vol_mute", "label": "Mute", "icon": "🔇", "color": "#FB7185", "group": "Media", "kind": "volume", "payload": "mute"},
    {"id": "vol_up", "label": "Vol +", "icon": "🔊", "color": "#A855F7", "group": "Media", "kind": "volume", "payload": "up"},
    {"id": "snip", "label": "Screenshot", "icon": "✂", "color": "#FCEE0A", "group": "System", "kind": "uri", "payload": "ms-screenclip:"},
    {"id": "desktop", "label": "Desktop", "icon": "🖥", "color": "#FCEE0A", "group": "System", "kind": "desktop", "payload": None},
    {"id": "taskmgr", "label": "Task Mgr", "icon": "📊", "color": "#FCEE0A", "group": "System", "kind": "startfile", "payload": ["taskmgr.exe"], "match": {"procs": ("taskmgr.exe",)}},
    {"id": "end_all", "label": "End All Tasks", "icon": "🧹", "color": "#FB7185", "group": "Dashboard", "kind": "end_all", "payload": None},
    {"id": "lock", "label": "Lock PC", "icon": "🔒", "color": "#C084FC", "group": "Power", "kind": "lock", "payload": None},
    {"id": "restart", "label": "Restart PC", "icon": "🔄", "color": "#A855F7", "group": "Power", "kind": "power", "payload": "restart"},
    {"id": "shutdown", "label": "Shutdown PC", "icon": "⏻", "color": "#FB7185", "group": "Power", "kind": "power", "payload": "shutdown"},
    {"id": "fedora_boot", "label": "Boot Fedora", "icon": "🐧", "color": "#60A5FA", "group": "Power", "kind": "power", "payload": "fedora"},
    {"id": "discord", "label": "Discord", "icon": "🎧", "color": "#5865F2", "group": "Apps", "kind": "uri", "payload": "discord:", "match": {"procs": ("discord.exe",), "titles": ("discord",)}},
    {"id": "explorer", "label": "Files", "icon": "📁", "color": "#00FF9C", "group": "Apps", "kind": "startfile", "payload": ["explorer.exe"], "match": {"classes": ("cabinetwclass",)}},
    {"id": "calc", "label": "Calculator", "icon": "🧮", "color": "#00FF9C", "group": "Apps", "kind": "startfile", "payload": ["calc.exe"], "match": {"procs": ("calculatorapp.exe", "calc.exe"), "titles": ("calculator",)}},
    {"id": "notepad", "label": "Notepad", "icon": "📝", "color": "#00FF9C", "group": "Apps", "kind": "startfile", "payload": ["notepad.exe"], "match": {"procs": ("notepad.exe",)}},
    {"id": "antigravity", "label": "Antigravity", "icon": "✦", "color": "#0A84FF", "group": "Apps", "kind": "startfile", "payload": [os.path.expandvars(r"%LOCALAPPDATA%\Programs\antigravity\Antigravity.exe")], "match": {"procs": ("antigravity.exe",), "titles": ("antigravity",)}},
    {"id": "whatsapp", "label": "WhatsApp", "icon": "💬", "color": "#22C55E", "group": "Apps", "kind": "uri", "payload": "whatsapp:", "match": {"procs": ("whatsapp.exe",), "titles": ("whatsapp",)}},
    {"id": "youtube", "label": "YouTube", "icon": "▶", "color": "#EF4444", "group": "Apps", "kind": "uri", "payload": "https://www.youtube.com", "match": {"titles": ("youtube",)}},
    {"id": "telegram", "label": "Telegram", "icon": "✈", "color": "#38BDF8", "group": "Apps", "kind": "uri", "payload": "tg:", "match": {"procs": ("telegram.exe",), "titles": ("telegram",)}},
    {"id": "phantom_tkl", "label": "Phantom TKL", "icon": "⌨", "color": "#0A84FF", "group": "RGB", "kind": "startfile", "payload": [r"C:\Program Files (x86)\Phantom TKL Software\Phantom TKL Software\Phantom TKL Software.exe"], "match": {"procs": ("phantom tkl software.exe",), "titles": ("phantom tkl",)}},
]

BUTTON_MAP: dict[str, dict[str, Any]] = {btn["id"]: btn for btn in BUTTONS}
PUBLIC_BUTTONS: list[dict[str, str]] = [
    {k: btn[k] for k in ("id", "label", "icon", "color", "group")}
    for btn in BUTTONS
]


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


def _filetime_to_int(ft: wintypes.FILETIME) -> int:
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


def _get_system_times() -> tuple[int, int, int]:
    idle = wintypes.FILETIME()
    kernel = wintypes.FILETIME()
    user = wintypes.FILETIME()
    ctypes.windll.kernel32.GetSystemTimes(
        ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
    )
    return (
        _filetime_to_int(idle),
        _filetime_to_int(kernel),
        _filetime_to_int(user),
    )


def _get_ram_stats() -> dict[str, float]:
    mem = _MemoryStatusEx()
    mem.dwLength = ctypes.sizeof(_MemoryStatusEx)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
    total_gb = mem.ullTotalPhys / (1024**3)
    used_gb = (mem.ullTotalPhys - mem.ullAvailPhys) / (1024**3)
    pct = (used_gb / total_gb * 100.0) if total_gb > 0 else 0.0
    return {
        "used_gb": round(used_gb, 2),
        "total_gb": round(total_gb, 2),
        "pct": round(pct, 1),
    }


class _PDH_FMT_COUNTERVALUE(ctypes.Structure):
    _fields_ = [("CStatus", wintypes.DWORD), ("_pad", wintypes.DWORD), ("doubleValue", ctypes.c_double)]


class _PDH_FMT_COUNTERVALUE_ITEM_W(ctypes.Structure):
    _fields_ = [("szName", wintypes.LPWSTR), ("FmtValue", _PDH_FMT_COUNTERVALUE)]


class _GpuPdhSampler:
    """Samples Windows Task Manager GPU engine utilization via pdh.dll."""

    def __init__(self) -> None:
        self._q = ctypes.c_void_p()
        self._c = ctypes.c_void_p()
        self._pdh = ctypes.windll.pdh if os.name == "nt" else None
        if self._pdh is not None:
            try:
                if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._q)) == 0:
                    if self._pdh.PdhAddEnglishCounterW(
                        self._q, r"\GPU Engine(*)\Utilization Percentage", 0, ctypes.byref(self._c)
                    ) == 0:
                        self._pdh.PdhCollectQueryData(self._q)
                    else:
                        self.close()
            except Exception:
                self.close()

    def sample(self) -> float | None:
        if self._pdh is None or not self._q.value or not self._c.value:
            return None
        try:
            if self._pdh.PdhCollectQueryData(self._q) != 0:
                return None
            buf_sz = wintypes.DWORD(0)
            cnt = wintypes.DWORD(0)
            self._pdh.PdhGetFormattedCounterArrayW(
                self._c, 0x00000200, ctypes.byref(buf_sz), ctypes.byref(cnt), None
            )
            if buf_sz.value == 0:
                return 0.0
            buf = ctypes.create_string_buffer(buf_sz.value)
            if self._pdh.PdhGetFormattedCounterArrayW(
                self._c, 0x00000200, ctypes.byref(buf_sz), ctypes.byref(cnt), buf
            ) != 0:
                return None
            items = ctypes.cast(buf, ctypes.POINTER(_PDH_FMT_COUNTERVALUE_ITEM_W))
            by_eng: dict[str, float] = {}
            for i in range(cnt.value):
                v = items[i].FmtValue
                if v.CStatus == 0 and v.doubleValue > 0.0:
                    name = items[i].szName or ""
                    eng = name.split("engtype_")[-1] if "engtype_" in name else "other"
                    by_eng[eng] = by_eng.get(eng, 0.0) + v.doubleValue
            return min(100.0, round(max(by_eng.values(), default=0.0), 1))
        except Exception:
            return None

    def close(self) -> None:
        if self._pdh is not None and self._q.value:
            try:
                self._pdh.PdhCloseQuery(self._q)
            except Exception:
                pass
        self._q = ctypes.c_void_p()
        self._c = ctypes.c_void_p()


def _get_gpu_stats(pdh_pct: float | None = None) -> dict[str, Any] | None:
    try:
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
            creationflags=_NO_WIN,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return {"name": "GPU", "pct": pdh_pct, "temp_c": None, "vram_used_mb": None, "vram_total_mb": None} if pdh_pct is not None else None
        parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
        if len(parts) < 5:
            return {"name": "GPU", "pct": pdh_pct, "temp_c": None, "vram_used_mb": None, "vram_total_mb": None} if pdh_pct is not None else None
        return {
            "name": parts[0],
            "pct": pdh_pct if pdh_pct is not None else float(parts[1]),
            "temp_c": float(parts[2]),
            "vram_used_mb": float(parts[3]),
            "vram_total_mb": float(parts[4]),
        }
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"name": "GPU", "pct": pdh_pct, "temp_c": None, "vram_used_mb": None, "vram_total_mb": None} if pdh_pct is not None else None


def _get_cpu_temp_c() -> float | None:
    ps = (
        "$v=$null;"
        "foreach($ns in 'root\\LibreHardwareMonitor','root\\OpenHardwareMonitor'){"
        "try{$s=Get-CimInstance -Namespace $ns -Query \"SELECT Name,Value FROM Sensor WHERE SensorType='Temperature'\" -EA Stop|"
        "Where-Object{$_.Name -match 'Package|Tctl|Tdie|CPU'}|Select-Object -First 1;"
        "if($s -and $s.Value -gt 0 -and $s.Value -lt 120){$v=[double]$s.Value;break}}catch{}};"
        "if($null -eq $v){try{$z=Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation -EA Stop|Select-Object -First 1;"
        "if($z.HighPrecisionTemperature -gt 2000){$v=$z.HighPrecisionTemperature/10.0-273.15}"
        "elseif($z.Temperature -gt 200){$v=$z.Temperature-273.15}}catch{}};"
        "if($null -eq $v){try{$a=Get-CimInstance -Namespace root\\WMI MSAcpi_ThermalZoneTemperature -EA Stop|Select-Object -First 1;"
        "if($a.CurrentTemperature -gt 2000){$v=$a.CurrentTemperature/10.0-273.15}}catch{}};"
        "if($null -ne $v -and $v -gt 0 -and $v -lt 120){[math]::Round($v,1)}"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
            creationflags=_NO_WIN,
        )
        out = res.stdout.strip()
        if res.returncode == 0 and out:
            val = float(out.splitlines()[-1].strip())
            if 0.0 < val < 120.0:
                return round(val, 1)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return None


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, s: str) -> _GUID:
        u = uuid.UUID(s)
        return cls(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))


_CLSID_MM_ENUM = _GUID.from_str("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_MM_ENUM = _GUID.from_str("A95664D2-9614-4F35-A746-DE8DB63617E6")
_IID_AUDIO_VOL = _GUID.from_str("5CDF2C82-841E-4546-9722-0CF74078229A")
_IID_SESSION_MGR2 = _GUID.from_str("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
_IID_SESSION_CTL2 = _GUID.from_str("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")
_IID_SIMPLE_VOL = _GUID.from_str("87CE5498-68D6-44E5-9215-6DA47EF883D8")


def _com_release(ptr: ctypes.c_void_p) -> None:
    if ptr and ptr.value:
        vt = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        rel = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])
        rel(ptr)


def _with_volume_endpoint(fn: Any, data_flow: int = 0) -> Any:
    ole32 = ctypes.windll.ole32
    ole32.CoInitializeEx(None, 2)
    enum_ptr = ctypes.c_void_p()
    dev_ptr = ctypes.c_void_p()
    vol_ptr = ctypes.c_void_p()
    try:
        hr = ole32.CoCreateInstance(
            ctypes.byref(_CLSID_MM_ENUM), None, 23, ctypes.byref(_IID_MM_ENUM), ctypes.byref(enum_ptr)
        )
        if hr != 0:
            raise OSError(f"CoCreateInstance failed: {hr:#x}")
        vt = ctypes.cast(enum_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        get_ep = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(vt[4])
        if get_ep(enum_ptr, data_flow, 1, ctypes.byref(dev_ptr)) != 0:
            raise OSError("GetDefaultAudioEndpoint failed")
        dvt = ctypes.cast(dev_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        activate = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(dvt[3])
        if activate(dev_ptr, ctypes.byref(_IID_AUDIO_VOL), 23, None, ctypes.byref(vol_ptr)) != 0:
            raise OSError("Activate IAudioEndpointVolume failed")
        vvt = ctypes.cast(vol_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        return fn(vol_ptr, vvt)
    finally:
        _com_release(vol_ptr)
        _com_release(dev_ptr)
        _com_release(enum_ptr)


def _get_volume_stats(data_flow: int = 0) -> dict[str, Any] | None:
    try:
        def _read(vol_ptr: ctypes.c_void_p, vvt: Any) -> dict[str, Any]:
            get_scalar = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float))(vvt[9])
            get_mute = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL))(vvt[15])
            lvl = ctypes.c_float()
            muted = wintypes.BOOL()
            get_scalar(vol_ptr, ctypes.byref(lvl))
            get_mute(vol_ptr, ctypes.byref(muted))
            return {"pct": int(round(lvl.value * 100)), "muted": bool(muted.value)}
        return _with_volume_endpoint(_read, data_flow=data_flow)
    except OSError:
        return None


def _adjust_volume(action: str) -> None:
    vk_map = {"up": 0xAF, "down": 0xAE, "mute": 0xAD}
    if action in vk_map:
        try:
            _send_vk_combo([vk_map[action]])
            return
        except RuntimeError:
            pass

    def _apply(vol_ptr: ctypes.c_void_p, vvt: Any) -> None:
        set_scalar = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_float, ctypes.c_void_p)(vvt[7])
        get_scalar = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float))(vvt[9])
        set_mute = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.BOOL, ctypes.c_void_p)(vvt[14])
        get_mute = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL))(vvt[15])
        lvl = ctypes.c_float()
        get_scalar(vol_ptr, ctypes.byref(lvl))
        if action == "up":
            set_mute(vol_ptr, 0, None)
            set_scalar(vol_ptr, min(1.0, lvl.value + 0.05), None)
        elif action == "down":
            set_scalar(vol_ptr, max(0.0, lvl.value - 0.05), None)
        elif action == "mute":
            muted = wintypes.BOOL()
            get_mute(vol_ptr, ctypes.byref(muted))
            set_mute(vol_ptr, 0 if muted.value else 1, None)
    _with_volume_endpoint(_apply)


_LAST_VOL_OSD_TS: float = 0.0


def _set_master_volume(pct: int | None = None, mute: bool | None = None) -> None:
    global _LAST_VOL_OSD_TS
    if pct is not None:
        target = max(0, min(100, pct))
        now = time.monotonic()
        wake_osd = (now - _LAST_VOL_OSD_TS) > 1.8
        _LAST_VOL_OSD_TS = now
        if wake_osd:
            pre = (target - 2) if target >= 2 else (target + 2)
            vk = 0xAF if target >= 2 else 0xAE
            def _preset(vol_ptr: ctypes.c_void_p, vvt: Any) -> None:
                set_scalar = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_float, ctypes.c_void_p)(vvt[7])
                set_scalar(vol_ptr, max(0.0, min(1.0, pre / 100.0)), None)
            _with_volume_endpoint(_preset)
            try:
                _send_vk_combo([vk])
                time.sleep(0.025)
            except RuntimeError:
                pass
        def _exact(vol_ptr: ctypes.c_void_p, vvt: Any) -> None:
            set_scalar = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_float, ctypes.c_void_p)(vvt[7])
            set_scalar(vol_ptr, target / 100.0, None)
        _with_volume_endpoint(_exact)

    if mute is not None:
        cur = _get_volume_stats()
        if cur is None or cur["muted"] != mute:
            _LAST_VOL_OSD_TS = time.monotonic()
            try:
                _send_vk_combo([0xAD])
            except RuntimeError:
                def _apply_mute(vol_ptr: ctypes.c_void_p, vvt: Any) -> None:
                    set_mute = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.BOOL, ctypes.c_void_p)(vvt[14])
                    set_mute(vol_ptr, 1 if mute else 0, None)
                _with_volume_endpoint(_apply_mute)


def _set_mic_volume(pct: int | None = None, mute: bool | None = None) -> None:
    ole32 = ctypes.windll.ole32
    ole32.CoInitializeEx(None, 2)
    enum_ptr = ctypes.c_void_p()
    col_ptr = ctypes.c_void_p()
    applied = 0
    try:
        if ole32.CoCreateInstance(ctypes.byref(_CLSID_MM_ENUM), None, 23, ctypes.byref(_IID_MM_ENUM), ctypes.byref(enum_ptr)) == 0:
            vt = ctypes.cast(enum_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
            enum_eps = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))(vt[3])
            if enum_eps(enum_ptr, 1, 1, ctypes.byref(col_ptr)) == 0 and col_ptr.value:
                cvt = ctypes.cast(col_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
                get_cnt = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT))(cvt[3])
                get_item = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))(cvt[4])
                cnt = wintypes.UINT(0)
                get_cnt(col_ptr, ctypes.byref(cnt))
                for i in range(cnt.value):
                    dev_ptr = ctypes.c_void_p()
                    vol_ptr = ctypes.c_void_p()
                    try:
                        if get_item(col_ptr, i, ctypes.byref(dev_ptr)) != 0 or not dev_ptr.value:
                            continue
                        dvt = ctypes.cast(dev_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
                        activate = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(dvt[3])
                        if activate(dev_ptr, ctypes.byref(_IID_AUDIO_VOL), 23, None, ctypes.byref(vol_ptr)) != 0 or not vol_ptr.value:
                            continue
                        vvt = ctypes.cast(vol_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
                        if pct is not None:
                            ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_float, ctypes.c_void_p)(vvt[7])(vol_ptr, max(0.0, min(1.0, pct / 100.0)), None)
                        if mute is not None:
                            ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.BOOL, ctypes.c_void_p)(vvt[14])(vol_ptr, 1 if mute else 0, None)
                        applied += 1
                    finally:
                        _com_release(vol_ptr)
                        _com_release(dev_ptr)
    finally:
        _com_release(col_ptr)
        _com_release(enum_ptr)
    if applied == 0:
        def _fallback(vol_ptr: ctypes.c_void_p, vvt: Any) -> None:
            if pct is not None:
                ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_float, ctypes.c_void_p)(vvt[7])(vol_ptr, max(0.0, min(1.0, pct / 100.0)), None)
            if mute is not None:
                ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.BOOL, ctypes.c_void_p)(vvt[14])(vol_ptr, 1 if mute else 0, None)
        _with_volume_endpoint(_fallback, data_flow=1)


def _for_each_audio_session(cb: Any, data_flow: int = 0) -> None:
    ole32 = ctypes.windll.ole32
    ole32.CoInitializeEx(None, 2)
    enum_ptr = ctypes.c_void_p()
    dev_ptr = ctypes.c_void_p()
    mgr_ptr = ctypes.c_void_p()
    se_ptr = ctypes.c_void_p()
    try:
        if ole32.CoCreateInstance(ctypes.byref(_CLSID_MM_ENUM), None, 23, ctypes.byref(_IID_MM_ENUM), ctypes.byref(enum_ptr)) != 0:
            return
        vt = ctypes.cast(enum_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        get_ep = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(vt[4])
        if get_ep(enum_ptr, data_flow, 1, ctypes.byref(dev_ptr)) != 0:
            return
        dvt = ctypes.cast(dev_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        activate = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(dvt[3])
        if activate(dev_ptr, ctypes.byref(_IID_SESSION_MGR2), 23, None, ctypes.byref(mgr_ptr)) != 0:
            return
        mvt = ctypes.cast(mgr_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        get_enum = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(mvt[5])
        if get_enum(mgr_ptr, ctypes.byref(se_ptr)) != 0:
            return
        svt = ctypes.cast(se_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        get_cnt = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int))(svt[3])
        get_ses = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(svt[4])
        cnt = ctypes.c_int()
        get_cnt(se_ptr, ctypes.byref(cnt))
        for i in range(cnt.value):
            ctl = ctypes.c_void_p()
            ctl2 = ctypes.c_void_p()
            sav = ctypes.c_void_p()
            try:
                if get_ses(se_ptr, i, ctypes.byref(ctl)) != 0 or not ctl.value:
                    continue
                cvt = ctypes.cast(ctl, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
                qi = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p))(cvt[0])
                if qi(ctl, ctypes.byref(_IID_SESSION_CTL2), ctypes.byref(ctl2)) != 0:
                    continue
                if qi(ctl, ctypes.byref(_IID_SIMPLE_VOL), ctypes.byref(sav)) != 0:
                    continue
                c2vt = ctypes.cast(ctl2, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
                pid = wintypes.DWORD()
                ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD))(c2vt[14])(ctl2, ctypes.byref(pid))
                savt = ctypes.cast(sav, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
                cb(pid.value, sav, savt)
            finally:
                _com_release(sav)
                _com_release(ctl2)
                _com_release(ctl)
    finally:
        _com_release(se_ptr)
        _com_release(mgr_ptr)
        _com_release(dev_ptr)
        _com_release(enum_ptr)


def _list_audio_sessions(data_flow: int = 0) -> list[dict[str, Any]]:
    sessions: dict[int, dict[str, Any]] = {}

    def _collect(pid: int, sav: ctypes.c_void_p, savt: Any) -> None:
        if pid in sessions:
            return
        lvl = ctypes.c_float()
        muted = wintypes.BOOL()
        ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float))(savt[4])(sav, ctypes.byref(lvl))
        ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL))(savt[6])(sav, ctypes.byref(muted))
        if pid == 0:
            name = "System Sounds"
        else:
            raw = _get_proc_name(pid)
            name = raw.removesuffix(".exe").capitalize() if raw else f"App {pid}"
        sessions[pid] = {
            "pid": pid,
            "name": name,
            "pct": int(round(lvl.value * 100)),
            "muted": bool(muted.value),
        }

    _for_each_audio_session(_collect, data_flow=data_flow)
    return list(sessions.values())


_SAVED_MIC_VOL: dict[int, float] = {}


def _set_app_volume(target_pid: int, pct: int | None = None, mute: bool | None = None, data_flow: int = 0) -> bool:
    updated = False

    def _apply(pid: int, sav: ctypes.c_void_p, savt: Any) -> None:
        nonlocal updated
        if pid != target_pid:
            return
        set_vol = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_float, ctypes.c_void_p)(savt[3])
        get_vol = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float))(savt[4])
        set_mute = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.BOOL, ctypes.c_void_p)(savt[5])
        if pct is not None:
            set_vol(sav, max(0.0, min(1.0, pct / 100.0)), None)
        if mute is not None:
            if data_flow == 1:
                if mute:
                    cur = ctypes.c_float()
                    get_vol(sav, ctypes.byref(cur))
                    if cur.value > 0.01:
                        _SAVED_MIC_VOL[pid] = cur.value
                    set_vol(sav, 0.0, None)
                elif pct is None:
                    set_vol(sav, _SAVED_MIC_VOL.pop(pid, 1.0), None)
            set_mute(sav, 1 if mute else 0, None)
        updated = True

    _for_each_audio_session(_apply, data_flow=data_flow)
    return updated


class _SP_DEV_IFACE(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", _GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_size_t),
    ]


def _find_hid_paths(substr: str) -> list[str]:
    setupapi = ctypes.windll.setupapi
    hid = ctypes.windll.hid
    setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(_GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
    setupapi.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_GUID), wintypes.DWORD, ctypes.POINTER(_SP_DEV_IFACE)]
    setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_SP_DEV_IFACE), ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

    hid_guid = _GUID()
    hid.HidD_GetHidGuid(ctypes.byref(hid_guid))
    hdev = setupapi.SetupDiGetClassDevsW(ctypes.byref(hid_guid), None, None, 0x12)
    if not hdev or hdev == 0xFFFFFFFFFFFFFFFF:
        return []
    paths: list[str] = []
    try:
        idx = 0
        target = substr.lower()
        cb_detail = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
        while True:
            ifd = _SP_DEV_IFACE()
            ifd.cbSize = ctypes.sizeof(ifd)
            if not setupapi.SetupDiEnumDeviceInterfaces(hdev, None, ctypes.byref(hid_guid), idx, ctypes.byref(ifd)):
                break
            idx += 1
            req = wintypes.DWORD(0)
            setupapi.SetupDiGetDeviceInterfaceDetailW(hdev, ctypes.byref(ifd), None, 0, ctypes.byref(req), None)
            if req.value <= 4:
                continue
            buf = ctypes.create_string_buffer(req.value)
            ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = cb_detail
            if setupapi.SetupDiGetDeviceInterfaceDetailW(hdev, ctypes.byref(ifd), buf, req.value, None, None):
                path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                if target in path.lower():
                    paths.append(path)
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdev)
    return paths


def _open_hid(path: str, overlapped: bool = False) -> ctypes.c_void_p | None:
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = ctypes.c_void_p
    flags = 0x40000000 if overlapped else 0
    h = k32.CreateFileW(path, 0xC0000000, 3, None, 3, flags, None)
    if not h or h == 0xFFFFFFFFFFFFFFFF:
        return None
    return h


def _close_hid(h: ctypes.c_void_p) -> None:
    k32 = ctypes.windll.kernel32
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle(h)


_MSI_MODES = {
    "off": 0x00,
    "static": 0x01,
    "breathing": 0x02,
    "flashing": 0x03,
    "double_flash": 0x04,
    "lightning": 0x05,
    "meteor": 0x07,
    "water_drop": 0x08,
    "color_ring": 0x0F,
    "planetary": 0x10,
    "energy": 0x12,
    "color_shift": 0x16,
    "color_wave": 0x17,
    "rainbow": 0x19,
    "rainbow_wave": 0x1A,
    "fire": 0x26,
}
_MSI_MODE_NAMES = {v: k for k, v in _MSI_MODES.items()}
_MSI_ZONE_OFFSETS = (1, 31, 42, 174)


def _get_msi_argb_status() -> dict[str, Any]:
    hid = ctypes.windll.hid
    hid.HidD_GetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]
    for path in _find_hid_paths("vid_1462&pid_7c95"):
        h = _open_hid(path)
        if not h:
            continue
        try:
            rep = (ctypes.c_ubyte * 185)()
            rep[0] = 0x52
            if hid.HidD_GetFeature(h, rep, 185):
                off = 31
                mode_id = rep[off]
                return {
                    "connected": True,
                    "mode": _MSI_MODE_NAMES.get(mode_id, "static"),
                    "r": rep[off + 1],
                    "g": rep[off + 2],
                    "b": rep[off + 3],
                    "brightness": (rep[off + 4] >> 2) & 0x0F,
                    "speed": rep[off + 4] & 0x03,
                }
        finally:
            _close_hid(h)
    return {"connected": False}


def _set_msi_argb(mode: str, r: int, g: int, b: int, brightness: int = 8, speed: int = 1) -> bool:
    hid = ctypes.windll.hid
    hid.HidD_GetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]
    hid.HidD_SetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]
    mode_byte = _MSI_MODES[mode]
    sb = ((brightness & 0x0F) << 2) | (speed & 0x03) | 0x80
    for path in _find_hid_paths("vid_1462&pid_7c95"):
        h = _open_hid(path)
        if not h:
            continue
        try:
            rep = (ctypes.c_ubyte * 185)()
            rep[0] = 0x52
            if not hid.HidD_GetFeature(h, rep, 185):
                continue
            for off in _MSI_ZONE_OFFSETS:
                rep[off] = mode_byte
                rep[off + 1] = r
                rep[off + 2] = g
                rep[off + 3] = b
                rep[off + 4] = sb
                rep[off + 5] = r
                rep[off + 6] = g
                rep[off + 7] = b
                rep[off + 8] = 0x80
            rep[184] = 0x00
            if hid.HidD_SetFeature(h, rep, 185):
                return True
        finally:
            _close_hid(h)
    return False


_POLL_CODE_TO_HZ = {0x08: 125, 0x04: 250, 0x02: 500, 0x01: 1000}
_HZ_TO_POLL_CODE = {v: k for k, v in _POLL_CODE_TO_HZ.items()}


_MOUSE_LOCK = threading.Lock()


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_size_t),
        ("InternalHigh", ctypes.c_size_t),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", ctypes.c_void_p),
    ]


def _hid_ov_io(k32: Any, h: ctypes.c_void_p, fn: Any, buf: Any, size: int, timeout_ms: int = 350) -> int:
    ev = k32.CreateEventW(None, True, False, None)
    if not ev:
        return 0
    ov = _OVERLAPPED(hEvent=ev)
    done = wintypes.DWORD(0)
    try:
        ok = fn(h, buf, size, ctypes.byref(done), ctypes.byref(ov))
        if not ok:
            if ctypes.get_last_error() != 997:  # ERROR_IO_PENDING
                return 0
            if k32.WaitForSingleObject(ev, timeout_ms) != 0:
                k32.CancelIoEx(h, ctypes.byref(ov))
                return 0
            if not k32.GetOverlappedResult(h, ctypes.byref(ov), ctypes.byref(done), False):
                return 0
        return done.value
    finally:
        k32.CloseHandle(ev)


def _ov_k32() -> Any:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateEventW.restype = ctypes.c_void_p
    k32.WriteFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_OVERLAPPED)]
    k32.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_OVERLAPPED)]
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    k32.GetOverlappedResult.argtypes = [ctypes.c_void_p, ctypes.POINTER(_OVERLAPPED), ctypes.POINTER(wintypes.DWORD), wintypes.BOOL]
    k32.CancelIoEx.argtypes = [ctypes.c_void_p, ctypes.POINTER(_OVERLAPPED)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    return k32


def _atk_xfer(h: ctypes.c_void_p, pkt: list[int], timeout_ms: int = 350) -> bytes | None:
    k32 = _ov_k32()
    full = (pkt + [0] * 16)[:16]
    full.append((0x55 - sum(full)) & 0xFF)
    arr = (ctypes.c_ubyte * 17)(*full)
    if _hid_ov_io(k32, h, k32.WriteFile, arr, 17, timeout_ms) == 0:
        return None
    resp = (ctypes.c_ubyte * 17)()
    if _hid_ov_io(k32, h, k32.ReadFile, resp, 17, timeout_ms) < 10:
        return None
    return bytes(resp)


_KB_LOCK = threading.Lock()
_KB_MODES: dict[str, tuple[int, int]] = {
    "off": (0x06, 0),
    "static": (0x06, 0),
    "breathing": (0x05, 0),
    "flashing": (0x07, 0),
    "double_flash": (0x08, 0),
    "lightning": (0x09, 0),
    "meteor": (0x0A, 0),
    "water_drop": (0x0B, 0),
    "color_ring": (0x03, 0),
    "planetary": (0x0D, 0),
    "energy": (0x0E, 0),
    "color_shift": (0x04, 1),
    "color_wave": (0x01, 0),
    "rainbow": (0x0C, 1),
    "rainbow_wave": (0x12, 1),
    "fire": (0x10, 0),
}


def _get_kb_connected() -> bool:
    return any("col04" in p.lower() for p in _find_hid_paths("vid_320f&pid_505b"))


def _evision_query(
    k32: Any,
    h: ctypes.c_void_p,
    cmd: int,
    offset: int = 0,
    data: bytes = b"",
    read_size: int = 0,
    timeout_ms: int = 350,
) -> bytes | None:
    pkt = [0] * 64
    pkt[0] = 0x04
    pkt[3] = cmd & 0xFF
    pkt[4] = len(data) if data else (read_size & 0xFF)
    pkt[5] = offset & 0xFF
    pkt[6] = (offset >> 8) & 0xFF
    for i, b in enumerate(data[:56]):
        pkt[8 + i] = b
    csum = sum(pkt[3:64]) & 0xFFFF
    pkt[1] = csum & 0xFF
    pkt[2] = (csum >> 8) & 0xFF
    arr = (ctypes.c_ubyte * 64)(*pkt)
    if _hid_ov_io(k32, h, k32.WriteFile, arr, 64, timeout_ms) == 0:
        return None
    resp = (ctypes.c_ubyte * 64)()
    if _hid_ov_io(k32, h, k32.ReadFile, resp, 64, timeout_ms) != 64:
        return None
    return bytes(resp)


def _set_kb_argb(mode: str, r: int, g: int, b: int, brightness: int = 8, speed: int = 1) -> bool:
    mode_byte, rand_flag = _KB_MODES[mode]
    kb_bright = 0 if mode == "off" else min(4, max(0, round(brightness * 4 / 10)))
    kb_speed = {0: 5, 1: 3, 2: 0}.get(speed, 3)
    k32 = _ov_k32()

    payload = bytes([
        mode_byte,
        kb_bright,
        kb_speed,
        0,
        255 if rand_flag else 0,
        r & 0xFF,
        g & 0xFF,
        b & 0xFF,
    ] + [0] * 10)

    with _KB_LOCK:
        for path in _find_hid_paths("vid_320f&pid_505b"):
            if "col04" not in path.lower():
                continue
            h = _open_hid(path, overlapped=True)
            if not h:
                continue
            try:
                if _evision_query(k32, h, 0x01) is None:
                    continue
                prof_resp = _evision_query(k32, h, 0x05, offset=0x00, read_size=1)
                if prof_resp is None:
                    _evision_query(k32, h, 0x02)
                    continue
                prof = prof_resp[8]
                if prof > 2:
                    prof = 0
                    _evision_query(k32, h, 0x06, offset=0x00, data=b"\x00")
                ok = _evision_query(k32, h, 0x06, offset=prof * 0x40 + 0x01, data=payload) is not None
                _evision_query(k32, h, 0x02)
                if ok:
                    return True
            finally:
                _close_hid(h)
    return False


def _get_win_mouse() -> dict[str, Any]:
    if os.name != "nt":
        return {"speed": 10, "accel": True, "scroll_lines": 3}
    u32 = ctypes.windll.user32
    spd = ctypes.c_int(10)
    u32.SystemParametersInfoW(0x0070, 0, ctypes.byref(spd), 0)  # SPI_GETMOUSESPEED
    params = (ctypes.c_int * 3)()
    u32.SystemParametersInfoW(0x0003, 0, params, 0)  # SPI_GETMOUSE
    lines = ctypes.c_uint(3)
    u32.SystemParametersInfoW(0x0068, 0, ctypes.byref(lines), 0)  # SPI_GETWHEELSCROLLLINES
    return {"speed": int(spd.value), "accel": bool(params[2]), "scroll_lines": int(lines.value)}


def _set_win_mouse(speed: int | None = None, accel: bool | None = None, scroll_lines: int | None = None) -> None:
    if os.name != "nt":
        return
    u32 = ctypes.windll.user32
    if speed is not None:
        u32.SystemParametersInfoW(0x0071, 0, ctypes.c_void_p(max(1, min(20, int(speed)))), 3)  # SPI_SETMOUSESPEED
    if accel is not None:
        params = (ctypes.c_int * 3)()
        u32.SystemParametersInfoW(0x0003, 0, params, 0)
        params[0] = 6 if accel else 0
        params[1] = 10 if accel else 0
        params[2] = 1 if accel else 0
        u32.SystemParametersInfoW(0x0004, 0, params, 3)  # SPI_SETMOUSE
    if scroll_lines is not None:
        u32.SystemParametersInfoW(0x0069, max(1, min(10, int(scroll_lines))), None, 3)  # SPI_SETWHEELSCROLLLINES


def _get_mouse_stats() -> dict[str, Any]:
    win_info = _get_win_mouse()
    with _MOUSE_LOCK:
        for path in _find_hid_paths("vid_373b&pid_10c9"):
            if "col05" not in path.lower():
                continue
            h = _open_hid(path, overlapped=True)
            if not h:
                continue
            try:
                bat = _atk_xfer(h, [0x08, 0x04])
                if not bat:
                    continue
                link = _atk_xfer(h, [0x08, 0x03])
                online = bool(link[6]) if link else True
                charging = bool(bat[7])
                mode = "2.4G (Sleeping)" if not online else ("2.4G + Charging" if charging else "2.4G Wireless")
                eep = _atk_xfer(h, [0x08, 0x08, 0x00, 0x00, 0x00, 0x0A])
                polling_hz = _POLL_CODE_TO_HZ.get(eep[6], 1000) if eep else 1000
                dpi_count = eep[8] if eep and 1 <= eep[8] <= 8 else 4
                dpi_stage = eep[10] if eep else 0
                return {
                    "connected": True,
                    "name": "ATK Wireless Mouse",
                    "mode": mode,
                    "online": online,
                    "battery_pct": min(100, max(0, bat[6])),
                    "charging": charging,
                    "voltage_mv": (bat[8] << 8) | bat[9],
                    "polling_hz": polling_hz,
                    "dpi_stage": dpi_stage,
                    "dpi_count": dpi_count,
                    "win": win_info,
                }
            finally:
                _close_hid(h)
    return {"connected": False, "win": win_info}


def _set_mouse_config(polling_hz: int | None = None, dpi_stage: int | None = None) -> bool:
    with _MOUSE_LOCK:
        for path in _find_hid_paths("vid_373b&pid_10c9"):
            if "col05" not in path.lower():
                continue
            h = _open_hid(path, overlapped=True)
            if not h:
                continue
            try:
                ok = True
                if polling_hz is not None:
                    code = _HZ_TO_POLL_CODE[polling_hz]
                    ok = ok and (_atk_xfer(h, [0x08, 0x07, 0x00, 0x00, 0x00, 0x02, code, (0x55 - code) & 0xFF]) is not None)
                if dpi_stage is not None:
                    ok = ok and (_atk_xfer(h, [0x08, 0x07, 0x00, 0x00, 0x04, 0x02, dpi_stage, (0x55 - dpi_stage) & 0xFF]) is not None)
                return ok
            finally:
                _close_hid(h)
    return False


def _get_disk_stats() -> dict[str, float]:
    usage = shutil.disk_usage("C:\\")
    total_gb = usage.total / (1024**3)
    used_gb = usage.used / (1024**3)
    pct = (used_gb / total_gb * 100.0) if total_gb > 0 else 0.0
    return {
        "used_gb": round(used_gb, 1),
        "total_gb": round(total_gb, 1),
        "pct": round(pct, 1),
    }


class StatsCollector:
    """Polls Windows telemetry in a background daemon thread."""

    def __init__(self, interval: float = 1.0) -> None:
        self.interval = interval
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._hostname = socket.gethostname()
        self._prev_times = _get_system_times()
        self._gpu_pdh = _GpuPdhSampler()
        self._cpu_temp_c: float | None = None
        self._last_cpu_temp_ts: float = 0.0
        self._latest = self._sample(cpu_pct=0.0)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _compute_cpu_pct(self) -> float:
        cur = _get_system_times()
        d_idle = cur[0] - self._prev_times[0]
        d_kernel = cur[1] - self._prev_times[1]
        d_user = cur[2] - self._prev_times[2]
        self._prev_times = cur
        total = d_kernel + d_user
        if total <= 0:
            return 0.0
        # Windows kernel time includes idle time
        busy = max(0, (d_kernel - d_idle) + d_user)
        return round(min(100.0, max(0.0, busy / total * 100.0)), 1)

    def _sample(self, cpu_pct: float | None = None) -> dict[str, Any]:
        now = time.time()
        if cpu_pct is None and (now - self._last_cpu_temp_ts >= 5.0):
            self._last_cpu_temp_ts = now
            self._cpu_temp_c = _get_cpu_temp_c()
        return {
            "hostname": self._hostname,
            "lan_ip": _get_lan_ip(),
            "uptime_s": int(ctypes.windll.kernel32.GetTickCount64() // 1000),
            "cpu_pct": self._compute_cpu_pct() if cpu_pct is None else cpu_pct,
            "cpu_temp_c": self._cpu_temp_c,
            "ram": _get_ram_stats(),
            "gpu": _get_gpu_stats(self._gpu_pdh.sample()),
            "disk": _get_disk_stats(),
            "volume": _get_volume_stats(),
            "ts": now,
        }

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            snap = self._sample()
            with self._lock:
                self._latest = snap

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._latest)

    def stop(self) -> None:
        self._stop.set()
        self._gpu_pdh.close()


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


_APPCOMMAND_MAP = {
    0xAD: 8,   # Volume Mute
    0xAE: 9,   # Volume Down
    0xAF: 10,  # Volume Up
    0xB0: 11,  # Media Next
    0xB1: 12,  # Media Previous
    0xB3: 14,  # Media Play/Pause
}


def _send_vk_combo(vks: list[int]) -> None:
    user32 = ctypes.windll.user32
    events: list[_INPUT] = []
    for vk in vks:
        ext = KEYEVENTF_EXTENDEDKEY if 0xAD <= vk <= 0xB3 else 0
        scan = user32.MapVirtualKeyW(vk, 0)
        events.append(_INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=ext))))
    for vk in reversed(vks):
        ext = KEYEVENTF_EXTENDEDKEY if 0xAD <= vk <= 0xB3 else 0
        scan = user32.MapVirtualKeyW(vk, 0)
        events.append(_INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=ext | KEYEVENTF_KEYUP))))
    arr = (_INPUT * len(events))(*events)
    sent = user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))
    if sent != len(events):
        if len(vks) == 1 and vks[0] in _APPCOMMAND_MAP:
            hwnd = user32.FindWindowW("Shell_TrayWnd", None) or user32.GetForegroundWindow()
            if hwnd and user32.PostMessageW(hwnd, 0x0319, hwnd, _APPCOMMAND_MAP[vks[0]] << 16):
                return
        raise RuntimeError(f"SendInput sent {sent}/{len(events)} events")


def _get_proc_name(pid: int) -> str:
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(260)
        size = wintypes.DWORD(260)
        if ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return Path(buf.value).name.lower()
        return ""
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def _toggle_app_window(match: dict[str, Any]) -> bool:
    user32 = ctypes.windll.user32
    dwmapi = ctypes.windll.dwmapi
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.PostMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

    procs = tuple(p.lower() for p in match.get("procs", ()))
    titles = tuple(t.lower() for t in match.get("titles", ()))
    classes = tuple(c.lower() for c in match.get("classes", ()))
    own_pid = os.getpid()
    found: list[int] = []

    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindow(hwnd, 4):  # GW_OWNER: skip owned helper/popup windows
            return True
        cloaked = ctypes.c_int(0)
        if dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4) == 0 and cloaked.value:
            return True
        tbuf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, tbuf, 256)
        title = tbuf.value.strip().lower()
        if not title or "start_usb" in title or "server.py" in title:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own_pid:
            return True
        cbuf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, cbuf, 128)
        cls_name = cbuf.value.lower()
        proc_name = _get_proc_name(pid.value) if procs else ""
        if (
            (procs and proc_name in procs)
            or (classes and cls_name in classes)
            or (titles and any(t in title for t in titles))
        ):
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(enum_proc(_cb), 0)
    if not found:
        return False
    hwnd = found[0]
    if user32.IsIconic(hwnd):
        user32.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
    else:
        user32.ShowWindowAsync(hwnd, 6)  # SW_MINIMIZE
        user32.PostMessageW(hwnd, 0x0112, 0xF020, 0)  # WM_SYSCOMMAND, SC_MINIMIZE
    return True


_PROTECTED_PROCS = {
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "searchhost.exe",
    "textinputhost.exe",
    "lockapp.exe",
    "adb.exe",
}


def _iter_user_windows() -> list[tuple[int, int, str, str]]:
    user32 = ctypes.windll.user32
    own_pids = {os.getpid(), os.getppid()}
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    out: list[tuple[int, int, str, str]] = []

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        tbuf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, tbuf, 256)
        title = tbuf.value.strip()
        if not title:
            return True
        tl = title.lower()
        if "start_usb" in tl or "server.py" in tl:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value <= 4 or pid.value in own_pids:
            return True
        proc_name = _get_proc_name(pid.value)
        if proc_name in _PROTECTED_PROCS:
            return True
        if proc_name == "explorer.exe":
            cbuf = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hwnd, cbuf, 128)
            if cbuf.value.lower() != "cabinetwclass":
                return True
        out.append((hwnd, pid.value, proc_name, title))
        return True

    user32.EnumWindows(enum_proc(_cb), 0)
    return out


def _list_open_apps() -> list[dict[str, Any]]:
    apps: dict[int, dict[str, Any]] = {}
    for _hwnd, pid, proc_name, title in _iter_user_windows():
        if pid in apps:
            continue
        name = proc_name.removesuffix(".exe").capitalize() if proc_name else f"App {pid}"
        apps[pid] = {"pid": pid, "name": name, "title": title}
    return list(apps.values())


def _end_app_task(target_pid: int) -> str:
    if target_pid <= 4 or target_pid in (os.getpid(), os.getppid()):
        return "forbidden"
    proc_name = _get_proc_name(target_pid)
    if proc_name in _PROTECTED_PROCS:
        return "forbidden"
    if proc_name == "explorer.exe":
        closed = False
        for hwnd, pid, _pn, _title in _iter_user_windows():
            if pid == target_pid:
                ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
                closed = True
        return "ok" if closed else "not_found"
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    h = k32.OpenProcess(0x0001, False, target_pid)  # PROCESS_TERMINATE
    if not h:
        return "not_found"
    try:
        return "ok" if k32.TerminateProcess(h, 0) else "not_found"
    finally:
        k32.CloseHandle(h)


def _end_all_tasks() -> None:
    user32 = ctypes.windll.user32
    for hwnd, _pid, _proc_name, _title in _iter_user_windows():
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE


def _clean_ram() -> str:
    before_gb = _get_ram_stats()["used_gb"]
    psapi = ctypes.windll.psapi
    k32 = ctypes.windll.kernel32
    pids = (wintypes.DWORD * 2048)()
    cb_needed = wintypes.DWORD(0)
    trimmed = 0
    if psapi.EnumProcesses(ctypes.byref(pids), ctypes.sizeof(pids), ctypes.byref(cb_needed)):
        count = cb_needed.value // ctypes.sizeof(wintypes.DWORD)
        for i in range(count):
            pid = pids[i]
            if pid <= 4:
                continue
            h = k32.OpenProcess(0x0500, False, pid)
            if h:
                if psapi.EmptyWorkingSet(h):
                    trimmed += 1
                k32.CloseHandle(h)
    after_gb = _get_ram_stats()["used_gb"]
    freed_mb = max(0, int(round((before_gb - after_gb) * 1024)))
    return f"RAM cleaned: freed {freed_mb} MB ({trimmed} procs)"


def execute_button(button_id: str) -> str | None:
    btn = BUTTON_MAP[button_id]
    kind = btn["kind"]
    payload = btn["payload"]
    if kind in ("startfile", "uri", "terminal") and "match" in btn:
        if _toggle_app_window(btn["match"]):
            return None
    if kind == "vk":
        _send_vk_combo(payload)
    elif kind == "lock":
        ctypes.windll.user32.LockWorkStation()
    elif kind == "end_all":
        _end_all_tasks()
    elif kind == "ram_clean":
        return _clean_ram()
    elif kind == "uri":
        os.startfile(payload)
    elif kind == "desktop":
        _send_vk_combo([0x5B, 0x44])
    elif kind == "terminal":
        subprocess.Popen(
            ["powershell.exe"],
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
    elif kind == "volume":
        _adjust_volume(payload)
    elif kind == "power":
        if payload == "restart":
            subprocess.Popen(["shutdown.exe", "/r", "/t", "0"], shell=False, creationflags=_NO_WIN)
        elif payload == "shutdown":
            subprocess.Popen(["shutdown.exe", "/s", "/t", "0"], shell=False, creationflags=_NO_WIN)
        elif payload == "fedora":
            ps_cmd = (
                "$out = bcdedit /enum firmware | Out-String; "
                "if ($out -match '(?is)identifier\\s+(\\{[0-9a-f-]+\\})[^\\r\\n]*[\\r\\n]+(?:(?!identifier).)*?description\\s+[^\\r\\n]*fedora') { "
                "bcdedit /set '{fwbootmgr}' bootsequence $matches[1]; shutdown /r /t 0 "
                "} else { shutdown /r /fw /t 0 }"
            )
            ctypes.windll.shell32.ShellExecuteW(
                None, "runas", "powershell.exe", f'-NoProfile -Command "{ps_cmd}"', None, 0
            )
    elif kind == "startfile":
        for exe in payload:
            try:
                os.startfile(exe)
                return None
            except OSError:
                continue
        return "App not installed on this PC"
    else:
        raise ValueError(f"Unsupported action kind: {kind}")


_SMTC_PS_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IInputStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$asStream = [System.IO.WindowsRuntimeStreamExtensions].GetMethod('AsStreamForRead', [type[]]@([Windows.Storage.Streams.IInputStream]))
$mgr = $asTask.MakeGenericMethod([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]).Invoke($null, @([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync())).GetAwaiter().GetResult()
$lastKey = ""
while ($null -ne ($line = [Console]::In.ReadLine())) {
  if ([string]::IsNullOrWhiteSpace($line)) { continue }
  try {
    $req = $line | ConvertFrom-Json
    $s = $mgr.GetCurrentSession()
    if ($null -eq $s) {
      $all = $mgr.GetSessions()
      if ($all.Count -gt 0) { $s = $all[0] }
    }
    if ($req.cmd -eq "get") {
      if ($null -eq $s) {
        $lastKey = ""
        Write-Output '{"active":false}'
        continue
      }
      $p = $asTask.MakeGenericMethod([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]).Invoke($null, @($s.TryGetMediaPropertiesAsync())).GetAwaiter().GetResult()
      $pb = $s.GetPlaybackInfo()
      $tl = $s.GetTimelineProperties()
      $posSec = $tl.Position.TotalSeconds
      if ([string]$pb.PlaybackStatus -eq "Playing" -and $tl.LastUpdatedTime.Year -gt 2000) {
        $elapsed = ([DateTimeOffset]::UtcNow - $tl.LastUpdatedTime).TotalSeconds
        if ($elapsed -gt 0 -and $elapsed -lt 3600) { $posSec += $elapsed }
      }
      $durSec = [Math]::Max(0, $tl.EndTime.TotalSeconds - $tl.StartTime.TotalSeconds)
      $posRel = [Math]::Max(0, $posSec - $tl.StartTime.TotalSeconds)
      if ($durSec -gt 0 -and $posRel -gt $durSec) { $posRel = $durSec }
      $key = "$($p.Title)|$($p.Artist)|$($s.SourceAppUserModelId)"
      $hasThumb = ($null -ne $p.Thumbnail)
      $obj = @{
        active = $true
        title = [string]$p.Title
        artist = [string]$p.Artist
        album = [string]$p.AlbumTitle
        app = [string]$s.SourceAppUserModelId
        status = [string]$pb.PlaybackStatus
        pos = [int][Math]::Floor($posRel)
        dur = [int][Math]::Floor($durSec)
        can_seek = [bool]$pb.Controls.IsPlaybackPositionEnabled
        has_thumb = $hasThumb
      }
      if ($hasThumb -and ($key -ne $lastKey)) {
        try {
          $stream = $asTask.MakeGenericMethod([Windows.Storage.Streams.IRandomAccessStreamWithContentType]).Invoke($null, @($p.Thumbnail.OpenReadAsync())).GetAwaiter().GetResult()
          $net = $asStream.Invoke($null, @($stream))
          $ms = New-Object System.IO.MemoryStream
          $net.CopyTo($ms)
          $obj["thumb_b64"] = [Convert]::ToBase64String($ms.ToArray())
          $net.Dispose(); $ms.Dispose()
          $lastKey = $key
        } catch { }
      } elseif (-not $hasThumb) {
        $lastKey = ""
      }
      Write-Output ($obj | ConvertTo-Json -Compress)
    } elseif ($null -eq $s) {
      Write-Output '{"ok":false}'
    } elseif ($req.cmd -eq "play_pause") {
      $null = $asTask.MakeGenericMethod([bool]).Invoke($null, @($s.TryTogglePlayPauseAsync())).GetAwaiter().GetResult()
      Write-Output '{"ok":true}'
    } elseif ($req.cmd -eq "next") {
      $null = $asTask.MakeGenericMethod([bool]).Invoke($null, @($s.TrySkipNextAsync())).GetAwaiter().GetResult()
      Write-Output '{"ok":true}'
    } elseif ($req.cmd -eq "prev") {
      $null = $asTask.MakeGenericMethod([bool]).Invoke($null, @($s.TrySkipPreviousAsync())).GetAwaiter().GetResult()
      Write-Output '{"ok":true}'
    } elseif ($req.cmd -eq "stop") {
      $null = $asTask.MakeGenericMethod([bool]).Invoke($null, @($s.TryStopAsync())).GetAwaiter().GetResult()
      Write-Output '{"ok":true}'
    } elseif ($req.cmd -eq "seek") {
      $tlSeek = $s.GetTimelineProperties()
      $ticks = $tlSeek.StartTime.Ticks + ([int64]$req.pos * 10000000)
      $null = $asTask.MakeGenericMethod([bool]).Invoke($null, @($s.TryChangePlaybackPositionAsync($ticks))).GetAwaiter().GetResult()
      Write-Output '{"ok":true}'
    } else {
      Write-Output '{"ok":false}'
    }
  } catch {
    Write-Output '{"active":false,"ok":false}'
  }
}
"""


def _friendly_media_app(app_id: str) -> str:
    low = (app_id or "").lower()
    if not low:
        return "Media"
    if "agimnkijcamfeangaknmldooml" in low or "youtube" in low:
        return "YouTube"
    if "spotify" in low:
        return "Spotify"
    if "chrome" in low:
        return "Chrome"
    if "msedge" in low or "edge" in low:
        return "Edge"
    if "firefox" in low:
        return "Firefox"
    if "vlc" in low:
        return "VLC"
    if "music" in low or "zune" in low:
        return "Media Player"
    base = app_id.rsplit("\\", 1)[-1].rsplit("/", 1)[-1].split("!")[0]
    if base.lower().endswith(".exe"):
        base = base[:-4]
    return base.title() if base else "Media"


class _SmtcWorker:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._thumb_bytes: bytes = b""
        self._thumb_id: str = ""
        self._last_pos: int = 0
        self._last_dur: int = 0
        atexit.register(self.close)

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass

    def _ensure_proc(self) -> subprocess.Popen[str] | None:
        if os.name != "nt":
            return None
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        enc = base64.b64encode(_SMTC_PS_SCRIPT.encode("utf-16le")).decode("ascii")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=flags,
            bufsize=1,
        )
        return self._proc

    def _rpc(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            proc = self._ensure_proc()
            if proc is None or proc.stdin is None or proc.stdout is None:
                return {"active": False, "ok": False}
            try:
                proc.stdin.write(json.dumps(payload) + "\n")
                proc.stdin.flush()
                line = proc.stdout.readline()
                if not line:
                    self.close()
                    return {"active": False, "ok": False}
                return json.loads(line)
            except Exception:
                self.close()
                return {"active": False, "ok": False}

    def get_state(self) -> dict[str, Any]:
        res = self._rpc({"cmd": "get"})
        if not res.get("active"):
            self._thumb_bytes = b""
            self._thumb_id = ""
            self._last_pos = 0
            self._last_dur = 0
            return {
                "active": False,
                "title": "",
                "artist": "",
                "album": "",
                "app": "Idle",
                "status": "Closed",
                "pos": 0,
                "dur": 0,
                "can_seek": False,
                "thumb_id": "",
            }
        if not res.get("has_thumb"):
            self._thumb_bytes = b""
            self._thumb_id = ""
        elif "thumb_b64" in res:
            try:
                raw = base64.b64decode(res["thumb_b64"])
                self._thumb_bytes = raw
                self._thumb_id = hashlib.sha1(raw).hexdigest()[:12]
            except Exception:
                self._thumb_bytes = b""
                self._thumb_id = ""
        pos = max(0, int(res.get("pos") or 0))
        dur = max(0, int(res.get("dur") or 0))
        self._last_pos = pos
        self._last_dur = dur
        return {
            "active": True,
            "title": (res.get("title") or "Unknown Title").strip(),
            "artist": (res.get("artist") or "").strip(),
            "album": (res.get("album") or "").strip(),
            "app": _friendly_media_app(res.get("app") or ""),
            "status": res.get("status") or "Paused",
            "pos": pos,
            "dur": dur,
            "can_seek": bool(res.get("can_seek")),
            "thumb_id": self._thumb_id,
        }

    def get_thumb(self) -> bytes:
        return self._thumb_bytes

    def control(self, action: str, pos: int | None = None) -> bool:
        if action == "skip_fwd":
            target = self._last_pos + 10
            if self._last_dur > 0:
                target = min(self._last_dur, target)
            return bool(self._rpc({"cmd": "seek", "pos": target}).get("ok"))
        if action == "skip_back":
            target = max(0, self._last_pos - 10)
            return bool(self._rpc({"cmd": "seek", "pos": target}).get("ok"))
        if action == "seek":
            return bool(self._rpc({"cmd": "seek", "pos": max(0, int(pos or 0))}).get("ok"))
        res = self._rpc({"cmd": action})
        if res.get("ok"):
            return True
        vk_map = {"play_pause": 0xB3, "next": 0xB0, "prev": 0xB1}
        if action in vk_map:
            _send_vk([vk_map[action]])
            return True
        return False


_SMTC = _SmtcWorker()


class DeckServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def __init__(self, server_address: tuple[str, int], collector: StatsCollector) -> None:
        self.collector = collector
        super().__init__(server_address, DeckHandler)


class DeckHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_bytes(self, status: int, content_type: str, data: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, status: int, obj: Any) -> None:
        self._send_bytes(status, "application/json; charset=utf-8", json.dumps(obj).encode("utf-8"))

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            ui_path = APP_DIR / "ui.html"
            if ui_path.is_file():
                self._send_bytes(200, "text/html; charset=utf-8", ui_path.read_bytes())
            else:
                self._send_json(404, {"error": "ui.html not found"})
            return
        if path == "/avatar.jpg":
            av_path = APP_DIR / "avatar.jpg"
            if av_path.is_file():
                self._send_bytes(200, "image/jpeg", av_path.read_bytes())
            else:
                self._send_json(404, {"error": "avatar.jpg not found"})
            return
        if path == "/icon.png":
            ic_path = APP_DIR / "icon.png"
            if ic_path.is_file():
                self._send_bytes(200, "image/png", ic_path.read_bytes())
            else:
                self._send_json(404, {"error": "icon.png not found"})
            return
        if path == "/api/buttons":
            self._send_json(200, {"buttons": PUBLIC_BUTTONS})
        elif path == "/api/stats":
            self._send_json(200, self.server.collector.snapshot())
        elif path == "/api/audio":
            self._send_json(200, {
                "master": _get_volume_stats(0) or {"pct": 0, "muted": False},
                "apps": _list_audio_sessions(0),
                "mic": _get_volume_stats(1) or {"pct": 0, "muted": False},
                "mic_apps": _list_audio_sessions(1),
            })
        elif path == "/api/rgb":
            st = _get_msi_argb_status()
            st["kb_connected"] = _get_kb_connected()
            self._send_json(200, st)
        elif path == "/api/mouse":
            self._send_json(200, _get_mouse_stats())
        elif path == "/api/tasks":
            self._send_json(200, {"tasks": _list_open_apps()})
        elif path == "/api/media":
            self._send_json(200, _SMTC.get_state())
        elif path == "/api/media/thumb":
            data = _SMTC.get_thumb()
            if not data:
                self._send_json(404, {"error": "no thumbnail"})
            else:
                ctype = "image/jpeg" if data[:2] == b"\xff\xd8" else "image/png"
                self._send_bytes(200, ctype, data)
        else:
            self._send_json(404, {"error": "not found"})

    def _read_json_body(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "invalid content-length"})
            return None
        if length <= 0 or length > 4096:
            self._send_json(400, {"error": "invalid payload size"})
            return None
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "invalid json"})
            return None
        if not isinstance(body, dict):
            self._send_json(400, {"error": "json object required"})
            return None
        return body

    def _handle_audio_post(self, body: dict[str, Any]) -> None:
        target = body.get("target")
        if target not in ("master", "app", "mic", "mic_app"):
            self._send_json(400, {"error": "invalid target"})
            return
        pct = body.get("pct")
        if pct is not None:
            if not isinstance(pct, (int, float)) or isinstance(pct, bool) or not (0 <= pct <= 100):
                self._send_json(400, {"error": "pct must be 0..100"})
                return
            pct = int(round(pct))
        mute = body.get("mute")
        if mute is not None and not isinstance(mute, bool):
            self._send_json(400, {"error": "mute must be boolean"})
            return
        if target == "master":
            _set_master_volume(pct=pct, mute=mute)
            self._send_json(200, {"ok": True})
            return
        if target == "mic":
            _set_mic_volume(pct=pct, mute=mute)
            self._send_json(200, {"ok": True})
            return
        pid = body.get("pid")
        if not isinstance(pid, int) or isinstance(pid, bool) or pid < 0:
            self._send_json(400, {"error": "invalid pid"})
            return
        data_flow = 1 if target == "mic_app" else 0
        if not _set_app_volume(pid, pct=pct, mute=mute, data_flow=data_flow):
            self._send_json(404, {"error": "audio session not found"})
            return
        self._send_json(200, {"ok": True})

    def _handle_rgb_post(self, body: dict[str, Any]) -> None:
        target = body.get("target", "both")
        if target not in ("both", "fans", "keyboard"):
            self._send_json(400, {"error": "invalid target"})
            return
        mode = body.get("mode")
        if not isinstance(mode, str) or mode not in _MSI_MODES:
            self._send_json(400, {"error": "invalid mode"})
            return
        r = body.get("r", 0)
        g = body.get("g", 117)
        b = body.get("b", 255)
        brightness = body.get("brightness", 8)
        speed = body.get("speed", 1)
        for val, hi, name in ((r, 255, "r"), (g, 255, "g"), (b, 255, "b"), (brightness, 10, "brightness"), (speed, 2, "speed")):
            if not isinstance(val, int) or isinstance(val, bool) or not (0 <= val <= hi):
                self._send_json(400, {"error": f"{name} must be 0..{hi}"})
                return
        ok_fans = _set_msi_argb(mode, r, g, b, brightness, speed) if target in ("both", "fans") else False
        ok_kb = _set_kb_argb(mode, r, g, b, brightness, speed) if target in ("both", "keyboard") else False
        if not (ok_fans or ok_kb):
            self._send_json(404, {"error": "No matching RGB device found"})
            return
        self._send_json(200, {"ok": True, "fans": ok_fans, "keyboard": ok_kb})

    def _handle_mouse_post(self, body: dict[str, Any]) -> None:
        speed = body.get("speed")
        if speed is not None and (not isinstance(speed, int) or isinstance(speed, bool) or not (1 <= speed <= 20)):
            self._send_json(400, {"error": "speed must be 1..20"})
            return
        accel = body.get("accel")
        if accel is not None and not isinstance(accel, bool):
            self._send_json(400, {"error": "accel must be bool"})
            return
        scroll_lines = body.get("scroll_lines")
        if scroll_lines is not None and (not isinstance(scroll_lines, int) or isinstance(scroll_lines, bool) or not (1 <= scroll_lines <= 10)):
            self._send_json(400, {"error": "scroll_lines must be 1..10"})
            return
        if speed is not None or accel is not None or scroll_lines is not None:
            _set_win_mouse(speed=speed, accel=accel, scroll_lines=scroll_lines)
            self._send_json(200, {"ok": True})
            return

        polling_hz = body.get("polling_hz")
        if polling_hz is not None:
            if not isinstance(polling_hz, int) or isinstance(polling_hz, bool) or polling_hz not in _HZ_TO_POLL_CODE:
                self._send_json(400, {"error": "polling_hz must be 125, 250, 500, or 1000"})
                return
        dpi_stage = body.get("dpi_stage")
        if dpi_stage is not None:
            if not isinstance(dpi_stage, int) or isinstance(dpi_stage, bool) or not (0 <= dpi_stage <= 3):
                self._send_json(400, {"error": "dpi_stage must be 0..3"})
                return
        if polling_hz is None and dpi_stage is None:
            self._send_json(400, {"error": "mouse setting required"})
            return
        if not _set_mouse_config(polling_hz=polling_hz, dpi_stage=dpi_stage):
            self._send_json(404, {"error": "ATK mouse not found"})
            return
        self._send_json(200, {"ok": True})

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/api/audio":
            body = self._read_json_body()
            if body is not None:
                self._handle_audio_post(body)
            return
        if path == "/api/rgb":
            body = self._read_json_body()
            if body is not None:
                self._handle_rgb_post(body)
            return
        if path == "/api/mouse":
            body = self._read_json_body()
            if body is not None:
                self._handle_mouse_post(body)
            return
        if path == "/api/media":
            body = self._read_json_body()
            if body is None:
                return
            action = body.get("action")
            if action not in ("play_pause", "next", "prev", "stop", "seek", "skip_fwd", "skip_back"):
                self._send_json(400, {"error": "invalid media action"})
                return
            pos = body.get("pos")
            if action == "seek":
                if not isinstance(pos, int) or isinstance(pos, bool) or pos < 0:
                    self._send_json(400, {"error": "pos must be >= 0"})
                    return
            _SMTC.control(action, pos=pos)
            self._send_json(200, {"ok": True})
            return
        if path == "/api/tasks/end":
            body = self._read_json_body()
            if body is None:
                return
            pid = body.get("pid")
            if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
                self._send_json(400, {"error": "invalid pid"})
                return
            res = _end_app_task(pid)
            if res == "forbidden":
                self._send_json(403, {"error": "protected process"})
                return
            if res == "not_found":
                self._send_json(404, {"error": "process not found"})
                return
            self._send_json(200, {"ok": True})
            return
        if path != "/api/action":
            self._send_json(404, {"error": "not found"})
            return
        body = self._read_json_body()
        if body is None:
            return
        btn_id = body.get("id")
        if not isinstance(btn_id, str) or btn_id not in BUTTON_MAP:
            self._send_json(404, {"error": "unknown button id"})
            return
        try:
            msg = execute_button(btn_id)
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})
            return
        resp: dict[str, Any] = {"ok": True, "id": btn_id}
        if msg:
            resp["message"] = msg
        self._send_json(200, resp)


def create_server(host: str = "0.0.0.0", port: int = 8765) -> DeckServer:
    collector = StatsCollector(interval=1.0)
    return DeckServer((host, port), collector)


def _get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def _has_authorized_adb_device() -> bool:
    res = subprocess.run(
        ["adb", "devices"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
        creationflags=_NO_WIN,
    )
    lines = [ln.strip() for ln in res.stdout.splitlines()[1:] if ln.strip()]
    return any(ln.endswith("\tdevice") or ln.endswith(" device") for ln in lines)


def _ensure_adb_reverse(port: int) -> bool:
    rev_list = subprocess.run(
        ["adb", "reverse", "--list"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
        creationflags=_NO_WIN,
    )
    rule = f"tcp:{port}"
    if rev_list.returncode == 0 and rule in rev_list.stdout:
        return True
    rev = subprocess.run(
        ["adb", "reverse", rule, rule],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
        creationflags=_NO_WIN,
    )
    return rev.returncode == 0


def _adb_watch_loop(port: int, stop_event: threading.Event, open_phone: bool) -> None:
    opened = False
    while not stop_event.is_set():
        try:
            if not _has_authorized_adb_device():
                opened = False
            elif _ensure_adb_reverse(port):
                if open_phone and not opened:
                    subprocess.run(
                        ["adb", "shell", "am", "start", "-n", "com.mio.pcdeck/.MainActivity"],
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                        creationflags=_NO_WIN,
                    )
                    opened = True
        except (OSError, subprocess.TimeoutExpired):
            pass
        stop_event.wait(5.0)


def main() -> None:
    parser = argparse.ArgumentParser(description="PC Dashboard + Stream Deck API server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open-phone", action="store_true", help="Launch PC Deck Android app via ADB")
    args = parser.parse_args()

    try:
        srv = create_server(args.host, args.port)
    except OSError:
        return
    if sys.stdout is not None:
        print(f"PC Deck API listening on http://{args.host}:{args.port} (USB: 127.0.0.1:{args.port} | Wi-Fi: {_get_lan_ip()}:{args.port})")

    adb_stop = threading.Event()
    adb_thread = threading.Thread(
        target=_adb_watch_loop, args=(args.port, adb_stop, args.open_phone), daemon=True
    )
    adb_thread.start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        adb_stop.set()
        srv.collector.stop()
        srv.server_close()


if __name__ == "__main__":
    main()
