import uuid
import enum
import hashlib
import json
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from typing import Optional, TYPE_CHECKING
from sqlalchemy import (
    String, Integer, Boolean, Numeric, DateTime, ForeignKey,
    Enum as SAEnum, Text, UniqueConstraint, Index, event
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB

from .base_model import Base, TimestampMixin, utcnow

if TYPE_CHECKING:
    from .base_platform import BasePlatform
    from .component import Component


class QuoteStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    EXPIRED = "EXPIRED"
    ORDERED = "ORDERED"


class Quote(Base, TimestampMixin):
    """
    Quote header. Contains mutable metadata + reference to the immutable snapshot.
    """
    __tablename__ = "quotes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Generated format: Q-YYYYMM-XXXXX (e.g. Q-202506-00001)
    quote_no: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    customer_name: Mapped[str] = mapped_column(String(256), nullable=False)
    customer_contact: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    customer_project: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    platform_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("base_platforms.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[QuoteStatus] = mapped_column(
        SAEnum(QuoteStatus, name="quote_status_enum"),
        nullable=False,
        default=QuoteStatus.DRAFT,
    )

    # Relationships
    platform: Mapped["BasePlatform"] = relationship("BasePlatform", lazy="selectin")
    line_items: Mapped[list["QuoteLineItem"]] = relationship(
        "QuoteLineItem", back_populates="quote", cascade="all, delete-orphan", lazy="selectin"
    )
    snapshots: Mapped[list["QuoteSnapshot"]] = relationship(
        "QuoteSnapshot", back_populates="quote", cascade="all, delete-orphan",
        order_by="QuoteSnapshot.created_at", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_quote_tenant_status", "tenant_id", "status"),
    )

    def generate_quote_no(self, sequence: int) -> str:
        from datetime import timezone
        now = datetime.now(timezone.utc)
        return f"Q-{now.strftime('%Y%m')}-{sequence:05d}"

    def __repr__(self) -> str:
        return f"<Quote {self.quote_no} status={self.status}>"


class QuoteLineItem(Base):
    """
    Mutable line items on an active quote (draft stage).
    On approval, a QuoteSnapshot is created from these.
    """
    __tablename__ = "quote_line_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    quote_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("quotes.id", ondelete="CASCADE"),
        nullable=False,
    )
    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("components.id", ondelete="RESTRICT"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    # Line-level discount on top of unit_price (0.0 = no discount)
    line_discount_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), nullable=False, default=Decimal("0")
    )

    # Relationships
    quote: Mapped["Quote"] = relationship("Quote", back_populates="line_items")
    component: Mapped["Component"] = relationship("Component", lazy="selectin")

    __table_args__ = (
        UniqueConstraint("quote_id", "seq", name="uq_quote_line_seq"),
        Index("ix_quote_line_quote", "quote_id"),
    )


class QuoteSnapshot(Base, TimestampMixin):
    """
    Immutable, tamper-evident snapshot of a quote at a point in time.
    snapshot_hash = SHA256 of the serialised configuration JSON.
    """
    __tablename__ = "quote_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    quote_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("quotes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Tamper-detection: SHA256 of JSON-serialised configuration field
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    # Full denormalised quote payload (see Task 4 schema)
    configuration: Mapped[dict] = mapped_column(JSONB, nullable=False)

    total_cost: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    total_price: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    margin_pct: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False, default=Decimal("0.13"))
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="CNY")
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    approval_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # True when margin falls below floor – prevents PDF export
    pdf_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    quote: Mapped["Quote"] = relationship("Quote", back_populates="snapshots")

    @staticmethod
    def canonicalize_configuration(configuration: dict) -> dict:
        """
        Return a canonical hash payload by excluding meta.snapshot_hash.
        """
        payload = deepcopy(configuration)
        meta = payload.get("meta")
        if isinstance(meta, dict):
            meta.pop("snapshot_hash", None)
        return payload

    @staticmethod
    def compute_hash(configuration: dict) -> str:
        canonical = QuoteSnapshot.canonicalize_configuration(configuration)
        payload = json.dumps(canonical, sort_keys=True, default=str)
        return hashlib.sha256(payload.encode()).hexdigest()

    def verify_hash(self) -> bool:
        return self.snapshot_hash == self.compute_hash(self.configuration)

    def __repr__(self) -> str:
        return (
            f"<QuoteSnapshot quote={self.quote_id} "
            f"margin={self.margin_pct} locked={self.pdf_locked}>"
        )
