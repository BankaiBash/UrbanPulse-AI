"""REST endpoints for Module 1 Data Pipeline Monitor."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response

from app.core.security import require_admin_access
from app.schemas.pipeline import DatasetSummary, PipelineRunRequest, PreviewResponse
from app.services.pipeline_service import (
    execute_dataset_pipeline,
    get_preview,
    list_datasets,
    load_saved_report,
    render_report_csv,
)
from urbanpulse.common.config import get_repo_root
from urbanpulse.data_engineering.ingestion import MissingCredentialsError

router = APIRouter(prefix="/api/v1", tags=["pipeline"])


@router.get("/datasets", response_model=list[DatasetSummary])
def api_list_datasets() -> list[dict[str, Any]]:
    return list_datasets()


@router.get("/datasets/{dataset_id}/report")
def api_get_report(dataset_id: str) -> dict[str, Any]:
    report = load_saved_report(dataset_id)
    if report is None:
        raise HTTPException(
            status_code=404,
            detail=f"No quality report found for '{dataset_id}'. Run the pipeline first.",
        )
    return report


@router.get("/datasets/{dataset_id}/preview", response_model=PreviewResponse)
def api_get_preview(
    dataset_id: str,
    stage: Literal["raw", "processed"] = Query(default="processed"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=200),
) -> dict[str, Any]:
    try:
        return get_preview(dataset_id, stage=stage, offset=offset, limit=limit)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/datasets/{dataset_id}/coordinates")
def api_get_coordinates(dataset_id: str) -> dict[str, Any]:
    report = load_saved_report(dataset_id)
    if report is None:
        raise HTTPException(
            status_code=404,
            detail=f"No coordinate report found for '{dataset_id}'. Run the pipeline first.",
        )
    return {
        "dataset_id": dataset_id,
        "city_id": report["dataset"]["city_id"],
        "storage_crs": report["dataset"]["storage_crs"],
        "metric_crs": report["dataset"]["metric_crs"],
        "validation": report["coordinates"],
        "points": report.get("coordinate_points", []),
    }


@router.post("/datasets/{dataset_id}/run", dependencies=[Depends(require_admin_access)])
def api_run_pipeline(dataset_id: str, payload: PipelineRunRequest) -> dict[str, Any]:
    try:
        return execute_dataset_pipeline(
            dataset_id,
            fetch_live=payload.fetch_live,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except MissingCredentialsError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="Pipeline execution failed due to an upstream or internal error.",
        ) from exc


MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB safety limit


@router.post("/datasets/{dataset_id}/upload", dependencies=[Depends(require_admin_access)])
async def api_upload_and_run(
    dataset_id: str,
    file: UploadFile = File(...),  # noqa: B008
) -> dict[str, Any]:
    filename = Path(file.filename or "upload.csv").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".csv", ".json"}:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{suffix}'. Upload a .csv or .json file.",
        )
    contents = await file.read(MAX_UPLOAD_BYTES + 1)
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Uploaded file exceeds the 25 MB safety limit.",
        )

    tmp_dir = Path(tempfile.mkdtemp(prefix="urbanpulse_upload_"))
    tmp_path = tmp_dir / Path(filename).name
    try:
        tmp_path.write_bytes(contents)
        return execute_dataset_pipeline(
            dataset_id,
            input_file=tmp_path,
            root=get_repo_root(),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
        if tmp_dir.exists():
            tmp_dir.rmdir()


@router.get("/datasets/{dataset_id}/report/download")
def api_download_report(
    dataset_id: str,
    format: Literal["json", "csv"] = Query(default="json"),
) -> Response:
    report = load_saved_report(dataset_id)
    if report is None:
        raise HTTPException(
            status_code=404,
            detail=f"No quality report found for '{dataset_id}'. Run the pipeline first.",
        )
    if format == "csv":
        csv_text = render_report_csv(report)
        return Response(
            content=csv_text,
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{dataset_id}_quality_report.csv"'
            },
        )
    return JSONResponse(
        content=json.loads(json.dumps(report, default=str)),
        headers={
            "Content-Disposition": f'attachment; filename="{dataset_id}_quality_report.json"'
        },
    )
