"""M11.5 — Data Quality and Model Performance Monitoring Engine & Historical Store."""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from urbanpulse.common.config import get_repo_root
from urbanpulse.mlops.monitoring_schemas import (
    AlertCategory,
    AlertSeverity,
    BatchMonitoringReport,
    DataQualityConfig,
    DataQualityReport,
    ModelPerformanceConfig,
    ModelPerformanceReport,
    MonitoringAlert,
)
from urbanpulse.mlops.registry import ModelRegistry

DEFAULT_MONITORING_DIR = Path("artifacts/monitoring")


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _seal_sha256(model_obj: Any) -> str:
    body = model_obj.model_dump(mode="json", exclude={"report_sha256"})
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _alert(
    category: AlertCategory,
    severity: AlertSeverity,
    code: str,
    metric: str,
    message: str,
    *,
    observed: float | int | str | None = None,
    threshold: float | int | str | None = None,
) -> MonitoringAlert:
    return MonitoringAlert(
        alert_id=f"al_{uuid.uuid4().hex[:10]}",
        category=category,
        severity=severity,
        code=code,
        metric=metric,
        observed_value=observed,
        threshold=threshold,
        message=message,
    )


def evaluate_data_quality(
    df: pd.DataFrame,
    config: DataQualityConfig,
    *,
    as_of_utc: datetime | None = None,
) -> DataQualityReport:
    """Evaluate schema, missingness, duplicates, value bounds, temporal gaps, distributions, and freshness."""
    now = as_of_utc or datetime.now(UTC)
    alerts: list[MonitoringAlert] = []
    n_rows = int(len(df))

    actual_cols = set(df.columns)
    expected_cols = set(config.expected_columns)
    missing_cols = sorted(expected_cols - actual_cols)
    extra_cols = sorted(actual_cols - expected_cols)

    if missing_cols:
        alerts.append(
            _alert(
                AlertCategory.DATA_QUALITY,
                AlertSeverity.CRITICAL,
                "SCHEMA_MISSING_COLUMNS",
                "schema",
                f"Required columns missing from {config.dataset_id}: {missing_cols}",
                observed=len(missing_cols),
                threshold=0,
            )
        )
    if extra_cols:
        alerts.append(
            _alert(
                AlertCategory.DATA_QUALITY,
                AlertSeverity.INFO,
                "SCHEMA_EXTRA_COLUMNS",
                "schema",
                f"Unexpected extra columns present in {config.dataset_id}: {extra_cols}",
                observed=len(extra_cols),
                threshold=0,
            )
        )

    if n_rows == 0:
        alerts.append(
            _alert(
                AlertCategory.DATA_QUALITY,
                AlertSeverity.CRITICAL,
                "EMPTY_DATASET",
                "row_count",
                f"Dataset {config.dataset_id} has zero rows.",
                observed=0,
                threshold=1,
            )
        )

    # Missingness per expected column present
    missingness: dict[str, float] = {}
    for col in config.expected_columns:
        if col in df.columns and n_rows > 0:
            rate = round(float(df[col].isna().mean()), 4)
            missingness[col] = rate
            if rate > config.max_missing_rate:
                alerts.append(
                    _alert(
                        AlertCategory.DATA_QUALITY,
                        AlertSeverity.CRITICAL if rate > 0.5 else AlertSeverity.WARNING,
                        "HIGH_MISSINGNESS",
                        col,
                        f"Column '{col}' missingness ({rate:.2%}) exceeds threshold ({config.max_missing_rate:.2%}).",
                        observed=rate,
                        threshold=config.max_missing_rate,
                    )
                )

    # Duplicates
    dup_count = 0
    dup_rate = 0.0
    if n_rows > 0:
        key_cols = [c for c in config.key_columns if c in df.columns]
        dup_count = int(df.duplicated(subset=key_cols).sum()) if key_cols else int(df.duplicated().sum())
        dup_rate = round(dup_count / n_rows, 4)
        if dup_rate > config.max_duplicate_rate:
            alerts.append(
                _alert(
                    AlertCategory.DATA_QUALITY,
                    AlertSeverity.WARNING if dup_rate <= 0.1 else AlertSeverity.CRITICAL,
                    "DUPLICATE_RECORDS",
                    "duplicate_rate",
                    f"Duplicate rate ({dup_rate:.2%}, {dup_count} rows) exceeds threshold ({config.max_duplicate_rate:.2%}).",
                    observed=dup_rate,
                    threshold=config.max_duplicate_rate,
                )
            )

    # Value bounds (invalid values)
    invalid_counts: dict[str, int] = {}
    for col, (lo, hi) in config.value_bounds.items():
        if col not in df.columns or n_rows == 0:
            continue
        series = pd.to_numeric(df[col], errors="coerce")
        valid_mask = series.notna()
        bad = pd.Series(False, index=df.index)
        if lo is not None:
            bad |= valid_mask & (series < lo)
        if hi is not None:
            bad |= valid_mask & (series > hi)
        bad_n = int(bad.sum())
        invalid_counts[col] = bad_n
        if bad_n > 0:
            alerts.append(
                _alert(
                    AlertCategory.DATA_QUALITY,
                    AlertSeverity.CRITICAL,
                    "INVALID_VALUES",
                    col,
                    f"Column '{col}' has {bad_n} out-of-bounds value(s) outside [{lo}, {hi}].",
                    observed=bad_n,
                    threshold=0,
                )
            )

    # Unexpected mean shifts vs reference (coarse distribution check)
    unexpected_dist: dict[str, float] = {}
    for col, (ref_mean, ref_std) in config.reference_means_stds.items():
        if col not in df.columns or ref_std <= 0.0 or n_rows == 0:
            continue
        vals = pd.to_numeric(df[col], errors="coerce").dropna()
        if len(vals) < 10:
            continue
        z_shift = round(abs(float(vals.mean()) - ref_mean) / ref_std, 4)
        if z_shift > config.max_mean_z_shift:
            unexpected_dist[col] = z_shift
            alerts.append(
                _alert(
                    AlertCategory.DATA_QUALITY,
                    AlertSeverity.WARNING,
                    "UNEXPECTED_DISTRIBUTION_MEAN",
                    col,
                    f"Column '{col}' mean shifted by {z_shift:.2f} reference stds (threshold {config.max_mean_z_shift}).",
                    observed=z_shift,
                    threshold=config.max_mean_z_shift,
                )
            )

    # Temporal gaps & freshness
    gap_count = 0
    max_gap_hours: float | None = None
    latest_ts_str: str | None = None
    freshness_days: float | None = None
    if config.timestamp_col and config.timestamp_col in df.columns and n_rows > 0:
        ts = pd.to_datetime(df[config.timestamp_col], utc=True, errors="coerce").dropna().sort_values().unique()
        if len(ts) > 0:
            latest_dt = pd.Timestamp(ts[-1]).to_pydatetime()
            latest_ts_str = latest_dt.isoformat()
            freshness_days = round((now - latest_dt).total_seconds() / 86400.0, 2)
            if config.max_staleness_days is not None and freshness_days > config.max_staleness_days:
                alerts.append(
                    _alert(
                        AlertCategory.DATA_QUALITY,
                        AlertSeverity.WARNING,
                        "STALE_DATASET",
                        "freshness_age_days",
                        f"Dataset latest timestamp is {freshness_days} days old (threshold {config.max_staleness_days} days).",
                        observed=freshness_days,
                        threshold=config.max_staleness_days,
                    )
                )
        if len(ts) >= 2 and config.expected_freq_minutes is not None:
            known_gaps = {pd.Timestamp(g).tz_convert("UTC") for g in config.known_expected_gaps_utc}
            diffs_h = np.diff(ts).astype("timedelta64[s]").astype(np.float64) / 3600.0
            expected_h = config.expected_freq_minutes / 60.0
            unexpected_gaps: list[float] = []
            for idx, d_h in enumerate(diffs_h):
                if d_h > expected_h * 1.5:
                    # Check if the missing intermediate hour is an explicitly documented gap (e.g. DST)
                    expected_next = pd.Timestamp(ts[idx]) + pd.Timedelta(minutes=config.expected_freq_minutes)
                    if expected_next in known_gaps and d_h <= expected_h * 2.5:
                        continue
                    unexpected_gaps.append(float(d_h))
            gap_count = len(unexpected_gaps)
            max_gap_hours = round(max(unexpected_gaps), 2) if unexpected_gaps else 0.0
            if config.max_temporal_gap_hours is not None and max_gap_hours > config.max_temporal_gap_hours:
                alerts.append(
                    _alert(
                        AlertCategory.DATA_QUALITY,
                        AlertSeverity.WARNING if gap_count <= 3 else AlertSeverity.CRITICAL,
                        "TEMPORAL_GAP_EXCEEDED",
                        "max_gap_hours",
                        f"Detected {gap_count} unexpected temporal gap(s) up to {max_gap_hours}h "
                        f"(threshold {config.max_temporal_gap_hours}h).",
                        observed=max_gap_hours,
                        threshold=config.max_temporal_gap_hours,
                    )
                )

    has_crit = any(a.severity == AlertSeverity.CRITICAL for a in alerts)
    has_warn = any(a.severity == AlertSeverity.WARNING for a in alerts)
    status = "FAIL" if has_crit else ("WARN" if has_warn else "PASS")

    rep = DataQualityReport(
        check_id=f"dq_{uuid.uuid4().hex[:10]}",
        dataset_id=config.dataset_id,
        checked_at_utc=now.isoformat(),
        status=status,
        row_count=n_rows,
        schema_missing_columns=missing_cols,
        schema_extra_columns=extra_cols,
        missingness_by_column=missingness,
        duplicate_row_count=dup_count,
        duplicate_rate=dup_rate,
        invalid_value_counts=invalid_counts,
        temporal_gap_count=gap_count,
        max_gap_hours=max_gap_hours,
        unexpected_distribution_cols=unexpected_dist,
        latest_timestamp_utc=latest_ts_str,
        freshness_age_days=freshness_days,
        alerts=alerts,
    )
    return rep.model_copy(update={"report_sha256": _seal_sha256(rep)})


