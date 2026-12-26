# NTP & Timezone Research — Daqiq v5.1.6

**Re-Validation Date:** `2026-12-16` (`2026-12-16T06:04:40Z` UTC UDP/123 live probe) — following initial `2026-12-11` and multi-probe `2026-12-15` surveys (`ntp.iranet.ir` `stratum=2`, `offset=-0.0626..-0.5107s`, `rtt=371..1379ms`; fallbacks `ntp.ultratime.ir` `stratum=5`, `ntp.time.ir` `stratum=4`, `0.asia.pool.ntp.org` `stratum=2`, `time.cloudflare.com` `stratum=3`, `time.nist.gov` `stratum=1`, `pool.ntp.org` timed out on single probe).  
**Pre-5.1.6 Baseline Defect:** `utils/datetime_format.py` previously used local system time (`date.today()`, `datetime.now()`) and rewrote historical database columns via `migrate_database_datetime`. Daqiq 5.1.6 stores immutable UTC ISO-8601 instants + canonical Gregorian `YYYY-MM-DD` business/due dates + immutable `due_timezone`/`timezone_snapshot` columns, and measures NTP offsets asynchronously without ever mutating the host clock.

---

## 1. Candidate Evaluation & Operator / Policy Evidence

### Iranian Domestic & Institutional Candidates
1. **`ntp.iranet.ir` (`194.225.150.25`, AS6736 — Institute for Research in Fundamental Sciences / IPM IRACNET, Tehran, Iran)**
   - **Operator & Longevity Evidence:** Operated by the Institute for Research in Fundamental Sciences (IPM / IRACNET academic/research backbone AS6736 in Tehran) and historically registered inside the `ir.pool.ntp.org` zone (`ntppool.org` / public routing records for `194.225.150.25`). Uses standard raw UTC over UDP/123.
   - **2026-12-15 Multi-Probe Result:** `3/3` UDP/123 responses OK, **Stratum 2**, RTT `[211.8, 198.7, 445.8] ms`, raw UTC.
   - **Selection Role:** **Selected Verified Iranian Primary (`RANK 1`)** due to domestic institutional AS6736 infrastructure, Stratum-2 tier, consistent `3/3` UDP/123 responses, and non-pooled single-host independence from multi-alias pool duplicates. *(Honest limitation noted: no commercial SLA is published; therefore it pairs with independent secondary and Asia/global fallbacks.)*
2. **`ntp.ultratime.ir` (`62.60.214.47`, AS43754 — Ultratime Public Domestic NTP, `https://ultratime.ir/ntp/`)**
   - **Operator & Policy Evidence:** Free domestic Iranian public NTP service operated by Ultratime. Public documentation at `ultratime.ir/ntp/` specifies UDP port `123`, raw UTC transmission (no client timezone mangling), explicit instruction to reference the domain `ntp.ultratime.ir` rather than hardcoding IP addresses, polite polling (non-abusive intervals), and no formal SLA (explicitly recommending redundant secondary sources).
   - **2026-12-15 Multi-Probe Result:** `3/3` UDP/123 responses OK, **Stratum 4**, RTT `[354.74, 258.88, 216.63] ms` (`stdev jitter = 70.77 ms`).
   - **Selection Role:** **Secondary Independent Domestic Iranian Server (`RANK 2`)**.
3. **`ntp.time.ir` (`185.192.112.101`, Tehran, Iran)**
   - **Operator / Reachability:** Domestic public Iranian NTP endpoint operating over UDP/123 (separate IP/host from `ntp.iranet.ir` and `ntp.ultratime.ir`).
   - **2026-12-15 Multi-Probe Result:** `3/3` UDP/123 responses OK, **Stratum 4**, RTT `[255.83, 250.65, 298.83] ms` (`stdev jitter = 26.45 ms`).
   - **Selection Role:** **Tertiary Independent Domestic Iranian Server (`RANK 3`)**.
4. **`ir.pool.ntp.org` / `0..3.ir.pool.ntp.org` (NTP Pool Project Iran Zone — `https://www.ntppool.org/en/zone/ir`)**
   - **Operator Policy & Caveat:** `ntppool.org/en/zone/ir` documents only **4 active IPv4 / 1 IPv6** servers in the Iran zone and explicitly notes the zone has too few servers, recommending `0..3.asia.pool.ntp.org` / `pool.ntp.org` alongside it.
   - **Empirical Alias Finding (`2026-12-15`):** All five hostnames (`ir.pool.ntp.org`, `0.ir.pool.ntp.org` .. `3.ir.pool.ntp.org`) resolved to the **exact same three IPv4 addresses** (`194.225.150.25`, `62.60.129.188`, `62.60.248.134`). Querying `0..3.ir.pool.ntp.org` separately creates false redundancy! Therefore `NtpTimeService` deduplicates resolved IPv4 endpoints (`seen_ips`) and avoids redundant pool-alias clutter in the default list.
5. **Removed / Disqualified Candidates (`2026-12-15` Re-Validation):**
   - `ntp.day.ir`: **REMOVED from defaults** — resolved on `2026-12-11` (`194.146.239.1`), **FAILED DNS on `2026-12-15` (`[Errno 11001] getaddrinfo failed`)**.
   - `ntp.ut.ac.ir`, `ntp.iut.ac.ir`, `ntp.sharif.ir`: **REJECTED** — external UDP/123 / public DNS unreachable or timed out (`2026-12-11` & `2026-12-15`).
   - `time.ir`: **REJECTED** — web portal only; UDP/123 times out.
   - `time.digiboy.ir` (`162.223.90.90`): Stratum 2 (`3/3` OK), but hosted in non-Iranian AS; kept out of primary domestic list in favor of true Iran-hosted nodes.

