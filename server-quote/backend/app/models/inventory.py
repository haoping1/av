import uuid
import enum
from datetime import datetime
from decimal import Decimal
from typing import Optional, TYPE_CHECKING
from sqlalchemy import (
    String, Integer, Boolean, Numeric, DateTime, ForeignKey,
    Enum as SAEnum, UniqueConstraint, Index, Text
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID

from .base_model import Base, TimestampMixin, utcnow

if TYPE_CHECKING:
    from .component import Component


class ChannelType(str, enum.Enum):
    DIRECT = "DIRECT"
    RESELLER = "RESELLER"
    DISTRIBUTOR = "DISTRIBUTOR"


class Inventory(Base, TimestampMixin):
    """
    Stock and cost information for a component (1:1 with Component).
    cost_price is sensitive and should only be exposed to admin roles.
    """
    __tablename__ = "inventories"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("components.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    # Sensitive field – expose only to admin roles at the API layer
    cost_price: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)

    stock_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reserved_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Self-referential FK: substitute / equivalent component (chain-resolvable)
    equivalent_component_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("components.id", ondelete="SET NULL"),
        nullable=True,
    )

    last_cost_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    supplier_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Relationships
    component: Mapped["Component"] = relationship(
        "Component",
        back_populates="inventory",
        foreign_keys=[component_id],
    )
    equivalent_component: Mapped[Optional["Component"]] = relationship(
        "Component",
        foreign_keys=[equivalent_component_id],
    )

    @property
    def available_qty(self) -> int:
        return max(0, self.stock_qty - self.reserved_qty)

    def __repr__(self) -> str:
        return f"<Inventory component={self.component_id} stock={self.stock_qty}>"


class PriceRule(Base, TimestampMixin):
    """
    Multi-tenant pricing rules.
    Each rule defines floor and suggested margins for a tenant+component+channel combination.
    """
    __tablename__ = "price_rules"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("components.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Minimum acceptable margin – quoting below this triggers approval_required
    floor_margin_pct: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    suggested_margin_pct: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)

    channel_type: Mapped[ChannelType] = mapped_column(
        SAEnum(ChannelType, name="channel_type_enum"), nullable=False
    )
    valid_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    valid_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    component: Mapped["Component"] = relationship("Component", lazy="selectin")

    __table_args__ = (
        UniqueConstraint("tenant_id", "component_id", "channel_type", "valid_from",
                         name="uq_price_rule_tenant_component_channel"),
        Index("ix_price_rule_tenant_active", "tenant_id", "valid_until"),
    )

    def __repr__(self) -> str:
        return (
            f"<PriceRule tenant={self.tenant_id} component={self.component_id} "
            f"channel={self.channel_type} floor={self.floor_margin_pct}>"
        )
