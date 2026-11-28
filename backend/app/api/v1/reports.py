"""/reports — catalogue, runs (json/xlsx/pdf) with export audit (SRS §9.2.13, FR-RPT-006)."""
import uuid

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy.orm import Session

from app.api.v1.common import Strict
from app.core.audit import audit
from app.core.context import Actor
from app.core.db import get_db
from app.core.deps import authenticated
from app.core.errors import ApiError
from app.reports import background, catalogue, export

router = APIRouter(prefix="/reports", tags=["Reports"])


class RunIn(Strict):
    filters: dict = {}
    format: str = Field(default="json", pattern="^(json|xlsx|pdf)$")
    sort: str | None = Field(default=None, max_length=60)
    order: str = Field(default="asc", pattern="^(asc|desc)$")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=100, ge=1, le=1000)


class ExportIn(Strict):
    filters: dict = {}
    format: str = Field(pattern="^(xlsx|pdf)$")
    sort: str | None = Field(default=None, max_length=60)
    order: str = Field(default="asc", pattern="^(asc|desc)$")


@router.post("/{code}/exports", status_code=202)
def request_export(code: str, body: ExportIn, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    """FR-RPT-007: generate in the background; the user is notified when the file is ready."""
    return background.serialize(background.request_export(db, actor, code, body.filters, body.format, body.sort, body.order))


@router.get("/exports/mine")
def my_exports(actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    return [background.serialize(j) for j in background.mine(db, actor)]


@router.get("/exports/{job_id}/download")
def download_export(job_id: uuid.UUID, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    data, media, name = background.download(db, actor, job_id)
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("")
def list_reports(actor: Actor = Depends(authenticated)):
    return catalogue.catalogue(actor)


@router.post("/{code}/runs")
def run(code: str, body: RunIn, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    """Permission is enforced per report inside catalogue.run (FR-RPT-001 AC1)."""
    rep = catalogue.sort_rows(catalogue.run(db, actor, code, body.filters), body.sort, body.order)
    if body.format == "json":
        if code in ("RPT-03", "RPT-13", "RPT-16"):
            audit(db, actor, "report.view", entity_type="report", entity_id=code, after={"filters": body.filters,
                                                                                         "rows": rep["row_count"]})
        return catalogue.page_rows(rep, body.page, body.page_size)       # exports below always carry every row
    from app.services import settings as settings_svc
    limit = int(settings_svc.get(db, "report.sync_export_max_rows", 5000))
    if rep["row_count"] > limit:
        raise ApiError(413, "EXPORT_TOO_LARGE", f"{rep['row_count']} rows is more than {limit}; export it in the background",
                       rule_id="FR-RPT-007", extra={"rows": rep["row_count"], "limit": limit})
    audit(db, actor, "report.export", entity_type="report", entity_id=code,
          after={"format": body.format, "filters": body.filters, "rows": rep["row_count"]})
    if body.format == "xlsx":
        return Response(export.to_xlsx(rep), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{code}.xlsx"'})
    return Response(export.to_pdf(rep), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{code}.pdf"'})
