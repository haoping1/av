"""
NLConfigParser — natural language → structured server configuration.

Uses Anthropic Claude API to parse free-form text descriptions into a
structured list of component hints, then fuzzy-matches against the
database SKU catalog.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Optional, Any

import anthropic
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.component import Component

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Output data classes
# ---------------------------------------------------------------------------

@dataclass
class ComponentHint:
    type: str                    # CPU / RAM / DISK / GPU / NIC / RAID / PSU
    model_hint: str | None       # Human-readable model description
    quantity: int
    sku: str | None              # Resolved SKU (null if not deterministic)
    attributes: dict = field(default_factory=dict)  # capacity_gb, speed_mhz …


@dataclass
class ParsedConfiguration:
    platform_hints: dict                          # {"form_factor": "2U", "socket_type": "LGA4677"}
    components: list[ComponentHint]
    ambiguities: list[str]
    confidence: float


@dataclass
class MatchedItem:
    hint: ComponentHint
    matched_component: Component | None
    similarity_score: float
    alternatives: list[Component] = field(default_factory=list)


@dataclass
class MatchResult:
    matched: list[MatchedItem]
    unmatched: list[ComponentHint]   # Could not resolve to any DB component


# ---------------------------------------------------------------------------
# NLConfigParser
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
你是服务器配置专家。将用户的非结构化描述解析为标准配置JSON。
规则：
- 输出严格 JSON，不含 markdown 代码块
- SKU 优先从已知型号推断，无法确定时 sku 填 null 并在 notes 说明
- 数量歧义时取保守值并在 ambiguities 列出
- component type 只能是以下之一: CPU, RAM, DISK, GPU, NIC, RAID, PSU

输出格式（严格遵守，不加任何其他字段或说明文字）：
{
  "platform_hints": {"form_factor": "2U", "socket_type": "LGA4677"},
  "components": [
    {
      "type": "CPU",
      "model_hint": "Intel Xeon w9-6414U",
      "quantity": 2,
      "sku": null,
      "attributes": {"cores": 32, "tdp_watts": 250}
    }
  ],
  "ambiguities": ["未指定内存速度，默认 4800MHz"],
  "confidence": 0.85
}
"""


class NLConfigParser:
    """
    Parse natural language server configuration descriptions into structured data.

    Usage:
        parser = NLConfigParser(api_key="sk-ant-...")
        result = await parser.parse("双路至强 4th Gen，256GB DDR5，4块3.84TB NVMe")
        match_result = await parser.match_skus(result, db_session)
    """

    def __init__(self, api_key: str, model: str = "claude-sonnet-4-20250514"):
        self.client = anthropic.AsyncAnthropic(api_key=api_key)
        self.model = model

    async def parse(
        self,
        description: str,
        available_skus: list[dict] | None = None,
    ) -> ParsedConfiguration:
        """
        Step 1: Call Claude to parse the natural language description.

        Args:
            description:    Free-form user input, e.g. "双路至强 4th Gen，256GB DDR5"
            available_skus: Optional list of known SKUs to help Claude resolve models.
                            Each dict: {"sku": str, "type": str, "model_name": str}

        Returns:
            ParsedConfiguration with component hints.
        """
        user_content = description
        if available_skus:
            sku_catalog = json.dumps(available_skus[:200], ensure_ascii=False)  # cap to avoid token overflow
            user_content = (
                f"已知 SKU 目录（供参考）：\n{sku_catalog}\n\n"
                f"用户描述：\n{description}"
            )

        logger.info("Calling Claude API for NL parse, model=%s", self.model)
        message = await self.client.messages.create(
            model=self.model,
            max_tokens=2048,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_content}],
        )

        raw = message.content[0].text.strip()
        logger.debug("Claude raw response: %s", raw)

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            logger.error("Claude returned invalid JSON: %s", raw)
            raise ValueError(f"LLM 返回非法 JSON: {exc}") from exc

        components = [
            ComponentHint(
                type=c.get("type", "OTHER"),
                model_hint=c.get("model_hint"),
                quantity=int(c.get("quantity", 1)),
                sku=c.get("sku"),
                attributes=c.get("attributes", {}),
            )
            for c in data.get("components", [])
        ]

        return ParsedConfiguration(
            platform_hints=data.get("platform_hints", {}),
            components=components,
            ambiguities=data.get("ambiguities", []),
            confidence=float(data.get("confidence", 0.5)),
        )

    async def match_skus(
        self,
        parsed: ParsedConfiguration,
        db: AsyncSession,
    ) -> MatchResult:
        """
        Step 2: For each component hint, try to resolve to a database Component.

        Strategy:
        1. If hint.sku is not None → exact SKU lookup.
        2. Otherwise → pg_trgm trigram similarity search on model_name.
        3. Return top match + up to 3 alternatives.
        """
        matched: list[MatchedItem] = []
        unmatched: list[ComponentHint] = []

        for hint in parsed.components:
            if hint.sku:
                # Exact SKU lookup
                result = await db.execute(
                    select(Component).where(
                        Component.sku == hint.sku,
                        Component.is_active.is_(True),
                    )
                )
                component = result.scalar_one_or_none()
                if component:
                    matched.append(MatchedItem(
                        hint=hint,
                        matched_component=component,
                        similarity_score=1.0,
                    ))
                    continue

            # Trigram fuzzy search (requires pg_trgm extension)
            if hint.model_hint:
                try:
                    fuzzy_sql = """
                        SELECT id, similarity(model_name, :query) AS sim
                        FROM components
                        WHERE is_active = true
                          AND component_type = :ctype
                          AND similarity(model_name, :query) > 0.1
                        ORDER BY sim DESC
                        LIMIT 4
                    """
                    from sqlalchemy import text
                    rows = await db.execute(
                        text(fuzzy_sql),
                        {"query": hint.model_hint, "ctype": hint.type},
                    )
                    rows = rows.fetchall()

                    if rows:
                        ids = [r[0] for r in rows]
                        sims = {r[0]: r[1] for r in rows}

                        comps_result = await db.execute(
                            select(Component).where(Component.id.in_(ids))
                        )
                        comps = {c.id: c for c in comps_result.scalars()}

                        best_id = ids[0]
                        best_comp = comps.get(best_id)
                        alternatives = [comps[i] for i in ids[1:] if i in comps]

                        matched.append(MatchedItem(
                            hint=hint,
                            matched_component=best_comp,
                            similarity_score=float(sims.get(best_id, 0)),
                            alternatives=alternatives,
                        ))
                        continue
                except Exception as exc:
                    logger.warning("Trigram search failed for %s: %s", hint.model_hint, exc)

            # Could not resolve
            unmatched.append(hint)

        return MatchResult(matched=matched, unmatched=unmatched)
