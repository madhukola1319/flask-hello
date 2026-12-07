"""Create the members table (id and name), as the app first had it.

Revision ID: 0001
Revises: (none: this is the first migration)
"""
from alembic import op
import sqlalchemy as sa

# Each migration has an id, and names the one that comes before it
# (down_revision). That makes a chain: 0001 -> 0002 -> ...
revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # CREATE TABLE members (id ..., name VARCHAR(50) NOT NULL UNIQUE)
    op.create_table(
        "members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.UniqueConstraint("name", name="members_name_key"),
    )


def downgrade():
    # Undo upgrade(): DROP TABLE members
    op.drop_table("members")
