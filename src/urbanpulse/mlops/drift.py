"""M11.6 — Scientifically defensible Data Drift, Covariate Shift, and Concept Drift Engine."""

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
from scipy import stats

from urbanpulse.common.config import get_repo_root
from urbanpulse.mlops.drift_schemas import (
    ConceptDriftResult,
    DriftConfig,
    DriftReport,
    DriftSeverity,
    FeatureDriftResult,
    PredictionDriftResult,
    TemporalDriftPoint,
)

DEFAULT_DRIFT_DIR = Path("artifacts/drift")


def _seal(obj: Any) -> str:
    body = obj.model_dump(mode="json", exclude={"report_sha256"})
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_psi(ref: np.ndarray, cur: np.ndarray, *, bins: int = 10, eps: float = 1e-6) -> float:
    """Population Stability Index using reference quantile edges with Laplace smoothing."""
    ref_clean = ref[np.isfinite(ref)]
    cur_clean = cur[np.isfinite(cur)]
    if len(ref_clean) < 2 or len(cur_clean) < 2:
        return 0.0
    quantiles = np.linspace(0.0, 1.0, bins + 1)
    edges = np.unique(np.quantile(ref_clean, quantiles))
    if len(edges) < 3:
        # Constant or near-constant reference feature: compare exact equality vs off-value
        ref_val = float(np.median(ref_clean))
        cur_off = float(np.mean(np.abs(cur_clean - ref_val) > 1e-9))
        return round(cur_off * 2.0, 6)
    edges[0] = -np.inf
    edges[-1] = np.inf
    ref_hist, _ = np.histogram(ref_clean, bins=edges)
    cur_hist, _ = np.histogram(cur_clean, bins=edges)
    ref_p = np.maximum(ref_hist / max(len(ref_clean), 1), eps)
    cur_p = np.maximum(cur_hist / max(len(cur_clean), 1), eps)
    psi_val = float(np.sum((cur_p - ref_p) * np.log(cur_p / ref_p)))
    return round(max(0.0, psi_val), 6)


def detect_numerical_feature_drift(
    feature: str,
    ref_series: pd.Series,
    cur_series: pd.Series,
    config: DriftConfig | None = None,
) -> FeatureDriftResult:
    """Evaluate numerical drift combining PSI, 2-sample KS, normalized Wasserstein, and missingness."""
    cfg = config or DriftConfig()
    ref_missing = round(float(ref_series.isna().mean()), 4) if len(ref_series) else 1.0
    cur_missing = round(float(cur_series.isna().mean()), 4) if len(cur_series) else 1.0
    miss_delta = round(cur_missing - ref_missing, 4)

    ref_vals = pd.to_numeric(ref_series, errors="coerce").dropna().to_numpy(dtype=np.float64)
    cur_vals = pd.to_numeric(cur_series, errors="coerce").dropna().to_numpy(dtype=np.float64)
    notes: list[str] = []

    if len(ref_vals) < cfg.min_samples_per_window or len(cur_vals) < cfg.min_samples_per_window:
        notes.append(
            f"Sample size below min_samples_per_window ({cfg.min_samples_per_window}); "
            "refusing to claim drift to avoid false certainty."
        )
        return FeatureDriftResult(
            feature=feature,
            feature_type="numerical",
            ref_count=int(len(ref_vals)),
            cur_count=int(len(cur_vals)),
            ref_missing_rate=ref_missing,
            cur_missing_rate=cur_missing,
            missing_rate_delta=miss_delta,
            severity=DriftSeverity.INSUFFICIENT_DATA,
            practical_effect_met=False,
            notes=notes,
        )

    psi = compute_psi(ref_vals, cur_vals, bins=cfg.psi_bins)
    ks_res = stats.ks_2samp(ref_vals, cur_vals)
    ks_stat = round(float(ks_res.statistic), 6)
    ks_p = round(float(ks_res.pvalue), 6)
    ref_std = float(np.std(ref_vals, ddof=1)) if len(ref_vals) > 1 else 0.0
    w_raw = float(stats.wasserstein_distance(ref_vals, cur_vals))
    w_norm = round(w_raw / ref_std, 6) if ref_std > 1e-12 else (0.0 if w_raw <= 1e-12 else 999.0)

    # Practical effect gating prevents huge-N tiny shifts from false alarms
    practical_significant = (
        psi >= cfg.psi_significant_threshold
        or w_norm >= cfg.wasserstein_std_significant
        or (ks_p < cfg.ks_alpha and ks_stat >= cfg.ks_min_effect_stat * 1.5)
    )
    practical_moderate = (
        psi >= cfg.psi_moderate_threshold
        or w_norm >= cfg.wasserstein_std_moderate
        or (ks_p < cfg.ks_alpha and ks_stat >= cfg.ks_min_effect_stat)
        or abs(miss_delta) >= cfg.missing_rate_delta_threshold
    )

    if abs(miss_delta) >= cfg.missing_rate_delta_threshold:
        notes.append(f"Missingness shifted by {miss_delta:+.2%}.")
    if ks_p < cfg.ks_alpha and not practical_moderate:
        notes.append("KS p-value < alpha due to sample size, but practical effect size is negligible (classified STABLE).")

    if practical_significant:
        sev = DriftSeverity.SIGNIFICANT_SHIFT
    elif practical_moderate:
        sev = DriftSeverity.MODERATE_SHIFT
    else:
        sev = DriftSeverity.STABLE

    return FeatureDriftResult(
        feature=feature,
        feature_type="numerical",
        ref_count=int(len(ref_vals)),
        cur_count=int(len(cur_vals)),
        ref_missing_rate=ref_missing,
        cur_missing_rate=cur_missing,
        missing_rate_delta=miss_delta,
        psi=psi,
        ks_statistic=ks_stat,
        ks_pvalue=ks_p,
        wasserstein_normalized=w_norm,
        severity=sev,
        practical_effect_met=practical_moderate or practical_significant,
        notes=notes,
    )


