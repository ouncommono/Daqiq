# -*- coding: utf-8 -*-
"""Lightweight SNTP client for background & manual internet time synchronization."""

from __future__ import annotations

import socket
import struct
import threading
import time
from typing import Callable, Optional

from utils import datetime_format

NTP_EPOCH_DELTA = 2208988800  # Seconds between 1900-01-01 and 1970-01-01

NTP_PRESET_SERVERS: list[tuple[str, str]] = [
    ("ایران — ir.pool.ntp.org (پیش‌فرض)", "ir.pool.ntp.org"),
    ("خودکار (ایران + بین‌الملل)", ""),
    ("ایران — 0.ir.pool.ntp.org", "0.ir.pool.ntp.org"),
    ("ایران — ntp.day.ir", "ntp.day.ir"),
    ("بین‌الملل — time.google.com", "time.google.com"),
    ("بین‌الملل — time.cloudflare.com", "time.cloudflare.com"),
    ("بین‌الملل — pool.ntp.org", "pool.ntp.org"),
    ("بین‌الملل — time.windows.com", "time.windows.com"),
]

_AUTO_FALLBACK_SERVERS = [
    "ir.pool.ntp.org",
    "0.ir.pool.ntp.org",
    "time.google.com",
    "time.cloudflare.com",
    "pool.ntp.org",
]


def query_sntp_offset(host: str, timeout: float = 2.5) -> float:
    """Query a single SNTP server and return (server_utc - local_utc) in seconds."""
    packet = b"\x1b" + 47 * b"\0"
    addr_info = socket.getaddrinfo(host, 123, type=socket.SOCK_DGRAM)
    if not addr_info:
        raise OSError(f"No UDP address resolved for {host}")
    family, socktype, proto, _, sockaddr = addr_info[0]
    with socket.socket(family, socktype, proto) as sock:
        sock.settimeout(timeout)
        t1 = time.time()
        sock.sendto(packet, sockaddr)
        data, _ = sock.recvfrom(1024)
        t4 = time.time()
    if len(data) < 48:
        raise ValueError("Invalid NTP response length")
    tx_sec, tx_frac = struct.unpack("!II", data[40:48])
    if tx_sec == 0:
        raise ValueError("NTP server returned zero transmit timestamp")
    ntp_unix = (tx_sec - NTP_EPOCH_DELTA) + (tx_frac / 2**32)
    midpoint = (t1 + t4) / 2.0
    return float(ntp_unix - midpoint)


def sync_ntp_time(server: str = "", timeout: float = 2.5, apply_offset: bool = True) -> dict:
    """Synchronize clock offset against the given NTP server or preset fallback chain."""
    target = str(server or "").strip()
    candidates = [target] if target else list(_AUTO_FALLBACK_SERVERS)
    last_err = ""
    for host in candidates:
        try:
            offset = query_sntp_offset(host, timeout=timeout)
            if apply_offset:
                datetime_format.set_ntp_clock_offset(offset)
            return {
                "ok": True,
                "offset_seconds": offset,
                "server": host,
                "error": "",
            }
        except Exception as exc:
            last_err = str(exc)
    return {
        "ok": False,
        "offset_seconds": datetime_format.get_ntp_clock_offset(),
        "server": target or candidates[0],
        "error": last_err or "اتصال به سرور زمان برقرار نشد.",
    }


def sync_ntp_async(
    server: str = "",
    callback: Optional[Callable[[dict], None]] = None,
    timeout: float = 2.5,
) -> threading.Thread:
    """Run NTP synchronization in a daemon background thread without blocking the UI."""

    def _worker():
        res = sync_ntp_time(server=server, timeout=timeout, apply_offset=True)
        if callback is not None:
            try:
                callback(res)
            except Exception:
                pass

    t = threading.Thread(target=_worker, name="DaqiqNtpSync", daemon=True)
    t.start()
    return t
