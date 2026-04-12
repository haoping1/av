"""
Platform CRUD endpoints.
GET  /api/v1/platforms        — list active platforms
GET  /api/v1/platforms/{id}   — get platform with compatible CPUs
POST /api/v1/platforms        — create platform (admin)
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user, require_role
from app.models.base_platform import BasePlatform, FormFactor, SocketType, OOBType
from app.models.user import User, UserRole
from app.schemas.common import BasePlatformOut, BasePlatformCreate

router = APIRouter(prefix="/platforms", tags=["platforms"])

DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[BasePlatformOut])
async def list_platforms(db: DB, _: User = Depends(get_current_user)):
    result = await db.execute(
        select(BasePlatform).where(BasePlatform.is_active.is_(True))
    )
    return result.scalars().all()


@router.get("/{platform_id}", response_model=BasePlatformOut)
async def get_platform(platform_id: uuid.UUID, db: DB, _: User = Depends(get_current_user)):
    result = await db.execute(
        select(BasePlatform).where(BasePlatform.id == platform_id)
    )
    platform = result.scalar_one_or_none()
    if not platform:
        raise HTTPException(status_code=404, detail="平台不存在")
    return platform


@router.post("", response_model=BasePlatformOut, status_code=status.HTTP_201_CREATED)
async def create_platform(
    payload: BasePlatformCreate,
    db: DB,
    _: User = Depends(require_role(UserRole.ADMIN)),
):
    platform = BasePlatform(
        **payload.model_dump(),
        form_factor=FormFactor(payload.form_factor),
        socket_type=SocketType(payload.socket_type),
        oob_type=OOBType(payload.oob_type),
    )
    db.add(platform)
    await db.commit()
    await db.refresh(platform)
    return platform