def detect_categorical_feature_drift(
    feature: str,
    ref_series: pd.Series,
    cur_series: pd.Series,
    config: DriftConfig | None = None,
) -> FeatureDriftResult:
    """Evaluate categorical drift using Total Variation Distance (TVD), Chi-square, and unseen categories."""
    cfg = config or DriftConfig()
    ref_missing = round(float(ref_series.isna().mean()), 4) if len(ref_series) else 1.0
    cur_missing = round(float(cur_series.isna().mean()), 4) if len(cur_series) else 1.0
    miss_delta = round(cur_missing - ref_missing, 4)

    ref_clean = ref_series.dropna().astype(str)
    cur_clean = cur_series.dropna().astype(str)
    notes: list[str] = []

    if len(ref_clean) < cfg.min_samples_per_window or len(cur_clean) < cfg.min_samples_per_window:
        notes.append(f"Sample size below min_samples_per_window ({cfg.min_samples_per_window}).")
        return FeatureDriftResult(
            feature=feature,
            feature_type="categorical",
            ref_count=int(len(ref_clean)),
            cur_count=int(len(cur_clean)),
            ref_missing_rate=ref_missing,
            cur_missing_rate=cur_missing,
            missing_rate_delta=miss_delta,
            severity=DriftSeverity.INSUFFICIENT_DATA,
            practical_effect_met=False,
            notes=notes,
        )

    ref_counts = ref_clean.value_counts()
    cur_counts = cur_clean.value_counts()
    all_cats = sorted(set(ref_counts.index) | set(cur_counts.index))
    unseen = sorted(set(cur_counts.index) - set(ref_counts.index))

    ref_probs = np.array([ref_counts.get(c, 0) / len(ref_clean) for c in all_cats], dtype=np.float64)
    cur_probs = np.array([cur_counts.get(c, 0) / len(cur_clean) for c in all_cats], dtype=np.float64)
    tvd = round(float(0.5 * np.sum(np.abs(cur_probs - ref_probs))), 6)

    # Chi-square test on contingency table with positive column sums
    table = np.vstack(
        [
            [ref_counts.get(c, 0) for c in all_cats],
            [cur_counts.get(c, 0) for c in all_cats],
        ]
    )
    chi2_p: float | None = None
    if table.shape[1] >= 2 and np.all(table.sum(axis=0) > 0):
        _, pval, _, _ = stats.chi2_contingency(table)
        chi2_p = round(float(pval), 6)

    if unseen:
        notes.append(f"Unseen categories in current window: {unseen[:10]}.")
    if abs(miss_delta) >= cfg.missing_rate_delta_threshold:
        notes.append(f"Missingness shifted by {miss_delta:+.2%}.")

    sig = tvd >= cfg.categorical_tvd_significant
    mod = tvd >= cfg.categorical_tvd_moderate or bool(unseen) or abs(miss_delta) >= cfg.missing_rate_delta_threshold
    sev = DriftSeverity.SIGNIFICANT_SHIFT if sig else (DriftSeverity.MODERATE_SHIFT if mod else DriftSeverity.STABLE)

    return FeatureDriftResult(
        feature=feature,
        feature_type="categorical",
        ref_count=int(len(ref_clean)),
        cur_count=int(len(cur_clean)),
        ref_missing_rate=ref_missing,
        cur_missing_rate=cur_missing,
        missing_rate_delta=miss_delta,
        tvd=tvd,
        chi2_pvalue=chi2_p,
        unseen_categories=unseen[:20],
        severity=sev,
        practical_effect_met=sig or mod,
        notes=notes,
    )


