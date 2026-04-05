"""Initial schema

Revision ID: 0001
Revises:
Create Date: 2025-06-01 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Enable pg_trgm for fuzzy SKU matching
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    # --- Enums ---
    op.execute("CREATE TYPE form_factor_enum AS ENUM ('1U','2U','4U','Tower')")
    op.execute("CREATE TYPE socket_type_enum AS ENUM ('LGA4677','SP5','SP6','LGA4189')")
    op.execute("CREATE TYPE oob_type_enum AS ENUM ('iDRAC','iLO','IPMI','BMC')")
    op.execute("CREATE TYPE component_type_enum AS ENUM ('CPU','RAM','DISK','GPU','NIC','RAID','PSU','OTHER')")
    op.execute("CREATE TYPE channel_type_enum AS ENUM ('DIRECT','RESELLER','DISTRIBUTOR')")
    op.execute("CREATE TYPE quote_status_enum AS ENUM ('DRAFT','PENDING_APPROVAL','APPROVED','EXPIRED','ORDERED')")

    # --- base_platforms ---
    op.create_table(
        "base_platforms",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("form_factor", sa.Enum("1U","2U","4U","Tower", name="form_factor_enum"), nullable=False),
        sa.Column("socket_type", sa.Enum("LGA4677","SP5","SP6","LGA4189", name="socket_type_enum"), nullable=False),
        sa.Column("socket_count", sa.Integer, nullable=False),
        sa.Column("dimm_slots", sa.Integer, nullable=False),
        sa.Column("dimm_slots_per_channel", sa.Integer, nullable=False),
        sa.Column("memory_channels_per_cpu", sa.Integer, nullable=False),
        sa.Column("max_memory_speed", sa.Integer, nullable=False),
        sa.Column("storage_bays", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("pcie_slots", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("psu_slots", sa.Integer, nullable=False),
        sa.Column("psu_redundancy", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("max_tdp_watts", sa.Integer, nullable=False),
        sa.Column("oob_type", sa.Enum("iDRAC","iLO","IPMI","BMC", name="oob_type_enum"), nullable=False),
        sa.Column("has_nvme_backplane", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_base_platforms_name", "base_platforms", ["name"])

    # --- components ---
    op.create_table(
        "components",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("component_type", sa.Enum("CPU","RAM","DISK","GPU","NIC","RAID","PSU","OTHER", name="component_type_enum"), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False, unique=True),
        sa.Column("manufacturer", sa.String(64), nullable=False),
        sa.Column("model_name", sa.String(256), nullable=False),
        sa.Column("interface_spec", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("tdp_watts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("form_factor", sa.String(32), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_components_sku", "components", ["sku"])
    op.create_index("ix_component_type_active", "components", ["component_type", "is_active"])
    # GIN index for trigram search on model_name
    op.execute("CREATE INDEX ix_components_model_trgm ON components USING gin (model_name gin_trgm_ops)")

    # --- platform_compatible_cpus ---
    op.create_table(
        "platform_compatible_cpus",
        sa.Column("platform_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("base_platforms.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("component_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("components.id", ondelete="CASCADE"), primary_key=True),
    )

    # --- inventories ---
    op.create_table(
        "inventories",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("component_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("components.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("cost_price", sa.Numeric(12, 4), nullable=False),
        sa.Column("stock_qty", sa.Integer, nullable=False, server_default="0"),
        sa.Column("reserved_qty", sa.Integer, nullable=False, server_default="0"),
        sa.Column("lead_time_days", sa.Integer, nullable=False, server_default="0"),
        sa.Column("equivalent_component_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("components.id", ondelete="SET NULL"), nullable=True),
        sa.Column("last_cost_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("supplier_code", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_inventories_component_id", "inventories", ["component_id"])

    # --- price_rules ---
    op.create_table(
        "price_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("component_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("components.id", ondelete="CASCADE"), nullable=False),
        sa.Column("floor_margin_pct", sa.Numeric(6, 4), nullable=False),
        sa.Column("suggested_margin_pct", sa.Numeric(6, 4), nullable=False),
        sa.Column("channel_type", sa.Enum("DIRECT","RESELLER","DISTRIBUTOR", name="channel_type_enum"), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "component_id", "channel_type", "valid_from",
                            name="uq_price_rule_tenant_component_channel"),
    )
    op.create_index("ix_price_rule_tenant_active", "price_rules", ["tenant_id", "valid_until"])

    # --- quotes ---
    op.create_table(
        "quotes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("quote_no", sa.String(20), nullable=False, unique=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_name", sa.String(256), nullable=False),
        sa.Column("customer_contact", sa.String(256), nullable=True),
        sa.Column("customer_project", sa.String(512), nullable=True),
        sa.Column("platform_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("base_platforms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.Enum("DRAFT","PENDING_APPROVAL","APPROVED","EXPIRED","ORDERED",
                                    name="quote_status_enum"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_quotes_quote_no", "quotes", ["quote_no"])
    op.create_index("ix_quote_tenant_status", "quotes", ["tenant_id", "status"])

    # --- quote_line_items ---
    op.create_table(
        "quote_line_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("quote_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("quotes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("component_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("components.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("seq", sa.Integer, nullable=False, server_default="1"),
        sa.Column("quantity", sa.Integer, nullable=False, server_default="1"),
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("line_discount_pct", sa.Numeric(6, 4), nullable=False, server_default="0"),
        sa.UniqueConstraint("quote_id", "seq", name="uq_quote_line_seq"),
    )
    op.create_index("ix_quote_line_quote", "quote_line_items", ["quote_id"])

    # --- quote_snapshots ---
    op.create_table(
        "quote_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("quote_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("quotes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_hash", sa.String(64), nullable=False),
        sa.Column("configuration", postgresql.JSONB, nullable=False),
        sa.Column("total_cost", sa.Numeric(16, 4), nullable=False),
        sa.Column("total_price", sa.Numeric(16, 4), nullable=False),
        sa.Column("margin_pct", sa.Numeric(6, 4), nullable=False),
        sa.Column("tax_rate", sa.Numeric(6, 4), nullable=False, server_default="0.13"),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approval_required", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pdf_locked", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_quote_snapshots_quote_id", "quote_snapshots", ["quote_id"])


def downgrade() -> None:
    op.drop_table("quote_snapshots")
    op.drop_table("quote_line_items")
    op.drop_table("quotes")
    op.drop_table("price_rules")
    op.drop_table("inventories")
    op.drop_table("platform_compatible_cpus")
    op.drop_table("components")
    op.drop_table("base_platforms")

    op.execute("DROP TYPE IF EXISTS quote_status_enum")
    op.execute("DROP TYPE IF EXISTS channel_type_enum")
    op.execute("DROP TYPE IF EXISTS component_type_enum")
    op.execute("DROP TYPE IF EXISTS oob_type_enum")
    op.execute("DROP TYPE IF EXISTS socket_type_enum")
    op.execute("DROP TYPE IF EXISTS form_factor_enum")
