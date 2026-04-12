"""
POST /api/v1/validate — real-time hardware compatibility validation.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.validator import ServerValidator
from app.models.base_platform import BasePlatform
from app.models.component import Component
from app.models.user import User
from app.schemas.common import ValidateRequest, ValidateResponse

router = APIRouter(prefix="/validate", tags=["validate"])
validator = ServerValidator()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.post("", response_model=ValidateResponse)
async def validate_configuration(
    payload: ValidateRequest,
    db: DB,
    _: User = Depends(get_current_user),
):
    # Load platform
    platform = await db.get(BasePlatform, payload.platform_id)
    if not platform:
        raise HTTPException(status_code=404, detail="平台不存在")

    # Load components grouped by type
    component_ids = [uuid.UUID(str(c["component_id"])) for c in payload.components]
    result = await db.execute(
        select(Component).where(Component.id.in_(component_ids))
    )
    components = result.scalars().all()

    # Build quantity-expanded list (for power calc TDP summing)
    qty_map = {str(c["component_id"]): int(c.get("quantity", 1)) for c in payload.components}
    expanded: list[Component] = []
    for comp in components:
        qty = qty_map.get(str(comp.id), 1)
        expanded.extend([comp] * qty)

    components_by_type: dict[str, list[Component]] = {}
    for comp in expanded:
        ctype = comp.component_type.value
        components_by_type.setdefault(ctype, []).append(comp)

    validation_result = validator.run_all(platform, components_by_type)

    return ValidateResponse(
        is_valid=validation_result.is_valid,
        issues=[
            {
                "severity": i.severity,
                "code": i.code,
                "message": i.message,
                "affected_components": i.affected_components,
                "suggestion": i.suggestion,
            }
            for i in validation_result.issues
        ],
        power_audit={
            "component_breakdown": validation_result.power_audit.component_breakdown,
            "total_tdp_watts": validation_result.power_audit.total_tdp_watts,
            "required_with_overhead_watts": validation_result.power_audit.required_with_overhead_watts,
            "psu_rated_watts": validation_result.power_audit.psu_rated_watts,
            "headroom_pct": validation_result.power_audit.headroom_pct,
        },
        memory_topology={
            "total_channels": validation_result.memory_topology.total_channels,
            "populated_slots": validation_result.memory_topology.populated_slots,
            "max_bandwidth_gbps": validation_result.memory_topology.max_bandwidth_gbps,
            "efficiency_pct": validation_result.memory_topology.efficiency_pct,
            "total_capacity_gb": validation_result.memory_topology.total_capacity_gb,
        },
    )
