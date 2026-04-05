"""
ExportService — PDF (WeasyPrint) and Excel (openpyxl) report generation.

Both generators are synchronous; call them via asyncio executor in async handlers.
"""
from __future__ import annotations

import copy
import io
import uuid
from pathlib import Path
from typing import Literal

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from jinja2 import Environment, FileSystemLoader, select_autoescape
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.quote import Quote, QuoteSnapshot

TEMPLATES_DIR = Path(__file__).parent.parent / "templates"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_HEADER_FILL = PatternFill("solid", fgColor="409EFF")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_TOTAL_FILL  = PatternFill("solid", fgColor="ECF5FF")
_TOTAL_FONT  = Font(bold=True, color="303133")
_BORDER_THIN = Border(
    left=Side(style="thin", color="E4E7ED"),
    right=Side(style="thin", color="E4E7ED"),
    top=Side(style="thin", color="E4E7ED"),
    bottom=Side(style="thin", color="E4E7ED"),
)

def _hrow(ws, row: int, values: list, col_widths: list | None = None) -> None:
    """Write a header row with blue background."""
    for c, val in enumerate(values, start=1):
        cell = ws.cell(row=row, column=c, value=val)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = _BORDER_THIN
        if col_widths and c <= len(col_widths):
            ws.column_dimensions[get_column_letter(c)].width = col_widths[c - 1]

def _drow(ws, row: int, values: list) -> None:
    """Write a plain data row."""
    for c, val in enumerate(values, start=1):
        cell = ws.cell(row=row, column=c, value=val)
        cell.border = _BORDER_THIN
        cell.alignment = Alignment(vertical="center", wrap_text=False)

