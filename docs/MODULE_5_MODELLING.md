# Module 5.4 — Urban Flood Susceptibility Modelling (Kolkata)

## 1. Chosen Approach & Justification

- **Chosen Approach**: **Transparent, Interpretable Multi-Criteria Susceptibility Index (`RULE_BASED_INDEX`)** (`score_type = RELATIVE_SUSCEPTIBILITY_INDEX`, `is_flood_probability = False`).
- **Why Not Supervised ML?**: As verified in [MODULE_5_DATA_AUDIT.md](MODULE_5_DATA_AUDIT.md) and [MODULE_5_EDA.md](MODULE_5_EDA.md), **zero** observed flood extent/waterlogging labels exist locally (`observed_flood_label = 100% NULL`). Training a supervised classifier would require fabricating labels from elevation, which is scientifically invalid.

---

## 2. Factor Selection, Hydrological Relevance & Normalization

Each factor is normalized to `[0, 1]` using **robust 5th–95th percentile min-max clipping** so extreme DSM rooftop outliers do not compress the dynamic range:

| Factor | Weight | Hydrological Relevance | Normalization |
| --- | ---: | --- | --- |
| `inv_elevation` | `0.25` | Lower-lying terrain (e.g., East Kolkata Wetlands margin) receives gravitational runoff from levees. | `1 - clip((elev - p5)/(p95 - p5), 0, 1)` |
| `twi_norm` | `0.30` | D8 Topographic Wetness Index (`ln(a / tan(beta))`) captures upslope contributing drainage area vs. slope. | `clip((twi - p5)/(p95 - p5), 0, 1)` |
| `inv_slope` | `0.20` | Flat slopes retard overland runoff velocity and prolong surface ponding. | `1 - clip((slope - p5)/(p95 - p5), 0, 1)` |
| `sink_norm` | `0.25` | Morphological sink depth (`grey_closing - elev`) identifies local closed depressions that trap stormwater. | `clip((sink - p5)/(p95 - p5), 0, 1)` |

- **Excluded Unavailable Factors**: `waterway_proximity`, `road_density`, and `impervious_built_up_fraction` remain `NULL` in the warehouse and are **not** included in the weighted sum.
- **Missing-Input Rule**: If any factor is `NULL` for a unit, weights re-normalize over available factors only when `available_factor_weight >= 0.50`; otherwise `susceptibility_score = NULL` and `susceptibility_tier = INSUFFICIENT_DATA`.

---

## 3. Category Thresholds & Limitations

- **Relative Tiers**: `LOW` `[0.00, 0.25)`, `MODERATE` `[0.25, 0.50)`, `HIGH` `[0.50, 0.75)`, `VERY_HIGH` `[0.75, 1.00]`.
- **Critical Caveats**: Scores represent **relative terrain-driven susceptibility within Kolkata**, not calibrated flood probability, and remain subject to Copernicus GLO-30 DSM building-height bias and missing underground KMC drainage telemetry.
