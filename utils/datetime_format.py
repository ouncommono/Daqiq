"""
Daqiq Canonical Time, Timezone, NTP & Multi-Calendar Rendering Service.

Canonical Persistence Policy (Daqiq 5.1.6):
- Event/audit timestamps are stored as immutable UTC ISO-8601 instants
  (``YYYY-MM-DDTHH:MM:SS.fffZ``).
- Business / due / warranty / validity date-only fields are stored as canonical
  Gregorian dates (``YYYY-MM-DD``).
- Calendar (``jalali`` / ``hijri`` / ``gregorian``), clock format (``24h`` / ``12h``),
  and display IANA timezone (default ``Asia/Tehran``) affect rendering and date-entry
  interpretation ONLY; changing display settings never mutates stored database rows.
- Live NTP verification is non-blocking and offline-safe, preferring verified Iranian
  domestic pools before regional/global raw-UTC fallbacks.
"""

from __future__ import annotations

import calendar as std_calendar
import re
import socket
import statistics
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any, Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import hijridate
import jdatetime

CALENDAR_JALALI = "jalali"
CALENDAR_HIJRI = "hijri"
CALENDAR_GREGORIAN = "gregorian"

SUPPORTED_CALENDARS = (CALENDAR_JALALI, CALENDAR_HIJRI, CALENDAR_GREGORIAN)

TIME_FORMAT_24H = "24h"
TIME_FORMAT_12H = "12h"

SUPPORTED_TIME_FORMATS = (TIME_FORMAT_24H, TIME_FORMAT_12H)

CALENDAR_NAMES_FA = {
    CALENDAR_JALALI: "شمسی",
    CALENDAR_HIJRI: "قمری",
    CALENDAR_GREGORIAN: "میلادی",
}

CALENDAR_LOOKUP = {
    "شمسی": CALENDAR_JALALI,
    "jalali": CALENDAR_JALALI,
    "shamsi": CALENDAR_JALALI,
    "قمری": CALENDAR_HIJRI,
    "hijri": CALENDAR_HIJRI,
    "ghamari": CALENDAR_HIJRI,
    "میلادی": CALENDAR_GREGORIAN,
    "gregorian": CALENDAR_GREGORIAN,
    "miladi": CALENDAR_GREGORIAN,
}

TIME_FORMAT_NAMES_FA = {
    TIME_FORMAT_24H: "۲۴ ساعته",
    TIME_FORMAT_12H: "۱۲ ساعته (AM / PM)",
}

TIME_FORMAT_LOOKUP = {
    "۲۴ ساعته": TIME_FORMAT_24H,
    "24h": TIME_FORMAT_24H,
    "24": TIME_FORMAT_24H,
    "۱۲ ساعته": TIME_FORMAT_12H,
    "۱۲ ساعته (AM / PM)": TIME_FORMAT_12H,
    "۱۲ ساعته (با ق.ظ / ب.ظ)": TIME_FORMAT_12H,
    "12h": TIME_FORMAT_12H,
    "12": TIME_FORMAT_12H,
}

_BIDI_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")

# Digits translation tables
_PERSIAN_ARABIC_TO_ASCII = str.maketrans({
    "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4",
    "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
    "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
})

_ASCII_TO_PERSIAN = str.maketrans({
    "0": "۰", "1": "۱", "2": "۲", "3": "۳", "4": "۴",
    "5": "۵", "6": "۶", "7": "۷", "8": "۸", "9": "۹",
})


DEFAULT_TIMEZONE = "Asia/Tehran"

CALENDAR_YEAR_BOUNDS: Dict[str, Tuple[int, int]] = {
    CALENDAR_JALALI: (1390, 1600),
    CALENDAR_HIJRI: (1403, 1613),
    CALENDAR_GREGORIAN: (2011, 2221),
}

HIJRI_UMM_AL_QURA_MIN_YEAR = 1343
HIJRI_UMM_AL_QURA_MAX_YEAR = 1500
_HIJRI_UMM_AL_QURA_MAX_GREG = date(2077, 11, 16)
_HIJRI_EXTRAP_START_ORDINAL = date(2077, 11, 17).toordinal()  # 1501/01/01 AH exact continuation
HIJRI_METHOD_UMM_AL_QURA = "umm_al_qura"
HIJRI_METHOD_TABULAR_EXTRAPOLATED = "tabular_extrapolated"

# Verified live NTP chain (docs/engineering/release_5_1_6/NTP_RESEARCH.md, re-validated 2026-12-15):
# Primary: Institutional Iranian Stratum-2 server (IPM/IRACNET AS6736), followed by documented domestic
# public Iranian servers, then regional Asia Pool and global raw-UTC fallbacks.
DEFAULT_NTP_SERVERS: Tuple[str, ...] = (
    "ntp.iranet.ir",
    "ntp.ultratime.ir",
    "ntp.time.ir",
    "0.asia.pool.ntp.org",
    "time.cloudflare.com",
    "pool.ntp.org",
    "time.nist.gov",
)

DEFAULT_NTP_SERVER_CONFIGS: Tuple[Dict[str, Any], ...] = tuple(
    {"host": h, "enabled": True} for h in DEFAULT_NTP_SERVERS
)

COMMON_TIMEZONES: Tuple[Tuple[str, str], ...] = (
    ("Asia/Tehran", "تهران — ایران (Asia/Tehran، UTC+03:30)"),
    ("UTC", "زمان هماهنگ جهانی (UTC+00:00)"),
    ("Asia/Dubai", "دبی — امارات (Asia/Dubai، UTC+04:00)"),
    ("Asia/Riyadh", "ریاض — عربستان (Asia/Riyadh، UTC+03:00)"),
    ("Asia/Baghdad", "بغداد — عراق (Asia/Baghdad، UTC+03:00)"),
    ("Asia/Kabul", "کابل — افغانستان (Asia/Kabul، UTC+04:30)"),
    ("Europe/Istanbul", "استانبول — ترکیه (Europe/Istanbul، UTC+03:00)"),
    ("Europe/Berlin", "برلین — اروپای مرکزی (Europe/Berlin)"),
    ("Europe/London", "لندن (Europe/London)"),
    ("America/New_York", "نیویورک (America/New_York)"),
)

_NTP_EPOCH_DELTA = 2208988800  # 1900-01-01 to 1970-01-01 in seconds
_TEHRAN_FIXED_FALLBACK = timezone(timedelta(hours=3, minutes=30), name="Asia/Tehran")
_ISO_TZ_SUFFIX_RE = re.compile(r"(Z|[+-]\d{2}:?\d{2})$", re.IGNORECASE)


