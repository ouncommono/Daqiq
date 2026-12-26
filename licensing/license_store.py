# licensing/license_store.py
"""Database-independent persistent storage for Daqiq offline licenses and clock state.

Enforces deterministic LocalAppData -> ProgramData storage paths, atomic file writes,
multi-location HMAC clock-state mirroring (LocalAppData + Registry HKCU + AppData),
and tamper-evident offline clock-rollback protection.
"""

import base64
import ctypes
from ctypes import wintypes
import datetime
import hashlib
import hmac
import json
import os
import sys
import uuid
from typing import Optional, Tuple, Dict, Any, List

from .license_models import (
    StorageError,
    ClockRollbackError,
)

CLOCK_TOLERANCE_SECONDS = 900  # 15 minutes tolerance for standard clock jitter
DEFAULT_CLOCK_TOLERANCE_SECONDS = 86400  # 24 hours allowable clock skew tolerance
CLOCK_STATE_FILENAME = "clock_state.json"
PRIMARY_CLOCK_FILE = ".clock_state.dat"
RUNTIME_ANCHOR_FILE = ".runtime_anchor.dat"
CLOCK_SECRET_FILENAME = ".clock_seal.dpapi"
LICENSE_FILENAME = "license.daqlic"
# Legacy V2/V3 HMAC constant retained read-only to upgrade pre-5.1.6 anchors without invalidation.
HMAC_SECRET_CONSTANT = b"DAQIQ-CLOCK-GUARD-V2-SECRET-93810482"
_CLOCK_DPAPI_ENTROPY = b"DAQIQ-CLOCK-SEAL-V4-ENTROPY"


def get_per_user_dir() -> str:
    """Return %LOCALAPPDATA%\\Daqiq\\license or cross-platform equivalent."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.path.expanduser("~")
    path = os.path.join(base, "Daqiq", "license")
    return os.path.normpath(path)


def get_machine_wide_dir() -> str:
    """Return %PROGRAMDATA%\\Daqiq\\license or cross-platform equivalent."""
    if sys.platform == "win32":
        base = os.environ.get("PROGRAMDATA", "C:\\ProgramData")
    else:
        base = "/tmp"
    path = os.path.join(base, "Daqiq", "license")
    return os.path.normpath(path)


def get_roaming_appdata_dir() -> str:
    """Return %APPDATA%\\Daqiq or cross-platform equivalent."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    else:
        base = os.path.expanduser("~")
    path = os.path.join(base, "Daqiq")
    return os.path.normpath(path)


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _dpapi_protect(raw_secret: bytes, entropy: bytes = _CLOCK_DPAPI_ENTROPY) -> Optional[bytes]:
    """Protect bytes using Windows DPAPI CryptProtectData (fail closed -> None on failure)."""
    if sys.platform != "win32" or not hasattr(ctypes, "windll"):
        return None
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        protect_fn = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            ctypes.c_void_p,
            wintypes.LPCWSTR,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
        )(("CryptProtectData", crypt32))
        local_free_fn = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p)(("LocalFree", kernel32))
        in_buf = ctypes.create_string_buffer(raw_secret, len(raw_secret))
        ent_buf = ctypes.create_string_buffer(entropy, len(entropy))
        blob_in = _DATA_BLOB(len(raw_secret), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_ubyte)))
        blob_ent = _DATA_BLOB(len(entropy), ctypes.cast(ent_buf, ctypes.POINTER(ctypes.c_ubyte)))
        blob_out = _DATA_BLOB()
        ok = protect_fn(
            ctypes.byref(blob_in),
            "DaqiqClockSealV4",
            ctypes.byref(blob_ent),
            None,
            None,
            0x01,  # CRYPTPROTECT_UI_FORBIDDEN
            ctypes.byref(blob_out),
        )
        if not ok:
            return None
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            if blob_out.pbData:
                local_free_fn(blob_out.pbData)
    except Exception:
        return None