### Regional & International Raw-UTC Fallbacks
1. **`0.asia.pool.ntp.org`** — NTP Pool Project Asia zone (`ntppool.org` recommended fallback for Iran; multi-IP rotation, raw UTC). Observed `2/3` OK Stratum 3 on `2026-12-15` (`217.85, 305.62 ms`).
2. **`time.cloudflare.com`** — Cloudflare Anycast NTP (`162.159.200.1`, `162.159.200.123`), `3/3` OK, Stratum 3, low jitter (`6.34 ms`), raw UTC (no leap-second smearing).
3. **`pool.ntp.org`** — Global NTP Pool (`ntppool.org`). **Critical `2026-12-15` Outlier Finding:** 2 of 3 probes succeeded at Stratum 2 (`+355 ms`, `+529 ms`), while 1 probe returned **Stratum 0** with `-4006291496646.27 ms` (`KoD`/unsynchronized packet). Directly motivated strict packet rejection (`LI==3`, `stratum==0`, `abs(offset) > 1 yr`) plus quorum/median filtering in `NtpTimeService`.
4. **`time.nist.gov`** — NIST Internet Time Service (Stratum 1, raw UTC; kept last in default list due to NIST rate-limit policy `>=4s` minimum polling interval).
5. **`time.google.com`** — Intentionally **excluded** from raw-UTC quorum list because Google NTP uses 24-hour leap-second smearing (`NTP_RESEARCH` rule: never silently mix smeared UTC and raw UTC).

---

## 2. Live DNS & SNTP Multi-Probe Summary (`2026-12-15`, UDP/123)

| Candidate Hostname | Resolved IPv4 Addresses | Success Rate | Stratum | RTT Samples (ms) | Jitter (`stdev` ms) | Disposition |
|---|---|---:|---:|---|---:|---|
| `ntp.iranet.ir` | `194.225.150.25` | `3/3` | 2 | `211.8, 198.7, 445.8` | ~139.0 | **Primary Domestic (AS6736)** |
| `ntp.ultratime.ir` | `62.60.214.47` | `3/3` | 4 | `354.74, 258.88, 216.63` | 70.77 | **Secondary Domestic** |
| `ntp.time.ir` | `185.192.112.101` | `3/3` | 4 | `255.83, 250.65, 298.83` | 26.45 | **Tertiary Domestic** |
| `0.asia.pool.ntp.org` | 4 rotating Asia Pool IPs | `2/3` | 3 | `217.85, 305.62` | 62.06 | **Regional Fallback 1** |
| `time.cloudflare.com` | `162.159.200.1`, `162.159.200.123` | `3/3` | 3 | `205.89, 198.03, 193.35` | 6.34 | **Global Anycast Fallback 2** |
| `pool.ntp.org` | 4 rotating global IPs | `2/3 valid` | 2 *(+1 Stratum 0 rejected)* | `191.66, 519.47` | — | **Global Fallback 3** |
| `time.nist.gov` | `132.163.96.2` | `3/3` | 1 | `355.2, 654.6, 281.9` | — | **Global Fallback 4 (rate-limited)** |
| `ntp.day.ir` | — | `0/3` (`DNS_FAIL`) | — | — | — | **Disqualified (DNS failure)** |

---

## 3. Production Client Architecture & Safety Guarantees (`§6.4`)

1. **Default Server Chain:** `("ntp.iranet.ir", "ntp.ultratime.ir", "ntp.time.ir", "0.asia.pool.ntp.org", "time.cloudflare.com", "pool.ntp.org", "time.nist.gov")`.
2. **Bounded Non-Blocking Execution:** Runs off the UI thread (`DaqiqNtpSync` daemon thread with clean `shutdown()` stop event); resolves IPv4 addresses and deduplicates `seen_ips` across candidates *before* enforcing `MAX_SERVERS_PER_CYCLE = 4` so pool aliases cannot impersonate independent sources or waste cycle slots.
3. **Packet Validation & Quorum Median:** Rejects `LI == 3`, `mode not in (4, 5)`, `stratum == 0` / `> 15`, zero timestamps, `RTT > 5000 ms`, or year-scale skew; aggregates agreeing samples within `±2.0 s` using `statistics.median` before choosing the lowest-stratum/lowest-RTT source metadata for status display.
4. **Offline & Anti-Rollback Protection:** Never blocks SQLite transactions or startup when offline; never mutates Windows OS clock automatically; never alters licensing high-water-mark anchors (`licensing/license_store.py`).
5. **Prompt D Hardening (`2026-12-24`, static — live UDP/123 probes intentionally NOT re-run during Prompt D no-execution audit):** `_parse_ntp_packet_timestamps` validates echoed origin timestamp `expected_tx` against sent Tx bytes 40–47; `probe_ntp_server` tries up to `addrs[:2]` with socket close in `finally`; `NtpTimeService` applies exponential backoff (`30s..900s`) on consecutive offline cycles (bypassed via `force=True` on manual `بررسی اکنون`); exposes `sample_count` and truthful `quality` (`good` for `>=2` inliers vs `single_source` for `1` vs `offline`). Last recorded live UDP/123 probe remains `2026-12-16T06:04:40Z` (`ntp.iranet.ir` stratum 2); live re-verification deferred to Prompt 8 / release environment.