def normalize_timezone_name(tz_name: Optional[str]) -> str:
    """Validate and return a canonical IANA timezone name (default ``Asia/Tehran``)."""
    cand = str(tz_name or "").strip()
    if not cand:
        return DEFAULT_TIMEZONE
    if cand.upper() == "UTC":
        return "UTC"
    try:
        ZoneInfo(cand)
        return cand
    except (ZoneInfoNotFoundError, ValueError, KeyError, OSError):
        return DEFAULT_TIMEZONE


def resolve_timezone(tz_name: Optional[str] = None) -> tzinfo:
    """Resolve an IANA ``tzinfo`` safely with ``Asia/Tehran`` fallback."""
    canon = normalize_timezone_name(tz_name)
    if canon == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(canon)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        try:
            return ZoneInfo(DEFAULT_TIMEZONE)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            return _TEHRAN_FIXED_FALLBACK


def timezone_snapshot_label(
    tz_name: Optional[str] = None,
    instant_utc: Optional[datetime] = None,
) -> str:
    """Return an immutable timezone snapshot label like ``Asia/Tehran (+03:30)``."""
    canon = normalize_timezone_name(tz_name)
    tz = resolve_timezone(canon)
    ref = instant_utc if instant_utc is not None else datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    local_ref = ref.astimezone(tz)
    offset = local_ref.utcoffset() or timedelta(0)
    total_mins = int(offset.total_seconds() // 60)
    sign = "+" if total_mins >= 0 else "-"
    hh, mm = divmod(abs(total_mins), 60)
    return f"{canon} ({sign}{hh:02d}:{mm:02d})"


def _parse_ntp_packet_timestamps(
    resp: bytes,
    expected_tx: Optional[Tuple[int, int]] = None,
) -> Optional[Tuple[int, float, float]]:
    """Decode raw 48-byte NTP packet into ``(stratum, t2_server_rx, t3_server_tx)``."""
    if not resp or len(resp) < 48:
        return None
    unpacked = struct.unpack("!BBbbIIIIIIIIIII", resp[:48])
    li = (unpacked[0] >> 6) & 0x3
    mode = unpacked[0] & 0x7
    stratum = unpacked[1]
    # Reject Leap Indicator alarm (3), KoD/unsynchronized stratum (0 or >15), and non-server modes
    if li == 3 or mode not in (4, 5) or not (1 <= stratum <= 15):
        return None
    if expected_tx is not None:
        orig_sec, orig_frac = unpacked[9], unpacked[10]
        if (orig_sec != 0 or orig_frac != 0) and (orig_sec, orig_frac) != expected_tx:
            return None
    rx_sec, rx_frac = unpacked[11], unpacked[12]
    tx_sec, tx_frac = unpacked[13], unpacked[14]
    if tx_sec == 0 or rx_sec == 0:
        return None
    t2 = (rx_sec - _NTP_EPOCH_DELTA) + (rx_frac / 4294967296.0)
    t3 = (tx_sec - _NTP_EPOCH_DELTA) + (tx_frac / 4294967296.0)
    if t3 < t2:
        return None
    return stratum, t2, t3


_NTP_HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?)*$")


def is_valid_ntp_host(host: str) -> bool:
    """Return True if *host* is a syntactically valid hostname or IPv4 address."""
    cand = str(host or "").strip()
    if not cand or len(cand) > 253:
        return False
    return bool(_NTP_HOST_RE.match(cand))


def normalize_ntp_server_list(raw_list: Any) -> List[Dict[str, Any]]:
    """Normalize stored NTP server list into ``[{'host': str, 'enabled': bool}, ...]``."""
    items = raw_list if isinstance(raw_list, (list, tuple)) else DEFAULT_NTP_SERVERS
    out: List[Dict[str, Any]] = []
    seen = set()
    for entry in items:
        if isinstance(entry, dict):
            host = str(entry.get("host") or "").strip()
            enabled = bool(entry.get("enabled", True))
        else:
            host = str(entry or "").strip()
            enabled = True
        if not host or not is_valid_ntp_host(host):
            continue
        k = host.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append({"host": host, "enabled": enabled})
    return out or [dict(x) for x in DEFAULT_NTP_SERVER_CONFIGS]