def _regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float | int | None]:
    mask = np.isfinite(y_true) & np.isfinite(y_pred)
    yt = y_true[mask].astype(np.float64)
    yp = y_pred[mask].astype(np.float64)
    n = int(len(yt))
    if n == 0:
        return {"n_samples": 0, "mae": None, "rmse": None, "r2": None, "bias": None}
    err = yp - yt
    mae = round(float(np.mean(np.abs(err))), 4)
    rmse = round(float(math.sqrt(float(np.mean(err**2)))), 4)
    bias = round(float(np.mean(err)), 4)
    ss_tot = float(np.sum((yt - float(np.mean(yt))) ** 2))
    r2 = round(1.0 - float(np.sum(err**2)) / ss_tot, 4) if ss_tot > 1e-12 else None
    return {"n_samples": n, "mae": mae, "rmse": rmse, "r2": r2, "bias": bias}


def evaluate_model_performance(
    y_true: np.ndarray | list[float] | None,
    y_pred: np.ndarray | list[float] | None,
    config: ModelPerformanceConfig,
    *,
    y_baseline: np.ndarray | list[float] | None = None,
    registry: ModelRegistry | None = None,
) -> ModelPerformanceReport:
    """Evaluate realized prediction errors when ground truth exists; never penalize missing ground truth."""
    now_str = _utc_now()
    alerts: list[MonitoringAlert] = []
    notes: list[str] = []

    reg_status: str | None = None
    reg_art_ok: bool | None = None
    if registry is not None:
        entry = registry.get(config.model_key, config.version)
        if entry is not None:
            reg_status = entry.status.value
            integrity = registry.verify_artifact(config.model_key, config.version)
            reg_art_ok = integrity.integrity_ok
            if not integrity.integrity_ok:
                alerts.append(
                    _alert(
                        AlertCategory.ARTIFACT_INTEGRITY,
                        AlertSeverity.CRITICAL,
                        f"REGISTRY_{integrity.status_code}",
                        "artifact_sha256",
                        f"Registered model ({config.model_key}@{config.version}) failed integrity check: {integrity.status_code}.",
                        observed=integrity.status_code,
                        threshold="OK",
                    )
                )

    # Honest handling when ground truth is absent or underpowered (NEVER a performance failure!)
    if y_true is None or y_pred is None:
        alerts.append(
            _alert(
                AlertCategory.GROUND_TRUTH_UNAVAILABLE,
                AlertSeverity.INFO,
                "NO_GROUND_TRUTH",
                "n_samples",
                "No paired ground-truth observations available; live model performance cannot be computed.",
                observed=0,
                threshold=config.min_ground_truth_samples,
            )
        )
        notes.append("Missing ground truth is reported honestly as GROUND_TRUTH_UNAVAILABLE, not model degradation.")
        rep = ModelPerformanceReport(
            check_id=f"mp_{uuid.uuid4().hex[:10]}",
            model_key=config.model_key,
            version=config.version,
            task_key=config.task_key,
            module=config.module,
            domain=config.domain,
            checked_at_utc=now_str,
            status="GROUND_TRUTH_UNAVAILABLE",
            ground_truth_available=False,
            n_samples=0,
            registry_status=reg_status,
            registry_artifact_ok=reg_art_ok,
            alerts=alerts,
            notes=notes,
        )
        return rep.model_copy(update={"report_sha256": _seal_sha256(rep)})

    yt_arr = np.asarray(y_true, dtype=np.float64)
    yp_arr = np.asarray(y_pred, dtype=np.float64)
    if len(yt_arr) != len(yp_arr):
        raise ValueError("y_true and y_pred must have equal length.")

    valid_n = int(np.sum(np.isfinite(yt_arr) & np.isfinite(yp_arr)))
    if valid_n < config.min_ground_truth_samples:
        alerts.append(
            _alert(
                AlertCategory.GROUND_TRUTH_UNAVAILABLE,
                AlertSeverity.INFO,
                "INSUFFICIENT_GROUND_TRUTH",
                "n_samples",
                f"Only {valid_n} valid paired observations (minimum required: {config.min_ground_truth_samples}).",
                observed=valid_n,
                threshold=config.min_ground_truth_samples,
            )
        )
        rep = ModelPerformanceReport(
            check_id=f"mp_{uuid.uuid4().hex[:10]}",
            model_key=config.model_key,
            version=config.version,
            task_key=config.task_key,
            module=config.module,
            domain=config.domain,
            checked_at_utc=now_str,
            status="GROUND_TRUTH_UNAVAILABLE",
            ground_truth_available=False,
            n_samples=valid_n,
            registry_status=reg_status,
            registry_artifact_ok=reg_art_ok,
            alerts=alerts,
            notes=["Insufficient paired ground-truth samples; not flagged as degradation."],
        )
        return rep.model_copy(update={"report_sha256": _seal_sha256(rep)})

    metrics = _regression_metrics(yt_arr, yp_arr)
    obs_rmse = metrics["rmse"]
    obs_mae = metrics["mae"]
    obs_r2 = metrics["r2"]

    base_metrics: dict[str, float | int | None] = {}
    beats_base: bool | None = None
    if y_baseline is not None:
        yb_arr = np.asarray(y_baseline, dtype=np.float64)
        base_metrics = _regression_metrics(yt_arr, yb_arr)
        b_rmse = base_metrics.get("rmse")
        if isinstance(obs_rmse, (int, float)) and isinstance(b_rmse, (int, float)):
            beats_base = bool(obs_rmse < b_rmse)
            if config.require_beat_baseline and not beats_base:
                alerts.append(
                    _alert(
                        AlertCategory.MODEL_PERFORMANCE,
                        AlertSeverity.CRITICAL,
                        "UNDERPERFORMS_BASELINE",
                        "rmse",
                        f"Model RMSE ({obs_rmse}) underperforms {config.baseline_name} baseline ({b_rmse}).",
                        observed=obs_rmse,
                        threshold=b_rmse,
                    )
                )

    deg_pct: float | None = None
    if isinstance(obs_rmse, (int, float)) and config.reference_rmse and config.reference_rmse > 0:
        deg_pct = round(((obs_rmse - config.reference_rmse) / config.reference_rmse) * 100.0, 2)
        if deg_pct > config.max_rmse_degradation_vs_reference_pct:
            alerts.append(
                _alert(
                    AlertCategory.MODEL_PERFORMANCE,
                    AlertSeverity.CRITICAL,
                    "RMSE_DEGRADATION",
                    "rmse_degradation_pct",
                    f"RMSE degraded by {deg_pct}% vs reference ({config.reference_rmse} -> {obs_rmse}).",
                    observed=deg_pct,
                    threshold=config.max_rmse_degradation_vs_reference_pct,
                )
            )

    if isinstance(obs_rmse, (int, float)) and config.max_rmse is not None and obs_rmse > config.max_rmse:
        alerts.append(
            _alert(
                AlertCategory.MODEL_PERFORMANCE,
                AlertSeverity.CRITICAL,
                "MAX_RMSE_EXCEEDED",
                "rmse",
                f"Observed RMSE ({obs_rmse}) exceeds threshold ({config.max_rmse}).",
                observed=obs_rmse,
                threshold=config.max_rmse,
            )
        )
    if isinstance(obs_mae, (int, float)) and config.max_mae is not None and obs_mae > config.max_mae:
        alerts.append(
            _alert(
                AlertCategory.MODEL_PERFORMANCE,
                AlertSeverity.WARNING,
                "MAX_MAE_EXCEEDED",
                "mae",
                f"Observed MAE ({obs_mae}) exceeds threshold ({config.max_mae}).",
                observed=obs_mae,
                threshold=config.max_mae,
            )
        )
    if isinstance(obs_r2, (int, float)) and config.min_r2 is not None and obs_r2 < config.min_r2:
        alerts.append(
            _alert(
                AlertCategory.MODEL_PERFORMANCE,
                AlertSeverity.WARNING,
                "MIN_R2_BREACHED",
                "r2",
                f"Observed R2 ({obs_r2}) fell below threshold ({config.min_r2}).",
                observed=obs_r2,
                threshold=config.min_r2,
            )
        )

    perf_crit = any(
        a.category == AlertCategory.MODEL_PERFORMANCE and a.severity == AlertSeverity.CRITICAL for a in alerts
    )
    perf_warn = any(
        a.category == AlertCategory.MODEL_PERFORMANCE and a.severity == AlertSeverity.WARNING for a in alerts
    )
    status = "DEGRADED" if perf_crit else ("WARN" if perf_warn else "PASS")

    rep = ModelPerformanceReport(
        check_id=f"mp_{uuid.uuid4().hex[:10]}",
        model_key=config.model_key,
        version=config.version,
        task_key=config.task_key,
        module=config.module,
        domain=config.domain,
        checked_at_utc=now_str,
        status=status,
        ground_truth_available=True,
        n_samples=valid_n,
        metrics=metrics,
        baseline_metrics=base_metrics,
        rmse_degradation_vs_reference_pct=deg_pct,
        beats_baseline_rmse=beats_base,
        registry_status=reg_status,
        registry_artifact_ok=reg_art_ok,
        alerts=alerts,
        notes=notes,
    )
    return rep.model_copy(update={"report_sha256": _seal_sha256(rep)})


