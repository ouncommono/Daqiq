"""Zero-Qt pure Win32 / CLI UI for Daqiq-Troubleshooter.exe (v5.1.6).

Uses ONLY Python standard library + native Win32 APIs (``user32.CreateWindowExW`` with
``WS_EX_LAYOUTRTL``, GDI typography, and 100% Persian horizontally-centered bottom buttons).
Strictly ZERO imports from Qt (PySide6/PyQt), tkinter, main, database, licensing, utils, or ui.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .core import (
    TroubleshootingPlan,
    discover_troubleshooting_targets,
    execute_troubleshooting_reset,
    find_running_daqiq_pids,
    terminate_running_daqiq,
)

# Canonical Persian button labels (preserved as defaults)
BTN_AUTO_CLOSE = "بستن خودکار و ادامه"
BTN_RECHECK = "بررسی مجدد"
BTN_START_RESET = "شروع پاک‌سازی امن"
BTN_KEEP_DBS = "نگهداری پایگاه‌های داده (توصیه‌شده)"
BTN_DELETE_DBS = "حذف پایگاه‌های داده فعال"
BTN_CONFIRM_DELETE_DBS = "تأیید حذف پایگاه‌های داده"
BTN_CANCEL = "انصراف"
BTN_CLOSE = "بستن"
BTN_OK = "تأیید و بستن"

_TS_LABELS: Dict[str, Dict[str, str]] = {
    "fa": {
        "btn_auto_close": BTN_AUTO_CLOSE,
        "btn_recheck": BTN_RECHECK,
        "btn_start_reset": BTN_START_RESET,
        "btn_keep_dbs": BTN_KEEP_DBS,
        "btn_delete_dbs": BTN_DELETE_DBS,
        "btn_confirm_delete_dbs": BTN_CONFIRM_DELETE_DBS,
        "btn_cancel": BTN_CANCEL,
        "btn_close": BTN_CLOSE,
        "btn_ok": BTN_OK,
        "running_title": "بستن برنامه دقیق پیش از بازنشانی",
        "running_body": (
            "نرم‌افزار حسابداری دقیق در حال اجرا است (شناسه پردازش: {pids}).\n\n"
            "برای جلوگیری از آسیب به فایل‌ها، پیش از بازنشانی باید برنامه دقیق بسته شود.\n"
            "می‌توانید برنامه را به‌صورت خودکار ببندید یا پس از بستن دستی، گزینه «بررسی مجدد» را بزنید."
        ),
        "close_err_title": "خطا در بستن برنامه دقیق",
        "close_err_body": "بستن خودکار برخی پردازش‌های دقیق ممکن نشد.\nلطفاً نرم‌افزار دقیق را به‌صورت دستی ببندید و دوباره تلاش کنید.",
        "summary_hdr": "ابزار مستقل عیب‌یابی و بازنشانی کامل دقیق (بدون وابستگی به Qt)",
        "cfg_found": "• فایل‌های پیکربندی شناسایی‌شده: {n}",
        "cache_found": "• پوشه/فایل‌های کش و گزارش خطا: {n}",
        "runtime_found": "• پوشه‌های موقت اجرا: {n}",
        "lic_found": "• فایل‌ها و لنگرهای لایسنس برای بازنشانی کامل: {n}",
        "db_found": "• فایل‌های پایگاه داده فعال یافت‌شده: {n}",
        "bk_protect": (
            "• حفاظت کامل از پشتیبان‌ها: {dirs} پوشه پشتیبان و {files} فایل پشتیبان "
            "(دستی و خودکار، مسیر پیش‌فرض و سفارشی) به‌طور کامل حفظ می‌شوند و به هیچ عنوان حذف نخواهند شد."
        ),
        "summary_q": "آیا مایل به شروع بازنشانی کامل برنامه (پاک‌سازی پیکربندی، کش و لایسنس) هستید؟",
        "summary_title": "عیب‌یابی و بازنشانی امن دقیق",
        "db_title": "وضعیت فایل‌های پایگاه داده",
        "db_body": (
            "تعداد {n} فایل پایگاه داده فعال شناسایی شد.\n\n"
            "لطفاً وضعیت فایل‌های پایگاه داده فعال را مشخص کنید.\n"
            "(توجه: تمامی پشتیبان‌های دستی و خودکار در هر دو حالت کاملاً حفظ می‌شوند.)"
        ),
        "del_confirm_title": "تأیید نهایی حذف پایگاه داده",
        "del_confirm_body": (
            "آیا مطمئن هستید که فایل‌های فعال پایگاه داده حذف شوند؟\n"
            "پشتیبان‌های دستی و خودکار در مسیر پیش‌فرض و مسیر سفارشی دست‌نخورده باقی می‌مانند."
        ),
        "aborted_title": "عملیات متوقف شد",
        "done_title": "پایان پاک‌سازی و بازنشانی دقیق",
        "done_hdr": "بازنشانی با موفقیت کامل انجام شد:",
        "done_cfg": "• پیکربندی‌های پاک‌شده: {n}",
        "done_cache": "• کش‌های پاک‌شده: {n}",
        "done_runtime": "• پوشه‌های موقت پاک‌شده: {n}",
        "done_lic": "• فایل‌ها و لنگرهای لایسنس پاک‌شده: {n}",
        "done_db": "• پایگاه‌های داده حذف‌شده: {n}",
        "done_bk": "• پشتیبان‌های محافظت‌شده (بدون تغییر): {n}",
        "warnings": "هشدارها:",
    },
    "en": {
        "btn_auto_close": "Auto-Close & Continue",
        "btn_recheck": "Recheck",
        "btn_start_reset": "Start Safe Reset",
        "btn_keep_dbs": "Keep Databases (Recommended)",
        "btn_delete_dbs": "Delete Active Databases",
        "btn_confirm_delete_dbs": "Confirm Delete Databases",
        "btn_cancel": "Cancel",
        "btn_close": "Close",
        "btn_ok": "OK & Close",
        "running_title": "Close Daqiq Before Reset",
        "running_body": (
            "Daqiq Accounting is currently running (PID: {pids}).\n\n"
            "To prevent file corruption, Daqiq must be closed before resetting.\n"
            "You can close it automatically below or close it manually and click Recheck."
        ),
        "close_err_title": "Failed to Close Daqiq",
        "close_err_body": "Some Daqiq processes could not be closed automatically.\nPlease close Daqiq manually and try again.",
        "summary_hdr": "Standalone Zero-Qt Daqiq Troubleshooter & Safe Reset Tool",
        "cfg_found": "- Configuration files detected: {n}",
        "cache_found": "- Cache & diagnostic log items: {n}",
        "runtime_found": "- Temporary runtime directories: {n}",
        "lic_found": "- License & clock anchor files to reset: {n}",
        "db_found": "- Active database files detected: {n}",
        "bk_protect": (
            "- Backup Protection: {dirs} backup folders and {files} backup files "
            "(manual & automatic, default & custom locations) are unconditionally preserved and never deleted."
        ),
        "summary_q": "Do you want to start a safe reset (clearing configuration, caches, and license state)?",
        "summary_title": "Daqiq Safe Troubleshooting & Reset",
        "db_title": "Active Database Files",
        "db_body": (
            "{n} active database file(s) detected.\n\n"
            "Choose how to handle active databases.\n"
            "(Note: all manual and automatic backups remain completely untouched in either option.)"
        ),
        "del_confirm_title": "Confirm Database Deletion",
        "del_confirm_body": (
            "Are you sure you want to delete active database files?\n"
            "All backups in default and custom folders remain untouched."
        ),
        "aborted_title": "Operation Stopped",
        "done_title": "Daqiq Reset Completed",
        "done_hdr": "Reset completed cleanly:",
        "done_cfg": "- Configs removed: {n}",
        "done_cache": "- Caches removed: {n}",
        "done_runtime": "- Runtime dirs removed: {n}",
        "done_lic": "- License & anchor files removed: {n}",
        "done_db": "- Active databases deleted: {n}",
        "done_bk": "- Protected backups preserved untouched: {n}",
        "warnings": "Warnings:",
    },
}


def detect_troubleshooter_lang(explicit_lang: Optional[str] = None) -> str:
    """Resolve UI language ('fa' or 'en') from CLI override or local app_config.json (stdlib only)."""
    if explicit_lang:
        return "en" if str(explicit_lang).strip().lower() in ("en", "english") else "fa"
    candidates: List[Path] = []
    try:
        onefile_bin = os.environ.get("NUITKA_ONEFILE_BINARY", "").strip()
        if onefile_bin:
            candidates.append(Path(onefile_bin).expanduser().resolve().parent / "app_config.json")
        if sys.argv and sys.argv[0]:
            candidates.append(Path(sys.argv[0]).expanduser().resolve().parent / "app_config.json")
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "app_config.json")
    except Exception:
        pass
    for env_k in ("LOCALAPPDATA", "APPDATA", "PROGRAMDATA"):
        val = os.environ.get(env_k)
        if val:
            candidates.append(Path(val) / "Daqiq" / "app_config.json")
    for p in candidates:
        try:
            if p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    raw_l = str(data.get("language") or "fa").strip().lower()
                    return "en" if raw_l in ("en", "english") else "fa"
        except Exception:
            continue
    return "fa"


def _ts_txt(lang: str, key: str, **kwargs) -> str:
    lk = "en" if str(lang or "fa").lower() == "en" else "fa"
    tmpl = _TS_LABELS[lk].get(key, _TS_LABELS["fa"].get(key, key))
    return tmpl.format(**kwargs) if kwargs else tmpl


def compute_centered_button_rects(
    client_width: int,
    client_height: int,
    button_labels: Sequence[str],
    *,
    button_height: int = 34,
    gap: int = 12,
    bottom_margin: int = 16,
) -> List[Dict[str, int]]:
    """Compute horizontally centered Win32 bottom button geometry in RTL coordinates."""
    labels = [str(lbl or "").strip() for lbl in (button_labels or [])]
    if not labels:
        return []
    widths = [max(108, min(250, len(lbl) * 8 + 34)) for lbl in labels]
    total_w = sum(widths) + gap * max(0, len(widths) - 1)
    if total_w > client_width - 24 and len(widths) > 0:
        scale = max(60, client_width - 24 - gap * max(0, len(widths) - 1)) / max(1, sum(widths))
        widths = [max(72, int(w * scale)) for w in widths]
        total_w = sum(widths) + gap * max(0, len(widths) - 1)

    x_cursor = max(12, (client_width - total_w) // 2)
    y_pos = max(12, client_height - bottom_margin - button_height)
    rects: List[Dict[str, int]] = []
    for idx, (lbl, w) in enumerate(zip(labels, widths)):
        rects.append({
            "index": idx,
            "label": lbl,
            "x": int(x_cursor),
            "y": int(y_pos),
            "w": int(w),
            "h": int(button_height),
        })
        x_cursor += w + gap
    return rects


def show_native_persian_dialog(
    title: str,
    body_text: str,
    buttons: Sequence[Tuple[str, str]],
    *,
    width: int = 560,
    min_height: int = 240,
    lang: str = "fa",
) -> str:
    """Render a native pure-Win32 RTL/LTR dialog with horizontally-centered bottom buttons."""
    if sys.platform != "win32" or not hasattr(ctypes, "windll"):
        print(f"[{title}]\n{body_text}")
        return next(
            (k for k, _lbl in buttons if k in ("cancel", "close", "ok")),
            buttons[-1][0] if buttons else "cancel",
        )

    from ctypes import wintypes

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    kernel32 = ctypes.windll.kernel32

    WNDPROC = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HICON),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]

    class MSG(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("message", wintypes.UINT),
            ("wParam", wintypes.WPARAM),
            ("lParam", wintypes.LPARAM),
            ("time", wintypes.DWORD),
            ("pt", wintypes.POINT),
        ]

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    user32.UnregisterClassW.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.IsDialogMessageW.argtypes = [wintypes.HWND, ctypes.POINTER(MSG)]
    user32.IsDialogMessageW.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
    user32.DispatchMessageW.restype = ctypes.c_ssize_t
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetClientRect.restype = wintypes.BOOL
    user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    user32.LoadCursorW.restype = wintypes.HICON
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, ctypes.c_void_p, wintypes.UINT,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HICON
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
    gdi32.CreateFontW.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR,
    ]
    gdi32.CreateFontW.restype = wintypes.HFONT
    gdi32.CreateSolidBrush.argtypes = [wintypes.COLORREF]
    gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.SetBkMode.restype = ctypes.c_int
    gdi32.SetBkColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
    gdi32.SetBkColor.restype = wintypes.COLORREF
    gdi32.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
    gdi32.SetTextColor.restype = wintypes.COLORREF

    WS_EX_LAYOUTRTL = 0x00400000
    WS_EX_TOPMOST = 0x00000008
    WS_OVERLAPPED = 0x00000000
    WS_CAPTION = 0x00C00000
    WS_SYSMENU = 0x00080000
    WS_CHILD = 0x40000000
    WS_VISIBLE = 0x10000000
    WS_TABSTOP = 0x00010000
    WS_VSCROLL = 0x00200000
    ES_LEFT = 0x00000000
    ES_MULTILINE = 0x00000004
    ES_AUTOVSCROLL = 0x00000040
    ES_READONLY = 0x00000800
    SS_LEFT = 0x00000000
    BS_PUSHBUTTON = 0x00000000
    BS_DEFPUSHBUTTON = 0x00000001
    WM_CREATE = 0x0001
    WM_DESTROY = 0x0002
    WM_CLOSE = 0x0010
    WM_COMMAND = 0x0111
    WM_KEYDOWN = 0x0100
    WM_SETFONT = 0x0030
    WM_CTLCOLORSTATIC = 0x0138
    WM_MOUSEWHEEL = 0x020A
    WM_VSCROLL = 0x0115
    SB_LINEUP = 0
    SB_LINEDOWN = 1
    VK_RETURN = 0x0D
    VK_ESCAPE = 0x1B
    TRANSPARENT = 1
    OPAQUE = 2
    IDC_ARROW = ctypes.c_void_p(32512)

    line_cnt = sum(max(1, (len(line) // 62) + 1) for line in body_text.splitlines())
    needs_scroll = line_cnt > 18
    win_h = max(min_height, min(580, 118 + line_cnt * 22))
    btn_labels = [lbl for _key, lbl in buttons]
    total_btn_needed = sum(max(108, min(250, len(lbl) * 8 + 34)) for lbl in btn_labels) + 12 * max(0, len(btn_labels) - 1) + 48
    win_w = max(width, min(760, total_btn_needed))

    screen_w = int(user32.GetSystemMetrics(0) or 1280)
    screen_h = int(user32.GetSystemMetrics(1) or 720)
    pos_x = max(20, (screen_w - win_w) // 2)
    pos_y = max(20, (screen_h - win_h) // 2)

    cancel_key = next(
        (k for k, _lbl in buttons if k in ("cancel", "close", "ok")),
        buttons[-1][0] if buttons else "cancel",
    )
    state = {"result": cancel_key, "body_hwnd": None}
    bg_color = 0x00FAF8F8  # Clean warm light surface
    bg_brush = gdi32.CreateSolidBrush(bg_color)
    h_font = gdi32.CreateFontW(-14, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
    h_font_bold = gdi32.CreateFontW(-14, 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
    hinst = kernel32.GetModuleHandleW(None)
    cls_name = f"DaqiqNativeTSDlg_{id(state)}"

    def _wnd_proc(hwnd, msg, wparam, lparam):
        if msg == WM_COMMAND:
            ctrl_id = int(wparam) & 0xFFFF
            if ctrl_id == 1 and buttons:  # IDOK from IsDialogMessageW Enter
                state["result"] = buttons[0][0]
                user32.DestroyWindow(hwnd)
                return 0
            if ctrl_id == 2 and buttons:  # IDCANCEL from IsDialogMessageW Esc
                state["result"] = cancel_key
                user32.DestroyWindow(hwnd)
                return 0
            idx = ctrl_id - 1000
            if 0 <= idx < len(buttons):
                state["result"] = buttons[idx][0]
                user32.DestroyWindow(hwnd)
                return 0
        elif msg == WM_MOUSEWHEEL and needs_scroll and state.get("body_hwnd"):
            delta = ctypes.c_short((int(wparam) >> 16) & 0xFFFF).value
            if delta != 0:
                step = SB_LINEUP if delta > 0 else SB_LINEDOWN
                for _ in range(max(1, abs(delta) // 120)):
                    user32.SendMessageW(state["body_hwnd"], WM_VSCROLL, step, 0)
            return 0
        elif msg == WM_KEYDOWN:
            if int(wparam) == VK_RETURN and buttons:
                state["result"] = buttons[0][0]
                user32.DestroyWindow(hwnd)
                return 0
            if int(wparam) == VK_ESCAPE and buttons:
                state["result"] = cancel_key
                user32.DestroyWindow(hwnd)
                return 0
        elif msg == WM_CTLCOLORSTATIC:
            hdc = wintypes.HDC(wparam)
            if needs_scroll:
                gdi32.SetBkMode(hdc, OPAQUE)
                gdi32.SetBkColor(hdc, bg_color)
            else:
                gdi32.SetBkMode(hdc, TRANSPARENT)
            gdi32.SetTextColor(hdc, 0x002A170F)
            return bg_brush
        elif msg == WM_CLOSE:
            if buttons:
                state["result"] = cancel_key
            user32.DestroyWindow(hwnd)
            return 0
        elif msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    wnd_proc_cb = WNDPROC(_wnd_proc)
    h_icon_lg = None
    h_icon_sm = None
    owns_icons = False
    try:
        # First try loading the Nuitka-embedded icon resource (IDI_ICON1 = 1)
        h_icon_lg = user32.LoadImageW(hinst, ctypes.c_void_p(1), 1, 32, 32, 0x00008000)
        h_icon_sm = user32.LoadImageW(hinst, ctypes.c_void_p(1), 1, 16, 16, 0x00008000)
        if not h_icon_lg:
            # Fallback to sibling or repository assets/daqiq_troubleshooter.ico
            cand_paths = [
                Path(sys.executable).resolve().parent / "assets" / "daqiq_troubleshooter.ico",
                Path(__file__).resolve().parent.parent / "assets" / "daqiq_troubleshooter.ico",
            ]
            for ico_p in cand_paths:
                if ico_p.is_file():
                    ico_w = ctypes.c_wchar_p(str(ico_p))
                    ico_ptr = ctypes.cast(ico_w, ctypes.c_void_p)
                    h_icon_lg = user32.LoadImageW(None, ico_ptr, 1, 32, 32, 0x00000010)
                    h_icon_sm = user32.LoadImageW(None, ico_ptr, 1, 16, 16, 0x00000010)
                    if h_icon_lg or h_icon_sm:
                        owns_icons = True
                        break
    except Exception:
        h_icon_lg = None
        h_icon_sm = None

    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = wnd_proc_cb
    wc.hInstance = hinst
    wc.hIcon = h_icon_lg
    wc.hIconSm = h_icon_sm or h_icon_lg
    wc.hCursor = user32.LoadCursorW(None, IDC_ARROW)
    wc.hbrBackground = bg_brush
    wc.lpszClassName = cls_name

    atom = user32.RegisterClassExW(ctypes.byref(wc))
    if not atom:
        if owns_icons:
            if h_icon_lg:
                user32.DestroyIcon(h_icon_lg)
            if h_icon_sm:
                user32.DestroyIcon(h_icon_sm)
        gdi32.DeleteObject(bg_brush)
        gdi32.DeleteObject(h_font)
        gdi32.DeleteObject(h_font_bold)
        return state["result"]

    is_rtl = (str(lang or "fa").strip().lower() != "en")
    ex_style = (WS_EX_LAYOUTRTL if is_rtl else 0) | WS_EX_TOPMOST
    hwnd = None
    try:
        hwnd = user32.CreateWindowExW(
            ex_style,
            cls_name,
            str(title),
            WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_VISIBLE,
            pos_x, pos_y, win_w, win_h,
            None, None, hinst, None,
        )
        if not hwnd:
            return state["result"]

        rc = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(rc))
        cw = max(320, int(rc.right - rc.left))
        ch = max(180, int(rc.bottom - rc.top))

        btn_rects = compute_centered_button_rects(cw, ch, btn_labels, button_height=34, gap=12, bottom_margin=16)
        if needs_scroll:
            lbl_hwnd = user32.CreateWindowExW(
                0, "EDIT", str(body_text).replace("\n", "\r\n"),
                WS_CHILD | WS_VISIBLE | WS_TABSTOP | WS_VSCROLL | ES_LEFT | ES_MULTILINE | ES_AUTOVSCROLL | ES_READONLY,
                18, 18, max(200, cw - 36), max(80, ch - 76),
                hwnd, wintypes.HMENU(500), hinst, None,
            )
        else:
            lbl_hwnd = user32.CreateWindowExW(
                0, "STATIC", str(body_text).replace("\n", "\r\n"),
                WS_CHILD | WS_VISIBLE | SS_LEFT,
                18, 18, max(200, cw - 36), max(80, ch - 76),
                hwnd, wintypes.HMENU(500), hinst, None,
            )
        state["body_hwnd"] = lbl_hwnd
        if lbl_hwnd and h_font:
            user32.SendMessageW(lbl_hwnd, WM_SETFONT, wintypes.WPARAM(h_font), 1)

        for spec in btn_rects:
            idx = spec["index"]
            b_style = WS_CHILD | WS_VISIBLE | WS_TABSTOP | (BS_DEFPUSHBUTTON if idx == 0 else BS_PUSHBUTTON)
            b_hwnd = user32.CreateWindowExW(
                0, "BUTTON", spec["label"],
                b_style,
                spec["x"], spec["y"], spec["w"], spec["h"],
                hwnd, wintypes.HMENU(1000 + idx), hinst, None,
            )
            if b_hwnd and h_font_bold:
                user32.SendMessageW(b_hwnd, WM_SETFONT, wintypes.WPARAM(h_font_bold), 1)

        msg_struct = MSG()
        while user32.GetMessageW(ctypes.byref(msg_struct), None, 0, 0) > 0:
            if not user32.IsDialogMessageW(hwnd, ctypes.byref(msg_struct)):
                user32.TranslateMessage(ctypes.byref(msg_struct))
                user32.DispatchMessageW(ctypes.byref(msg_struct))
    finally:
        if hwnd:
            try:
                user32.DestroyWindow(hwnd)
            except Exception:
                pass
        user32.UnregisterClassW(cls_name, hinst)
        if owns_icons:
            if h_icon_lg:
                user32.DestroyIcon(h_icon_lg)
            if h_icon_sm:
                user32.DestroyIcon(h_icon_sm)
        gdi32.DeleteObject(bg_brush)
        gdi32.DeleteObject(h_font)
        gdi32.DeleteObject(h_font_bold)

    return state["result"]


def run_interactive_native_ui(lang: Optional[str] = None) -> int:
    """Execute the complete native Win32 RTL/LTR wizard for Daqiq-Troubleshooter."""
    ui_lang = detect_troubleshooter_lang(lang)
    plan = discover_troubleshooting_targets()

    while plan.running_pids:
        pids_str = ", ".join(str(p) for p in plan.running_pids)
        choice = show_native_persian_dialog(
            _ts_txt(ui_lang, "running_title"),
            _ts_txt(ui_lang, "running_body", pids=pids_str),
            buttons=[
                ("auto_close", _ts_txt(ui_lang, "btn_auto_close")),
                ("recheck", _ts_txt(ui_lang, "btn_recheck")),
                ("cancel", _ts_txt(ui_lang, "btn_cancel")),
            ],
            lang=ui_lang,
        )
        if choice == "cancel":
            return 0
        if choice == "auto_close":
            remaining = terminate_running_daqiq()
            if remaining:
                show_native_persian_dialog(
                    _ts_txt(ui_lang, "close_err_title"),
                    _ts_txt(ui_lang, "close_err_body"),
                    buttons=[("close", _ts_txt(ui_lang, "btn_close"))],
                    lang=ui_lang,
                )
                return 1
        plan = discover_troubleshooting_targets()

    summary_lines = [
        _ts_txt(ui_lang, "summary_hdr"),
        "",
        _ts_txt(ui_lang, "cfg_found", n=len(plan.config_files)),
        _ts_txt(ui_lang, "cache_found", n=len(plan.cache_paths)),
        _ts_txt(ui_lang, "runtime_found", n=len(plan.runtime_paths)),
        _ts_txt(ui_lang, "lic_found", n=len(plan.license_paths)),
        _ts_txt(ui_lang, "db_found", n=len(plan.database_files)),
        "",
        _ts_txt(ui_lang, "bk_protect", dirs=len(plan.protected_backup_dirs), files=len(plan.protected_backup_files)),
        "",
        _ts_txt(ui_lang, "summary_q"),
    ]
    proceed = show_native_persian_dialog(
        _ts_txt(ui_lang, "summary_title"),
        "\n".join(summary_lines),
        buttons=[("proceed", _ts_txt(ui_lang, "btn_start_reset")), ("cancel", _ts_txt(ui_lang, "btn_cancel"))],
        lang=ui_lang,
    )
    if proceed != "proceed":
        return 0

    delete_dbs = False
    if plan.database_files:
        db_choice = show_native_persian_dialog(
            _ts_txt(ui_lang, "db_title"),
            _ts_txt(ui_lang, "db_body", n=len(plan.database_files)),
            buttons=[
                ("keep", _ts_txt(ui_lang, "btn_keep_dbs")),
                ("delete", _ts_txt(ui_lang, "btn_delete_dbs")),
                ("cancel", _ts_txt(ui_lang, "btn_cancel")),
            ],
            lang=ui_lang,
        )
        if db_choice == "cancel":
            return 0
        if db_choice == "delete":
            confirm_del = show_native_persian_dialog(
                _ts_txt(ui_lang, "del_confirm_title"),
                _ts_txt(ui_lang, "del_confirm_body"),
                buttons=[
                    ("cancel", _ts_txt(ui_lang, "btn_cancel")),
                    ("confirm_delete", _ts_txt(ui_lang, "btn_confirm_delete_dbs")),
                ],
                lang=ui_lang,
            )
            if confirm_del != "confirm_delete":
                return 0
            delete_dbs = True

    result = execute_troubleshooting_reset(plan, delete_databases=delete_dbs)
    if result.aborted_reason:
        show_native_persian_dialog(
            _ts_txt(ui_lang, "aborted_title"),
            result.aborted_reason,
            buttons=[("close", _ts_txt(ui_lang, "btn_close"))],
            lang=ui_lang,
        )
        return 1

    done_lines = [
        _ts_txt(ui_lang, "done_hdr"),
        _ts_txt(ui_lang, "done_cfg", n=len(result.removed_configs)),
        _ts_txt(ui_lang, "done_cache", n=len(result.removed_caches)),
        _ts_txt(ui_lang, "done_runtime", n=len(result.removed_runtime)),
        _ts_txt(ui_lang, "done_lic", n=len(result.removed_licenses)),
        _ts_txt(ui_lang, "done_db", n=len(result.removed_databases)),
        _ts_txt(ui_lang, "done_bk", n=len(result.preserved_backups)),
    ]
    if result.warnings:
        done_lines.extend(["", _ts_txt(ui_lang, "warnings"), *result.warnings])

    show_native_persian_dialog(
        _ts_txt(ui_lang, "done_title"),
        "\n".join(done_lines),
        buttons=[("ok", _ts_txt(ui_lang, "btn_ok"))],
        lang=ui_lang,
    )
    return 0


def launch_gui(lang: Optional[str] = None) -> int:
    """Entry alias launching the zero-Qt native Win32 troubleshooting wizard."""
    return run_interactive_native_ui(lang=lang)


def run_self_test() -> int:
    """Headless automated self-test proving zero-Qt reset logic, centered Persian buttons, and backup preservation."""
    with tempfile.TemporaryDirectory(prefix="daqiq_ts_selftest_") as tmp_str:
        root = Path(tmp_str)
        exe_dir = root / "exe"
        local_app = root / "local"
        roaming_app = root / "roaming"
        prog_data = root / "progdata"
        tmp_dir = root / "tmp"
        db_dir = root / "docs" / "DaqiqDBs"
        custom_bk = root / "custom_bk"
        default_bk = db_dir / "Backups"
        nuitka_daqiq = local_app / "Nuitka" / "Daqiq"
        for d in (
            exe_dir,
            local_app / "Daqiq" / "license",
            roaming_app / "Daqiq",
            prog_data / "Daqiq" / "license",
            nuitka_daqiq,
            tmp_dir,
            default_bk,
            custom_bk,
        ):
            d.mkdir(parents=True, exist_ok=True)
        (local_app / "Daqiq" / "license" / "license.daqlic").write_text("{}", encoding="utf-8")
        (roaming_app / "Daqiq" / ".runtime_anchor.dat").write_text("{}", encoding="utf-8")
        (prog_data / "Daqiq" / "license" / "license.daqlic").write_text("{}", encoding="utf-8")
        (nuitka_daqiq / "cached.bin").write_bytes(b"123")
        active_db = db_dir / "store.db"
        active_db.write_bytes(b"SQLite format 3\x00test")
        bk_file = default_bk / "store_backup_14050101_000000.db"
        bk_file.write_bytes(b"BACKUP_SAFE")
        bk_custom = custom_bk / "store_backup_14050101_010000.db"
        bk_custom.write_bytes(b"CUSTOM_BACKUP_SAFE")
        (exe_dir / "app_config.json").write_text(
            f'{{"db_path": "{active_db.as_posix()}", "auto_backup_dir": "{custom_bk.as_posix()}"}}',
            encoding="utf-8",
        )
        plan = discover_troubleshooting_targets(
            executable_dir=exe_dir,
            local_app_data=local_app,
            roaming_app_data=roaming_app,
            program_data=prog_data,
            temp_dir=tmp_dir,
            process_lister=lambda: [],
        )
        res = execute_troubleshooting_reset(plan, delete_databases=True, process_lister=lambda: [])
        assert not res.aborted_reason, res.aborted_reason
        assert not (exe_dir / "app_config.json").exists()
        assert not (local_app / "Daqiq" / "license" / "license.daqlic").exists()
        assert not (roaming_app / "Daqiq" / ".runtime_anchor.dat").exists()
        assert not (prog_data / "Daqiq" / "license" / "license.daqlic").exists()
        assert not nuitka_daqiq.exists()
        assert not active_db.exists()
        assert bk_file.read_bytes() == b"BACKUP_SAFE"
        assert bk_custom.read_bytes() == b"CUSTOM_BACKUP_SAFE"

    rects = compute_centered_button_rects(560, 240, [BTN_START_RESET, BTN_CANCEL])
    assert len(rects) == 2
    left_gap = rects[0]["x"]
    right_gap = 560 - (rects[-1]["x"] + rects[-1]["w"])
    assert abs(left_gap - right_gap) <= 1

    # Verify native CreateWindowExW symbol resolves on Windows cleanly (without showing a dialog)
    if sys.platform == "win32" and hasattr(ctypes, "windll"):
        assert callable(getattr(ctypes.windll.user32, "CreateWindowExW", None))

    # Assert zero Qt/GUI modules loaded in this process
    for forbidden_mod in ("PySide6", "PyQt5", "PyQt6", "shiboken6", "tkinter"):
        assert forbidden_mod not in sys.modules, f"Forbidden GUI module loaded: {forbidden_mod}"

    print("DAQIQ_TROUBLESHOOTER_SELF_TEST_OK")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="Daqiq-Troubleshooter",
        description="Zero-Qt standalone cache/config troubleshooting and safe reset tool for Daqiq.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan paths cleanly and print reset plan without modifying any files.",
    )
    parser.add_argument(
        "--delete-databases",
        action="store_true",
        help="Include active database deletion in --dry-run preview (never deletes backups).",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run non-interactive internal reset & zero-Qt verification test.",
    )
    parser.add_argument(
        "--lang",
        choices=["fa", "en"],
        default=None,
        help="UI language override ('fa' or 'en'; defaults to app_config.json language).",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if args.dry_run:
        plan = discover_troubleshooting_targets()
        res = execute_troubleshooting_reset(
            plan,
            delete_databases=bool(args.delete_databases),
            dry_run=True,
        )
        print("DAQIQ_TROUBLESHOOTER_DRY_RUN_OK")
        print(f"RUNNING_DAQIQ_PIDS={plan.running_pids}")
        print(f"CONFIGS_TO_CLEAR={len(res.removed_configs)}")
        print(f"CACHES_TO_CLEAR={len(res.removed_caches)}")
        print(f"RUNTIME_TO_CLEAR={len(res.removed_runtime)}")
        print(f"PROTECTED_BACKUP_DIRS={len(plan.protected_backup_dirs)}")
        print(f"PROTECTED_BACKUP_FILES={len(plan.protected_backup_files)}")
        print(f"DATABASE_FILES={len(plan.database_files)}")
        return 0

    return run_interactive_native_ui(lang=args.lang)