def probe_ntp_server(
    host: str,
    timeout: float = 1.5,
    *,
    resolved_ip: Optional[str] = None,
) -> Dict[str, Any]:
    """Query one NTP server over UDP/123 without mutating the OS clock."""
    clean_host = str(host or "").strip()
    if not clean_host:
        return {"ok": False, "server": clean_host, "error": "empty_host"}
    # Send 48-byte NTPv4 client request packet (LI=0, VN=4, Mode=3 -> 0x23) with Tx timestamp = t1
    t1_fixed = time.time()
    sec_part = int(t1_fixed) + _NTP_EPOCH_DELTA
    frac_part = int((t1_fixed - int(t1_fixed)) * 4294967296.0) & 0xFFFFFFFF
    packet = struct.pack("!BBbb11I", 0x23, 0, 6, -20, 0, 0, 0, 0, 0, 0, 0, 0, 0, sec_part & 0xFFFFFFFF, frac_part)
    if resolved_ip:
        addrs = [(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", (resolved_ip, 123))]
    else:
        try:
            addrs = socket.getaddrinfo(clean_host, 123, socket.AF_INET, socket.SOCK_DGRAM)
        except OSError as exc:
            return {"ok": False, "server": clean_host, "error": str(exc)}
    if not addrs:
        return {"ok": False, "server": clean_host, "error": "no_ipv4_address"}

    expected_tx = (sec_part & 0xFFFFFFFF, frac_part)
    sock = None
    last_err = "timeout"
    for _fam, stype, proto, _cname, sockaddr in addrs[:2]:
        try:
            sock = socket.socket(socket.AF_INET, stype, proto)
            sock.settimeout(max(0.2, min(4.0, float(timeout))))
            t1 = time.time()
            sock.sendto(packet, sockaddr)
            resp, _ = sock.recvfrom(1024)
            t4 = time.time()
            parsed = _parse_ntp_packet_timestamps(resp, expected_tx=expected_tx)
            if parsed is None:
                last_err = "invalid_ntp_reply"
                continue
            stratum, t2, t3 = parsed
            offset_sec = ((t2 - t1) + (t3 - t4)) / 2.0
            rtt_ms = ((t4 - t1) - max(0.0, t3 - t2)) * 1000.0
            # Reject extreme implausible delays (>5s) or multi-year epoch errors
            if rtt_ms < 0.0 or rtt_ms > 5000.0 or abs(offset_sec) > 86400.0 * 365.0:
                last_err = "implausible_ntp_sample"
                continue
            return {
                "ok": True,
                "server": clean_host,
                "ip": sockaddr[0],
                "stratum": stratum,
                "offset_seconds": round(offset_sec, 6),
                "rtt_ms": round(rtt_ms, 2),
                "utc_iso": datetime.fromtimestamp(t4 + offset_sec, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            }
        except OSError as exc:
            last_err = str(exc)
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
                sock = None
    return {"ok": False, "server": clean_host, "error": last_err}


class NtpTimeService:
    """Thread-safe non-blocking SNTP offset tracker with quorum/median outlier rejection."""

    MAX_SERVERS_PER_CYCLE = 4
    OUTLIER_SPREAD_SECONDS = 2.0

    def __init__(self, servers: Tuple[str, ...] = DEFAULT_NTP_SERVERS):
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._server_configs: List[Dict[str, Any]] = normalize_ntp_server_list(list(servers))
        self._enabled: bool = True
        self._preferred_server: str = ""
        self._status: str = "idle"
        self._active_server: str = ""
        self._stratum: Optional[int] = None
        self._offset_seconds: float = 0.0
        self._rtt_ms: Optional[float] = None
        self._checked_monotonic: Optional[float] = None
        self._checked_at_utc: str = ""
        self._last_error: str = ""
        self._sync_in_flight: bool = False
        self._consecutive_failures: int = 0
        self._next_allowed_monotonic: Optional[float] = None
        self._sample_count: int = 0
        self._quality: str = "idle"

    def shutdown(self) -> None:
        self._stop_event.set()

    def configure(
        self,
        *,
        enabled: bool = True,
        preferred_server: str = "",
        server_configs: Optional[Any] = None,
    ) -> None:
        with self._lock:
            self._enabled = bool(enabled)
            self._preferred_server = str(preferred_server or "").strip()
            if server_configs is not None:
                self._server_configs = normalize_ntp_server_list(server_configs)
            if not self._enabled:
                self._offset_seconds = 0.0
                self._status = "disabled"
                self._quality = "disabled"
                self._sample_count = 0

    def get_server_configs(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self._server_configs]

    def candidate_servers(self) -> Tuple[str, ...]:
        with self._lock:
            pref = self._preferred_server
            base = tuple(item["host"] for item in self._server_configs if item.get("enabled", True))
        if pref and is_valid_ntp_host(pref) and pref not in base:
            return (pref,) + base
        if pref and pref in base:
            return (pref,) + tuple(s for s in base if s != pref)
        return base

    def sync_once(
        self,
        *,
        servers: Optional[Tuple[str, ...]] = None,
        timeout: float = 1.2,
        force: bool = False,
    ) -> Dict[str, Any]:
        with self._lock:
            if not self._enabled:
                self._status = "disabled"
                self._offset_seconds = 0.0
                self._quality = "disabled"
                return self.get_status()
            if (
                not force
                and servers is None
                and self._next_allowed_monotonic is not None
                and time.monotonic() < self._next_allowed_monotonic
            ):
                return self.get_status()
        candidates = tuple(servers) if servers is not None else self.candidate_servers()
        # Probe up to MAX_SERVERS_PER_CYCLE (4) unique IPv4 hosts with bounded parallel wait
        def _resolve_ipv4(h: str) -> Optional[str]:
            try:
                addrs = socket.getaddrinfo(h, 123, socket.AF_INET, socket.SOCK_DGRAM)
                return addrs[0][4][0] if addrs else None
            except OSError:
                return None

        unique_probes: List[Tuple[str, Optional[str]]] = []
        seen_ips = set()
        for h in candidates:
            if len(unique_probes) >= self.MAX_SERVERS_PER_CYCLE:
                break
            ip0 = _resolve_ipv4(h)
            if ip0 and ip0 in seen_ips:
                continue
            if ip0:
                seen_ips.add(ip0)
            unique_probes.append((h, ip0))

        def _probe_resolved(host: str, ip0: Optional[str]) -> Tuple[str, Dict[str, Any]]:
            if not ip0:
                return host, {"ok": False, "server": host, "error": "no_ipv4_address"}
            return host, probe_ntp_server(host, timeout=timeout, resolved_ip=ip0)

        valid_samples: List[Dict[str, Any]] = []
        errors: List[str] = []
        if unique_probes and not self._stop_event.is_set():
            pool = ThreadPoolExecutor(max_workers=min(4, len(unique_probes)))
            try:
                futs = {pool.submit(_probe_resolved, h, ip0): h for h, ip0 in unique_probes}
                try:
                    for fut in as_completed(futs, timeout=max(1.5, float(timeout) + 1.0)):
                        if self._stop_event.is_set():
                            break
                        try:
                            host, res = fut.result(timeout=0.1)
                            if res.get("ok"):
                                valid_samples.append(res)
                            else:
                                errors.append(f"{host}: {res.get('error', 'failed')}")
                        except Exception as exc:
                            errors.append(str(exc))
                except TimeoutError:
                    errors.append("ntp_cycle_timeout")
            finally:
                pool.shutdown(wait=False, cancel_futures=True)

        if valid_samples:
            offsets = [float(s["offset_seconds"]) for s in valid_samples]
            med = statistics.median(offsets)
            inliers = [
                s for s in valid_samples
                if abs(float(s["offset_seconds"]) - med) <= self.OUTLIER_SPREAD_SECONDS
            ] or [min(valid_samples, key=lambda s: (int(s["stratum"]), float(s["rtt_ms"])))]
            final_offset = statistics.median([float(s["offset_seconds"]) for s in inliers])
            best_source = min(inliers, key=lambda s: (int(s["stratum"]), float(s["rtt_ms"])))
            now_utc_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
            with self._lock:
                self._status = "synced"
                self._active_server = str(best_source["server"])
                self._stratum = int(best_source["stratum"])
                self._offset_seconds = round(float(final_offset), 6)
                self._rtt_ms = float(best_source["rtt_ms"])
                self._checked_monotonic = time.monotonic()
                self._checked_at_utc = now_utc_str
                self._last_error = ""
                self._consecutive_failures = 0
                self._next_allowed_monotonic = None
                self._sample_count = len(inliers)
                self._quality = "good" if len(inliers) >= 2 else "single_source"
                return self.get_status()

        with self._lock:
            self._status = "offline"
            self._offset_seconds = 0.0
            self._active_server = ""
            self._stratum = None
            self._rtt_ms = None
            self._checked_monotonic = time.monotonic()
            self._checked_at_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
            self._last_error = "; ".join(errors[:3]) if errors else "unreachable"
            self._consecutive_failures += 1
            backoff_sec = min(900.0, 30.0 * (2 ** min(5, self._consecutive_failures - 1)))
            self._next_allowed_monotonic = self._checked_monotonic + backoff_sec
            self._sample_count = 0
            self._quality = "offline"
            return self.get_status()

    def sync_async(
        self,
        *,
        servers: Optional[Tuple[str, ...]] = None,
        timeout: float = 1.2,
        force: bool = False,
        on_done: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> bool:
        with self._lock:
            if self._sync_in_flight or not self._enabled:
                return False
            self._sync_in_flight = True

        def _worker():
            try:
                status = self.sync_once(servers=servers, timeout=timeout, force=force)
            finally:
                with self._lock:
                    self._sync_in_flight = False
            if callable(on_done):
                try:
                    on_done(status)
                except Exception:
                    pass

        t = threading.Thread(target=_worker, name="DaqiqNtpSync", daemon=True)
        t.start()
        return True

    def get_effective_offset_seconds(self) -> float:
        with self._lock:
            if not self._enabled or self._status != "synced":
                return 0.0
            return float(self._offset_seconds)

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "enabled": self._enabled,
                "status": self._status,
                "preferred_server": self._preferred_server,
                "server": self._active_server,
                "stratum": self._stratum,
                "offset_seconds": self._offset_seconds,
                "rtt_ms": self._rtt_ms,
                "checked_at_utc": self._checked_at_utc,
                "last_error": self._last_error,
                "sync_in_flight": self._sync_in_flight,
                "sample_count": self._sample_count,
                "quality": self._quality,
            }


ntp_service = NtpTimeService()


def now_utc(use_ntp_offset: bool = True) -> datetime:
    """Return current timezone-aware UTC datetime, honoring synced NTP offset when enabled."""
    base = datetime.now(timezone.utc)
    if use_ntp_offset:
        offset = ntp_service.get_effective_offset_seconds()
        if offset:
            base = base + timedelta(seconds=offset)
    return base


def now_utc_iso(use_ntp_offset: bool = True) -> str:
    """Return canonical UTC ISO-8601 instant ``YYYY-MM-DDTHH:MM:SS.fffZ``."""
    return now_utc(use_ntp_offset=use_ntp_offset).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def today_gregorian(
    tz_name: Optional[str] = DEFAULT_TIMEZONE,
    use_ntp_offset: bool = True,
) -> date:
    """Return today's Gregorian ``date`` inside the configured business timezone."""
    return now_utc(use_ntp_offset=use_ntp_offset).astimezone(resolve_timezone(tz_name)).date()


def today_gregorian_str(
    tz_name: Optional[str] = DEFAULT_TIMEZONE,
    use_ntp_offset: bool = True,
) -> str:
    """Return canonical Gregorian date-only ``YYYY-MM-DD`` inside ``tz_name``."""
    return today_gregorian(tz_name=tz_name, use_ntp_offset=use_ntp_offset).isoformat()


def normalize_digits(s: Optional[str]) -> str:
    """Convert Persian and Arabic unicode digits to ASCII standard digits."""
    if s is None:
        return ""
    return str(s).translate(_PERSIAN_ARABIC_TO_ASCII)


def to_persian_digits(s: Optional[str]) -> str:
    """Convert ASCII digits to Persian digits."""
    if s is None:
        return ""
    return str(s).translate(_ASCII_TO_PERSIAN)


# ---------------------------------------------------------------------------
# Core Date Parsing, Origin Detection & Conversion
# ---------------------------------------------------------------------------

def parse_date_parts(date_str: str) -> Optional[Tuple[int, int, int]]:
    """Parse 'YYYY/MM/DD' or 'YYYY-MM-DD' into (year, month, day) using normalized digits."""
    if not date_str:
        return None
    cleaned = _BIDI_RE.sub("", normalize_digits(str(date_str))).strip()
    m = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})$", cleaned)
    if not m:
        return None
    try:
        y, mth, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mth <= 12 and 1 <= d <= 31:
            return y, mth, d
    except (ValueError, TypeError):
        pass
    return None


def detect_date_calendar(
    date_str: str,
    fallback_cal: str = CALENDAR_JALALI,
    explicit_cal: Optional[str] = None,
) -> str:
    """Resolve calendar system explicitly without heuristic Jalali/Hijri year guessing.

    - Canonical ISO Gregorian ``YYYY-MM-DD`` or years >= 1900 return ``gregorian``.
    - Otherwise ``explicit_cal`` or ``fallback_cal`` governs (never guess Jalali vs Hijri from numeric year).
    """
    if explicit_cal:
        return CALENDAR_LOOKUP.get(explicit_cal, CALENDAR_JALALI)
    fallback = CALENDAR_LOOKUP.get(fallback_cal, CALENDAR_JALALI)
    if not date_str:
        return fallback
    cleaned = _BIDI_RE.sub("", normalize_digits(str(date_str))).strip()
    m = re.match(r"^(\d{4})([/-])(\d{1,2})\2(\d{1,2})", cleaned)
    if not m:
        return fallback
    y = int(m.group(1))
    sep = m.group(2)
    if y >= 1900 or (sep == "-" and 1800 <= y <= 2300):
        return CALENDAR_GREGORIAN
    return fallback


def _is_tabular_hijri_leap(y: int) -> bool:
    """Kuwaiti/tabular 30-year arithmetic leap rule."""
    return (11 * int(y) + 14) % 30 < 11


def _tabular_hijri_month_days(y: int, m: int) -> int:
    if not (1 <= int(m) <= 12):
        raise ValueError(f"Invalid Hijri month: {m}")
    if int(m) == 12:
        return 30 if _is_tabular_hijri_leap(y) else 29
    return 30 if int(m) % 2 == 1 else 29


def _tabular_hijri_year_days(y: int) -> int:
    return 355 if _is_tabular_hijri_leap(y) else 354


def get_hijri_conversion_method(hijri_year: int) -> str:
    """Return ``umm_al_qura`` within hijridate's verified table, else ``tabular_extrapolated``."""
    if HIJRI_UMM_AL_QURA_MIN_YEAR <= int(hijri_year) <= HIJRI_UMM_AL_QURA_MAX_YEAR:
        return HIJRI_METHOD_UMM_AL_QURA
    return HIJRI_METHOD_TABULAR_EXTRAPOLATED


def _tabular_hijri_to_gregorian(y: int, m: int, d: int) -> date:
    """Deterministic arithmetic extrapolation anchored continuously at 1501/01/01 AH."""
    yy, mm, dd = int(y), int(m), int(d)
    if yy <= HIJRI_UMM_AL_QURA_MAX_YEAR or yy > 1750:
        raise ValueError(f"Extrapolated Hijri year out of supported bounds: {yy}")
    max_d = _tabular_hijri_month_days(yy, mm)
    if not (1 <= dd <= max_d):
        raise ValueError(f"Invalid extrapolated Hijri day {dd} for {yy}/{mm}")
    offset = 0
    for cur_y in range(HIJRI_UMM_AL_QURA_MAX_YEAR + 1, yy):
        offset += _tabular_hijri_year_days(cur_y)
    for cur_m in range(1, mm):
        offset += _tabular_hijri_month_days(yy, cur_m)
    offset += (dd - 1)
    return date.fromordinal(_HIJRI_EXTRAP_START_ORDINAL + offset)


def _gregorian_to_tabular_hijri(g_date: date) -> Tuple[int, int, int]:
    """Bijective inverse of ``_tabular_hijri_to_gregorian`` beyond 2077-11-16."""
    rem = g_date.toordinal() - _HIJRI_EXTRAP_START_ORDINAL
    if rem < 0:
        raise ValueError("Date is inside Umm al-Qura table range")
    yy = HIJRI_UMM_AL_QURA_MAX_YEAR + 1
    while yy <= 1750:
        yd = _tabular_hijri_year_days(yy)
        if rem < yd:
            break
        rem -= yd
        yy += 1
    mm = 1
    while mm <= 12:
        md = _tabular_hijri_month_days(yy, mm)
        if rem < md:
            break
        rem -= md
        mm += 1
    return yy, mm, rem + 1


def to_gregorian_date(y: int, m: int, d: int, cal_type: str) -> date:
    """Convert a year, month, day from the given calendar to python datetime.date."""
    cal = CALENDAR_LOOKUP.get(cal_type, CALENDAR_JALALI)
    if cal == CALENDAR_JALALI:
        jd = jdatetime.date(y, m, d)
        return jd.togregorian()
    elif cal == CALENDAR_HIJRI:
        if HIJRI_UMM_AL_QURA_MIN_YEAR <= int(y) <= HIJRI_UMM_AL_QURA_MAX_YEAR:
            h = hijridate.Hijri(y, m, d)
            return h.to_gregorian()
        if int(y) > HIJRI_UMM_AL_QURA_MAX_YEAR:
            return _tabular_hijri_to_gregorian(y, m, d)
        raise OverflowError(f"Hijri year {y} below Umm al-Qura range")
    elif cal == CALENDAR_GREGORIAN:
        return date(y, m, d)
    raise ValueError(f"Unsupported calendar type: {cal_type}")


def from_gregorian_date_with_meta(g_date: date, cal_type: str) -> Tuple[int, int, int, str]:
    """Return ``(year, month, day, method)`` identifying Umm al-Qura vs tabular extrapolation."""
    cal = CALENDAR_LOOKUP.get(cal_type, CALENDAR_JALALI)
    if cal == CALENDAR_JALALI:
        jd = jdatetime.date.fromgregorian(date=g_date)
        return jd.year, jd.month, jd.day, "jalali_arithmetic"
    elif cal == CALENDAR_HIJRI:
        if g_date <= _HIJRI_UMM_AL_QURA_MAX_GREG:
            h = hijridate.Gregorian(g_date.year, g_date.month, g_date.day).to_hijri()
            return h.year, h.month, h.day, HIJRI_METHOD_UMM_AL_QURA
        hy, hm, hd = _gregorian_to_tabular_hijri(g_date)
        return hy, hm, hd, HIJRI_METHOD_TABULAR_EXTRAPOLATED
    elif cal == CALENDAR_GREGORIAN:
        return g_date.year, g_date.month, g_date.day, "gregorian"
    raise ValueError(f"Unsupported calendar type: {cal_type}")


def from_gregorian_date(g_date: date, cal_type: str) -> Tuple[int, int, int]:
    """Convert a python datetime.date to (year, month, day) in the target calendar."""
    y, m, d, _ = from_gregorian_date_with_meta(g_date, cal_type)
    return y, m, d


def validate_date_in_bounds(y: int, m: int, d: int, cal_type: str) -> bool:
    """Validate calendar year bounds (1390-1600 Jalali, 1403-1613 Hijri, 2011-2221 Gregorian) & date validity."""
    cal = CALENDAR_LOOKUP.get(cal_type, CALENDAR_JALALI)
    y_min, y_max = CALENDAR_YEAR_BOUNDS.get(cal, CALENDAR_YEAR_BOUNDS[CALENDAR_JALALI])
    if not (y_min <= int(y) <= y_max and 1 <= int(m) <= 12 and 1 <= int(d) <= 31):
        return False
    try:
        to_gregorian_date(int(y), int(m), int(d), cal)
        return True
    except (TypeError, ValueError, OverflowError):
        return False


def convert_date(
    date_str: str,
    from_cal: str,
    to_cal: str,
    auto_detect_origin: bool = False,
) -> str:
    """Convert date string from one calendar system to another.

    Returns normalized 'YYYY/MM/DD'. If invalid, returns original string unmodified.
    """
    if not date_str:
        return date_str
    src_cal = CALENDAR_LOOKUP.get(from_cal, CALENDAR_JALALI)
    if auto_detect_origin:
        src_cal = detect_date_calendar(date_str, fallback_cal=src_cal)
    dst_cal = CALENDAR_LOOKUP.get(to_cal, CALENDAR_JALALI)

    parts = parse_date_parts(date_str)
    if not parts:
        return date_str

    y, m, d = parts
    if src_cal == dst_cal:
        return f"{y:04d}/{m:02d}/{d:02d}"

    try:
        g_date = to_gregorian_date(y, m, d, src_cal)
        ny, nm, nd = from_gregorian_date(g_date, dst_cal)
        return f"{ny:04d}/{nm:02d}/{nd:02d}"
    except Exception:
        return date_str


def parse_date_to_gregorian(
    date_or_dt_str: Optional[str],
    fallback_cal: str = CALENDAR_JALALI,
) -> Optional[date]:
    """Extract the leading date from a date/datetime value and convert to Gregorian ``date``."""
    if not date_or_dt_str:
        return None
    cleaned = _BIDI_RE.sub("", normalize_digits(str(date_or_dt_str))).strip()
    m = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})", cleaned)
    if not m:
        return None
    y, mth, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    origin_cal = detect_date_calendar(cleaned, fallback_cal=fallback_cal)
    try:
        return to_gregorian_date(y, mth, d, origin_cal)
    except Exception:
        return None


