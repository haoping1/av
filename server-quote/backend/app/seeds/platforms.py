"""
Seed data — platform definitions.
3 real server platforms with accurate specs.
"""
from __future__ import annotations

import uuid
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base_platform import BasePlatform, FormFactor, SocketType, OOBType

# Fixed UUIDs for idempotency
PLATFORM_R760    = uuid.UUID("11111111-0001-0001-0001-000000000001")
PLATFORM_DL380   = uuid.UUID("11111111-0001-0001-0001-000000000002")
PLATFORM_SM2124  = uuid.UUID("11111111-0001-0001-0001-000000000003")

PLATFORMS = [
    {
        "id": PLATFORM_R760,
        "name": "Dell PowerEdge R760",
        "form_factor": FormFactor.U2,
        "socket_type": SocketType.LGA4677,
        "socket_count": 2,
        "dimm_slots": 32,
        "dimm_slots_per_channel": 2,
        "memory_channels_per_cpu": 8,
        "max_memory_speed": 4800,
        "storage_bays": {"2.5_SAS": 8, "E3.S": 4, "E1.S": 0, "NVMe_U2": 4},
        "pcie_slots": [
            {"slot_id": "1", "gen": 5, "width": "x16", "bifurcation": None, "cpu_affinity": 0},
            {"slot_id": "2", "gen": 5, "width": "x16", "bifurcation": "x8x8", "cpu_affinity": 0},
            {"slot_id": "3", "gen": 5, "width": "x16", "bifurcation": None, "cpu_affinity": 1},
            {"slot_id": "4", "gen": 4, "width": "x16", "bifurcation": None, "cpu_affinity": 1},
            {"slot_id": "5", "gen": 4, "width": "x8",  "bifurcation": None, "cpu_affinity": 1},
            {"slot_id": "6", "gen": 3, "width": "x8",  "bifurcation": None, "cpu_affinity": 0},
        ],
        "psu_slots": 2,
        "psu_redundancy": True,
        "max_tdp_watts": 3000,
        "oob_type": OOBType.IDRAC,
        "has_nvme_backplane": True,
        "is_active": True,
    },
    {
        "id": PLATFORM_DL380,
        "name": "HPE ProLiant DL380 Gen11",
        "form_factor": FormFactor.U2,
        "socket_type": SocketType.LGA4677,
        "socket_count": 2,
        "dimm_slots": 32,
        "dimm_slots_per_channel": 2,
        "memory_channels_per_cpu": 8,
        "max_memory_speed": 4800,
        "storage_bays": {"2.5_SAS": 8, "E3.S": 2, "NVMe_U2": 2},
        "pcie_slots": [
            {"slot_id": "1", "gen": 5, "width": "x16", "bifurcation": None, "cpu_affinity": 0},
            {"slot_id": "2", "gen": 5, "width": "x16", "bifurcation": "x8x8", "cpu_affinity": 0},
            {"slot_id": "3", "gen": 4, "width": "x16", "bifurcation": None, "cpu_affinity": 1},
            {"slot_id": "4", "gen": 4, "width": "x16", "bifurcation": None, "cpu_affinity": 1},
            {"slot_id": "5", "gen": 3, "width": "x8",  "bifurcation": None, "cpu_affinity": 0},
        ],
        "psu_slots": 2,
        "psu_redundancy": True,
        "max_tdp_watts": 2800,
        "oob_type": OOBType.ILO,
        "has_nvme_backplane": True,
        "is_active": True,
    },
    {
        "id": PLATFORM_SM2124,
        "name": "Supermicro AS-2124BT-HTR",
        "form_factor": FormFactor.U2,
        "socket_type": SocketType.SP5,
        "socket_count": 2,
        "dimm_slots": 24,
        "dimm_slots_per_channel": 1,
        "memory_channels_per_cpu": 12,
        "max_memory_speed": 4800,
        "storage_bays": {"2.5_SAS": 24, "NVMe_U2": 0},
        "pcie_slots": [
            {"slot_id": "1", "gen": 5, "width": "x16", "bifurcation": None, "cpu_affinity": 0},
            {"slot_id": "2", "gen": 5, "width": "x16", "bifurcation": None, "cpu_affinity": 0},
            {"slot_id": "3", "gen": 5, "width": "x16", "bifurcation": None, "cpu_affinity": 1},
            {"slot_id": "4", "gen": 4, "width": "x16", "bifurcation": None, "cpu_affinity": 1},
        ],
        "psu_slots": 2,
        "psu_redundancy": True,
        "max_tdp_watts": 4000,
        "oob_type": OOBType.IPMI,
        "has_nvme_backplane": False,
        "is_active": True,
    },
]


async def seed_platforms(db: AsyncSession) -> None:
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)

    for p in PLATFORMS:
        data = dict(p)
        data["form_factor"] = data["form_factor"].value
        data["socket_type"] = data["socket_type"].value
        data["oob_type"] = data["oob_type"].value
        data["created_at"] = now
        data["updated_at"] = now

        stmt = pg_insert(BasePlatform).values(**data)
        stmt = stmt.on_conflict_do_nothing(index_elements=["id"])
        await db.execute(stmt)

    await db.commit()
    print(f"  ✓ Seeded {len(PLATFORMS)} platforms")
