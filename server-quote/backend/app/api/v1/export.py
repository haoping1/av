"""
PDF and Excel export endpoints.

GET /api/v1/quotes/{id}/export/pdf   — WeasyPrint PDF
GET /api/v1/quotes/{id}/export/excel — openpyxl XLSX
"""
from __future__ import annotations

import asyncio
import io
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.services.export_service import ExportService

router = APIRouter(prefix="/quotes", tags=["export"])

DB = Annotated[AsyncSession, Depends(get_db)]
_svc = ExportService()


@router.get("/{quote_id}/export/pdf")
async def export_pdf(
    quote_id: uuid.UUID,
    db: DB,
    current_user: User = Depends(get_current_user),
):
    user_role = current_user.role.value
    """Export quote snapshot as PDF (role-aware cost redaction)."""
    quote, snapshot = await _svc.get_snapshot_for_quote(db, quote_id)
    quote_no = snapshot.configuration["meta"]["quote_no"]

    loop = asyncio.get_event_loop()
    pdf_bytes = await loop.run_in_executor(
        None, lambda: _svc.generate_pdf(quote, snapshot, user_role)
    )

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{quote_no}.pdf"'},
    )


@router.get("/{quote_id}/export/excel")
async def export_excel(
    quote_id: uuid.UUID,
    db: DB,
    current_user: User = Depends(get_current_user),
):
    user_role = current_user.role.value
    """Export quote snapshot as Excel workbook (role-aware cost redaction)."""
    quote, snapshot = await _svc.get_snapshot_for_quote(db, quote_id)
    quote_no = snapshot.configuration["meta"]["quote_no"]

    loop = asyncio.get_event_loop()
    xlsx_bytes = await loop.run_in_executor(
        None, lambda: _svc.generate_excel(quote, snapshot, user_role)
    )

    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{quote_no}.xlsx"'},
    )