def detect_prediction_drift(
    ref_preds: np.ndarray | list[float],
    cur_preds: np.ndarray | list[float],
    config: DriftConfig | None = None,
) -> PredictionDriftResult:
    """Compare prediction distributions without claiming proven model degradation."""
    cfg = config or DriftConfig()
    ref_s = pd.Series(ref_preds, dtype="float64")
    cur_s = pd.Series(cur_preds, dtype="float64")
    res = detect_numerical_feature_drift("prediction", ref_s, cur_s, cfg)
    ref_clean = ref_s.dropna().to_numpy(dtype=np.float64)
    cur_clean = cur_s.dropna().to_numpy(dtype=np.float64)
    r_mean = round(float(np.mean(ref_clean)), 4) if len(ref_clean) else None
    c_mean = round(float(np.mean(cur_clean)), 4) if len(cur_clean) else None
    m_shift = round(c_mean - r_mean, 4) if (r_mean is not None and c_mean is not None) else None
    notes = list(res.notes) + [
        "Prediction distribution shift alone does NOT prove model degradation without ground truth."
    ]
    return PredictionDriftResult(
        ref_count=res.ref_count,
        cur_count=res.cur_count,
        ref_mean=r_mean,
        cur_mean=c_mean,
        mean_shift=m_shift,
        psi=res.psi,
        ks_statistic=res.ks_statistic,
        ks_pvalue=res.ks_pvalue,
        wasserstein_normalized=res.wasserstein_normalized,
        severity=res.severity,
        notes=notes,
    )


def detect_concept_drift(
    ref_y_true: np.ndarray | list[float] | None,
    ref_y_pred: np.ndarray | list[float] | None,
    cur_y_true: np.ndarray | list[float] | None,
    cur_y_pred: np.ndarray | list[float] | None,
    config: DriftConfig | None = None,
) -> ConceptDriftResult:
    """Assess concept drift ONLY when paired reference and current ground truth exist."""
    cfg = config or DriftConfig()
    if ref_y_true is None or ref_y_pred is None or cur_y_true is None or cur_y_pred is None:
        return ConceptDriftResult(
            ground_truth_available=False,
            status="GROUND_TRUTH_UNAVAILABLE",
            notes=["Ground truth is unavailable; refusing to claim or infer concept drift."],
        )

    ryt = np.asarray(ref_y_true, dtype=np.float64)
    ryp = np.asarray(ref_y_pred, dtype=np.float64)
    cyt = np.asarray(cur_y_true, dtype=np.float64)
    cyp = np.asarray(cur_y_pred, dtype=np.float64)

    r_mask = np.isfinite(ryt) & np.isfinite(ryp)
    c_mask = np.isfinite(cyt) & np.isfinite(cyp)
    r_err = ryp[r_mask] - ryt[r_mask]
    c_err = cyp[c_mask] - cyt[c_mask]

    if len(r_err) < cfg.min_samples_per_window or len(c_err) < cfg.min_samples_per_window:
        return ConceptDriftResult(
            ground_truth_available=True,
            status="INSUFFICIENT_DATA",
            ref_samples=int(len(r_err)),
            cur_samples=int(len(c_err)),
            notes=[f"Need at least {cfg.min_samples_per_window} paired ground-truth rows per window."],
        )

    ref_rmse = round(float(math.sqrt(float(np.mean(r_err**2)))), 4)
    cur_rmse = round(float(math.sqrt(float(np.mean(c_err**2)))), 4)
    ref_bias = round(float(np.mean(r_err)), 4)
    cur_bias = round(float(np.mean(c_err)), 4)
    rmse_chg = round(((cur_rmse - ref_rmse) / ref_rmse) * 100.0, 2) if ref_rmse > 1e-12 else None

    ks = stats.ks_2samp(np.abs(r_err), np.abs(c_err))
    ks_stat = round(float(ks.statistic), 6)
    ks_p = round(float(ks.pvalue), 6)

    suspected = bool(
        rmse_chg is not None
        and rmse_chg >= cfg.concept_drift_rmse_increase_pct
        and ks_p < cfg.ks_alpha
        and ks_stat >= cfg.ks_min_effect_stat
    )
    notes = [
        "Concept drift requires BOTH practical RMSE degradation and statistically significant residual-error shift."
    ]
    return ConceptDriftResult(
        ground_truth_available=True,
        status="CONCEPT_DRIFT_SUSPECTED" if suspected else "STABLE",
        ref_samples=int(len(r_err)),
        cur_samples=int(len(c_err)),
        ref_rmse=ref_rmse,
        cur_rmse=cur_rmse,
        rmse_change_pct=rmse_chg,
        ref_bias=ref_bias,
        cur_bias=cur_bias,
        residual_ks_stat=ks_stat,
        residual_ks_pvalue=ks_p,
        notes=notes,
    )


