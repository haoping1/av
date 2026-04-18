"""
Quote CRUD + snapshot endpoints.

POST /api/v1/quotes                    — create draft quote
GET  /api/v1/quotes/{id}               — get quote with latest snapshot
POST /api/v1/quotes/{id}/submit        — finalise → create snapshot
POST /api/v1/quotes/{id}/approve       — manager approval
GET  /api/v1/quotes/{id}/snapshot      — retrieve immutable snapshot (role-filtered)
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, func, and_, cast, Integer, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user, require_role
from app.core.pricing import PricingEngine, LineItem
from app.core.validator import ServerValidator
from app.models.base_platform import BasePlatform
from app.models.component import Component
from app.models.inventory import Inventory, PriceRule, ChannelType
from app.models.quote import Quote, QuoteLineItem as QuoteLineItemModel, QuoteSnapshot, QuoteStatus
from app.models.user import User, UserRole
from app.schemas.common import QuoteCreate, QuoteOut, QuoteListItem, QuoteListOut, QuoteDetailOut
from app.schemas.quote_snapshot import (
    QuoteSnapshotSchema, QuoteMeta, QuoteCustomer, QuotePlatform,
    QuoteLineItem as SnapshotLineItem, FinancialsSchema, ValidationReportSchema,
    PowerAuditSchema, MemoryTopologySchema, ValidationIssueSchema, AuditSchema,
)

router = APIRouter(prefix="/quotes", tags=["quotes"])
pricing_engine = PricingEngine()
validator = ServerValidator()

DB = Annotated[AsyncSession, Depends(get_db)]


async def _next_quote_number(db: AsyncSession) -> str:
    now = datetime.now(timezone.utc)
    prefix = f"Q-{now.strftime('%Y%m')}"
    # Serialize per-month sequence generation to avoid duplicate quote_no
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
        {"lock_key": f"quote_no:{prefix}"},
    )
    result = await db.execute(
        select(func.max(cast(func.right(Quote.quote_no, 5), Integer)))
        .where(Quote.quote_no.like(f"{prefix}-%"))
    )
    max_sequence = result.scalar_one()
    return f"{prefix}-{(max_sequence or 0) + 1:05d}"


@router.get("", response_model=QuoteListOut)
async def list_quotes(
    db: DB,
    current_user: User = Depends(get_current_user),
    quote_status: Optional[str] = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    tenant_id = current_user.tenant_id
    """List quotes for the current tenant with pagination and optional status filter."""
    # Subquery: latest snapshot per quote
    latest_snap_sq = (
        select(
            QuoteSnapshot.quote_id,
            func.max(QuoteSnapshot.created_at).label("max_created_at"),
        )
        .group_by(QuoteSnapshot.quote_id)
        .subquery()
    )

    base_stmt = (
        select(Quote, QuoteSnapshot)
        .outerjoin(latest_snap_sq, Quote.id == latest_snap_sq.c.quote_id)
        .outerjoin(
            QuoteSnapshot,
            and_(
                QuoteSnapshot.quote_id == latest_snap_sq.c.quote_id,
                QuoteSnapshot.created_at == latest_snap_sq.c.max_created_at,
            ),
        )
        .where(Quote.tenant_id == tenant_id)
    )

    if quote_status:
        try:
            base_stmt = base_stmt.where(Quote.status == QuoteStatus(quote_status))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"无效的状态值: {quote_status}")

    # Count total
    count_stmt = select(func.count()).select_from(base_stmt.subquery())
    total_result = await db.execute(count_stmt)
    total = total_result.scalar_one()

    # Fetch paginated
    stmt = (
        base_stmt.order_by(Quote.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = await db.execute(stmt)
    items = []
    for quote, snapshot in rows:
        items.append(QuoteListItem(
            id=quote.id,
            quote_no=quote.quote_no,
            customer_name=quote.customer_name,
            customer_project=quote.customer_project,
            status=quote.status.value,
            grand_total=snapshot.total_price if snapshot else None,
            valid_until=snapshot.valid_until if snapshot else None,
            approval_required=snapshot.approval_required if snapshot else None,
            pdf_locked=snapshot.pdf_locked if snapshot else None,
            created_at=quote.created_at,
        ))

    pages = max(1, (total + page_size - 1) // page_size)
    return QuoteListOut(items=items, total=total, page=page, page_size=page_size, pages=pages)


@router.post("", response_model=QuoteOut, status_code=status.HTTP_201_CREATED)
async def create_quote(
    payload: QuoteCreate,
    db: DB,
    current_user: User = Depends(get_current_user),
):
    platform = await db.get(BasePlatform, payload.platform_id)
    if not platform:
        raise HTTPException(status_code=404, detail="平台不存在")

    quote_no = await _next_quote_number(db)
    quote = Quote(
        quote_no=quote_no,
        tenant_id=current_user.tenant_id,
        created_by_user_id=current_user.id,
        customer_name=payload.customer_name,
        customer_contact=payload.customer_contact,
        customer_project=payload.customer_project,
        platform_id=payload.platform_id,
        status=QuoteStatus.DRAFT,
    )
    db.add(quote)
    await db.flush()

    for seq, item in enumerate(payload.line_items, start=1):
        li = QuoteLineItemModel(
            quote_id=quote.id,
            component_id=item.component_id,
            seq=seq,
            quantity=item.quantity,
            unit_price=item.unit_price,
            line_discount_pct=item.line_discount_pct,
        )
        db.add(li)

    await db.commit()
    await db.refresh(quote)
    return quote


@router.get("/{quote_id}", response_model=QuoteDetailOut)
async def get_quote(
    quote_id: uuid.UUID,
    db: DB,
    current_user: User = Depends(get_current_user),
):
    quote = await db.get(Quote, quote_id)
    if not quote or quote.tenant_id != current_user.tenant_id:
        raise HTTPException(status_code=404, detail="报价单不存在")

    # Fetch latest snapshot
    snap_result = await db.execute(
        select(QuoteSnapshot)
        .where(QuoteSnapshot.quote_id == quote_id)
        .order_by(QuoteSnapshot.created_at.desc())
        .limit(1)
    )
    snapshot = snap_result.scalar_one_or_none()

    # Count line items
    count_result = await db.execute(
        select(func.count(QuoteLineItemModel.id))
        .where(QuoteLineItemModel.quote_id == quote_id)
    )
    line_item_count = count_result.scalar_one()

    return QuoteDetailOut(
        id=quote.id,
        quote_no=quote.quote_no,
        customer_name=quote.customer_name,
        customer_contact=quote.customer_contact,
        customer_project=quote.customer_project,
        platform_id=quote.platform_id,
        status=quote.status.value,
        created_at=quote.created_at,
        updated_at=quote.updated_at,
        line_item_count=line_item_count,
        grand_total=snapshot.total_price if snapshot else None,
        valid_until=snapshot.valid_until if snapshot else None,
        approval_required=snapshot.approval_required if snapshot else None,
        pdf_locked=snapshot.pdf_locked if snapshot else None,
    )


@router.post("/{quote_id}/submit", status_code=status.HTTP_201_CREATED)
async def submit_quote(
    quote_id: uuid.UUID,
    db: DB,
    current_user: User = Depends(get_current_user),
):
    """Finalise the draft quote: run validation + pricing, create immutable snapshot."""
    tenant_id = current_user.tenant_id
    user_id = str(current_user.id)
    quote = await db.get(Quote, quote_id)
    if not quote or quote.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="报价单不存在")
    if quote.status not in (QuoteStatus.DRAFT,):
        raise HTTPException(status_code=400, detail="只有草稿状态的报价单可以提交")

    # Load line items with components
    platform = await db.get(BasePlatform, quote.platform_id)
    li_result = await db.execute(
        select(QuoteLineItemModel).where(QuoteLineItemModel.quote_id == quote_id)
    )
    line_items_db = li_result.scalars().all()

    if not line_items_db:
        raise HTTPException(status_code=400, detail="报价单没有配件，请先添加配件")

    component_ids = [li.component_id for li in line_items_db]
    comp_result = await db.execute(
        select(Component).where(Component.id.in_(component_ids))
    )
    components_map = {c.id: c for c in comp_result.scalars()}

    inv_result = await db.execute(
        select(Inventory).where(Inventory.component_id.in_(component_ids))
    )
    inventory_map = {inv.component_id: inv for inv in inv_result.scalars()}

    # Build line items for pricing
    pricing_items: list[LineItem] = []
    for li in line_items_db:
        comp = components_map.get(li.component_id)
        inv = inventory_map.get(li.component_id)
        if not comp or not inv:
            raise HTTPException(
                status_code=422,
                detail=f"组件 {li.component_id} 缺少库存/成本价记录"
            )
        pricing_items.append(LineItem(
            component_id=li.component_id,
            sku=comp.sku,
            component_type=comp.component_type.value,
            model_name=comp.model_name,
            quantity=li.quantity,
            cost_price=inv.cost_price,
            unit_price=li.unit_price,
            line_discount_pct=li.line_discount_pct,
            interface_spec=comp.interface_spec or {},
        ))

    # Fetch floor margin (use lowest floor across components for this tenant)
    rule_result = await db.execute(
        select(PriceRule).where(
            PriceRule.tenant_id == tenant_id,
            PriceRule.component_id.in_(component_ids),
            PriceRule.channel_type == ChannelType.DIRECT,
        )
    )
    rules = rule_result.scalars().all()
    floor_margin = min((r.floor_margin_pct for r in rules), default=Decimal("0.08"))

    price_calc = pricing_engine.calculate_quote_price(
        line_items=pricing_items,
        floor_margin_pct=floor_margin,
    )

    # Run hardware validation
    qty_map = {li.component_id: li.quantity for li in line_items_db}
    expanded_by_type: dict[str, list[Component]] = {}
    for li in line_items_db:
        comp = components_map.get(li.component_id)
        if not comp:
            continue
        ctype = comp.component_type.value
        expanded_by_type.setdefault(ctype, []).extend([comp] * li.quantity)

    val_result = validator.run_all(platform, expanded_by_type)

    # Build snapshot
    now = datetime.now(timezone.utc)
    valid_until = now + timedelta(days=30)

    snapshot_line_items = [
        {
            "seq": d.seq,
            "component_type": d.component_type,
            "sku": d.sku,
            "model": d.model_name,
            "quantity": d.quantity,
            "unit_cost": str(d.unit_cost),
            "unit_price": str(d.unit_price),
            "line_total": str(d.line_total),
            "margin_pct": str(d.margin_pct),
            "interface_spec": d.interface_spec,
        }
        for d in price_calc.line_details
    ]

    configuration = {
        "meta": {
            "quote_no": quote.quote_no,
            "schema_version": "2.0",
            "generated_at": now.isoformat(),
            "valid_until": valid_until.isoformat(),
            "snapshot_hash": "",  # filled after hash computation
            "currency": "CNY",
            "tax_rate": str(price_calc.tax_rate),
        },
        "customer": {
            "name": quote.customer_name,
            "contact": quote.customer_contact or "",
            "project": quote.customer_project or "",
        },
        "platform": {
            "id": str(platform.id),
            "name": platform.name,
            "form_factor": platform.form_factor.value,
            "socket_type": platform.socket_type.value,
        },
        "line_items": snapshot_line_items,
        "financials": {
            "subtotal_cost": str(price_calc.subtotal_cost),
            "subtotal_price": str(price_calc.subtotal_price),
            "overall_margin_pct": str(price_calc.overall_margin_pct),
            "floor_margin_pct": str(price_calc.floor_margin_pct),
            "discount_pct": str(price_calc.discount_pct),
            "tax_amount": str(price_calc.tax_amount),
            "grand_total": str(price_calc.grand_total),
            "approval_required": price_calc.approval_decision.required,
            "approval_status": "PENDING" if price_calc.approval_decision.required else "N/A",
        },
        "validation_report": {
            "is_valid": val_result.is_valid,
            "power_audit": {
                "total_tdp_watts": val_result.power_audit.total_tdp_watts,
                "required_with_overhead_watts": val_result.power_audit.required_with_overhead_watts,
                "psu_rated_watts": val_result.power_audit.psu_rated_watts,
                "headroom_pct": val_result.power_audit.headroom_pct,
            },
            "memory_topology": {
                "total_channels": val_result.memory_topology.total_channels,
                "populated_slots": val_result.memory_topology.populated_slots,
                "max_bandwidth_gbps": val_result.memory_topology.max_bandwidth_gbps,
                "efficiency_pct": val_result.memory_topology.efficiency_pct,
                "total_capacity_gb": val_result.memory_topology.total_capacity_gb,
            },
            "issues": [
                {
                    "severity": i.severity,
                    "code": i.code,
                    "message": i.message,
                    "affected_components": i.affected_components,
                    "suggestion": i.suggestion,
                }
                for i in val_result.issues
            ],
        },
        "audit": {
            "created_by": user_id,
            "approved_by": None,
            "change_log": [],
        },
    }

    # Compute and embed hash
    snap_hash = QuoteSnapshot.compute_hash(configuration)
    configuration["meta"]["snapshot_hash"] = snap_hash

    approval_required = price_calc.approval_decision.required
    snapshot = QuoteSnapshot(
        quote_id=quote.id,
        snapshot_hash=snap_hash,
        configuration=configuration,
        total_cost=price_calc.subtotal_cost,
        total_price=price_calc.subtotal_price,
        margin_pct=price_calc.overall_margin_pct,
        tax_rate=price_calc.tax_rate,
        valid_until=valid_until,
        approval_required=approval_required,
        pdf_locked=approval_required,
    )
    db.add(snapshot)

    quote.status = QuoteStatus.PENDING_APPROVAL if approval_required else QuoteStatus.APPROVED
    await db.commit()

    return {
        "snapshot_id": str(snapshot.id),
        "quote_no": quote.quote_no,
        "status": quote.status.value,
        "approval_required": approval_required,
        "grand_total": str(price_calc.grand_total),
        "margin_pct": str(price_calc.overall_margin_pct),
        "pdf_locked": snapshot.pdf_locked,
        "is_valid": val_result.is_valid,
    }


@router.get("/{quote_id}/snapshot")
async def get_snapshot(
    quote_id: uuid.UUID,
    db: DB,
    current_user: User = Depends(get_current_user),
):
    """Return latest snapshot with role-based field redaction."""
    user_role = current_user.role.value
    quote = await db.get(Quote, quote_id)
    if not quote or quote.tenant_id != current_user.tenant_id:
        raise HTTPException(status_code=404, detail="报价单不存在")

    snap_result = await db.execute(
        select(QuoteSnapshot)
        .where(QuoteSnapshot.quote_id == quote_id)
        .order_by(QuoteSnapshot.created_at.desc())
        .limit(1)
    )
    snapshot = snap_result.scalar_one_or_none()
    if not snapshot:
        raise HTTPException(status_code=404, detail="尚无快照，请先提交报价单")

    if not snapshot.verify_hash():
        raise HTTPException(status_code=409, detail="快照哈希校验失败，数据可能被篡改")

    config = snapshot.configuration
    # Redact cost data for non-admin users
    if user_role not in ("admin", "manager"):
        for item in config.get("line_items", []):
            item.pop("unit_cost", None)
            item.pop("margin_pct", None)
        fin = config.get("financials", {})
        fin.pop("subtotal_cost", None)
        fin.pop("overall_margin_pct", None)

    return config


@router.post("/{quote_id}/approve")
async def approve_quote(
    quote_id: uuid.UUID,
    db: DB,
    current_user: User = Depends(require_role(UserRole.ADMIN, UserRole.MANAGER)),
):
    quote = await db.get(Quote, quote_id)
    if not quote or quote.tenant_id != current_user.tenant_id:
        raise HTTPException(status_code=404, detail="报价单不存在")
    if quote.status != QuoteStatus.PENDING_APPROVAL:
        raise HTTPException(status_code=400, detail="只有待审批状态的报价单可以审批")

    snap_result = await db.execute(
        select(QuoteSnapshot)
        .where(QuoteSnapshot.quote_id == quote_id)
        .order_by(QuoteSnapshot.created_at.desc())
        .limit(1)
    )
    snapshot = snap_result.scalar_one_or_none()
    if snapshot:
        snapshot.approved_by = current_user.id
        snapshot.approved_at = datetime.now(timezone.utc)
        snapshot.pdf_locked = False
        snapshot.configuration["audit"]["approved_by"] = str(current_user.id)

    quote.status = QuoteStatus.APPROVED
    await db.commit()

    return {"status": "APPROVED", "approved_by": str(current_user.id)}
