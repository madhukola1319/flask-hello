"""Member photos: a small JPEG and when it was last changed.

Only ADDS two empty columns, so it is safe for the live site before the
new code is running there.

Revision ID: 0013
Revises: 0012
"""
from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    # Plain ADD COLUMN: every database can do it in place. (batch mode
    # would make SQLite copy the whole table, which tables pointing at
    # "members" don't allow.)
    op.add_column("members", sa.Column("photo", sa.LargeBinary(), nullable=True))
    op.add_column("members", sa.Column("photo_updated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("members", "photo_updated_at")
    op.drop_column("members", "photo")