def detect_temporal_drift(
    df: pd.DataFrame,
    *,
    timestamp_col: str,
    feature: str,
    reference_values: pd.Series,
    freq: str = "ME",
    config: DriftConfig | None = None,
) -> list[TemporalDriftPoint]:
    """Track drift of a numerical feature across sequential calendar windows against a fixed reference."""
    cfg = config or DriftConfig()
    if timestamp_col not in df.columns or feature not in df.columns or df.empty:
        return []
    work = df[[timestamp_col, feature]].copy()
    work["_ts"] = pd.to_datetime(work[timestamp_col], utc=True, errors="coerce")
    work = work.dropna(subset=["_ts"]).sort_values("_ts")
    points: list[TemporalDriftPoint] = []
    for period_end, grp in work.groupby(pd.Grouper(key="_ts", freq=freq)):
        if grp.empty:
            continue
        res = detect_numerical_feature_drift(feature, reference_values, grp[feature], cfg)
        vals = pd.to_numeric(grp[feature], errors="coerce").dropna()
        points.append(
            TemporalDriftPoint(
                window_label=str(period_end)[:10],
                sample_count=int(len(vals)),
                mean_value=round(float(vals.mean()), 4) if len(vals) else None,
                psi=res.psi,
                ks_statistic=res.ks_statistic,
                severity=res.severity,
            )
        )
    return points


def build_drift_report(
    *,
    dataset_id: str,
    reference_window: str,
    current_window: str,
    ref_df: pd.DataFrame,
    cur_df: pd.DataFrame,
    numerical_features: list[str],
    categorical_features: list[str] | None = None,
    ref_preds: np.ndarray | list[float] | None = None,
    cur_preds: np.ndarray | list[float] | None = None,
    ref_y_true: np.ndarray | list[float] | None = None,
    cur_y_true: np.ndarray | list[float] | None = None,
    temporal_feature: str | None = None,
    timestamp_col: str | None = None,
    config: DriftConfig | None = None,
) -> DriftReport:
    """Assemble a complete, reproducible DriftReport separating shift from proven degradation."""
    cfg = config or DriftConfig()
    feature_results: list[FeatureDriftResult] = []
    for col in numerical_features:
        if col in ref_df.columns and col in cur_df.columns:
            feature_results.append(detect_numerical_feature_drift(col, ref_df[col], cur_df[col], cfg))
    for col in categorical_features or []:
        if col in ref_df.columns and col in cur_df.columns:
            feature_results.append(detect_categorical_feature_drift(col, ref_df[col], cur_df[col], cfg))

    drifted = sum(
        1 for f in feature_results if f.severity in {DriftSeverity.MODERATE_SHIFT, DriftSeverity.SIGNIFICANT_SHIFT}
    )
    total_eval = len(feature_results)
    cov_share = round(drifted / total_eval, 4) if total_eval > 0 else 0.0

    pred_drift = (
        detect_prediction_drift(ref_preds, cur_preds, cfg)
        if ref_preds is not None and cur_preds is not None
        else None
    )
    concept_drift = detect_concept_drift(ref_y_true, ref_preds, cur_y_true, cur_preds, cfg)

    temporal_series: list[TemporalDriftPoint] = []
    if temporal_feature and timestamp_col and temporal_feature in ref_df.columns and temporal_feature in cur_df.columns:
        temporal_series = detect_temporal_drift(
            cur_df,
            timestamp_col=timestamp_col,
            feature=temporal_feature,
            reference_values=ref_df[temporal_feature],
            config=cfg,
        )

    dist_shift = drifted > 0 or (
        pred_drift is not None and pred_drift.severity in {DriftSeverity.MODERATE_SHIFT, DriftSeverity.SIGNIFICANT_SHIFT}
    )
    degradation_proven = concept_drift.status == "CONCEPT_DRIFT_SUSPECTED"

    limitations = [
        "Distribution shifts (covariate/prediction drift) do NOT automatically imply model accuracy degradation.",
        "Concept drift is never inferred without paired ground-truth observations meeting minimum sample thresholds.",
        "Hourly time series are autocorrelated; KS p-values are interpreted alongside practical effect-size gates (PSI, Wasserstein).",
    ]
    rep = DriftReport(
        report_id=f"dr_{uuid.uuid4().hex[:10]}",
        dataset_id=dataset_id,
        reference_window=reference_window,
        current_window=current_window,
        generated_at_utc=datetime.now(UTC).isoformat(),
        feature_drifts=feature_results,
        drifted_feature_count=drifted,
        total_features_evaluated=total_eval,
        covariate_shift_share=cov_share,
        prediction_drift=pred_drift,
        concept_drift=concept_drift,
        temporal_drift_series=temporal_series,
        distribution_shift_detected=dist_shift,
        model_degradation_proven=degradation_proven,
        limitations=limitations,
    )
    return rep.model_copy(update={"report_sha256": _seal(rep)})


