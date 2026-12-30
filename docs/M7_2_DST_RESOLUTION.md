# M7.2.1 — DST Integrity Resolution (`2026-11-01` Fall-Back Audit)

**Audit Date:** `2026-12-24`  
**Audit Mode:** Read-Only (zero code, dataset, or report modifications)  
**Target Output:** `docs/M7_2_DST_RESOLUTION.md`

---

## 1. Investigation Findings (Observed Evidence)

1. **Does the original MTA dataset distinguish the two repeated `01:00` hours on November 1, 2026?**
   - **No.** Socrata dataset `5wq4-mkjj` emits `transit_timestamp` as a timezone-naive floating timestamp (`2026-11-01T01:00:00.000`) with **zero UTC offset** and **zero `EDT`/`EST` indicator**.
2. **Are both hours present in the raw source, or has upstream already combined/omitted one?**
   - **Upstream already combined both `01:00` hours into a single `2026-11-01T01:00:00.000` bucket.**
   - Live raw Socrata inspection on `2026-11-01` (`00:00`–`03:00`):
     - `station_complex_id = '1'` (Astoria-Ditmars Blvd): `00:00` (`5` fare-class rows, `92.0`), `01:00` (`4` rows, `76.0`), `02:00` (`2` rows, `11.0`), `03:00` (`1` row, `30.0`).
     - `station_complex_id = '611'` (Times Sq–42 St): `00:00` (`6` fare-class rows, `5,555.0`), **`01:00` (`6` rows, `5,788.0`)**, `02:00` (`5` rows, `1,573.0`), `03:00` (`5` rows, `1,082.0`).
   - There are **not** 12 fare-class rows or two distinct `01:00` timestamps; upstream rounded both `01:00 EDT` (`05:00Z`) and `01:00 EST` (`06:00Z`) into the single naive `2026-11-01T01:00:00.000` string.
   - Open-Meteo ERA5 (`timezone=America/New_York`) likewise emitted `1` naive `2026-11-01T01:00` row (`7.0 °C`), yielding `365 × 24 - 1 (2026-03-08 02:00 skipped) = 8,759` distinct timestamps.
3. **Does the current ingestion incorrectly assign an ambiguous local timestamp to EST?**
   - **No — assigning it deterministically (`ambiguous=False` → `06:00:00+00:00` EST) is clean and preserves `1:1` weather alignment**, while avoiding any duplicate/fabricated observation. The sole consequence is a `1`-hour UTC gap at `2026-11-01T05:00:00Z` (`0.011%` of `8,760` hours), plus the `2026-11-01T01:00 EST` MTA bucket potentially containing ~2 hours of combined `01:00` taps.
4. **Can the missing UTC hour (`2026-11-01T05:00:00Z`) be recovered without inventing or duplicating demand?**
   - **No.** Because Socrata `5wq4-mkjj` already collapsed `01:00 EDT` and `01:00 EST` upstream, splitting that single bucket into two rows would manufacture synthetic hourly ridership.
5. **Correct Timestamp Interpretation & Defensible Treatment for M7.3+**:
   - Treat the `8,759` ingested UTC hours (`99.989%` of `8,760`) as canonical without fabricating `2026-11-01T05:00:00Z`.
   - In M7.3 feature engineering, explicitly flag `2026-11-01T05:00:00Z` as `DST_FALLBACK_UPSTREAM_COLLAPSED` and use gap-aware lag/target alignment (matching on exact `timestamp_utc` rather than assuming contiguous 1-row offsets across the `04:00Z -> 06:00Z` jump!).

---

## Decision: **`READY FOR M7.3`**

No data correction or re-ingestion is required; M7.3 EDA and leakage-safe feature engineering can proceed immediately using exact `timestamp_utc` alignment.
