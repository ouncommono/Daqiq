# -*- coding: utf-8 -*-
"""Hardened SNTP client for background & manual internet time synchronization."""

from __future__ import annotations

import socket
import struct
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Optional

from utils import datetime_format

NTP_EPOCH_DELTA = 2208988800  # Seconds between 1900-01-01 and 1970-01-01
MAX_ABS_OFFSET_SECONDS = 7 * 86400.0  # Reject offsets beyond +/- 7 days
MAX_JUMP_SECONDS = 3600.0  # Reject sudden >1h jumps relative to last-known-good
MIN_VALID_UNIX_TS = 1577836800.0  # 2020-01-01T00:00:00Z
MAX_VALID_UNIX_TS = 4102444800.0  # 2100-01-01T00:00:00Z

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

_STATE_LOCK = threading.Lock()
_LAST_KNOWN_GOOD: dict = {}


def get_last_known_good_ntp_state() -> dict:
    """Return a snapshot of the last verified NTP synchronization metadata."""
    with _STATE_LOCK:
        return dict(_LAST_KNOWN_GOOD)


def _unix_to_ntp_pair(unix_ts: float) -> tuple[int, int]:
    ntp_ts = float(unix_ts) + NTP_EPOCH_DELTA
    sec = int(ntp_ts)
    frac = int((ntp_ts - sec) * (2**32)) & 0xFFFFFFFF
    return sec, frac


def query_sntp_details(host: str, timeout: float = 2.5) -> dict:
    """Query a single SNTP server with strict RFC 4330/5905 validation and return offset + telemetry."""
    t1_unix = time.time()
    t1_sec, t1_frac = _unix_to_ntp_pair(t1_unix)
    tx_bytes = struct.pack("!II", t1_sec, t1_frac)
    packet = b"\x1b" + (39 * b"\0") + tx_bytes  # LI=0, VN=3, Mode=3 (Client)

    addr_info = socket.getaddrinfo(host, 123, type=socket.SOCK_DGRAM)
    if not addr_info:
        raise OSError(f"No UDP address resolved for {host}")
    family, socktype, proto, _, sockaddr = addr_info[0]
    with socket.socket(family, socktype, proto) as sock:
        sock.settimeout(float(timeout))
        t1 = time.time()
        sock.sendto(packet, sockaddr)
        data, _ = sock.recvfrom(1024)
        t4 = time.time()

    if len(data) < 48:
        raise ValueError("Invalid NTP response length")

    b0 = data[0]
    li = (b0 >> 6) & 0x03
    vn = (b0 >> 3) & 0x07
    mode = b0 & 0x07
    stratum = data[1]

    if li == 3:
        raise ValueError("NTP server clock unsynchronized (LI=3)")
    if vn not in (3, 4):
        raise ValueError(f"Unsupported NTP version: {vn}")
    if mode != 4:
        raise ValueError(f"Unexpected NTP mode: {mode}")
    if stratum == 0:
        kiss_code = data[12:16].decode("ascii", errors="replace").strip("\x00 ")
        raise ValueError(f"NTP Kiss-of-Death received ({kiss_code or 'KOD'})")
    if stratum > 15:
        raise ValueError(f"Invalid NTP stratum: {stratum}")

    # Verify Originate Timestamp (bytes 24..32) matches our Transmit Timestamp T1
    if data[24:32] != tx_bytes:
        raise ValueError("NTP originate timestamp mismatch")

    rx_sec, rx_frac = struct.unpack("!II", data[32:40])
    tx_sec, tx_frac = struct.unpack("!II", data[40:48])
    if tx_sec == 0 or rx_sec == 0:
        raise ValueError("NTP server returned zero timestamp")

    t2 = (rx_sec - NTP_EPOCH_DELTA) + (rx_frac / 2**32)
    t3 = (tx_sec - NTP_EPOCH_DELTA) + (tx_frac / 2**32)
    if not (MIN_VALID_UNIX_TS <= t3 <= MAX_VALID_UNIX_TS):
        raise ValueError("NTP transmit timestamp outside valid epoch bounds")

    rtt = (t4 - t1) - (t3 - t2)
    if rtt < -0.5 or (t4 - t1) > max(10.0, float(timeout) * 2.0):
        raise ValueError("NTP round-trip latency outside safe bounds")

    offset = ((t2 - t1) + (t3 - t4)) / 2.0
    if abs(offset) > MAX_ABS_OFFSET_SECONDS:
        raise ValueError(f"NTP offset ({offset:.1f}s) exceeds safety threshold")

    confidence = "high" if stratum <= 2 and (t4 - t1) < 0.5 else ("medium" if stratum <= 4 else "low")
    return {
        "offset_seconds": float(offset),
        "stratum": int(stratum),
        "rtt_ms": round(max(0.0, rtt) * 1000.0, 1),
        "confidence": confidence,
        "server": host,
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "source": "sntp",
    }


