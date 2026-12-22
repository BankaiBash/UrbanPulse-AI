import type { DatasetSummary, PreviewResponse, QualityReport } from '../types/pipeline';

const API_BASE = '/api/v1';

async function parseError(resp: Response): Promise<string> {
  try {
    const body = await resp.json();
    if (body?.detail) return String(body.detail);
  } catch {
    // ignore JSON parse failure
  }
  return `HTTP ${resp.status} ${resp.statusText}`;
}

export async function fetchDatasets(): Promise<DatasetSummary[]> {
  const resp = await fetch(`${API_BASE}/datasets`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchQualityReport(datasetId: string): Promise<QualityReport | null> {
  const resp = await fetch(`${API_BASE}/datasets/${datasetId}/report`);
  if (resp.status === 404) return null;
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchPreview(
  datasetId: string,
  stage: 'raw' | 'processed',
  offset = 0,
  limit = 15,
): Promise<PreviewResponse | null> {
  const resp = await fetch(
    `${API_BASE}/datasets/${datasetId}/preview?stage=${stage}&offset=${offset}&limit=${limit}`,
  );
  if (resp.status === 404) return null;
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function runPipelineApi(
  datasetId: string,
  options: { fetch_live: boolean; start_date?: string; end_date?: string },
): Promise<QualityReport> {
  const resp = await fetch(`${API_BASE}/datasets/${datasetId}/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(options),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function uploadDatasetFile(datasetId: string, file: File): Promise<QualityReport> {
  const form = new FormData();
  form.append('file', file);
  const resp = await fetch(`${API_BASE}/datasets/${datasetId}/upload`, {
    method: 'POST',
    body: form,
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export function getReportDownloadUrl(datasetId: string, format: 'json' | 'csv'): string {
  return `${API_BASE}/datasets/${datasetId}/report/download?format=${format}`;
}
