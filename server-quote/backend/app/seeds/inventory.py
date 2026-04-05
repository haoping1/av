"""
Seed data — inventory (cost prices, stock levels).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.inventory import Inventory

# {sku: (cost_price_cny, stock_qty, lead_time_days, supplier_code)}
INVENTORY_DATA: dict[str, tuple[str, int, int, str]] = {
    "INTEL-W9-6414U":      ("28000.0000", 10, 7,  "INT-CN-001"),
    "INTEL-W9-6530":       ("35000.0000", 8,  7,  "INT-CN-001"),
    "INTEL-W5-6416H":      ("18000.0000", 15, 5,  "INT-CN-001"),
    "AMD-EPYC-9654":       ("65000.0000", 6,  10, "AMD-CN-002"),
    "AMD-EPYC-9554":       ("48000.0000", 8,  10, "AMD-CN-002"),

    "MEM-64G-D5-4800-2R":  ("2200.0000",  200, 3, "SAM-CN-003"),
    "MEM-32G-D5-4800-1R":  ("1200.0000",  300, 3, "SAM-CN-003"),
    "MEM-128G-D5-4800-2R": ("4800.0000",  100, 5, "MIC-CN-004"),

    "DISK-NVME-3P84T-U2":  ("9500.0000",  50, 5,  "KIO-CN-005"),
    "DISK-NVME-7P68T-U2":  ("18000.0000", 30, 7,  "KIO-CN-005"),
    "DISK-SAS-4T-35":      ("3200.0000",  80, 3,  "SEA-CN-006"),
    "DISK-SAS-2T-25":      ("2000.0000",  100, 3, "SEA-CN-006"),

    "GPU-H100-SXM5-80G":   ("220000.0000", 4, 30, "NV-CN-007"),
    "GPU-A100-PCIE-80G":   ("120000.0000", 8, 21, "NV-CN-007"),

    "NIC-MCX755106AS-HEAT":("8500.0000",  30, 7,  "MEL-CN-008"),
    "NIC-MCX623106AN-CDAT":("3200.0000",  50, 5,  "MEL-CN-008"),

    "RAID-MR-9560-8I":     ("4500.0000",  20, 5,  "BRC-CN-009"),
    "HBA-LSI-9500-16I":    ("2800.0000",  25, 5,  "BRC-CN-009"),

    "PSU-1600W-CRPS-PLAT": ("3800.0000",  40, 3,  "DEL-CN-010"),
    "PSU-2000W-CRPS-TITAN":("5500.0000",  20, 5,  "DEL-CN-010"),
}


async def seed_inventory(
    db: AsyncSession,
    sku_to_component_id: dict[str, uuid.UUID],
) -> None:
    now = datetime.now(timezone.utc)
    count = 0

    for sku, (cost, stock, lead, supplier) in INVENTORY_DATA.items():
        comp_id = sku_to_component_id.get(sku)
        if not comp_id:
            continue

        inv_id = uuid.UUID(f"33333333-0003-0003-0003-{abs(hash(sku)):012d}"[:36])

        stmt = pg_insert(Inventory).values(
            id=inv_id,
            component_id=comp_id,
            cost_price=Decimal(cost),
            stock_qty=stock,
            reserved_qty=0,
            lead_time_days=lead,
            supplier_code=supplier,
            last_cost_updated_at=now,
            created_at=now,
            updated_at=now,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["component_id"],
            set_={
                "cost_price": stmt.excluded.cost_price,
                "stock_qty": stmt.excluded.stock_qty,
                "lead_time_days": stmt.excluded.lead_time_days,
                "supplier_code": stmt.excluded.supplier_code,
                "last_cost_updated_at": stmt.excluded.last_cost_updated_at,
                "updated_at": stmt.excluded.updated_at,
            },
        )
        await db.execute(stmt)
        count += 1

    await db.commit()
    print(f"  ✓ Seeded {count} inventory records")
