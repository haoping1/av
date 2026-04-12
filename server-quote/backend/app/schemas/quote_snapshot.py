"""
QuoteSnapshotSchema — Pydantic v2 model for the immutable quote JSON payload.

This schema corresponds exactly to the JSON stored in QuoteSnapshot.configuration
and the Task 4 specification.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from pydantic import BaseModel, Field, model_validator, field_serializer


# ---------------------------------------------------------------------------
# Nested sub-schemas
# ---------------------------------------------------------------------------

class QuoteMeta(BaseModel):
    quote_no: str = Field(..., examples=["Q-202506-00001"])
    schema_version: str = Field(default="2.0")
    generated_at: datetime
    valid_until: datetime
    snapshot_hash: str = Field(
        ..., description="SHA-256 of the canonical JSON payload (computed server-side)"
    )
    currency: str = Field(default="CNY")
    tax_rate: Decimal = Field(default=Decimal("0.13"), ge=0, le=1)


class QuoteCustomer(BaseModel):
    name: str
    contact: str = ""
    project: str = ""


class QuotePlatform(BaseModel):
    id: str               # UUID as string
    name: str
    form_factor: str
    socket_type: str


class QuoteLineItem(BaseModel):
    seq: int = Field(..., ge=1)
    component_type: str
    sku: str
    model: str
    quantity: int = Field(..., ge=1)

    # Sensitive fields — set to None for non-admin roles before serialisation
    unit_cost: Optional[Decimal] = Field(
        default=None,
        description="Unit cost price. Visible to admin roles only.",
    )
    unit_price: Decimal
    line_total: Decimal
    margin_pct: Optional[Decimal] = Field(
        default=None,
        description="Line-level margin. Visible to admin/manager roles.",
    )
    interface_spec: dict[str, Any] = Field(default_factory=dict)


class PowerAuditSchema(BaseModel):
    total_tdp_watts: int
    required_with_overhead_watts: int
    psu_rated_watts: Optional[int] = None
    headroom_pct: Optional[float] = None


class MemoryTopologySchema(BaseModel):
    total_channels: int
    populated_slots: int
    max_bandwidth_gbps: float = 0.0
    efficiency_pct: float = 0.0
    total_capacity_gb: int = 0


class ValidationIssueSchema(BaseModel):
    severity: str   # ERROR / WARNING / INFO
    code: str
    message: str
    affected_components: list[str] = Field(default_factory=list)
    suggestion: Optional[str] = None


class ValidationReportSchema(BaseModel):
    is_valid: bool
    power_audit: PowerAuditSchema
    memory_topology: MemoryTopologySchema
    issues: list[ValidationIssueSchema] = Field(default_factory=list)


class FinancialsSchema(BaseModel):
    subtotal_cost: Optional[Decimal] = Field(
        default=None,
        description="Visible to admin roles only.",
    )
    subtotal_price: Decimal
    overall_margin_pct: Optional[Decimal] = Field(
        default=None,
        description="Visible to admin/manager roles.",
    )
    floor_margin_pct: Decimal
    discount_pct: Decimal = Decimal("0")
    tax_amount: Decimal
    grand_total: Decimal
    approval_required: bool = False
    approval_status: str = "N/A"   # N/A / PENDING / APPROVED / REJECTED


class AuditSchema(BaseModel):
    created_by: str     # user_id
    approved_by: Optional[str] = None
    change_log: list[dict[str, Any]] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Root schema
# ---------------------------------------------------------------------------

class QuoteSnapshotSchema(BaseModel):
    """
    Complete, immutable quote snapshot.
    snapshot_hash must be computed server-side before storage.
    """
    meta: QuoteMeta
    customer: QuoteCustomer
    platform: QuotePlatform
    line_items: list[QuoteLineItem]
    financials: FinancialsSchema
    validation_report: ValidationReportSchema
    audit: AuditSchema

    @model_validator(mode="after")
    def validate_hash(self) -> "QuoteSnapshotSchema":
        """
        Verify that snapshot_hash matches SHA-256 of the canonical payload
        (all fields except meta.snapshot_hash itself).
        """
        payload = self._canonical_payload()
        expected = hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode()
        ).hexdigest()
        if self.meta.snapshot_hash and self.meta.snapshot_hash != expected:
            raise ValueError(
                f"snapshot_hash 校验失败: expected {expected}, "
                f"got {self.meta.snapshot_hash}"
            )
        return self

    def _canonical_payload(self) -> dict:
        """Return dict without snapshot_hash for hashing purposes."""
        data = self.model_dump(mode="json")
        data["meta"].pop("snapshot_hash", None)
        return data

    @classmethod
    def compute_hash(cls, snapshot_data: dict) -> str:
        """Compute the hash for a snapshot dict (before setting meta.snapshot_hash)."""
        data = dict(snapshot_data)
        if "meta" in data:
            data["meta"] = {k: v for k, v in data["meta"].items() if k != "snapshot_hash"}
        return hashlib.sha256(
            json.dumps(data, sort_keys=True, default=str).encode()
        ).hexdigest()

    def redact_sensitive(self, user_role: str) -> "QuoteSnapshotSchema":
        """
        Return a copy with sensitive fields nulled for non-admin users.
        Admin / manager roles see cost and margin; sales reps do not.
        """
        if user_role in ("admin", "manager"):
            return self

        # Redact line-item costs
        redacted_items = []
        for item in self.line_items:
            redacted_items.append(item.model_copy(update={"unit_cost": None, "margin_pct": None}))

        redacted_fin = self.financials.model_copy(
            update={"subtotal_cost": None, "overall_margin_pct": None}
        )

        return self.model_copy(
            update={"line_items": redacted_items, "financials": redacted_fin}
        )
