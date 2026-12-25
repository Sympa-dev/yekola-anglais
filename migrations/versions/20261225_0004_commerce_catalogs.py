"""Add Library, marketplace and pending-order commerce tables.

Revision ID: 20261225_0004
Revises: 20261225_0003
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261225_0004"
down_revision: str | None = "20261225_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "library_resources",
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("subtitle", sa.String(500)),
        sa.Column("description", sa.Text()),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("level", sa.String(10)),
        sa.Column("author_id", sa.Uuid(), sa.ForeignKey("profiles.id", ondelete="SET NULL")),
        sa.Column("publisher_name", sa.String(200)),
        sa.Column("price_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("pages", sa.Integer()),
        sa.Column("file_size_mb", sa.Numeric(8, 2)),
        sa.Column("format", sa.String(32), nullable=False),
        sa.Column("isbn", sa.String(32)),
        sa.Column("file_key", sa.String(512)),
        sa.Column("rating", sa.Numeric(3, 2), nullable=False),
        sa.Column("downloads_count", sa.Integer(), nullable=False),
        sa.Column("image_url", sa.String(1000)),
        sa.Column("cover_tone", sa.String(64)),
        sa.Column("table_of_contents", sa.JSON(), nullable=False),
        sa.Column("sample_pages", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("featured", sa.Boolean(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_library_resources_status_category", "library_resources", ["status", "category"]
    )

    op.create_table(
        "seller_profiles",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("headline", sa.String(255)),
        sa.Column("bio", sa.Text()),
        sa.Column("country", sa.String(2)),
        sa.Column("rating", sa.Numeric(3, 2), nullable=False),
        sa.Column("students_or_buyers", sa.Integer(), nullable=False),
        sa.Column("resources_count", sa.Integer(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("initials", sa.String(8)),
        sa.Column("tone", sa.String(64)),
        sa.Column("specialties", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_seller_profiles_user"),
    )

    op.create_table(
        "marketplace_products",
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("short_description", sa.String(500)),
        sa.Column("description", sa.Text()),
        sa.Column(
            "seller_id",
            sa.Uuid(),
            sa.ForeignKey("seller_profiles.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("level", sa.String(10)),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("price_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("original_price_usd", sa.Numeric(10, 2)),
        sa.Column("rating", sa.Numeric(3, 2), nullable=False),
        sa.Column("reviews_count", sa.Integer(), nullable=False),
        sa.Column("sales_count", sa.Integer(), nullable=False),
        sa.Column("image_url", sa.String(1000)),
        sa.Column("cover_tone", sa.String(64)),
        sa.Column("included_items", sa.JSON(), nullable=False),
        sa.Column("file_format", sa.String(32)),
        sa.Column("file_key", sa.String(512)),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_marketplace_products_status_category", "marketplace_products", ["status", "category"]
    )

    op.create_table(
        "cart_items",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("item_id", sa.String(100), nullable=False),
        sa.Column("item_type", sa.String(32), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "item_id", "item_type", name="uq_cart_items_user_item"),
    )
    op.create_index("ix_cart_items_user_added", "cart_items", ["user_id", "added_at"])

    op.create_table(
        "promo_codes",
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("discount_type", sa.String(16), nullable=False),
        sa.Column("discount_value", sa.Numeric(10, 2), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("max_uses", sa.Integer()),
        sa.Column("used_count", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("code"),
    )
    op.execute(
        sa.text(
            "INSERT INTO promo_codes "
            "(code, discount_type, discount_value, active, used_count) "
            "VALUES ('YEKOLA10', 'percent', 10, true, 0)"
        )
    )

    op.create_table(
        "orders",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("buyer_name", sa.String(200)),
        sa.Column("buyer_email", sa.String(320)),
        sa.Column("subtotal_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("discount_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("total_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("promo_code", sa.String(64)),
        sa.Column("payment_method", sa.String(64)),
        sa.Column("payment_provider_ref", sa.String(255)),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_orders_user_created", "orders", ["user_id", "created_at"])

    op.create_table(
        "order_items",
        sa.Column(
            "order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("item_id", sa.String(100), nullable=False),
        sa.Column("item_type", sa.String(32), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("seller_id", sa.Uuid()),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("price_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("platform_fee_rate", sa.Numeric(5, 2), nullable=False),
        sa.Column("seller_net_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_order_items_order_id", "order_items", ["order_id"])

    op.create_table(
        "user_entitlements",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("item_id", sa.String(100), nullable=False),
        sa.Column("item_type", sa.String(32), nullable=False),
        sa.Column(
            "order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "item_id", "item_type", name="uq_user_entitlement_item"),
    )
    op.create_index("ix_user_entitlements_user", "user_entitlements", ["user_id"])

    op.create_table(
        "platform_settings",
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )
    op.execute(
        sa.text(
            "INSERT INTO platform_settings (key, value, updated_at) "
            "VALUES ('commissionRatePercent', '{\"value\": 15}', now())"
        )
    )


def downgrade() -> None:
    op.drop_table("platform_settings")
    op.drop_index("ix_user_entitlements_user", table_name="user_entitlements")
    op.drop_table("user_entitlements")
    op.drop_index("ix_order_items_order_id", table_name="order_items")
    op.drop_table("order_items")
    op.drop_index("ix_orders_user_created", table_name="orders")
    op.drop_table("orders")
    op.drop_table("promo_codes")
    op.drop_index("ix_cart_items_user_added", table_name="cart_items")
    op.drop_table("cart_items")
    op.drop_index("ix_marketplace_products_status_category", table_name="marketplace_products")
    op.drop_table("marketplace_products")
    op.drop_table("seller_profiles")
    op.drop_index("ix_library_resources_status_category", table_name="library_resources")
    op.drop_table("library_resources")
