"""Reviews: star ratings and comments on books and products.

Only ADDS a table, so it is safe for the live site before the new code
is running there.

Revision ID: 0008
Revises: 0007
"""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=True),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="reviews_pkey"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE",
                                name="reviews_user_id_fkey"),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete="CASCADE",
                                name="reviews_book_id_fkey"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"],
                                ondelete="CASCADE",
                                name="reviews_product_id_fkey"),
        sa.UniqueConstraint("user_id", "book_id", name="reviews_user_book_key"),
        sa.UniqueConstraint("user_id", "product_id",
                            name="reviews_user_product_key"),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="reviews_rating_check"),
        sa.CheckConstraint("(book_id IS NULL) <> (product_id IS NULL)",
                           name="reviews_one_item_check"),
    )
    op.create_index("ix_reviews_book_id", "reviews", ["book_id"])
    op.create_index("ix_reviews_product_id", "reviews", ["product_id"])


def downgrade():
    op.drop_index("ix_reviews_product_id", table_name="reviews")
    op.drop_index("ix_reviews_book_id", table_name="reviews")
    op.drop_table("reviews")
