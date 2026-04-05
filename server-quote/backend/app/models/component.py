import uuid
import enum
from typing import TYPE_CHECKING
from sqlalchemy import String, Integer, Boolean, Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy import Index

from .base_model import Base, TimestampMixin
from .base_platform import platform_compatible_cpus

if TYPE_CHECKING:
    from .base_platform import BasePlatform
    from .inventory import Inventory


class ComponentType(str, enum.Enum):
    CPU = "CPU"
    RAM = "RAM"
    DISK = "DISK"
    GPU = "GPU"
    NIC = "NIC"
    RAID = "RAID"
    PSU = "PSU"
    OTHER = "OTHER"


class Component(Base, TimestampMixin):
    """
    Single-table inheritance for all component types.

    interface_spec per component_type:

    CPU:
      {"socket": "LGA4677", "cores": 32, "base_freq_ghz": 2.0, "boost_freq_ghz": 3.5,
       "tdp": 250, "pcie_gen": 5, "pcie_lanes": 80}

    RAM:
      {"type": "DDR5", "speed_mhz": 4800, "capacity_gb": 64, "ecc": true,
       "rank": "2Rx4", "rdimm": true}

    DISK:
      {"interface": "NVMe", "protocol": "PCIe5", "form_factor": "U.2",
       "capacity_tb": 3.84, "endurance_dwpd": 3}

    GPU:
      {"pcie_gen": 5, "width": "x16", "vram_gb": 80, "tdp": 700, "nvlink": true}

    NIC:
      {"pcie_gen": 4, "width": "x16", "ports": 2, "speed_gbps": 100, "protocol": "Ethernet"}

    RAID:
      {"pcie_gen": 4, "width": "x8", "cache_gb": 4,
       "supported_interfaces": ["SAS3", "SATA"], "has_cachevault": false}

    PSU:
      {"rated_watts": 1600, "efficiency": "80PLUS Platinum", "form_factor": "CRPS"}
    """
    __tablename__ = "components"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Discriminator column for STI
    component_type: Mapped[ComponentType] = mapped_column(
        SAEnum(ComponentType, name="component_type_enum"),
        nullable=False,
        index=True,
    )

    sku: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    manufacturer: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(256), nullable=False)

    # Type-specific interface parameters (structure documented per ComponentType above)
    interface_spec: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    tdp_watts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    form_factor: Mapped[str] = mapped_column(String(32), nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    # Relationships
    compatible_platforms: Mapped[list["BasePlatform"]] = relationship(
        "BasePlatform",
        secondary=platform_compatible_cpus,
        back_populates="compatible_cpus",
        lazy="selectin",
    )
    inventory: Mapped["Inventory"] = relationship(
        "Inventory",
        back_populates="component",
        uselist=False,
        lazy="selectin",
    )

    __table_args__ = (
        Index("ix_component_type_active", "component_type", "is_active"),
    )

    __mapper_args__ = {
        "polymorphic_on": "component_type",
        "polymorphic_identity": "OTHER",
    }

    def __repr__(self) -> str:
        return f"<Component {self.component_type} {self.sku} {self.model_name}>"


class CPUComponent(Component):
    __mapper_args__ = {"polymorphic_identity": ComponentType.CPU}


class RAMComponent(Component):
    __mapper_args__ = {"polymorphic_identity": ComponentType.RAM}


class DiskComponent(Component):
    __mapper_args__ = {"polymorphic_identity": ComponentType.DISK}


class GPUComponent(Component):
    __mapper_args__ = {"polymorphic_identity": ComponentType.GPU}


class NICComponent(Component):
    __mapper_args__ = {"polymorphic_identity": ComponentType.NIC}


class RAIDComponent(Component):
    __mapper_args__ = {"polymorphic_identity": ComponentType.RAID}


class PSUComponent(Component):
    __mapper_args__ = {"polymorphic_identity": ComponentType.PSU}
