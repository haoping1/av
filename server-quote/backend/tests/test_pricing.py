"""
Unit tests for PricingEngine.
"""
import uuid
from decimal import Decimal
import pytest
from app.core.pricing import PricingEngine, LineItem


@pytest.fixture
def engine():
    return PricingEngine()


def make_item(sku: str, cost: str, price: str, qty: int = 1, discount: str = "0") -> LineItem:
    return LineItem(
        component_id=uuid.uuid4(),
        sku=sku,
        component_type="CPU",
        model_name=sku,
        quantity=qty,
        cost_price=Decimal(cost),
        unit_price=Decimal(price),
        line_discount_pct=Decimal(discount),
    )


class TestPricingEngine:

    def test_basic_calculation(self, engine):
        items = [make_item("CPU-1", "10000", "12000", qty=2)]
        calc = engine.calculate_quote_price(items, floor_margin_pct=Decimal("0.08"))
        assert calc.subtotal_cost == Decimal("20000.00")
        assert calc.subtotal_price == Decimal("24000.00")
        assert calc.overall_margin_pct == Decimal("0.1667")

    def test_floor_margin_not_triggered(self, engine):
        items = [make_item("CPU-1", "10000", "12000")]
        calc = engine.calculate_quote_price(items, floor_margin_pct=Decimal("0.08"))
        assert not calc.approval_decision.required

    def test_below_floor_margin_triggers_approval(self, engine):
        items = [make_item("CPU-1", "10000", "10500")]  # ~4.76% margin
        calc = engine.calculate_quote_price(items, floor_margin_pct=Decimal("0.08"))
        assert calc.approval_decision.required
        assert calc.approval_decision.reason is not None

    def test_tax_calculation(self, engine):
        items = [make_item("CPU-1", "10000", "10000")]
        calc = engine.calculate_quote_price(
            items, floor_margin_pct=Decimal("0"), tax_rate=Decimal("0.13")
        )
        assert calc.tax_amount == Decimal("1300.00")
        assert calc.grand_total == Decimal("11300.00")

    def test_line_discount_applied(self, engine):
        items = [make_item("CPU-1", "5000", "10000", discount="0.1")]
        calc = engine.calculate_quote_price(items, floor_margin_pct=Decimal("0"))
        # effective price = 10000 * 0.9 = 9000
        assert calc.subtotal_price == Decimal("9000.00")

    def test_overall_discount(self, engine):
        items = [make_item("CPU-1", "5000", "10000")]
        calc = engine.calculate_quote_price(
            items, floor_margin_pct=Decimal("0"),
            overall_discount_pct=Decimal("0.05"),
        )
        assert calc.subtotal_price == Decimal("9500.00")

    def test_suggest_unit_price(self, engine):
        # cost=10000, target margin=20% → price = 10000 / 0.8 = 12500
        price = engine.suggest_unit_price(Decimal("10000"), Decimal("0.20"))
        assert price == Decimal("12500.00")

    def test_margin_range_sales(self, engine):
        rng = engine.get_margin_range(Decimal("0.08"), "sales")
        assert rng["min"] == Decimal("0.08")
        assert not rng["can_see_cost"]

    def test_margin_range_admin(self, engine):
        rng = engine.get_margin_range(Decimal("0.08"), "admin")
        assert rng["min"] == Decimal("0")
        assert rng["can_see_cost"]

    def test_zero_quantity_excluded_from_cost(self, engine):
        items = [make_item("CPU-1", "10000", "12000", qty=0)]
        calc = engine.calculate_quote_price(items, floor_margin_pct=Decimal("0"))
        assert calc.subtotal_cost == Decimal("0.00")
