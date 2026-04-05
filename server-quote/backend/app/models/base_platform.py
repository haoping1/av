import uuid
import enum
from typing import TYPE_CHECKING
from sqlalchemy import String, Integer, Boolean, Enum as SAEnum, ForeignKey, Table, Column
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB

from .base_model import Base, TimestampMixin

if TYPE_CHECKING:
    from .component import Component


class FormFactor(str, enum.Enum):
    U1 = "1U"
    U2 = "2U"
    U4 = "4U"
    TOWER = "Tower"


class SocketType(str, enum.Enum):
    LGA4677 = "LGA4677"   # Intel Xeon Scalable 4th/5th Gen (Sapphire/Emerald Rapids)
    SP5 = "SP5"           # AMD EPYC Genoa/Bergamo
    SP6 = "SP6"           # AMD EPYC Turin
    LGA4189 = "LGA4189"   # Intel Xeon Scalable 3rd Gen (Ice Lake)


class OOBType(str, enum.Enum):
    IDRAC = "iDRAC"       # Dell
    ILO = "iLO"           # HPE
    IPMI = "IPMI"         # Generic
    BMC = "BMC"           # Supermicro / generic BMC


# M:M association table: platform <-> compatible CPUs
platform_compatible_cpus = Table(
    "platform_compatible_cpus",
    Base.metadata,
    Column("platform_id", UUID(as_uuid=True), ForeignKey("base_platforms.id", ondelete="CASCADE"), primary_key=True),
    Column("component_id", UUID(as_uuid=True), ForeignKey("components.id", ondelete="CASCADE"), primary_key=True),
)


class BasePlatform(Base, TimestampMixin):
    """
    Server chassis / platform (barebones) definition.
    Examples: Dell PowerEdge R760, HPE ProLiant DL380 Gen11
    """
    __tablename__ = "base_platforms"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)

    form_factor: Mapped[FormFactor] = mapped_column(
        SAEnum(FormFactor, name="form_factor_enum"), nullable=False
    )
    socket_type: Mapped[SocketType] = mapped_column(
        SAEnum(SocketType, name="socket_type_enum"), nullable=False
    )
    socket_count: Mapped[int] = mapped_column(Integer, nullable=False)         # 1 or 2

    # Memory topology parameters
    dimm_slots: Mapped[int] = mapped_column(Integer, nullable=False)           # Total DIMM slots, e.g. 32
    dimm_slots_per_channel: Mapped[int] = mapped_column(Integer, nullable=False)  # e.g. 2
    memory_channels_per_cpu: Mapped[int] = mapped_column(Integer, nullable=False) # e.g. 8 (SPR) / 12 (Genoa)
    max_memory_speed: Mapped[int] = mapped_column(Integer, nullable=False)     # MHz, e.g. 4800

    # Storage bay inventory as JSON
    # Example: {"2.5_SAS": 8, "E1.S": 0, "E3.S": 4, "3.5_SAS": 0, "NVMe_U2": 4}
    storage_bays: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    # PCIe slot topology
    # Example: [{"slot_id": "1", "gen": 5, "width": "x16", "bifurcation": "x8x8", "cpu_affinity": 0}]
    pcie_slots: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)

    psu_slots: Mapped[int] = mapped_column(Integer, nullable=False)            # 1 or 2
    psu_redundancy: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_tdp_watts: Mapped[int] = mapped_column(Integer, nullable=False)        # Chassis thermal ceiling

    oob_type: Mapped[OOBType] = mapped_column(
        SAEnum(OOBType, name="oob_type_enum"), nullable=False
    )

    # Whether the platform has native NVMe backplane support (no HBA needed)
    has_nvme_backplane: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Relationships
    compatible_cpus: Mapped[list["Component"]] = relationship(
        "Component",
        secondary=platform_compatible_cpus,
        back_populates="compatible_platforms",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<BasePlatform {self.name} ({self.form_factor}, {self.socket_type})>"
