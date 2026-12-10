"""Saved company financials from the SEC, for the Stocks page.

Only ADDS a table, so it is safe for the live site before the new code
is running there.

Revision ID: 0011
Revises: 0010
"""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "stock_facts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cik", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=12), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("exchange", sa.String(length=30), nullable=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="stock_facts_pkey"),
        sa.UniqueConstraint("cik", name="stock_facts_cik_key"),
    )
    op.create_index("ix_stock_facts_ticker", "stock_facts", ["ticker"])


def downgrade():
    op.drop_index("ix_stock_facts_ticker", table_name="stock_facts")
    op.drop_table("stock_facts")
