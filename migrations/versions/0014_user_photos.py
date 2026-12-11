"""User photos, for the thumbnail in the top-right corner of every page.

Only ADDS two empty columns, so it is safe for the live site before the
new code is running there.

Revision ID: 0014
Revises: 0013
"""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    # Plain ADD COLUMN: every database can do it in place. (batch mode
    # would make SQLite copy the whole table, which tables pointing at
    # "users" don't allow.)
    op.add_column("users", sa.Column("photo", sa.LargeBinary(), nullable=True))
    op.add_column("users", sa.Column("photo_updated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("users", "photo_updated_at")
    op.drop_column("users", "photo")
