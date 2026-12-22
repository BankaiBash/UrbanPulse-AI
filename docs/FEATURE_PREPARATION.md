# M1.4 — Leak-Free Feature Preparation Utilities

Implemented in `src/urbanpulse/warehouse/features.py` (no ML training or fabricated labels):
- `build_weather_calendar_features(df)` — `hour_of_day`, `day_of_week`, `month`, `is_weekend`, cyclical `hour_sin` / `hour_cos` computed from `Asia/Kolkata` local timestamps.
- `build_past_rolling_features(df, group_cols, lags, windows)` — strictly positive lags and `.shift(1).rolling(...)` windows so the target at time `t` never leaks into its own feature vector; includes `*_is_available` boolean indicator.
- `build_geospatial_cell_features(h3_df)` — computes `road_density_km_per_km2` and `waterway_density_km_per_km2` while preserving `NULL` whenever OSM data is unavailable.
