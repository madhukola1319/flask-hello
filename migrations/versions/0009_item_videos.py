"""Saved YouTube searches for books and products.

Only ADDS a table, so it is safe for the live site before the new code
is running there.

Revision ID: 0009
Revises: 0008
"""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "item_videos",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=True),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("videos", sa.JSON(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="item_videos_pkey"),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete="CASCADE",
                                name="item_videos_book_id_fkey"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"],
                                ondelete="CASCADE",
                                name="item_videos_product_id_fkey"),
        sa.UniqueConstraint("book_id", name="item_videos_book_id_key"),
        sa.UniqueConstraint("product_id", name="item_videos_product_id_key"),
        sa.CheckConstraint("(book_id IS NULL) <> (product_id IS NULL)",
                           name="item_videos_one_item_check"),
    )


def downgrade():
    op.drop_table("item_videos")
