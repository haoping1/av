"""
Component CRUD endpoints.
GET  /api/v1/components           — list/filter components
GET  /api/v1/components/{id}      — single component
POST /api/v1/components           — create (admin)
"""
from __future__ import annotations

import uuid
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user, require_role
from app.models.component import Component, ComponentType
from app.models.user import User, UserRole
from app.schemas.common import ComponentOut, ComponentCreate

router = APIRouter(prefix="/components", tags=["components"])

DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[ComponentOut])
async def list_components(
    db: DB,
    _: User = Depends(get_current_user),
    component_type: Optional[str] = Query(default=None),
    platform_id: Optional[uuid.UUID] = Query(default=None),
    skip: int = 0,
    limit: int = 100,
):
    stmt = select(Component).where(Component.is_active.is_(True))
    if component_type:
        try:
            ct = ComponentType(component_type.upper())
            stmt = stmt.where(Component.component_type == ct)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"无效的组件类型: {component_type}")

    if platform_id:
        # Filter to CPUs compatible with the given platform
        from app.models.base_platform import platform_compatible_cpus
        stmt = stmt.join(
            platform_compatible_cpus,
            Component.id == platform_compatible_cpus.c.component_id,
        ).where(platform_compatible_cpus.c.platform_id == platform_id)

    stmt = stmt.offset(skip).limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/{component_id}", response_model=ComponentOut)
async def get_component(component_id: uuid.UUID, db: DB, _: User = Depends(get_current_user)):
    comp = await db.get(Component, component_id)
    if not comp:
        raise HTTPException(status_code=404, detail="组件不存在")
    return comp


@router.post("", response_model=ComponentOut, status_code=status.HTTP_201_CREATED)
async def create_component(
    payload: ComponentCreate,
    db: DB,
    _: User = Depends(require_role(UserRole.ADMIN)),
):
    try:
        ctype = ComponentType(payload.component_type.upper())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"无效的组件类型: {payload.component_type}")

    comp = Component(
        sku=payload.sku,
        manufacturer=payload.manufacturer,
        model_name=payload.model_name,
        component_type=ctype,
        interface_spec=payload.interface_spec,
        tdp_watts=payload.tdp_watts,
        form_factor=payload.form_factor,
    )
    db.add(comp)
    await db.commit()
    await db.refresh(comp)
    return comp