def is_date_in_range(
    value: Optional[str],
    from_str: Optional[str],
    to_str: Optional[str],
    active_cal: str = CALENDAR_JALALI,
    *,
    tz_name: str = DEFAULT_TIMEZONE,
) -> bool:
    """Return True if *value* falls within [from_str, to_str] inclusive across mixed calendars."""
    inst = parse_utc_instant(value)
    if inst is not None:
        d_val = inst.astimezone(resolve_timezone(tz_name)).date()
    else:
        d_val = parse_date_to_gregorian(value, fallback_cal=active_cal)
    d_from = parse_date_to_gregorian(from_str, fallback_cal=active_cal)
    d_to = parse_date_to_gregorian(to_str, fallback_cal=active_cal)
    if d_val is not None:
        if d_from is not None and d_val < d_from:
            return False
        if d_to is not None and d_val > d_to:
            return False
        if d_from is not None or d_to is not None:
            return True
    raw_val = normalize_digits(str(value or ""))[:10]
    raw_from = normalize_digits(str(from_str or ""))[:10]
    raw_to = normalize_digits(str(to_str or ""))[:10]
    if raw_from and raw_val < raw_from:
        return False
    if raw_to and raw_val > raw_to:
        return False
    return True


def add_calendar_days(
    start_date_str: str,
    days: int,
    cal_type: str = CALENDAR_JALALI,
) -> str:
    """Add exact calendar days while preserving/targeting the active calendar."""
    if not start_date_str or not str(start_date_str).strip():
        return ""
    g_start = parse_date_to_gregorian(start_date_str, fallback_cal=cal_type)
    if g_start is None:
        return start_date_str
    g_end = g_start + timedelta(days=int(days))
    dst_cal = CALENDAR_LOOKUP.get(cal_type, detect_date_calendar(start_date_str))
    y, m, d = from_gregorian_date(g_end, dst_cal)
    return f"{y:04d}/{m:02d}/{d:02d}"