def _fmt(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------------------
# ExportService
# ---------------------------------------------------------------------------

class ExportService:

    def __init__(self):
        self._jinja_env = Environment(
            loader=FileSystemLoader(str(TEMPLATES_DIR)),
            autoescape=select_autoescape(["html"]),
        )

    # ------------------------------------------------------------------
    # Shared: fetch snapshot
    # ------------------------------------------------------------------

    async def get_snapshot_for_quote(
        self, db: AsyncSession, quote_id: uuid.UUID
    ) -> tuple[Quote, QuoteSnapshot]:
        quote = await db.get(Quote, quote_id)
        if not quote:
            raise HTTPException(status_code=404, detail="报价单不存在")

        snap_result = await db.execute(
            select(QuoteSnapshot)
            .where(QuoteSnapshot.quote_id == quote_id)
            .order_by(QuoteSnapshot.created_at.desc())
            .limit(1)
        )
        snapshot = snap_result.scalar_one_or_none()
        if not snapshot:
            raise HTTPException(status_code=404, detail="快照不存在，请先提交报价单")

        if not snapshot.verify_hash():
            raise HTTPException(status_code=409, detail="快照哈希校验失败，数据可能被篡改")

        return quote, snapshot

    # ------------------------------------------------------------------
    # PDF export
    # ------------------------------------------------------------------

    def generate_pdf(
        self, quote: Quote, snapshot: QuoteSnapshot, user_role: str
    ) -> bytes:
        """Render Jinja2 HTML → WeasyPrint → PDF bytes (synchronous)."""
        if snapshot.pdf_locked and user_role not in ("admin", "manager"):
            raise HTTPException(status_code=403, detail="报价单已锁定，请联系管理员审批后导出")

        show_cost = user_role in ("admin", "manager")
        config = self._redact_config(snapshot.configuration, show_cost)

        template = self._jinja_env.get_template("quote_pdf.html")
        html_str = template.render(
            quote_no=config["meta"]["quote_no"],
            generated_at=config["meta"].get("generated_at", ""),
            valid_until=config["meta"].get("valid_until", ""),
            currency=config["meta"].get("currency", "CNY"),
            snapshot_hash=config["meta"].get("snapshot_hash", ""),
            customer=config["customer"],
            platform=config["platform"],
            line_items=config["line_items"],
            financials=config["financials"],
            validation_report=config["validation_report"],
            show_cost=show_cost,
        )

        from weasyprint import HTML
        return HTML(string=html_str).write_pdf()

    # ------------------------------------------------------------------
    # Excel export
    # ------------------------------------------------------------------

    def generate_excel(
        self, quote: Quote, snapshot: QuoteSnapshot, user_role: str
    ) -> bytes:
        """Build openpyxl Workbook with 4 sheets → XLSX bytes (synchronous)."""
        if snapshot.pdf_locked and user_role not in ("admin", "manager"):
            raise HTTPException(status_code=403, detail="报价单已锁定，请联系管理员审批后导出")

        show_cost = user_role in ("admin", "manager")
        config = self._redact_config(snapshot.configuration, show_cost)
        meta = config["meta"]
        customer = config["customer"]
        platform = config["platform"]
        line_items = config["line_items"]
        financials = config["financials"]
        vr = config["validation_report"]

        wb = openpyxl.Workbook()

        # ---- Sheet 1: 报价单信息 ----
        ws1 = wb.active
        ws1.title = "报价单信息"
        ws1.row_dimensions[1].height = 24
        info_rows = [
            ("报价单号",  meta["quote_no"]),
            ("生成时间",  meta.get("generated_at", "")[:19]),
            ("有效期至",  meta.get("valid_until", "")[:10]),
            ("币种",      meta.get("currency", "CNY")),
            ("税率",      f"{_fmt(meta.get('tax_rate', 0.13)) * 100:.0f}%"),
            ("", ""),
            ("客户名称",  customer["name"]),
            ("联系方式",  customer.get("contact", "")),
            ("项目名称",  customer.get("project", "")),
            ("", ""),
            ("平台型号",  platform["name"]),
            ("机箱规格",  f"{platform['form_factor']} / {platform['socket_type']}"),
        ]
        _hrow(ws1, 1, ["字段", "内容"], [20, 40])
        for r, (k, v) in enumerate(info_rows, start=2):
            _drow(ws1, r, [k, v])

        # ---- Sheet 2: 配件明细 ----
        ws2 = wb.create_sheet("配件明细")
        cols2 = ["序号", "类型", "SKU", "型号", "数量", "单价", "小计"]
        widths2 = [6, 8, 22, 36, 6, 14, 14]
        if show_cost:
            cols2 += ["单位成本", "毛利率"]
            widths2 += [14, 9]
        _hrow(ws2, 1, cols2, widths2)

        for r, item in enumerate(line_items, start=2):
            row_data = [
                item["seq"], item["component_type"], item["sku"], item["model"],
                item["quantity"],
                round(_fmt(item["unit_price"]), 2),
                round(_fmt(item["line_total"]), 2),
            ]
            if show_cost:
                row_data += [
                    round(_fmt(item.get("unit_cost")), 2) if item.get("unit_cost") else None,
                    f'{_fmt(item.get("margin_pct", 0)) * 100:.2f}%' if item.get("margin_pct") else None,
                ]
            _drow(ws2, r, row_data)

        # ---- Sheet 3: 财务汇总 ----
        ws3 = wb.create_sheet("财务汇总")
        _hrow(ws3, 1, ["项目", "金额"], [24, 20])
        fin_rows: list[tuple[str, str | float]] = []
        if show_cost and financials.get("subtotal_cost"):
            fin_rows.append(("合计成本", round(_fmt(financials["subtotal_cost"]), 2)))
        fin_rows += [
            ("合计报价",   round(_fmt(financials["subtotal_price"]), 2)),
            ("折扣",       f'{_fmt(financials.get("discount_pct", 0)) * 100:.1f}%'),
            ("税额",       round(_fmt(financials["tax_amount"]), 2)),
            ("含税总价",   round(_fmt(financials["grand_total"]), 2)),
            ("底线毛利率", f'{_fmt(financials["floor_margin_pct"]) * 100:.1f}%'),
            ("审批状态",   financials["approval_status"]),
        ]
        if show_cost and financials.get("overall_margin_pct"):
            fin_rows.insert(1, ("综合毛利率", f'{_fmt(financials["overall_margin_pct"]) * 100:.2f}%'))

        for r, (k, v) in enumerate(fin_rows, start=2):
            _drow(ws3, r, [k, v])
            if k in ("含税总价",):
                for c in range(1, 3):
                    ws3.cell(r, c).fill = _TOTAL_FILL
                    ws3.cell(r, c).font = _TOTAL_FONT

        # ---- Sheet 4: 校验报告 ----
        ws4 = wb.create_sheet("硬件校验报告")
        _hrow(ws4, 1, ["类别", "指标", "数值"], [14, 24, 20])
        audit = vr["power_audit"]
        mem   = vr["memory_topology"]
        report_rows = [
            ("功耗审计",  "总 TDP (W)",           audit.get("total_tdp_watts")),
            ("功耗审计",  "含冗余需求 (W)",        audit.get("required_with_overhead_watts")),
            ("功耗审计",  "PSU 额定 (W)",          audit.get("psu_rated_watts", "—")),
            ("功耗审计",  "PSU 余量 (%)",          f'{audit.get("headroom_pct", 0):.1f}' if audit.get("headroom_pct") is not None else "—"),
            ("内存拓扑",  "总通道数",              mem.get("total_channels")),
            ("内存拓扑",  "已插槽位",              mem.get("populated_slots")),
            ("内存拓扑",  "总容量 (GB)",           mem.get("total_capacity_gb")),
            ("内存拓扑",  "带宽效率 (%)",          mem.get("efficiency_pct")),
            ("校验结论",  "是否通过",              "是" if vr["is_valid"] else "否"),
        ]
        for r, row_data in enumerate(report_rows, start=2):
            _drow(ws4, r, list(row_data))

        # Issues sub-table
        if vr.get("issues"):
            _hrow(ws4, len(report_rows) + 3, ["级别", "代码", "消息", "建议"],
                  [10, 28, 48, 40])
            for r, issue in enumerate(vr["issues"], start=len(report_rows) + 4):
                _drow(ws4, r, [
                    issue["severity"], issue["code"],
                    issue["message"], issue.get("suggestion", ""),
                ])

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    # ------------------------------------------------------------------
    # Redact helper
    # ------------------------------------------------------------------

    @staticmethod
    def _redact_config(config: dict, show_cost: bool) -> dict:
        c = copy.deepcopy(config)
        if not show_cost:
            for item in c.get("line_items", []):
                item.pop("unit_cost", None)
                item.pop("margin_pct", None)
            fin = c.get("financials", {})
            fin.pop("subtotal_cost", None)
            fin.pop("overall_margin_pct", None)
        return c
