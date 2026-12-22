import type { AcfResult, HistogramResult, KdeResult, PcaResult } from '../types/eda';

export interface HistogramBinDatum {
  label: string;
  midpoint: number;
  count: number;
}

export interface KdeDatum {
  x: number;
  density: number;
}

export interface PcaScreeDatum {
  component: string;
  explainedPct: number;
  cumulativePct: number;
}

export interface AcfChartDatum {
  lag: number;
  label: string;
  acf: number | null;
  ciUpper: number | null;
  ciLower: number | null;
  pairCount: number;
}

export function formatNumber(val: number | null | undefined, digits = 2, nullText = 'NULL'): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return nullText;
  return val.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function toHistogramData(hist: HistogramResult): HistogramBinDatum[] {
  const edges = hist.bin_edges ?? [];
  const counts = hist.counts ?? [];
  if (hist.suppressed || counts.length === 0 || edges.length < counts.length + 1) {
    return [];
  }
  return counts.map((count, i) => {
    const lo = edges[i];
    const hi = edges[i + 1];
    const midpoint = Number(((lo + hi) / 2).toFixed(2));
    return {
      label: `${lo.toFixed(1)}–${hi.toFixed(1)}`,
      midpoint,
      count,
    };
  });
}

export function toKdeData(kde: KdeResult): KdeDatum[] {
  if (kde.suppressed || kde.x.length === 0 || kde.x.length !== kde.density.length) {
    return [];
  }
  return kde.x.map((x, i) => ({
    x: Number(x.toFixed(3)),
    density: Number(kde.density[i].toFixed(5)),
  }));
}

export function toPcaScreeData(pca: PcaResult | null): PcaScreeDatum[] {
  if (!pca || pca.n_components === 0) return [];
  return pca.explained_variance_ratio.map((evr, i) => ({
    component: `PC${i + 1}`,
    explainedPct: Number((evr * 100).toFixed(2)),
    cumulativePct: Number(((pca.cumulative_explained_variance[i] ?? 0) * 100).toFixed(2)),
  }));
}

export function toAcfChartData(acf: AcfResult): AcfChartDatum[] {
  return acf.lags.map((pt) => ({
    lag: pt.lag,
    label: pt.label,
    acf: pt.acf,
    ciUpper: pt.ci_95_upper,
    ciLower: pt.ci_95_lower,
    pairCount: pt.pair_count,
  }));
}

export function correlationCellColor(val: number | null): string {
  if (val === null || !Number.isFinite(val)) return '#F1F5F9';
  const clamped = Math.max(-1, Math.min(1, val));
  const alpha = Math.min(0.85, Math.abs(clamped) * 0.78 + 0.08);
  return clamped >= 0
    ? `rgba(2, 132, 199, ${alpha.toFixed(2)})`
    : `rgba(217, 119, 6, ${alpha.toFixed(2)})`;
}

export function terrainColor(value: number | null | undefined, minVal: number, maxVal: number): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '#CBD5E1';
  const span = Math.max(0.001, maxVal - minVal);
  const t = Math.max(0, Math.min(1, (value - minVal) / span));
  if (t < 0.2) return '#1E3A8A';
  if (t < 0.4) return '#0284C7';
  if (t < 0.6) return '#0D9488';
  if (t < 0.8) return '#D97706';
  return '#B91C1C';
}