def _dpapi_unprotect(cipher_blob: bytes, entropy: bytes = _CLOCK_DPAPI_ENTROPY) -> Optional[bytes]:
    """Unprotect bytes sealed with Windows DPAPI CryptUnprotectData."""
    if sys.platform != "win32" or not hasattr(ctypes, "windll") or not cipher_blob:
        return None
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        unprotect_fn = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
        )(("CryptUnprotectData", crypt32))
        local_free_fn = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p)(("LocalFree", kernel32))
        in_buf = ctypes.create_string_buffer(cipher_blob, len(cipher_blob))
        ent_buf = ctypes.create_string_buffer(entropy, len(entropy))
        blob_in = _DATA_BLOB(len(cipher_blob), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_ubyte)))
        blob_ent = _DATA_BLOB(len(entropy), ctypes.cast(ent_buf, ctypes.POINTER(ctypes.c_ubyte)))
        blob_out = _DATA_BLOB()
        ok = unprotect_fn(
            ctypes.byref(blob_in),
            None,
            ctypes.byref(blob_ent),
            None,
            None,
            0x01,
            ctypes.byref(blob_out),
        )
        if not ok:
            return None
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            if blob_out.pbData:
                local_free_fn(blob_out.pbData)
    except Exception:
        return None


def _compute_clock_hmac(last_seen_iso: str, device_fingerprint: str) -> str:
    """Verify legacy V2/V3 HMAC-SHA256 high-water mark."""
    key = hashlib.sha256(HMAC_SECRET_CONSTANT + device_fingerprint.encode("utf-8")).digest()
    msg = f"CLOCK-V2|{last_seen_iso}|{device_fingerprint}".encode("utf-8")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def _compute_clock_hmac_v4(last_seen_iso: str, device_fingerprint: str, secret_key: bytes) -> str:
    """Compute DPAPI-bound V4 HMAC-SHA256 for monotonic clock anchors."""
    key = hashlib.sha256(
        b"DAQIQ-CLOCK-V4|" + bytes(secret_key) + b"|" + device_fingerprint.encode("utf-8")
    ).digest()
    msg = f"CLOCK-V4|{last_seen_iso}|{device_fingerprint}".encode("utf-8")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