class DriftStore:
    """Append-only local SQLite + JSON history store for drift reports."""

    def __init__(self, base_dir: Path | None = None, *, repo_root: Path | None = None) -> None:
        self.repo_root = (repo_root or get_repo_root()).resolve()
        self.base_dir = (base_dir or (self.repo_root / DEFAULT_DRIFT_DIR)).resolve()
        self.history_dir = self.base_dir / "history"
        self.db_path = self.base_dir / "drift.db"
        self.history_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path))
        con.row_factory = sqlite3.Row
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS drift_reports (
                    report_id TEXT PRIMARY KEY,
                    dataset_id TEXT NOT NULL,
                    reference_window TEXT NOT NULL,
                    current_window TEXT NOT NULL,
                    generated_at_utc TEXT NOT NULL,
                    drifted_feature_count INTEGER NOT NULL,
                    distribution_shift_detected INTEGER NOT NULL,
                    model_degradation_proven INTEGER NOT NULL,
                    concept_status TEXT NOT NULL,
                    report_sha256 TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            con.commit()

    def save(self, report: DriftReport) -> Path:
        raw = json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True)
        out = self.history_dir / f"{report.report_id}.json"
        tmp = out.with_suffix(".json.tmp")
        tmp.write_text(raw, encoding="utf-8")
        os.replace(tmp, out)
        with self._connect() as con:
            con.execute(
                """
                INSERT OR REPLACE INTO drift_reports (
                    report_id, dataset_id, reference_window, current_window,
                    generated_at_utc, drifted_feature_count, distribution_shift_detected,
                    model_degradation_proven, concept_status, report_sha256, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report.report_id,
                    report.dataset_id,
                    report.reference_window,
                    report.current_window,
                    report.generated_at_utc,
                    report.drifted_feature_count,
                    1 if report.distribution_shift_detected else 0,
                    1 if report.model_degradation_proven else 0,
                    report.concept_drift.status,
                    report.report_sha256,
                    raw,
                ),
            )
            con.commit()
        return out

    def list_history(self, *, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                """
                SELECT report_id, dataset_id, reference_window, current_window,
                       generated_at_utc, drifted_feature_count,
                       distribution_shift_detected, model_degradation_proven,
                       concept_status, report_sha256
                FROM drift_reports ORDER BY generated_at_utc DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]


