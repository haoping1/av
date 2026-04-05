"""
Seed data — price rules for the demo tenant.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.inventory import PriceRule, ChannelType

DEMO_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


async def seed_price_rules(
    db: AsyncSession,
    sku_to_component_id: dict[str, uuid.UUID],
) -> None:
    now = datetime.now(timezone.utc)
    count = 0

    for sku, comp_id in sku_to_component_id.items():
        rule_id = uuid.UUID(f"44444444-0004-0004-0004-{abs(hash(sku)):012d}"[:36])

        stmt = pg_insert(PriceRule).values(
            id=rule_id,
            tenant_id=DEMO_TENANT_ID,
            component_id=comp_id,
            floor_margin_pct=Decimal("0.0800"),
            suggested_margin_pct=Decimal("0.1500"),
            channel_type=ChannelType.DIRECT,
            valid_from=now,
            valid_until=None,
            created_at=now,
            updated_at=now,
        )
        stmt = stmt.on_conflict_do_nothing(
            constraint="uq_price_rule_tenant_component_channel"
        )
        await db.execute(stmt)
        count += 1

    await db.commit()
    print(f"  ✓ Seeded {count} price rules for tenant {DEMO_TENANT_ID}")
