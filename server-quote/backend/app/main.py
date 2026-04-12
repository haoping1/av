"""
FastAPI application entry point.
"""
from __future__ import annotations

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.deps import require_role
from app.models.user import UserRole
from app.api.v1 import platforms, components, validate, quotes, parse_nl, import_excel, export, auth

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="服务器整机选型报价系统 API",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers under /api/v1
PREFIX = "/api/v1"
app.include_router(platforms.router, prefix=PREFIX)
app.include_router(components.router, prefix=PREFIX)
app.include_router(validate.router, prefix=PREFIX)
app.include_router(quotes.router, prefix=PREFIX)
app.include_router(parse_nl.router, prefix=PREFIX)
app.include_router(import_excel.router, prefix=PREFIX)
# Export must be registered after quotes router (same /quotes prefix, different paths)
app.include_router(export.router, prefix=PREFIX)
app.include_router(auth.router, prefix=PREFIX)


@app.get("/health")
async def health():
    return {"status": "ok", "service": settings.app_name}


@app.post("/api/v1/admin/seed", tags=["admin"])
async def run_seed(_=Depends(require_role(UserRole.ADMIN))):
    """
    Populate demo data (platforms, components, inventory, price rules, users).
    Idempotent — safe to call multiple times. Admin-only.
    Only available when DEBUG=true.
    """
    if not settings.debug:
        raise HTTPException(status_code=403, detail="Seed endpoint only available in DEBUG mode")

    from app.core.database import AsyncSessionLocal
    from app.seeds.platforms import seed_platforms
    from app.seeds.components import seed_components
    from app.seeds.inventory import seed_inventory
    from app.seeds.price_rules import seed_price_rules
    from app.seeds.seed import seed_users

    async with AsyncSessionLocal() as db:
        platform_ids = await seed_platforms(db)
        sku_to_id = await seed_components(db, platform_ids)
        await seed_inventory(db, sku_to_id)
        await seed_price_rules(db, sku_to_id)
        await seed_users(db)

    return {"status": "ok", "message": "Seed data applied successfully"}