def get_calendar_month_days(year: int, month: int, cal_type: str) -> int:
    """Return the exact number of days in (year, month) for the specified calendar."""
    cal = CALENDAR_LOOKUP.get(cal_type, CALENDAR_JALALI)
    if cal == CALENDAR_JALALI:
        if month <= 6:
            return 31
        if month <= 11:
            return 30
        return 30 if jdatetime.date(year, 1, 1).isleap() else 29
    if cal == CALENDAR_HIJRI:
        if HIJRI_UMM_AL_QURA_MIN_YEAR <= int(year) <= HIJRI_UMM_AL_QURA_MAX_YEAR:
            return hijridate.Hijri(year, month, 1).month_length()
        return _tabular_hijri_month_days(year, month)
    return std_calendar.monthrange(year, month)[1]


# ---------------------------------------------------------------------------
# Core Time Parsing & Conversion
# ---------------------------------------------------------------------------

def parse_time_parts_precise(time_str: str) -> Optional[Tuple[int, int, int, int]]:
    """
    Parse time string into 24-hour (hour, minute, second, microsecond).
    Supports:
      - 24h: '14:30:00', '14:30:00.123', '14:30', '09:15:20'
      - 12h English: '02:30:00 PM', '02:30:00 AM', '2:30 PM'
      - 12h legacy Persian: '02:30:00 ب.ظ', '02:30:00 ق.ظ'
    """
    if not time_str:
        return None
    raw = _BIDI_RE.sub("", normalize_digits(str(time_str))).strip()
    is_pm = bool(re.search(r"(?:ب\.?\s*ظ|\bpm\b)", raw, re.IGNORECASE))
    is_am = bool(re.search(r"(?:ق\.?\s*ظ|\bam\b)", raw, re.IGNORECASE))

    us = 0
    frac_m = re.search(r"[.,](\d{1,6})\b", raw)
    if frac_m:
        us = int(frac_m.group(1).ljust(6, "0")[:6])
        raw = raw[:frac_m.start()] + raw[frac_m.end():]

    clean_digits = re.sub(r"[^\d:]", "", raw)
    time_parts = [p for p in clean_digits.split(":") if p != ""]
    if len(time_parts) < 2:
        return None

    try:
        h = int(time_parts[0])
        m = int(time_parts[1])
        s = int(time_parts[2]) if len(time_parts) > 2 else 0

        if not (0 <= m < 60 and 0 <= s < 60):
            return None

        if is_pm or is_am:
            if not (1 <= h <= 12):
                return None
            if is_pm and h < 12:
                h += 12
            elif is_am and h == 12:
                h = 0
        else:
            if not (0 <= h < 24):
                return None

        return h, m, s, us
    except (ValueError, TypeError):
        return None


