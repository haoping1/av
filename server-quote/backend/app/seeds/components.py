"""
Seed data — components with realistic SKUs and interface_spec.
Returns {sku: component_id} mapping and wires CPU-platform compatibility.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.component import Component, ComponentType
from app.models.base_platform import platform_compatible_cpus

# Fixed UUIDs for idempotency
_BASE = "22222222-0002-0002-0002-{:012d}"

def _uid(n: int) -> uuid.UUID:
    return uuid.UUID(_BASE.format(n))


COMPONENTS = [
    # ---------------------------------------------------------------
    # CPUs — LGA4677 (Intel Xeon Scalable 4th/5th Gen, Sapphire/Emerald Rapids)
    # ---------------------------------------------------------------
    {
        "id": _uid(1),
        "sku": "INTEL-W9-6414U",
        "manufacturer": "Intel",
        "model_name": "Intel Xeon w9-6414U",
        "component_type": ComponentType.CPU,
        "tdp_watts": 250,
        "form_factor": "LGA4677",
        "interface_spec": {
            "socket": "LGA4677", "cores": 32, "threads": 64,
            "base_freq_ghz": 2.0, "boost_freq_ghz": 3.7,
            "tdp": 250, "pcie_gen": 5, "pcie_lanes": 80,
        },
    },
    {
        "id": _uid(2),
        "sku": "INTEL-W9-6530",
        "manufacturer": "Intel",
        "model_name": "Intel Xeon w9-6530",
        "component_type": ComponentType.CPU,
        "tdp_watts": 270,
        "form_factor": "LGA4677",
        "interface_spec": {
            "socket": "LGA4677", "cores": 32, "threads": 64,
            "base_freq_ghz": 2.1, "boost_freq_ghz": 3.9,
            "tdp": 270, "pcie_gen": 5, "pcie_lanes": 80,
        },
    },
    {
        "id": _uid(3),
        "sku": "INTEL-W5-6416H",
        "manufacturer": "Intel",
        "model_name": "Intel Xeon w5-6416H",
        "component_type": ComponentType.CPU,
        "tdp_watts": 195,
        "form_factor": "LGA4677",
        "interface_spec": {
            "socket": "LGA4677", "cores": 22, "threads": 44,
            "base_freq_ghz": 1.9, "boost_freq_ghz": 3.6,
            "tdp": 195, "pcie_gen": 5, "pcie_lanes": 64,
        },
    },
    # ---------------------------------------------------------------
    # CPUs — SP5 (AMD EPYC Genoa)
    # ---------------------------------------------------------------
    {
        "id": _uid(4),
        "sku": "AMD-EPYC-9654",
        "manufacturer": "AMD",
        "model_name": "AMD EPYC 9654",
        "component_type": ComponentType.CPU,
        "tdp_watts": 360,
        "form_factor": "SP5",
        "interface_spec": {
            "socket": "SP5", "cores": 96, "threads": 192,
            "base_freq_ghz": 2.4, "boost_freq_ghz": 3.7,
            "tdp": 360, "pcie_gen": 5, "pcie_lanes": 128,
        },
    },
    {
        "id": _uid(5),
        "sku": "AMD-EPYC-9554",
        "manufacturer": "AMD",
        "model_name": "AMD EPYC 9554",
        "component_type": ComponentType.CPU,
        "tdp_watts": 360,
        "form_factor": "SP5",
        "interface_spec": {
            "socket": "SP5", "cores": 64, "threads": 128,
            "base_freq_ghz": 3.1, "boost_freq_ghz": 3.75,
            "tdp": 360, "pcie_gen": 5, "pcie_lanes": 128,
        },
    },
    # ---------------------------------------------------------------
    # RAM — DDR5 RDIMMs
    # ---------------------------------------------------------------
    {
        "id": _uid(10),
        "sku": "MEM-64G-D5-4800-2R",
        "manufacturer": "Samsung",
        "model_name": "Samsung 64GB DDR5-4800 RDIMM 2Rx4",
        "component_type": ComponentType.RAM,
        "tdp_watts": 6,
        "form_factor": "RDIMM",
        "interface_spec": {
            "type": "DDR5", "speed_mhz": 4800, "capacity_gb": 64,
            "ecc": True, "rank": "2Rx4", "rdimm": True,
        },
    },
    {
        "id": _uid(11),
        "sku": "MEM-32G-D5-4800-1R",
        "manufacturer": "Samsung",
        "model_name": "Samsung 32GB DDR5-4800 RDIMM 1Rx4",
        "component_type": ComponentType.RAM,
        "tdp_watts": 4,
        "form_factor": "RDIMM",
        "interface_spec": {
            "type": "DDR5", "speed_mhz": 4800, "capacity_gb": 32,
            "ecc": True, "rank": "1Rx4", "rdimm": True,
        },
    },
    {
        "id": _uid(12),
        "sku": "MEM-128G-D5-4800-2R",
        "manufacturer": "Micron",
        "model_name": "Micron 128GB DDR5-4800 RDIMM 2Rx4",
        "component_type": ComponentType.RAM,
        "tdp_watts": 10,
        "form_factor": "RDIMM",
        "interface_spec": {
            "type": "DDR5", "speed_mhz": 4800, "capacity_gb": 128,
            "ecc": True, "rank": "2Rx4", "rdimm": True,
        },
    },
    # ---------------------------------------------------------------
    # Disks — NVMe
    # ---------------------------------------------------------------
    {
        "id": _uid(20),
        "sku": "DISK-NVME-3P84T-U2",
        "manufacturer": "Kioxia",
        "model_name": "Kioxia CM7 3.84TB NVMe PCIe 5.0 U.2",
        "component_type": ComponentType.DISK,
        "tdp_watts": 25,
        "form_factor": "U.2",
        "interface_spec": {
            "interface": "NVMe", "protocol": "PCIe5", "form_factor": "U.2",
            "capacity_tb": 3.84, "endurance_dwpd": 3,
        },
    },
    {
        "id": _uid(21),
        "sku": "DISK-NVME-7P68T-U2",
        "manufacturer": "Kioxia",
        "model_name": "Kioxia CM7 7.68TB NVMe PCIe 5.0 U.2",
        "component_type": ComponentType.DISK,
        "tdp_watts": 28,
        "form_factor": "U.2",
        "interface_spec": {
            "interface": "NVMe", "protocol": "PCIe5", "form_factor": "U.2",
            "capacity_tb": 7.68, "endurance_dwpd": 1,
        },
    },
    # Disks — SAS
    {
        "id": _uid(22),
        "sku": "DISK-SAS-4T-35",
        "manufacturer": "Seagate",
        "model_name": "Seagate Exos 7E10 4TB SAS 3.5\" 7200RPM",
        "component_type": ComponentType.DISK,
        "tdp_watts": 8,
        "form_factor": "3.5\"",
        "interface_spec": {
            "interface": "SAS", "protocol": "SAS3", "form_factor": "3.5\"",
            "capacity_tb": 4.0, "endurance_dwpd": 0.3,
        },
    },
    {
        "id": _uid(23),
        "sku": "DISK-SAS-2T-25",
        "manufacturer": "Seagate",
        "model_name": "Seagate Exos 10E2400 2TB SAS 2.5\" 10KRPM",
        "component_type": ComponentType.DISK,
        "tdp_watts": 7,
        "form_factor": "2.5\"",
        "interface_spec": {
            "interface": "SAS", "protocol": "SAS3", "form_factor": "2.5\"",
            "capacity_tb": 2.0, "endurance_dwpd": 0.5,
        },
    },
    # ---------------------------------------------------------------
    # GPUs
    # ---------------------------------------------------------------
    {
        "id": _uid(30),
        "sku": "GPU-H100-SXM5-80G",
        "manufacturer": "NVIDIA",
        "model_name": "NVIDIA H100 SXM5 80GB HBM3",
        "component_type": ComponentType.GPU,
        "tdp_watts": 700,
        "form_factor": "SXM5",
        "interface_spec": {
            "pcie_gen": 5, "width": "x16", "vram_gb": 80,
            "tdp": 700, "nvlink": True,
        },
    },
    {
        "id": _uid(31),
        "sku": "GPU-A100-PCIE-80G",
        "manufacturer": "NVIDIA",
        "model_name": "NVIDIA A100 PCIe 80GB",
        "component_type": ComponentType.GPU,
        "tdp_watts": 400,
        "form_factor": "PCIe",
        "interface_spec": {
            "pcie_gen": 4, "width": "x16", "vram_gb": 80,
            "tdp": 400, "nvlink": False,
        },
    },
    # ---------------------------------------------------------------
    # NICs
    # ---------------------------------------------------------------
    {
        "id": _uid(40),
        "sku": "NIC-MCX755106AS-HEAT",
        "manufacturer": "NVIDIA/Mellanox",
        "model_name": "Mellanox ConnectX-7 2×100GbE QSFP112",
        "component_type": ComponentType.NIC,
        "tdp_watts": 75,
        "form_factor": "PCIe",
        "interface_spec": {
            "pcie_gen": 5, "width": "x16", "ports": 2,
            "speed_gbps": 100, "protocol": "Ethernet",
        },
    },
    {
        "id": _uid(41),
        "sku": "NIC-MCX623106AN-CDAT",
        "manufacturer": "NVIDIA/Mellanox",
        "model_name": "Mellanox ConnectX-6 2×25GbE SFP28",
        "component_type": ComponentType.NIC,
        "tdp_watts": 35,
        "form_factor": "PCIe",
        "interface_spec": {
            "pcie_gen": 4, "width": "x16", "ports": 2,
            "speed_gbps": 25, "protocol": "Ethernet",
        },
    },
    # ---------------------------------------------------------------
    # RAID / HBA
    # ---------------------------------------------------------------
    {
        "id": _uid(50),
        "sku": "RAID-MR-9560-8I",
        "manufacturer": "Broadcom",
        "model_name": "Broadcom MegaRAID 9560-8i SAS3 8-Port 8GB Cache",
        "component_type": ComponentType.RAID,
        "tdp_watts": 25,
        "form_factor": "PCIe",
        "interface_spec": {
            "pcie_gen": 4, "width": "x8", "cache_gb": 8,
            "supported_interfaces": ["SAS3", "SATA"],
            "has_cachevault": False,
        },
    },
    {
        "id": _uid(51),
        "sku": "HBA-LSI-9500-16I",
        "manufacturer": "Broadcom",
        "model_name": "Broadcom/LSI 9500-16i HBA SAS3 16-Port",
        "component_type": ComponentType.RAID,
        "tdp_watts": 18,
        "form_factor": "PCIe",
        "interface_spec": {
            "pcie_gen": 4, "width": "x8", "cache_gb": 0,
            "supported_interfaces": ["SAS3", "SATA"],
            "has_cachevault": False,
        },
    },
    # ---------------------------------------------------------------
    # PSUs
    # ---------------------------------------------------------------
    {
        "id": _uid(60),
        "sku": "PSU-1600W-CRPS-PLAT",
        "manufacturer": "Delta",
        "model_name": "Delta 1600W 80PLUS Platinum CRPS",
        "component_type": ComponentType.PSU,
        "tdp_watts": 0,
        "form_factor": "CRPS",
        "interface_spec": {
            "rated_watts": 1600, "efficiency": "80PLUS Platinum", "form_factor": "CRPS",
        },
    },
    {
        "id": _uid(61),
        "sku": "PSU-2000W-CRPS-TITAN",
        "manufacturer": "Delta",
        "model_name": "Delta 2000W 80PLUS Titanium CRPS",
        "component_type": ComponentType.PSU,
        "tdp_watts": 0,
        "form_factor": "CRPS",
        "interface_spec": {
            "rated_watts": 2000, "efficiency": "80PLUS Titanium", "form_factor": "CRPS",
        },
    },
]

# CPU SKUs compatible with each platform (by platform name)
CPU_PLATFORM_COMPAT = {
    "Dell PowerEdge R760":        ["INTEL-W9-6414U", "INTEL-W9-6530", "INTEL-W5-6416H"],
    "HPE ProLiant DL380 Gen11":   ["INTEL-W9-6414U", "INTEL-W9-6530", "INTEL-W5-6416H"],
    "Supermicro AS-2124BT-HTR":   ["AMD-EPYC-9654", "AMD-EPYC-9554"],
}


async def seed_components(
    db: AsyncSession,
    platform_ids: dict[str, uuid.UUID],
) -> dict[str, uuid.UUID]:
    """Seed components and wire platform-CPU compatibility. Returns {sku: id}."""
    now = datetime.now(timezone.utc)
    sku_to_id: dict[str, uuid.UUID] = {}

    for comp in COMPONENTS:
        data = dict(comp)
        data["component_type"] = data["component_type"].value
        data["created_at"] = now
        data["updated_at"] = now
        data.setdefault("is_active", True)

        stmt = pg_insert(Component).values(**data)
        stmt = stmt.on_conflict_do_nothing(index_elements=["id"])
        await db.execute(stmt)
        sku_to_id[comp["sku"]] = comp["id"]

    await db.commit()

    # Wire CPU ↔ platform compatibility
    for platform_name, cpu_skus in CPU_PLATFORM_COMPAT.items():
        plat_id = platform_ids.get(platform_name)
        if not plat_id:
            continue
        for sku in cpu_skus:
            cpu_id = sku_to_id.get(sku)
            if not cpu_id:
                continue
            stmt = pg_insert(platform_compatible_cpus).values(
                platform_id=plat_id, component_id=cpu_id
            ).on_conflict_do_nothing()
            await db.execute(stmt)

    await db.commit()
    print(f"  ✓ Seeded {len(COMPONENTS)} components + CPU-platform compatibility")
    return sku_to_id