class LicenseStore:
    """Manages persistent read/write operations for licenses and clock state."""

    def __init__(
        self,
        machine_dir: Optional[str] = None,
        user_dir: Optional[str] = None,
        roaming_dir: Optional[str] = None,
    ):
        self.machine_dir = machine_dir or get_machine_wide_dir()
        self.user_dir = user_dir or get_per_user_dir()
        self._is_test_env = bool(machine_dir or user_dir)
        self.roaming_dir = roaming_dir or (
            os.path.join(self.user_dir, ".roaming_anchor")
            if self._is_test_env
            else get_roaming_appdata_dir()
        )

    def _get_search_dirs(self) -> List[str]:
        """Return list of candidate directories in write priority order."""
        dirs = [self.machine_dir, self.user_dir, self.roaming_dir]
        unique_dirs: List[str] = []
        for d in dirs:
            if d and d not in unique_dirs:
                unique_dirs.append(d)
        return unique_dirs

    def _get_read_dirs(self) -> List[str]:
        """Return candidate directories in read priority order (per-user first, then machine-wide)."""
        dirs = [self.user_dir, self.machine_dir, self.roaming_dir]
        unique_dirs: List[str] = []
        for d in dirs:
            if d and d not in unique_dirs:
                unique_dirs.append(d)
        return unique_dirs

    def _resolve_read_path(self, filename: str) -> Optional[str]:
        """Check user_dir first, then machine_dir, then roaming_dir."""
        for d in self._get_read_dirs():
            target = os.path.join(d, filename)
            if os.path.isfile(target):
                return target
        return None

    def _resolve_write_target(self, filename: str) -> Tuple[str, str]:
        """Determine writable target path (attempting Machine-Wide, falling back to Per-User)."""
        for d in self._get_search_dirs():
            try:
                os.makedirs(d, exist_ok=True)
                probe = os.path.join(d, f".probe_{uuid.uuid4().hex}.tmp")
                with open(probe, "w", encoding="utf-8") as f:
                    f.write("ok")
                os.remove(probe)
                return d, os.path.join(d, filename)
            except (PermissionError, OSError):
                continue
        raise StorageError("هیچ مسیر قابل نوشتنی برای ذخیره‌سازی لایسنس در سیستم یافت نشد.")

    def load_license_bytes(self) -> Optional[bytes]:
        """Read raw bytes of the stored license from disk, or None if missing."""
        path = self._resolve_read_path(LICENSE_FILENAME)
        if not path:
            return None
        try:
            with open(path, "rb") as f:
                return f.read()
        except Exception as e:
            raise StorageError(f"خطا در خواندن فایل لایسنس ذخیره‌شده: {e}") from e

    @staticmethod
    def _atomic_write_bytes(target_dir: str, filename: str, raw_bytes: bytes) -> str:
        os.makedirs(target_dir, exist_ok=True)
        target_file = os.path.join(target_dir, filename)
        tmp_file = os.path.join(target_dir, f"{filename}.{uuid.uuid4().hex}.tmp")
        try:
            with open(tmp_file, "wb") as f:
                f.write(raw_bytes)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_file, target_file)
            return target_file
        except Exception:
            if os.path.exists(tmp_file):
                try:
                    os.remove(tmp_file)
                except Exception:
                    pass
            raise

    def save_license_bytes_atomic(self, raw_bytes: bytes) -> str:
        """Atomically persist raw license bytes to disk without damaging existing files."""
        target_dir, target_file = self._resolve_write_target(LICENSE_FILENAME)
        try:
            saved_path = self._atomic_write_bytes(target_dir, LICENSE_FILENAME, raw_bytes)
        except Exception as e:
            raise StorageError(f"خطا در ذخیره‌سازی اتمیک لایسنس: {e}") from e

        # Mirror to per-user directory when primary write targeted machine_dir so user-level updates stay consistent.
        if self.user_dir and self.user_dir != target_dir:
            try:
                self._atomic_write_bytes(self.user_dir, LICENSE_FILENAME, raw_bytes)
            except (PermissionError, OSError):
                pass
        return saved_path

    def remove_license(self) -> bool:
        """Remove stored license from all candidate directories."""
        removed = False
        for d in self._get_search_dirs():
            target = os.path.join(d, LICENSE_FILENAME)
            if os.path.isfile(target):
                try:
                    os.remove(target)
                    removed = True
                except Exception:
                    pass
        return removed

    def _write_anchor_atomic(self, directory: str, filename: str, state_dict: dict) -> bool:
        """Atomically persist clock state to an anchor location, returning True if successful."""
        try:
            os.makedirs(directory, exist_ok=True)
            target = os.path.join(directory, filename)
            tmp = os.path.join(directory, f"{filename}.{uuid.uuid4().hex}.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(state_dict, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, target)
            return True
        except (PermissionError, OSError):
            return False

    def _get_or_create_clock_secret(self, *, create: bool = True) -> Optional[bytes]:
        """Load DPAPI-sealed local clock HMAC secret (creating it atomically if absent)."""
        for d in self._get_read_dirs():
            if not d:
                continue
            target = os.path.join(d, CLOCK_SECRET_FILENAME)
            if not os.path.isfile(target):
                continue
            try:
                with open(target, "r", encoding="utf-8") as sf:
                    raw_txt = sf.read().strip()
                if raw_txt.startswith("V4DPAPI:"):
                    blob = base64.b64decode(raw_txt[len("V4DPAPI:"):].encode("ascii"))
                    secret = _dpapi_unprotect(blob)
                    if secret and len(secret) >= 32:
                        return secret
                elif sys.platform != "win32" and raw_txt.startswith("V4POSIX:"):
                    secret = base64.b64decode(raw_txt[len("V4POSIX:"):].encode("ascii"))
                    if secret and len(secret) >= 32:
                        return secret
            except Exception:
                continue

        if not create:
            return None

        new_secret = os.urandom(32)
        if sys.platform == "win32":
            sealed = _dpapi_protect(new_secret)
            if not sealed:
                return None
            payload_bytes = b"V4DPAPI:" + base64.b64encode(sealed)
        else:
            payload_bytes = b"V4POSIX:" + base64.b64encode(new_secret)

        wrote_any = False
        for d in (self.user_dir, self.roaming_dir, self.machine_dir):
            if not d:
                continue
            # Never clobber an existing unreadable secret on shared machine_dir (e.g. another Windows user).
            if d == self.machine_dir and os.path.isfile(os.path.join(d, CLOCK_SECRET_FILENAME)):
                continue
            try:
                written_path = self._atomic_write_bytes(d, CLOCK_SECRET_FILENAME, payload_bytes)
                if sys.platform != "win32":
                    try:
                        os.chmod(written_path, 0o600)
                    except OSError:
                        pass
                wrote_any = True
            except (PermissionError, OSError):
                continue
        return new_secret if wrote_any else None

    def check_and_update_clock_state(
        self,
        device_fingerprint: str,
        is_subscription: bool,
        now_utc: Optional[datetime.datetime] = None,
        tolerance_sec: int = CLOCK_TOLERANCE_SECONDS,
    ) -> datetime.datetime:
        """Verify high-water mark across multi-location redundant filesystem anchors.

        Uses DPAPI-sealed HMAC-SHA256 V4 High-Water-Mark anchors across independent locations,
        seamlessly accepting and upgrading valid legacy V2/V3 anchors without breaking offline licenses.
        """
        if now_utc is None:
            now_utc = datetime.datetime.now(datetime.timezone.utc)
        elif now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=datetime.timezone.utc)
        else:
            now_utc = now_utc.astimezone(datetime.timezone.utc)

        clock_secret = self._get_or_create_clock_secret(create=False)

        # 1. Read and authenticate all redundant filesystem anchors
        anchor_files = [PRIMARY_CLOCK_FILE, RUNTIME_ANCHOR_FILE, CLOCK_STATE_FILENAME]
        verified_timestamps: List[datetime.datetime] = []

        for d in self._get_search_dirs():
            if not d:
                continue
            for a_name in anchor_files:
                target = os.path.join(d, a_name)
                if os.path.isfile(target):
                    try:
                        with open(target, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        if isinstance(data, dict):
                            s_iso = data.get("last_seen_utc")
                            s_hmac = data.get("hmac_tag")
                            ver = int(data.get("version") or 2)
                            if s_iso and s_hmac:
                                tag_ok = False
                                if ver >= 4:
                                    if clock_secret is not None:
                                        expected_v4 = _compute_clock_hmac_v4(s_iso, device_fingerprint, clock_secret)
                                        tag_ok = hmac.compare_digest(s_hmac, expected_v4)
                                else:
                                    expected_v2 = _compute_clock_hmac(s_iso, device_fingerprint)
                                    tag_ok = hmac.compare_digest(s_hmac, expected_v2)
                                if tag_ok:
                                    clean_iso = s_iso.strip()
                                    if clean_iso.endswith("Z"):
                                        clean_iso = clean_iso[:-1] + "+00:00"
                                    p = datetime.datetime.fromisoformat(clean_iso)
                                    if p.tzinfo is None:
                                        p = p.replace(tzinfo=datetime.timezone.utc)
                                    verified_timestamps.append(p)
                    except Exception:
                        pass

        # High-water mark is maximum verified timestamp across all anchors
        last_seen = max(verified_timestamps) if verified_timestamps else None

        # Check for clock rollback on subscriptions/trials
        if is_subscription and last_seen is not None:
            allowed_floor = last_seen - datetime.timedelta(seconds=tolerance_sec)
            if now_utc < allowed_floor:
                diff = int((last_seen - now_utc).total_seconds())
                raise ClockRollbackError(
                    f"عقب کشیدن ساعت سیستم تشخیص داده شد (اختلاف {diff} ثانیه). لطفاً ساعت و تاریخ ویندوز را همگام‌سازی نمایید."
                )

        # Update high-water mark and seal with V4 DPAPI HMAC
        new_high = now_utc
        if last_seen is not None and last_seen > now_utc:
            new_high = last_seen

        write_secret = clock_secret or self._get_or_create_clock_secret(create=True)
        if write_secret is None:
            raise StorageError("امکان محافظت امن از لنگر زمانی (DPAPI) در این سیستم فراهم نشد.")

        new_iso = new_high.strftime("%Y-%m-%dT%H:%M:%SZ")
        new_hmac = _compute_clock_hmac_v4(new_iso, device_fingerprint, write_secret)
        state_dict = {
            "version": 4,
            "last_seen_utc": new_iso,
            "hmac_tag": new_hmac,
        }

        # 2. Multi-location redundant filesystem writes (Zero Windows Registry calls!)
        # Primary user directory (%LOCALAPPDATA%\Daqiq\license): .clock_state.dat + clock_state.json
        if self.user_dir:
            self._write_anchor_atomic(self.user_dir, PRIMARY_CLOCK_FILE, state_dict)
            self._write_anchor_atomic(self.user_dir, CLOCK_STATE_FILENAME, state_dict)

        # Roaming AppData directory (%APPDATA%\Daqiq): .runtime_anchor.dat
        if self.roaming_dir and self.roaming_dir != self.user_dir:
            self._write_anchor_atomic(self.roaming_dir, RUNTIME_ANCHOR_FILE, state_dict)

        # Machine-wide directory (%PROGRAMDATA%\Daqiq\license): .runtime_anchor.dat (if writable)
        if self.machine_dir and self.machine_dir != self.user_dir:
            self._write_anchor_atomic(self.machine_dir, RUNTIME_ANCHOR_FILE, state_dict)

        return new_high
