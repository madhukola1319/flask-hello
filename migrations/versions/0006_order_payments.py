"""Record card payments on orders: paid_at and stripe_session_id.

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    # Both are optional: existing orders were never paid by card.
    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("paid_at", sa.DateTime(timezone=True),
                                      nullable=True))
        batch_op.add_column(sa.Column("stripe_session_id",
                                      sa.String(length=255), nullable=True))


def downgrade():
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_column("stripe_session_id")
        batch_op.drop_column("paid_at")
