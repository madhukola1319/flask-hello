"""Products from DummyJSON: topics, products, a products cart, and
order lines that can hold a product.

Only ADDS things (three new tables and one optional column), so it is
safe for the live site even before the new code is running there.

Revision ID: 0007
Revises: 0006
"""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "product_categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("cover", sa.String(length=500), nullable=True),
        sa.PrimaryKeyConstraint("id", name="product_categories_pkey"),
        sa.UniqueConstraint("slug", name="product_categories_slug_key"),
    )

    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("brand", sa.String(length=100), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("price", sa.Numeric(8, 2), nullable=False),
        sa.Column("rating", sa.Numeric(3, 2), nullable=True),
        sa.Column("stock", sa.Integer(), nullable=False),
        sa.Column("thumbnail", sa.String(length=500), nullable=True),
        sa.Column("images", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="products_pkey"),
        sa.UniqueConstraint("source_id", name="products_source_id_key"),
        sa.ForeignKeyConstraint(["category_id"], ["product_categories.id"],
                                name="products_category_id_fkey"),
    )
    op.create_index("ix_products_category_id", "products", ["category_id"])

    op.create_table(
        "product_cart_items",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("user_id", "product_id",
                                name="product_cart_items_pkey"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE",
                                name="product_cart_items_user_id_fkey"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"],
                                ondelete="CASCADE",
                                name="product_cart_items_product_id_fkey"),
    )

    # Existing order lines are all books, so product_id starts empty.
    with op.batch_alter_table("order_items") as batch_op:
        batch_op.add_column(sa.Column("product_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("order_items_product_id_fkey", "products",
                                    ["product_id"], ["id"], ondelete="SET NULL")


def downgrade():
    with op.batch_alter_table("order_items") as batch_op:
        batch_op.drop_constraint("order_items_product_id_fkey",
                                 type_="foreignkey")
        batch_op.drop_column("product_id")
    op.drop_table("product_cart_items")
    op.drop_index("ix_products_category_id", table_name="products")
    op.drop_table("products")
    op.drop_table("product_categories")
