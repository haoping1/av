"""
Multi-tenant pricing engine.

Rules:
- Each line item has a cost_price from Inventory and a PriceRule for the tenant+channel.
- Sales reps can adjust margin within [floor_margin, 1.0].
- If margin < floor_margin → approval_required = True, pdf_locked = True.
- Admins see cost price; sales reps only see margin range.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timezone
from typing import Optional


# ---------------------------------------------------------------------------
# Input / output data classes
# ---------------------------------------------------------------------------

@dataclass
class LineItem:
    component_id: uuid.UUID
    sku: str
    component_type: str
    model_name: str
    quantity: int
    cost_price: Decimal          # Unit cost from Inventory (sensitive)
    unit_price: Decimal          # Proposed selling price per unit
    line_discount_pct: Decimal = field(default_factory=lambda: Decimal("0"))
    interface_spec: dict = field(default_factory=dict)


@dataclass
class LineDetail:
    seq: int
    component_id: uuid.UUID
    sku: str
    component_type: str
    model_name: str
    quantity: int
    unit_cost: Decimal           # Hidden from non-admin roles at API layer
    unit_price: Decimal
    effective_unit_price: Decimal  # after line_discount_pct
    line_total: Decimal
    line_cost: Decimal
    margin_pct: Decimal
    interface_spec: dict


@dataclass
class ApprovalDecision:
    required: bool
    reason: str | None = None
    floor_margin_pct: Decimal = Decimal("0")
    actual_margin_pct: Decimal = Decimal("0")


@dataclass
class PriceCalculation:
    line_details: list[LineDetail]
    subtotal_cost: Decimal
    subtotal_price: Decimal
    overall_margin_pct: Decimal
    floor_margin_pct: Decimal
    discount_pct: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    grand_total: Decimal
    approval_decision: ApprovalDecision
    currency: str = "CNY"


# ---------------------------------------------------------------------------
# PricingEngine
# ---------------------------------------------------------------------------

TWO = Decimal("0.01")
FOUR = Decimal("0.0001")


def _round2(v: Decimal) -> Decimal:
    return v.quantize(TWO, rounding=ROUND_HALF_UP)


def _round4(v: Decimal) -> Decimal:
    return v.quantize(FOUR, rounding=ROUND_HALF_UP)


class PricingEngine:

    def calculate_quote_price(
        self,
        line_items: list[LineItem],
        floor_margin_pct: Decimal,
        tax_rate: Decimal = Decimal("0.13"),
        overall_discount_pct: Decimal = Decimal("0"),
        currency: str = "CNY",
    ) -> PriceCalculation:
        """
        Calculate full quote financials from line items.

        Args:
            line_items:          List of LineItem (must include cost_price & unit_price).
            floor_margin_pct:    Minimum allowed margin (from PriceRule for this tenant/channel).
            tax_rate:            VAT rate (default 13% for China).
            overall_discount_pct: Additional whole-quote discount applied to subtotal_price.
            currency:            Quote currency.

        Returns:
            PriceCalculation with full breakdown.
        """
        details: list[LineDetail] = []

        for seq, item in enumerate(line_items, start=1):
            # Apply line-level discount to unit_price
            effective_unit_price = _round4(
                item.unit_price * (1 - item.line_discount_pct)
            )
            line_total = _round2(effective_unit_price * item.quantity)
            line_cost = _round2(item.cost_price * item.quantity)

            if line_total > 0:
                line_margin = _round4(
                    (line_total - line_cost) / line_total
                )
            else:
                line_margin = Decimal("0")

            details.append(LineDetail(
                seq=seq,
                component_id=item.component_id,
                sku=item.sku,
                component_type=item.component_type,
                model_name=item.model_name,
                quantity=item.quantity,
                unit_cost=item.cost_price,
                unit_price=item.unit_price,
                effective_unit_price=effective_unit_price,
                line_total=line_total,
                line_cost=line_cost,
                margin_pct=line_margin,
                interface_spec=item.interface_spec,
            ))

        subtotal_cost = _round2(sum(d.line_cost for d in details))
        subtotal_price_pre_discount = _round2(sum(d.line_total for d in details))
        subtotal_price = _round2(
            subtotal_price_pre_discount * (1 - overall_discount_pct)
        )

        if subtotal_price > 0:
            overall_margin = _round4(
                (subtotal_price - subtotal_cost) / subtotal_price
            )
        else:
            overall_margin = Decimal("0")

        tax_amount = _round2(subtotal_price * tax_rate)
        grand_total = _round2(subtotal_price + tax_amount)

        approval = self.check_approval_required(overall_margin, floor_margin_pct)

        return PriceCalculation(
            line_details=details,
            subtotal_cost=subtotal_cost,
            subtotal_price=subtotal_price,
            overall_margin_pct=overall_margin,
            floor_margin_pct=floor_margin_pct,
            discount_pct=overall_discount_pct,
            tax_rate=tax_rate,
            tax_amount=tax_amount,
            grand_total=grand_total,
            approval_decision=approval,
            currency=currency,
        )

    def check_approval_required(
        self,
        margin_pct: Decimal,
        floor_margin_pct: Decimal,
    ) -> ApprovalDecision:
        """
        Determine whether this quote needs manager approval.

        Returns ApprovalDecision with required=True when margin_pct < floor_margin_pct.
        Also signals pdf_locked state (handled at QuoteSnapshot creation).
        """
        if margin_pct < floor_margin_pct:
            gap = _round4(floor_margin_pct - margin_pct)
            return ApprovalDecision(
                required=True,
                reason=(
                    f"报价毛利率 {margin_pct:.2%} 低于底线毛利率 "
                    f"{floor_margin_pct:.2%}，低 {gap:.2%}，需要管理员审批。"
                ),
                floor_margin_pct=floor_margin_pct,
                actual_margin_pct=margin_pct,
            )
        return ApprovalDecision(
            required=False,
            reason=None,
            floor_margin_pct=floor_margin_pct,
            actual_margin_pct=margin_pct,
        )

    def suggest_unit_price(
        self,
        cost_price: Decimal,
        target_margin_pct: Decimal,
    ) -> Decimal:
        """
        Back-calculate a unit_price that achieves the target margin.
        margin = (price - cost) / price  → price = cost / (1 - margin)
        """
        if target_margin_pct >= Decimal("1"):
            raise ValueError("Target margin must be less than 100%")
        return _round2(cost_price / (1 - target_margin_pct))

    def get_margin_range(
        self,
        floor_margin_pct: Decimal,
        user_role: str,
    ) -> dict:
        """
        Returns the margin slider range for the given user role.
        Admin: 0% – 100% (can override floor for visibility)
        Sales: floor_margin_pct – 100% (cannot go below floor without triggering approval)
        """
        if user_role in ("admin", "manager"):
            return {
                "min": Decimal("0"),
                "max": Decimal("1"),
                "floor": floor_margin_pct,
                "can_see_cost": True,
            }
        return {
            "min": floor_margin_pct,
            "max": Decimal("1"),
            "floor": floor_margin_pct,
            "can_see_cost": False,
        }