class MonitoringStore:
    """Append-only local SQLite + JSON history store for monitoring checks."""

    def __init__(self, base_dir: Path | None = None, *, repo_root: Path | None = None) -> None:
        self.repo_root = (repo_root or get_repo_root()).resolve()
        self.base_dir = (base_dir or (self.repo_root / DEFAULT_MONITORING_DIR)).resolve()
        self.runs_dir = self.base_dir / "history"
        self.db_path = self.base_dir / "monitoring.db"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path))
        con.row_factory = sqlite3.Row
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS monitoring_history (
                    record_id TEXT PRIMARY KEY,
                    record_type TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    checked_at_utc TEXT NOT NULL,
                    alert_count INTEGER NOT NULL,
                    report_sha256 TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_mon_type ON monitoring_history(record_type, target_id)"
            )
            con.commit()

    def _save(self, record_id: str, record_type: str, target_id: str, status: str, checked_at: str, alert_count: int, sha: str, payload: dict[str, Any]) -> Path:
        raw = json.dumps(payload, indent=2, sort_keys=True)
        out_file = self.runs_dir / f"{record_id}.json"
        tmp = out_file.with_suffix(".json.tmp")
        tmp.write_text(raw, encoding="utf-8")
        os.replace(tmp, out_file)
        with self._connect() as con:
            con.execute(
                """
                INSERT OR REPLACE INTO monitoring_history (
                    record_id, record_type, target_id, status, checked_at_utc,
                    alert_count, report_sha256, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (record_id, record_type, target_id, status, checked_at, alert_count, sha, raw),
            )
            con.commit()
        return out_file

    def save_data_quality(self, report: DataQualityReport) -> Path:
        return self._save(
            report.check_id,
            "data_quality",
            report.dataset_id,
            report.status,
            report.checked_at_utc,
            len(report.alerts),
            report.report_sha256,
            report.model_dump(mode="json"),
        )

    def save_model_performance(self, report: ModelPerformanceReport) -> Path:
        return self._save(
            report.check_id,
            "model_performance",
            f"{report.model_key}@{report.version}",
            report.status,
            report.checked_at_utc,
            len(report.alerts),
            report.report_sha256,
            report.model_dump(mode="json"),
        )

    def save_batch(self, report: BatchMonitoringReport) -> Path:
        return self._save(
            report.batch_id,
            "batch",
            "urbanpulse_batch",
            "FAIL" if (report.data_quality_failed_count or report.model_degraded_count) else "PASS",
            report.checked_at_utc,
            report.total_alerts,
            report.report_sha256,
            report.model_dump(mode="json"),
        )

    def list_history(self, *, record_type: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        if record_type:
            sql = "SELECT record_id, record_type, target_id, status, checked_at_utc, alert_count, report_sha256 FROM monitoring_history WHERE record_type = ? ORDER BY checked_at_utc DESC LIMIT ?"
            params: tuple[Any, ...] = (record_type, limit)
        else:
            sql = "SELECT record_id, record_type, target_id, status, checked_at_utc, alert_count, report_sha256 FROM monitoring_history ORDER BY checked_at_utc DESC LIMIT ?"
            params = (limit,)
        with self._connect() as con:
            rows = con.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def run_batch_monitoring(
    *,
    root: Path | None = None,
    monitoring_dir: Path | None = None,
    registry_dir: Path | None = None,
) -> BatchMonitoringReport:
    """Execute real batch monitoring over verified local UrbanPulse datasets & models."""
    repo_root = (root or get_repo_root()).resolve()
    store = MonitoringStore(monitoring_dir, repo_root=repo_root)
    registry = ModelRegistry(registry_dir, repo_root=repo_root)
    dq_reports: list[DataQualityReport] = []
    mp_reports: list[ModelPerformanceReport] = []

    # 1. Data quality: Kolkata AQ aligned Jan 2025
    aq_path = repo_root / "data" / "curated" / "air_quality" / "kolkata_aq_weather_aligned.parquet"
    if aq_path.exists():
        aq_df = pd.read_parquet(aq_path)
        dq_aq = evaluate_data_quality(
            aq_df,
            DataQualityConfig(
                dataset_id="kolkata_air_quality_cams",
                expected_columns=["timestamp_utc", "station_id", "pm25", "pm10", "no2", "so2", "co", "o3"],
                timestamp_col="timestamp_utc",
                key_columns=["station_id", "timestamp_utc"],
                expected_freq_minutes=60.0,
                max_missing_rate=0.05,
                max_duplicate_rate=0.0,
                max_temporal_gap_hours=2.0,
                value_bounds={"pm25": (0.0, 1000.0), "pm10": (0.0, 1500.0), "o3": (0.0, 500.0)},
            ),
        )
        store.save_data_quality(dq_aq)
        dq_reports.append(dq_aq)

    # 2. Data quality: NYC MTA test split (preserving documented DST gap at 2026-11-01T05:00:00Z!)
    nyc_test_path = repo_root / "data" / "curated" / "transit" / "nyc_mta_features_test.parquet"
    if nyc_test_path.exists():
        nyc_df = pd.read_parquet(nyc_test_path, columns=["station_complex_id", "timestamp_utc", "ridership", "temperature_2m"])
        dq_nyc = evaluate_data_quality(
            nyc_df,
            DataQualityConfig(
                dataset_id="nyc_mta_features_test",
                expected_columns=["station_complex_id", "timestamp_utc", "ridership", "temperature_2m"],
                timestamp_col="timestamp_utc",
                key_columns=["station_complex_id", "timestamp_utc"],
                expected_freq_minutes=60.0,
                max_missing_rate=0.05,
                max_duplicate_rate=0.0,
                max_temporal_gap_hours=2.0,
                value_bounds={"ridership": (0.0, 100000.0), "temperature_2m": (-40.0, 55.0)},
                known_expected_gaps_utc=["2026-11-01T05:00:00+00:00"],
            ),
        )
        store.save_data_quality(dq_nyc)
        dq_reports.append(dq_nyc)

    # 3. Model performance WITH real ground truth: M4.9 OpenAQ REAL_OBSERVED vs CAMS PM2.5 (Jan 2025 vs Mar 2025)
    m49_path = repo_root / "data" / "curated" / "air_quality" / "kolkata_m4_9_matched_timeseries.parquet"
    if m49_path.exists():
        m49 = pd.read_parquet(m49_path)
        pm25_mar = m49.loc[(m49["parameter"] == "pm25") & (pd.to_datetime(m49["timestamp_utc"]).dt.month == 3)]
        mp_m49 = evaluate_model_performance(
            pm25_mar["openaq_value"].to_numpy(dtype=np.float64),
            pm25_mar["cams_value"].to_numpy(dtype=np.float64),
            ModelPerformanceConfig(
                model_key="kolkata_air_quality_cams:pm25:1h:ridge",
                version="m4_5_aq_v1",
                task_key="kolkata_air_quality_cams:pm25:1h",
                module="M4",
                domain="air_quality",
                reference_rmse=55.0,
                max_rmse_degradation_vs_reference_pct=25.0,
                min_ground_truth_samples=50,
            ),
            registry=registry,
        )
        store.save_model_performance(mp_m49)
        mp_reports.append(mp_m49)

    # 4. Model performance WITHOUT live ground truth: NYC MTA 1h (honestly GROUND_TRUTH_UNAVAILABLE)
    mp_nyc_live = evaluate_model_performance(
        None,
        None,
        ModelPerformanceConfig(
            model_key="nyc_mta:1h:hist_gradient_boosting",
            version="m7_4_v1",
            task_key="nyc_mta:1h",
            module="M7",
            domain="transit",
            reference_rmse=124.09,
        ),
        registry=registry,
    )
    store.save_model_performance(mp_nyc_live)
    mp_reports.append(mp_nyc_live)

    dq_failed = sum(1 for r in dq_reports if r.status == "FAIL")
    mp_degraded = sum(1 for r in mp_reports if r.status == "DEGRADED")
    gt_unavail = sum(1 for r in mp_reports if r.status == "GROUND_TRUTH_UNAVAILABLE")
    total_alerts = sum(len(r.alerts) for r in dq_reports) + sum(len(r.alerts) for r in mp_reports)

    batch = BatchMonitoringReport(
        batch_id=f"batch_{uuid.uuid4().hex[:10]}",
        checked_at_utc=_utc_now(),
        data_quality_reports=dq_reports,
        model_performance_reports=mp_reports,
        data_quality_failed_count=dq_failed,
        model_degraded_count=mp_degraded,
        ground_truth_unavailable_count=gt_unavail,
        total_alerts=total_alerts,
        notes=[
            "Historical archives only; no live telemetry fabricated.",
            "Missing live ground truth is reported as GROUND_TRUTH_UNAVAILABLE, never as degradation.",
        ],
    )
    sealed = batch.model_copy(update={"report_sha256": _seal_sha256(batch)})
    store.save_batch(sealed)
    return sealed
