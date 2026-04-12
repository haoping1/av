"""
Master seed script. Idempotent — safe to run multiple times.

Usage:
    cd backend
    python -m app.seeds.seed
"""
from __future__ import annotations

import asyncio
import uuid

from app.core.database import AsyncSessionLocal
from app.seeds.platforms import seed_platforms, PLATFORM_R760, PLATFORM_DL380, PLATFORM_SM2124
from app.seeds.components import seed_components
from app.seeds.inventory import seed_inventory
from app.seeds.price_rules import seed_price_rules, DEMO_TENANT_ID


async def seed_users(db) -> None:
    """Create demo users for all three roles (seeded after Task D adds User model)."""
    # Imported lazily so the seed script works even before the users migration
    try:
        from app.models.user import User, UserRole
        from app.services.auth_service import get_password_hash
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from datetime import datetime, timezone
    except ImportError:
        print("  ⏭  Skipping user seed (auth module not yet available)")
        return

    now = datetime.now(timezone.utc)
    demo_users = [
        {"email": "admin@demo.com",   "password": "admin123",   "role": UserRole.ADMIN},
        {"email": "manager@demo.com", "password": "manager123", "role": UserRole.MANAGER},
        {"email": "sales@demo.com",   "password": "sales123",   "role": UserRole.SALES},
    ]

    count = 0
    for u in demo_users:
        uid = uuid.uuid5(uuid.NAMESPACE_DNS, u["email"])
        stmt = pg_insert(User).values(
            id=uid,
            email=u["email"],
            hashed_password=get_password_hash(u["password"]),
            role=u["role"],
            tenant_id=DEMO_TENANT_ID,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        stmt = stmt.on_conflict_do_nothing(index_elements=["email"])
        await db.execute(stmt)
        count += 1

    await db.commit()
    print(f"  ✓ Seeded {count} demo users")
    print("    admin@demo.com / admin123")
    print("    manager@demo.com / manager123")
    print("    sales@demo.com / sales123")


async def main() -> None:
    print("🌱 Starting seed data import...")
    print(f"   Demo tenant ID: {DEMO_TENANT_ID}")

    async with AsyncSessionLocal() as db:
        print("\n[1/5] Seeding platforms...")
        platform_ids = await seed_platforms(db)

        print("\n[2/5] Seeding components...")
        sku_to_id = await seed_components(db, platform_ids)

        print("\n[3/5] Seeding inventory...")
        await seed_inventory(db, sku_to_id)

        print("\n[4/5] Seeding price rules...")
        await seed_price_rules(db, sku_to_id)

        print("\n[5/5] Seeding users...")
        await seed_users(db)

    print("\n✅ Seed complete!")
    print("\nQuick demo flow:")
    print("  1. Login:  POST /api/v1/auth/login  (admin@demo.com / admin123)")
    print("  2. List platforms:  GET  /api/v1/platforms")
    print("  3. List CPUs:       GET  /api/v1/components?component_type=CPU")
    print("  4. Validate config: POST /api/v1/validate")
    print("  5. Create quote:    POST /api/v1/quotes")
    print("  6. Submit quote:    POST /api/v1/quotes/{id}/submit")
    print("  7. Export PDF:      GET  /api/v1/quotes/{id}/export/pdf")


if __name__ == "__main__":
    asyncio.run(main())