def parse_time_parts(time_str: str) -> Optional[Tuple[int, int, int]]:
    """Parse time string into 24-hour (hour, minute, second)."""
    res = parse_time_parts_precise(time_str)
    if res is None:
        return None
    return res[0], res[1], res[2]


def format_time_24h(h: int, m: int, s: int) -> str:
    """Format hour, minute, second into 24h 'HH:MM:SS'."""
    return f"{h:02d}:{m:02d}:{s:02d}"


def format_time_12h(h: int, m: int, s: int) -> str:
    """Format 24h hour, minute, second into English 12h 'hh:mm:ss AM/PM'."""
    suffix = "PM" if h >= 12 else "AM"
    h12 = h % 12
    if h12 == 0:
        h12 = 12
    return f"{h12:02d}:{m:02d}:{s:02d} {suffix}"


def convert_time(time_str: str, from_fmt: str, to_fmt: str) -> str:
    """
    Convert time string between 24h and 12h (English AM/PM) formats.
    Returns converted time string or original if unparseable.
    """
    if not time_str:
        return time_str
    dst_fmt = TIME_FORMAT_LOOKUP.get(to_fmt, TIME_FORMAT_24H)

    parts = parse_time_parts(time_str)
    if not parts:
        return time_str

    h, m, s = parts
    if dst_fmt == TIME_FORMAT_12H:
        return format_time_12h(h, m, s)
    return format_time_24h(h, m, s)


# ---------------------------------------------------------------------------
# Combined Datetime Conversion & Display Formatting
# ---------------------------------------------------------------------------