def run_real_project_drift_suite(
    *,
    root: Path | None = None,
    drift_dir: Path | None = None,
) -> list[DriftReport]:
    """Run representative stable and shifted drift evaluations on real UrbanPulse datasets."""
    repo_root = (root or get_repo_root()).resolve()
    store = DriftStore(drift_dir, repo_root=repo_root)
    reports: list[DriftReport] = []

    weather_path = repo_root / "data" / "processed" / "kolkata" / "kolkata_weather_hourly.parquet"
    if weather_path.exists():
        wdf = pd.read_parquet(weather_path)
        ts = pd.to_datetime(wdf["timestamp"], utc=True)
        # 1. Stable comparison: Jan 1-15 vs Jan 16-31 2024
        jan1 = wdf.loc[(ts >= "2024-01-01") & (ts < "2024-01-16")]
        jan2 = wdf.loc[(ts >= "2024-01-16") & (ts < "2024-02-01")]
        r_stable = build_drift_report(
            dataset_id="kolkata_weather_hourly",
            reference_window="2024-01-01..2024-01-15 (Winter)",
            current_window="2024-01-16..2024-01-31 (Winter)",
            ref_df=jan1,
            cur_df=jan2,
            numerical_features=["temperature_2m", "relative_humidity_2m", "surface_pressure"],
        )
        store.save(r_stable)
        reports.append(r_stable)

        # 2. Shifted seasonal comparison: Winter (Jan-Feb) vs Monsoon (Jul-Aug) + monthly temporal drift
        winter = wdf.loc[(ts >= "2024-01-01") & (ts < "2024-03-01")]
        monsoon = wdf.loc[(ts >= "2024-07-01") & (ts < "2024-09-01")]
        r_shift = build_drift_report(
            dataset_id="kolkata_weather_hourly",
            reference_window="2024-01..2024-02 (Winter)",
            current_window="2024-07..2024-08 (Monsoon)",
            ref_df=winter,
            cur_df=monsoon,
            numerical_features=["temperature_2m", "relative_humidity_2m", "surface_pressure", "precipitation"],
            temporal_feature="temperature_2m",
            timestamp_col="timestamp",
        )
        store.save(r_shift)
        reports.append(r_shift)

    # 3. Ground-truth-backed CAMS vs OpenAQ PM2.5 (Jan 2025 vs Mar 2025)
    m49_path = repo_root / "data" / "curated" / "air_quality" / "kolkata_m4_9_matched_timeseries.parquet"
    if m49_path.exists():
        m49 = pd.read_parquet(m49_path)
        pm25 = m49.loc[m49["parameter"] == "pm25"]
        mts = pd.to_datetime(pm25["timestamp_utc"], utc=True)
        jan_m49 = pm25.loc[mts.dt.month == 1]
        mar_m49 = pm25.loc[mts.dt.month == 3]
        r_m49 = build_drift_report(
            dataset_id="kolkata_m4_9_pm25_cams_vs_openaq",
            reference_window="2025-01 (Station 8172, n=675)",
            current_window="2025-03 (13 Active Stations, n=8502)",
            ref_df=jan_m49,
            cur_df=mar_m49,
            numerical_features=["cams_value", "openaq_value"],
            ref_preds=jan_m49["cams_value"].to_numpy(dtype=np.float64),
            cur_preds=mar_m49["cams_value"].to_numpy(dtype=np.float64),
            ref_y_true=jan_m49["openaq_value"].to_numpy(dtype=np.float64),
            cur_y_true=mar_m49["openaq_value"].to_numpy(dtype=np.float64),
        )
        store.save(r_m49)
        reports.append(r_m49)

    # 4. NYC MTA numerical + categorical covariate comparison (train vs test, no live GT)
    tr_p = repo_root / "data" / "curated" / "transit" / "nyc_mta_features_train.parquet"
    te_p = repo_root / "data" / "curated" / "transit" / "nyc_mta_features_test.parquet"
    if tr_p.exists() and te_p.exists():
        tr_df = pd.read_parquet(tr_p, columns=["ridership", "temperature_2m", "borough"]).sample(
            n=25_000, random_state=42
        )
        te_df = pd.read_parquet(te_p, columns=["ridership", "temperature_2m", "borough"]).sample(
            n=25_000, random_state=42
        )
        r_nyc = build_drift_report(
            dataset_id="nyc_mta_hourly_ridership",
            reference_window="Train split (2025-12..2026-08, n=25k sample)",
            current_window="Test split (2026-10..2026-12, n=25k sample)",
            ref_df=tr_df,
            cur_df=te_df,
            numerical_features=["ridership", "temperature_2m"],
            categorical_features=["borough"],
        )
        store.save(r_nyc)
        reports.append(r_nyc)

    return reports
