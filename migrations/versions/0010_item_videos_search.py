"""Remember the search words of each saved YouTube search.

Only ADDS an optional column, so it is safe for the live site before
the new code is running there. Rows saved before have none, so the new
code searches again for them on their next visit.

Revision ID: 0010
Revises: 0009
"""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("item_videos") as batch_op:
        batch_op.add_column(sa.Column("search", sa.String(length=300),
                                      nullable=True))


def downgrade():
    with op.batch_alter_table("item_videos") as batch_op:
        batch_op.drop_column("search")
