"""
POST /api/v1/parse-nl — natural language → configuration parser.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.llm_parser import NLConfigParser
from app.models.component import Component
from app.models.user import User
from app.schemas.common import ParseNLRequest, ParseNLResponse

router = APIRouter(prefix="/parse-nl", tags=["nlp"])

DB = Annotated[AsyncSession, Depends(get_db)]


def get_parser() -> NLConfigParser:
    if not settings.anthropic_api_key:
        raise HTTPException(
            status_code=503,
            detail="Anthropic API key 未配置，NL 解析功能不可用。"
        )
    return NLConfigParser(
        api_key=settings.anthropic_api_key,
        model=settings.llm_model,
    )


@router.post("", response_model=ParseNLResponse)
async def parse_natural_language(
    payload: ParseNLRequest,
    db: DB,
    _: User = Depends(get_current_user),
):
    parser = get_parser()

    # Provide available SKUs as hints to the LLM
    result = await db.execute(
        select(Component.sku, Component.component_type, Component.model_name)
        .where(Component.is_active.is_(True))
        .limit(500)
    )
    available_skus = [
        {"sku": row.sku, "type": row.component_type.value, "model_name": row.model_name}
        for row in result
    ]

    try:
        parsed = await parser.parse(payload.description, available_skus)
        match_result = await parser.match_skus(parsed, db)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LLM 调用失败: {exc}")

    matched_out = [
        {
            "type": m.hint.type,
            "model_hint": m.hint.model_hint,
            "quantity": m.hint.quantity,
            "sku": m.matched_component.sku if m.matched_component else None,
            "model_name": m.matched_component.model_name if m.matched_component else None,
            "component_id": str(m.matched_component.id) if m.matched_component else None,
            "similarity_score": m.similarity_score,
            "attributes": m.hint.attributes,
        }
        for m in match_result.matched
    ]
    unmatched_out = [
        {
            "type": h.type,
            "model_hint": h.model_hint,
            "quantity": h.quantity,
            "attributes": h.attributes,
        }
        for h in match_result.unmatched
    ]

    return ParseNLResponse(
        platform_hints=parsed.platform_hints,
        components=[
            {
                "type": c.type,
                "model_hint": c.model_hint,
                "quantity": c.quantity,
                "sku": c.sku,
                "attributes": c.attributes,
            }
            for c in parsed.components
        ],
        ambiguities=parsed.ambiguities,
        confidence=parsed.confidence,
        matched=matched_out,
        unmatched=unmatched_out,
    )