def query_sntp_offset(host: str, timeout: float = 2.5) -> float:
    """Query a single SNTP server and return validated (server_utc - local_utc) in seconds."""
    return float(query_sntp_details(host, timeout=timeout)["offset_seconds"])


def sync_ntp_time(
    server: str = "",
    timeout: float = 2.5,
    apply_offset: bool = True,
    cancel_event: Optional[threading.Event] = None,
    force: bool = False,
) -> dict:
    """Synchronize bounded in-process clock offset against the given NTP server or fallback chain."""
    target = str(server or "").strip()
    candidates = [target] if target else list(_AUTO_FALLBACK_SERVERS)
    last_err = ""
    for host in candidates:
        if cancel_event is not None and cancel_event.is_set():
            return {
                "ok": False,
                "cancelled": True,
                "offset_seconds": datetime_format.get_ntp_clock_offset(),
                "server": host,
                "error": "همگام‌سازی زمان لغو شد.",
            }
        try:
            details = query_sntp_details(host, timeout=timeout)
            offset = float(details["offset_seconds"])
            with _STATE_LOCK:
                prev_offset = _LAST_KNOWN_GOOD.get("offset_seconds")
                if not force and prev_offset is not None and abs(offset - float(prev_offset)) > MAX_JUMP_SECONDS:
                    raise ValueError(f"Unsafe NTP offset jump rejected ({offset - float(prev_offset):+.1f}s)")
                _LAST_KNOWN_GOOD.clear()
                _LAST_KNOWN_GOOD.update(details)
            if apply_offset:
                datetime_format.set_ntp_clock_offset(offset)
            return {
                "ok": True,
                "offset_seconds": offset,
                "server": host,
                "stratum": details["stratum"],
                "rtt_ms": details["rtt_ms"],
                "confidence": details["confidence"],
                "timestamp_utc": details["timestamp_utc"],
                "error": "",
            }
        except Exception as exc:
            last_err = str(exc)
    return {
        "ok": False,
        "offset_seconds": datetime_format.get_ntp_clock_offset(),
        "server": target or candidates[0],
        "last_known_good": get_last_known_good_ntp_state(),
        "error": last_err or "اتصال به سرور زمان برقرار نشد.",
    }


def sync_ntp_async(
    server: str = "",
    callback: Optional[Callable[[dict], None]] = None,
    timeout: float = 2.5,
    cancel_event: Optional[threading.Event] = None,
) -> threading.Thread:
    """Run NTP synchronization in a daemon background thread without blocking the UI."""

    def _worker():
        res = sync_ntp_time(server=server, timeout=timeout, apply_offset=True, cancel_event=cancel_event)
        if callback is not None and not (cancel_event is not None and cancel_event.is_set()):
            try:
                callback(res)
            except Exception:
                pass

    t = threading.Thread(target=_worker, name="DaqiqNtpSync", daemon=True)
    t.start()
    return t