def convert_datetime_str(
    dt_str: str,
    from_cal: str = CALENDAR_JALALI,
    from_time_fmt: str = TIME_FORMAT_24H,
    to_cal: str = CALENDAR_JALALI,
    to_time_fmt: str = TIME_FORMAT_24H,
    auto_detect_origin: bool = False,
) -> str:
    """
    Convert combined datetime string (e.g. '1403/05/20 14:30:00' or '1403/05/20').
    Supports 'T' ISO separator as well as space separator.
    Safely preserves original text if unparseable.
    """
    if not dt_str:
        return dt_str

    cleaned = _BIDI_RE.sub("", str(dt_str)).strip()
    if not cleaned:
        return dt_str

    # Handle ISO T separator and optional subseconds cleanly
    if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", cleaned):
        cleaned = cleaned.replace("T", " ", 1)
    if "." in cleaned:
        m_sub = re.match(r"^(\d{4}[/-]\d{1,2}[/-]\d{1,2}\s+\d{1,2}:\d{2}:\d{2})\.\d+(.*)$", cleaned)
        if m_sub:
            cleaned = m_sub.group(1) + m_sub.group(2)

    # Normalize legacy 'Date - Time' separator into canonical single-space 'Date Time'
    cleaned = re.sub(r"\s*-\s*(?=\d{1,2}:\d{2})", " ", cleaned)

    tokens = cleaned.split(" ", 1)
    date_part = tokens[0]
    time_part = tokens[1].strip() if len(tokens) > 1 else ""

    converted_date = convert_date(
        date_part,
        from_cal,
        to_cal,
        auto_detect_origin=auto_detect_origin,
    )
    if not time_part:
        return converted_date

    converted_time = convert_time(time_part, from_time_fmt, to_time_fmt)
    return f"{converted_date} {converted_time}"


def parse_utc_instant(value: Optional[str]) -> Optional[datetime]:
    """Parse an explicit UTC/offset ISO-8601 instant (ending in ``Z`` or ``±HH:MM``)."""
    if not value:
        return None
    raw = _BIDI_RE.sub("", normalize_digits(str(value))).strip()
    if not _ISO_TZ_SUFFIX_RE.search(raw):
        return None
    iso_cand = raw[:-1] + "+00:00" if raw[-1] in ("Z", "z") else raw
    try:
        dt = datetime.fromisoformat(iso_cand)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def to_canonical_gregorian_date(
    date_str: Optional[str],
    active_cal: str = CALENDAR_JALALI,
    tz_name: Optional[str] = DEFAULT_TIMEZONE,
) -> str:
    """Convert a date or UTC instant string into canonical Gregorian ``YYYY-MM-DD``."""
    raw = _BIDI_RE.sub("", normalize_digits(str(date_str or ""))).strip()
    if not raw:
        return ""
    utc_dt = parse_utc_instant(raw)
    if utc_dt is not None:
        return utc_dt.astimezone(resolve_timezone(tz_name)).date().isoformat()
    src_cal = CALENDAR_LOOKUP.get(active_cal, CALENDAR_JALALI)
    detected = detect_date_calendar(raw, fallback_cal=src_cal)
    m = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?:\b|$)", raw)
    if not m:
        raise ValueError(f"تاریخ نامعتبر است: {date_str}")
    y, mth, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    g_date = to_gregorian_date(y, mth, d, detected)
    return g_date.isoformat()


def to_canonical_utc_instant(
    dt_str: Optional[str],
    active_cal: str = CALENDAR_JALALI,
    tz_name: Optional[str] = DEFAULT_TIMEZONE,
    use_current_time_if_date_only: bool = True,
) -> str:
    """Convert a date/datetime expression into immutable UTC ISO-8601 ``YYYY-MM-DDTHH:MM:SS.fffZ``."""
    raw = _BIDI_RE.sub("", normalize_digits(str(dt_str or ""))).strip()
    if not raw:
        return now_utc_iso()
    utc_dt = parse_utc_instant(raw)
    if utc_dt is not None:
        return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    normalized = re.sub(r"\s*-\s*(?=\d{1,2}:\d{2})", " ", raw.replace("T", " ", 1))
    m = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})(.*)$", normalized)
    if not m:
        raise ValueError(f"زمان نامعتبر است: {dt_str}")
    src_cal = CALENDAR_LOOKUP.get(active_cal, CALENDAR_JALALI)
    date_tok = f"{m.group(1)}/{m.group(2)}/{m.group(3)}"
    detected = detect_date_calendar(date_tok, fallback_cal=src_cal)
    g_date = to_gregorian_date(int(m.group(1)), int(m.group(2)), int(m.group(3)), detected)

    tz = resolve_timezone(tz_name)
    tail = m.group(4).strip()
    t_parts = parse_time_parts_precise(tail) if tail else None
    if t_parts is not None:
        h, mi, s, us = t_parts
    elif use_current_time_if_date_only:
        local_now = now_utc().astimezone(tz)
        h, mi, s, us = local_now.hour, local_now.minute, local_now.second, local_now.microsecond
    else:
        h, mi, s, us = 0, 0, 0, 0

    local_dt = datetime(g_date.year, g_date.month, g_date.day, h, mi, s, us, tzinfo=tz)
    return local_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def format_date_for_display(
    date_or_dt_str: Optional[str],
    cal_type: str = CALENDAR_JALALI,
    tz_name: Optional[str] = DEFAULT_TIMEZONE,
) -> str:
    """Render a canonical Gregorian date, UTC instant, or legacy date in ``cal_type``."""
    if not date_or_dt_str or not str(date_or_dt_str).strip():
        return ""
    raw = _BIDI_RE.sub("", normalize_digits(str(date_or_dt_str))).strip()
    target_cal = CALENDAR_LOOKUP.get(cal_type, CALENDAR_JALALI)
    utc_dt = parse_utc_instant(raw)
    if utc_dt is not None:
        g_date = utc_dt.astimezone(resolve_timezone(tz_name)).date()
    else:
        g_date = parse_date_to_gregorian(raw, fallback_cal=target_cal)
    if g_date is None:
        return raw
    try:
        ny, nm, nd = from_gregorian_date(g_date, target_cal)
        return f"{ny:04d}/{nm:02d}/{nd:02d}"
    except Exception:
        return g_date.strftime("%Y/%m/%d")


