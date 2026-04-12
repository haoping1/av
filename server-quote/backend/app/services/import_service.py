"""
ExcelImportService — bulk import of component inventory and pricing from Excel.

Supports:
- Auto-detection of column headers with fuzzy matching (multiple language aliases)
- dry_run mode: returns diff preview without touching the database
- Batch upsert via PostgreSQL ON CONFLICT DO UPDATE
- Audit logging of old → new price changes
"""
from __future__ import annotations

import io
import uuid
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

import openpyxl
from fastapi import UploadFile
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.component import Component
from app.models.inventory import Inventory

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Column alias mapping
# ---------------------------------------------------------------------------

COLUMN_MAPPING_TEMPLATE: dict[str, list[str]] = {
    "sku":            ["SKU", "料号", "Part Number", "PN", "part_no", "item_no"],
    "cost_price":     ["成本价", "Cost", "采购价", "Unit Cost", "cost_price", "进价"],
    "stock_qty":      ["库存", "Qty", "数量", "Stock", "stock_qty", "在库数量"],
    "lead_time_days": ["货期(天)", "Lead Time", "交货期", "lead_time", "LT(days)"],
    "supplier_code":  ["供应商编码", "Supplier Code", "Vendor", "supplier_code"],
}

# ---------------------------------------------------------------------------
# Result data classes
# ---------------------------------------------------------------------------

@dataclass
class ImportRow:
    row_num: int
    sku: str
    cost_price: Decimal
    stock_qty: int
    lead_time_days: int
    supplier_code: str | None = None
    old_cost_price: Decimal | None = None   # For diff display in dry_run
    old_stock_qty: int | None = None
    is_new: bool = False
    error: str | None = None


@dataclass
class ImportResult:
    total: int
    success: int
    failed: int
    warnings: list[str]
    preview_rows: list[ImportRow]  # Always populated (dry_run or live)
    audit_log: list[dict]          # [{sku, old_cost, new_cost, changed_at}]
    dry_run: bool


# ---------------------------------------------------------------------------
# ExcelImportService
# ---------------------------------------------------------------------------

def _normalise(s: str) -> str:
    """Lowercase, strip whitespace for fuzzy header matching."""
    return s.lower().strip().replace(" ", "").replace("(", "").replace(")", "")


