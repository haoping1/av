"""
POST /api/v1/import/excel — bulk inventory import from Excel.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_role
from app.models.user import User, UserRole
from app.services.import_service import ExcelImportService
from app.schemas.common import ImportResultOut

router = APIRouter(prefix="/import", tags=["import"])

DB = Annotated[AsyncSession, Depends(get_db)]
_service = ExcelImportService()


@router.post("/excel", response_model=ImportResultOut)
async def import_excel(
    file: UploadFile = File(...),
    dry_run: bool = Form(default=True),
    db: DB = Depends(get_db),
    current_user: User = Depends(require_role(UserRole.ADMIN)),
):
    result = await _service.import_from_excel(
        file=file,
        tenant_id=current_user.tenant_id,
        db=db,
        dry_run=dry_run,
    )

    return ImportResultOut(
        total=result.total,
        success=result.success,
        failed=result.failed,
        warnings=result.warnings,
        preview_rows=[
            {
                "row_num": r.row_num,
                "sku": r.sku,
                "cost_price": str(r.cost_price),
                "stock_qty": r.stock_qty,
                "lead_time_days": r.lead_time_days,
                "supplier_code": r.supplier_code,
                "old_cost_price": str(r.old_cost_price) if r.old_cost_price else None,
                "old_stock_qty": r.old_stock_qty,
                "is_new": r.is_new,
                "error": r.error,
            }
            for r in result.preview_rows
        ],
        audit_log=result.audit_log,
        dry_run=result.dry_run,
    )
