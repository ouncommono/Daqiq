# Prompt 8-R3 Live Protocol-Level NTP Probe Record — Daqiq v5.1.6

**Probe Date:** `2026-12-25T19:52:43Z` – `2026-12-25T19:52:51Z` (UTC)  
**Environment:** Windows 11 Pro `10.0.26100` AMD64, Python `3.14.6`, direct UDP/123 SNTPv4 client (`LI=0, VN=4, Mode=3`, `48`-byte packet, `timeout=2.5s`, up to 2 resolved IPv4 attempts per host).  
**Host Clock Safety:** Read-only probe only; **zero** OS clock modifications performed.

---

## 1. Configured Server Chain (`utils/datetime_format.py`)
`DEFAULT_NTP_SERVERS = ("ntp.iranet.ir", "ntp.ultratime.ir", "ntp.time.ir", "0.asia.pool.ntp.org", "time.cloudflare.com", "pool.ntp.org", "time.nist.gov")`  
Research basis: [NTP_RESEARCH.md](file:///d:/Projects/Antigravity/Daqiq/docs/engineering/release_5_1_6/NTP_RESEARCH.md) (IPM/IRACNET AS6736 institutional Iranian primary `ntp.iranet.ir`, independent Iranian public servers, regional Asia Pool, Cloudflare Anycast, Global Pool, and NIST Stratum-1 raw-UTC sources).

---

## 2. Two-Round Live UDP/123 Protocol Probe Results (`14 / 14` OK on Attempt 1)

### Round 1
| Hostname | Probe UTC | IP Used (DNS IPv4s) | LI / VN / Mode | Stratum | Origin Match | Orig TS (`sec.frac`) | Tx TS (`sec.frac`) | RTT (ms) | Offset (s) | Status |
|---|---|---|---|---:|---|---|---|---:|---:|---|
| `ntp.iranet.ir` | `2026-12-25T19:52:43.285Z` | `194.225.150.25` | `0 / 4 / 4` | 2 | `true` | `4007217163.1266909184` | `4007217161.1517661977` | `322.78` | `-2.103717` | `OK` |
| `ntp.ultratime.ir` | `2026-12-25T19:52:43.618Z` | `62.60.214.47` | `0 / 4 / 4` | 5 | `true` | `4007217163.3564541952` | `4007217161.3589635792` | `275.38` | `-2.131991` | `OK` |
| `ntp.time.ir` | `2026-12-25T19:52:44.105Z` | `185.192.112.101` | `0 / 4 / 4` | 4 | `true` | `4007217164.456141824` | `4007217162.341479350` | `222.74` | `-2.138296` | `OK` |
| `0.asia.pool.ntp.org` | `2026-12-25T19:52:44.329Z` | `202.12.97.45` *(4 IPs)* | `0 / 4 / 4` | 1 | `true` | `4007217165.2771406848` | `4007217163.2819312185` | `348.38` | `-2.163150` | `OK` |
| `time.cloudflare.com` | `2026-12-25T19:52:45.993Z` | `162.159.200.123` *(2 IPs)* | `0 / 4 / 4` | 3 | `true` | `4007217166.1013850112` | `4007217164.654069990` | `240.50` | `-2.204237` | `OK` |
| `pool.ntp.org` | `2026-12-25T19:52:46.476Z` | `185.51.192.62` *(4 IPs)* | `0 / 4 / 4` | 2 | `true` | `4007217166.3380431872` | `4007217164.3013689532` | `246.24` | `-2.208658` | `OK` |
| `time.nist.gov` | `2026-12-25T19:52:47.033Z` | `132.163.96.2` | `0 / 3 / 4` | 1 | `true` | `4007217167.1230133248` | `4007217165.1226500981` | `284.11` | `-2.142973` | `OK` |

### Round 2
| Hostname | Probe UTC | IP Used (DNS IPv4s) | LI / VN / Mode | Stratum | Origin Match | Orig TS (`sec.frac`) | Tx TS (`sec.frac`) | RTT (ms) | Offset (s) | Status |
|---|---|---|---|---:|---|---|---|---:|---:|---|
| `ntp.iranet.ir` | `2026-12-25T19:52:49.071Z` | `194.225.150.25` | `0 / 4 / 4` | 2 | `true` | `4007217169.323677184` | `4007217167.203644450` | `257.95` | `-2.156976` | `OK` |
| `ntp.ultratime.ir` | `2026-12-25T19:52:49.333Z` | `62.60.214.47` | `0 / 4 / 4` | 5 | `true` | `4007217169.1434328064` | `4007217167.1537739948` | `630.98` | `-2.291590` | `OK` |
| `ntp.time.ir` | `2026-12-25T19:52:49.965Z` | `185.192.112.101` | `0 / 4 / 4` | 4 | `true` | `4007217169.4149118976` | `4007217168.137128842` | `341.31` | `-2.104932` | `OK` |
| `0.asia.pool.ntp.org` | `2026-12-25T19:52:50.307Z` | `202.12.97.45` *(4 IPs)* | `0 / 4 / 4` | 1 | `true` | `4007217170.1324643328` | `4007217168.1443487593` | `375.84` | `-2.160389` | `OK` |
| `time.cloudflare.com` | `2026-12-25T19:52:50.684Z` | `162.159.200.123` *(2 IPs)* | `0 / 4 / 4` | 3 | `true` | `4007217170.2942175232` | `4007217168.2586721938` | `241.30` | `-2.203576` | `OK` |
| `pool.ntp.org` | `2026-12-25T19:52:50.926Z` | `185.51.192.62` *(4 IPs)* | `0 / 4 / 4` | 2 | `true` | `4007217170.3982234624` | `4007217168.3617758218` | `271.11` | `-2.220511` | `OK` |
| `time.nist.gov` | `2026-12-25T19:52:51.198Z` | `132.163.96.3` | `0 / 3 / 4` | 1 | `true` | `4007217171.1403420672` | `4007217169.1354385819` | `283.41` | `-2.153181` | `OK` |

**Cross-Source Consensus:** All 7 independent sources agree on the host clock offset within **`-2.1037s` .. `-2.2916s`** (`0.19s` spread across Iran, Asia, Cloudflare, Global Pool, and NIST Stratum-1).

---

## 3. Production `NtpTimeService` Quorum, Fallback & Offline Checks (`task-5473`)
- **Live default chain:** `{"status": "synced", "server": "0.asia.pool.ntp.org", "quality": "good", "sample_count": 4, "offset_seconds": -2.330705, "rtt_ms": 408.03}` (4-source quorum; displayed metadata picks lowest-stratum agreeing sample).
- **Primary (`ntp.iranet.ir`) unavailable fallback:** `{"status": "synced", "server": "0.asia.pool.ntp.org", "quality": "good", "sample_count": 3}` — seamlessly completed quorum using remaining sources.
- **Total offline fallback:** `{"status": "offline", "quality": "offline", "sample_count": 0}` — non-blocking, app remains fully usable offline.
- **Packet-validation guards verified in unit tests:** `test_ntp_disabled_state_and_origin_mismatch_rejection` (origin mismatch rejected) and `test_ntp_deterministic_mock_socket_valid_and_invalid` (LI=3 rejected, timeout handled gracefully).