class ExcelImportService:

    def _detect_column_map(self, header_row: list[Any]) -> dict[str, int]:
        """
        Auto-detect which Excel column index maps to which logical field.
        Returns {field_name: col_index}.  Unrecognised columns are ignored.
        """
        alias_to_field: dict[str, str] = {}
        for field_name, aliases in COLUMN_MAPPING_TEMPLATE.items():
            for alias in aliases:
                alias_to_field[_normalise(alias)] = field_name

        col_map: dict[str, int] = {}
        for idx, cell_value in enumerate(header_row):
            if cell_value is None:
                continue
            key = _normalise(str(cell_value))
            if key in alias_to_field:
                field_name = alias_to_field[key]
                if field_name not in col_map:   # first match wins
                    col_map[field_name] = idx

        return col_map

    def _parse_row(
        self,
        row_values: list[Any],
        col_map: dict[str, int],
        row_num: int,
    ) -> ImportRow | None:
        """Parse a single data row into ImportRow.  Returns None if SKU is empty."""

        def get(field: str) -> Any:
            idx = col_map.get(field)
            if idx is None or idx >= len(row_values):
                return None
            return row_values[idx]

        sku = get("sku")
        if not sku:
            return None
        sku = str(sku).strip()

        # cost_price
        raw_cost = get("cost_price")
        try:
            cost_price = Decimal(str(raw_cost)).quantize(Decimal("0.0001"))
        except (InvalidOperation, TypeError):
            return ImportRow(
                row_num=row_num, sku=sku, cost_price=Decimal(0),
                stock_qty=0, lead_time_days=0,
                error=f"无效成本价: {raw_cost!r}",
            )

        if cost_price <= 0:
            return ImportRow(
                row_num=row_num, sku=sku, cost_price=cost_price,
                stock_qty=0, lead_time_days=0,
                error="成本价必须大于 0",
            )

        raw_qty = get("stock_qty")
        try:
            stock_qty = int(raw_qty) if raw_qty is not None else 0
        except (ValueError, TypeError):
            stock_qty = 0

        raw_lt = get("lead_time_days")
        try:
            lead_time_days = int(raw_lt) if raw_lt is not None else 0
        except (ValueError, TypeError):
            lead_time_days = 0

        supplier_code = get("supplier_code")
        if supplier_code:
            supplier_code = str(supplier_code).strip() or None

        return ImportRow(
            row_num=row_num,
            sku=sku,
            cost_price=cost_price,
            stock_qty=max(0, stock_qty),
            lead_time_days=max(0, lead_time_days),
            supplier_code=supplier_code,
        )

    async def import_from_excel(
        self,
        file: UploadFile,
        tenant_id: uuid.UUID,
        db: AsyncSession,
        dry_run: bool = True,
    ) -> ImportResult:
        """
        Import inventory data from an uploaded Excel file.

        Steps:
        1. Read with openpyxl, auto-detect column headers.
        2. Parse and validate each row.
        3. Look up existing Inventory records by SKU.
        4. In dry_run mode: return diff preview only.
        5. Otherwise: batch upsert with PostgreSQL ON CONFLICT DO UPDATE.
        6. Record audit log for cost price changes.

        Args:
            file:       Uploaded Excel file (.xlsx).
            tenant_id:  Tenant context (for audit log; not a filter on components).
            db:         Async SQLAlchemy session.
            dry_run:    If True, validate but do not write to DB.

        Returns:
            ImportResult summary.
        """
        contents = await file.read()
        wb = openpyxl.load_workbook(io.BytesIO(contents), read_only=True, data_only=True)
        ws = wb.active

        rows_iter = ws.iter_rows(values_only=True)
        try:
            header_raw = next(rows_iter)
        except StopIteration:
            return ImportResult(
                total=0, success=0, failed=0,
                warnings=["Excel 文件为空或无表头行"],
                preview_rows=[], audit_log=[], dry_run=dry_run,
            )

        col_map = self._detect_column_map(list(header_raw))
        missing = [f for f in ("sku", "cost_price") if f not in col_map]
        if missing:
            return ImportResult(
                total=0, success=0, failed=1,
                warnings=[f"必要列缺失，无法识别: {missing}。请检查表头。"],
                preview_rows=[], audit_log=[], dry_run=dry_run,
            )

        # Parse all rows
        parsed_rows: list[ImportRow] = []
        for idx, row_values in enumerate(rows_iter, start=2):
            if all(v is None for v in row_values):
                continue  # skip blank rows
            ir = self._parse_row(list(row_values), col_map, row_num=idx)
            if ir is not None:
                parsed_rows.append(ir)

        if not parsed_rows:
            return ImportResult(
                total=0, success=0, failed=0,
                warnings=["未找到任何数据行。"],
                preview_rows=[], audit_log=[], dry_run=dry_run,
            )

        # Fetch existing records for diff
        skus = [r.sku for r in parsed_rows if not r.error]
        existing_components = {}
        existing_inventories = {}

        if skus:
            comp_result = await db.execute(
                select(Component).where(Component.sku.in_(skus))
            )
            for c in comp_result.scalars():
                existing_components[c.sku] = c

            inv_result = await db.execute(
                select(Inventory).where(
                    Inventory.component_id.in_([c.id for c in existing_components.values()])
                )
            )
            for inv in inv_result.scalars():
                # Map component_id → inventory
                existing_inventories[inv.component_id] = inv

        # Enrich rows with current values for diff display
        failed_rows = []
        valid_rows = []
        warnings: list[str] = []

        for row in parsed_rows:
            if row.error:
                failed_rows.append(row)
                continue

            comp = existing_components.get(row.sku)
            if comp is None:
                row.error = f"SKU '{row.sku}' 在组件库中不存在，跳过。"
                failed_rows.append(row)
                warnings.append(row.error)
                continue

            inv = existing_inventories.get(comp.id)
            if inv:
                row.old_cost_price = inv.cost_price
                row.old_stock_qty = inv.stock_qty
                row.is_new = False
            else:
                row.is_new = True

            valid_rows.append(row)

        audit_log: list[dict] = []

        if not dry_run and valid_rows:
            now = datetime.now(timezone.utc)
            for row in valid_rows:
                comp = existing_components[row.sku]
                # Build upsert values
                upsert_values = {
                    "component_id": comp.id,
                    "cost_price": row.cost_price,
                    "stock_qty": row.stock_qty,
                    "lead_time_days": row.lead_time_days,
                    "last_cost_updated_at": now,
                    "updated_at": now,
                }
                if row.supplier_code:
                    upsert_values["supplier_code"] = row.supplier_code

                if row.is_new:
                    upsert_values["id"] = uuid.uuid4()
                    upsert_values["reserved_qty"] = 0
                    upsert_values["created_at"] = now

                stmt = pg_insert(Inventory).values(**upsert_values)
                stmt = stmt.on_conflict_do_update(
                    index_elements=["component_id"],
                    set_={
                        "cost_price": stmt.excluded.cost_price,
                        "stock_qty": stmt.excluded.stock_qty,
                        "lead_time_days": stmt.excluded.lead_time_days,
                        "last_cost_updated_at": stmt.excluded.last_cost_updated_at,
                        "updated_at": stmt.excluded.updated_at,
                        **({"supplier_code": stmt.excluded.supplier_code}
                           if row.supplier_code else {}),
                    },
                )
                await db.execute(stmt)

                # Audit log entry
                if row.old_cost_price is not None and row.old_cost_price != row.cost_price:
                    audit_log.append({
                        "sku": row.sku,
                        "tenant_id": str(tenant_id),
                        "old_cost_price": str(row.old_cost_price),
                        "new_cost_price": str(row.cost_price),
                        "changed_at": now.isoformat(),
                    })

            await db.commit()
            logger.info(
                "Import complete: %d upserted, %d price changes audited",
                len(valid_rows), len(audit_log),
            )

        return ImportResult(
            total=len(parsed_rows),
            success=len(valid_rows),
            failed=len(failed_rows),
            warnings=warnings,
            preview_rows=valid_rows + failed_rows,
            audit_log=audit_log,
            dry_run=dry_run,
        )