def format_timestamp_for_display(
    dt_str: Optional[str],
    cal_type: str = CALENDAR_JALALI,
    time_fmt: str = TIME_FORMAT_24H,
    tz_name: Optional[str] = DEFAULT_TIMEZONE,
) -> str:
    """Render an immutable UTC instant or legacy timestamp in ``(tz_name, cal_type, time_fmt)``."""
    if not dt_str or not str(dt_str).strip():
        return "—"
    raw = _BIDI_RE.sub("", normalize_digits(str(dt_str))).strip()
    target_cal = CALENDAR_LOOKUP.get(cal_type, CALENDAR_JALALI)
    target_tf = TIME_FORMAT_LOOKUP.get(time_fmt, TIME_FORMAT_24H)

    utc_dt = parse_utc_instant(raw)
    if utc_dt is not None:
        local_dt = utc_dt.astimezone(resolve_timezone(tz_name))
        g_date = local_dt.date()
        t_parts = (local_dt.hour, local_dt.minute, local_dt.second)
    else:
        cleaned = raw.replace("T", " ", 1)
        cleaned = re.sub(r"\s*-\s*(?=\d{1,2}:\d{2})", " ", cleaned)
        if "." in cleaned and re.match(r"^\d{4}[/-]\d{1,2}[/-]\d{1,2}", cleaned):
            cleaned = re.sub(r"\.\d+", "", cleaned)
        tokens = cleaned.split(" ", 1)
        g_date = parse_date_to_gregorian(tokens[0], fallback_cal=target_cal)
        if g_date is None:
            return raw or "—"
        t_parts = parse_time_parts(tokens[1]) if len(tokens) > 1 else None

    try:
        ny, nm, nd = from_gregorian_date(g_date, target_cal)
        date_out = f"{ny:04d}/{nm:02d}/{nd:02d}"
    except Exception:
        date_out = g_date.strftime("%Y/%m/%d")

    if t_parts is None:
        return f"{date_out} 12:00 AM" if target_tf == TIME_FORMAT_12H else f"{date_out} 00:00"

    h, m, _s = t_parts
    if target_tf == TIME_FORMAT_12H:
        suffix = "PM" if h >= 12 else "AM"
        h12 = h % 12 or 12
        return f"{date_out} {h12:02d}:{m:02d} {suffix}"
    return f"{date_out} {h:02d}:{m:02d}"


def chronological_sort_key(
    value: Optional[str],
    fallback_cal: str = CALENDAR_JALALI,
    tz_name: Optional[str] = DEFAULT_TIMEZONE,
) -> Optional[Tuple[int, int, int, int, int, int]]:
    """Build a chronological sort tuple ``(0, date_ordinal, hour24, min, sec, usec)``."""
    raw = _BIDI_RE.sub("", normalize_digits(str(value or ""))).strip()
    if not raw:
        return None

    utc_dt = parse_utc_instant(raw)
    if utc_dt is not None:
        local_dt = utc_dt.astimezone(resolve_timezone(tz_name))
        return (
            0,
            local_dt.date().toordinal(),
            local_dt.hour,
            local_dt.minute,
            local_dt.second,
            local_dt.microsecond,
        )

    # Normalize separator between date and time (e.g. '1405/01/15 - 02:30 PM' or ISO 'T')
    normalized = re.sub(r"\s*-\s*(?=\d{1,2}:\d{2})", " ", raw.replace("T", " ", 1))

    # Case 1: Leading date YYYY/MM/DD (or YYYY-MM-DD) + optional time
    m_date = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})(.*)$", normalized)
    if m_date:
        date_token = f"{m_date.group(1)}/{m_date.group(2)}/{m_date.group(3)}"
        g_date = parse_date_to_gregorian(date_token, fallback_cal=fallback_cal)
        ordinal = (
            g_date.toordinal()
            if g_date is not None
            else (int(m_date.group(1)) * 400 + int(m_date.group(2)) * 32 + int(m_date.group(3)))
        )
        tail = m_date.group(4).strip()
        t_parts = parse_time_parts_precise(tail) if tail else None
        h, m, s, us = t_parts if t_parts is not None else (0, 0, 0, 0)
        return (0, ordinal, h, m, s, us)

    # Case 2: DD/MM/YYYY format
    m_dmy = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})(.*)$", normalized)
    if m_dmy:
        y, mth, d = int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1))
        g_date = parse_date_to_gregorian(f"{y:04d}/{mth:02d}/{d:02d}", fallback_cal=fallback_cal)
        ordinal = g_date.toordinal() if g_date is not None else (y * 400 + mth * 32 + d)
        tail = m_dmy.group(4).strip()
        t_parts = parse_time_parts_precise(tail) if tail else None
        h, m, s, us = t_parts if t_parts is not None else (0, 0, 0, 0)
        return (0, ordinal, h, m, s, us)

    # Case 3: Pure time string (e.g. '09:15:00 AM' vs '02:30:00 PM')
    if re.match(r"^\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d{1,6})?)?(?:\s*(?:am|pm|ق\.?\s*ظ|ب\.?\s*ظ))?$", normalized, re.IGNORECASE):
        t_parts = parse_time_parts_precise(normalized)
        if t_parts is not None:
            h, m, s, us = t_parts
            return (0, 0, h, m, s, us)

    return None


# ---------------------------------------------------------------------------
# Live "Now" & "Today" Helpers (Timezone + NTP aware)
# ---------------------------------------------------------------------------

def get_today_date(
    cal_type: str = CALENDAR_JALALI,
    tz_name: Optional[str] = DEFAULT_TIMEZONE,
) -> str:
    """Return today's date formatted as 'YYYY/MM/DD' in ``(cal_type, tz_name)``."""
    today_g = today_gregorian(tz_name=tz_name)
    try:
        y, m, d = from_gregorian_date(today_g, cal_type)
        return f"{y:04d}/{m:02d}/{d:02d}"
    except Exception:
        return today_g.strftime("%Y/%m/%d")


def get_now_time(
    time_fmt: str = TIME_FORMAT_24H,
    tz_name: Optional[str] = DEFAULT_TIMEZONE,
) -> str:
    """Return current time in requested time format ('24h' or '12h') inside ``tz_name``."""
    now = now_utc().astimezone(resolve_timezone(tz_name))
    if TIME_FORMAT_LOOKUP.get(time_fmt) == TIME_FORMAT_12H:
        return format_time_12h(now.hour, now.minute, now.second)
    return format_time_24h(now.hour, now.minute, now.second)


def get_now_datetime(
    cal_type: str = CALENDAR_JALALI,
    time_fmt: str = TIME_FORMAT_24H,
    tz_name: Optional[str] = DEFAULT_TIMEZONE,
) -> str:
    """Return current formatted datetime string in ``(cal_type, time_fmt, tz_name)``."""
    return f"{get_today_date(cal_type, tz_name=tz_name)} {get_now_time(time_fmt, tz_name=tz_name)}"
