"""
Common Pydantic v2 schemas for request/response.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Platform schemas
# ---------------------------------------------------------------------------

class BasePlatformOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    name: str
    form_factor: str
    socket_type: str
    socket_count: int
    dimm_slots: int
    dimm_slots_per_channel: int
    memory_channels_per_cpu: int
    max_memory_speed: int
    storage_bays: dict
    pcie_slots: list
    psu_slots: int
    psu_redundancy: bool
    max_tdp_watts: int
    oob_type: str
    has_nvme_backplane: bool
    is_active: bool


class BasePlatformCreate(BaseModel):
    name: str
    form_factor: str
    socket_type: str
    socket_count: int = Field(..., ge=1, le=2)
    dimm_slots: int = Field(..., ge=1)
    dimm_slots_per_channel: int = Field(..., ge=1)
    memory_channels_per_cpu: int = Field(..., ge=1)
    max_memory_speed: int = Field(..., ge=1600)
    storage_bays: dict = Field(default_factory=dict)
    pcie_slots: list = Field(default_factory=list)
    psu_slots: int = Field(..., ge=1, le=4)
    psu_redundancy: bool = False
    max_tdp_watts: int = Field(..., ge=100)
    oob_type: str
    has_nvme_backplane: bool = False


# ---------------------------------------------------------------------------
# Component schemas
# ---------------------------------------------------------------------------

class ComponentOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    sku: str
    manufacturer: str
    model_name: str
    component_type: str
    interface_spec: dict
    tdp_watts: int
    form_factor: Optional[str]
    is_active: bool


class ComponentCreate(BaseModel):
    sku: str
    manufacturer: str
    model_name: str
    component_type: str
    interface_spec: dict = Field(default_factory=dict)
    tdp_watts: int = 0
    form_factor: Optional[str] = None


# ---------------------------------------------------------------------------
# Quote schemas
# ---------------------------------------------------------------------------

class QuoteLineItemIn(BaseModel):
    component_id: uuid.UUID
    quantity: int = Field(..., ge=1)
    unit_price: Decimal = Field(..., gt=0)
    line_discount_pct: Decimal = Field(default=Decimal("0"), ge=0, lt=1)


class QuoteCreate(BaseModel):
    customer_name: str
    customer_contact: Optional[str] = None
    customer_project: Optional[str] = None
    platform_id: uuid.UUID
    line_items: list[QuoteLineItemIn]
    currency: str = "CNY"
    tax_rate: Decimal = Field(default=Decimal("0.13"), ge=0, le=1)
    overall_discount_pct: Decimal = Field(default=Decimal("0"), ge=0, lt=1)
    valid_days: int = Field(default=30, ge=1)


class QuoteOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    quote_no: str
    customer_name: str
    customer_contact: Optional[str]
    customer_project: Optional[str]
    platform_id: uuid.UUID
    status: str
    created_at: datetime
    updated_at: datetime


class QuoteListItem(BaseModel):
    id: uuid.UUID
    quote_no: str
    customer_name: str
    customer_project: Optional[str]
    status: str
    grand_total: Optional[Decimal] = None
    valid_until: Optional[datetime] = None
    approval_required: Optional[bool] = None
    pdf_locked: Optional[bool] = None
    created_at: datetime


class QuoteListOut(BaseModel):
    items: list[QuoteListItem]
    total: int
    page: int
    page_size: int
    pages: int


class QuoteDetailOut(QuoteOut):
    line_item_count: int = 0
    grand_total: Optional[Decimal] = None
    valid_until: Optional[datetime] = None
    approval_required: Optional[bool] = None
    pdf_locked: Optional[bool] = None


class UserCreate(BaseModel):
    email: str
    password: str
    role: str = "sales"
    tenant_id: uuid.UUID


class UserOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    email: str
    role: str
    tenant_id: uuid.UUID
    is_active: bool


# ---------------------------------------------------------------------------
# Validation request/response
# ---------------------------------------------------------------------------

class ValidateRequest(BaseModel):
    platform_id: uuid.UUID
    components: list[dict[str, Any]]  # [{component_id: uuid, quantity: int}]


class ValidateResponse(BaseModel):
    is_valid: bool
    issues: list[dict]
    power_audit: dict
    memory_topology: dict


# ---------------------------------------------------------------------------
# NL Parse
# ---------------------------------------------------------------------------

class ParseNLRequest(BaseModel):
    description: str = Field(..., min_length=5, max_length=2000)


class ParseNLResponse(BaseModel):
    platform_hints: dict
    components: list[dict]
    ambiguities: list[str]
    confidence: float
    matched: list[dict]
    unmatched: list[dict]


# ---------------------------------------------------------------------------
# Excel import
# ---------------------------------------------------------------------------

class ImportResultOut(BaseModel):
    total: int
    success: int
    failed: int
    warnings: list[str]
    preview_rows: list[dict]
    audit_log: list[dict]
    dry_run: bool
