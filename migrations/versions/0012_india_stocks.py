"""Saved figures for Indian stocks (from Yahoo Finance), for the India
stocks page.

Only ADDS a table, so it is safe for the live site before the new code
is running there.

Revision ID: 0012
Revises: 0011
"""
from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "india_stocks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("exchange", sa.String(length=10), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="india_stocks_pkey"),
        sa.UniqueConstraint("symbol", name="india_stocks_symbol_key"),
    )


def downgrade():
    op.drop_table("india_stocks")
