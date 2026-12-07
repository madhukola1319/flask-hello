"""Give members an email, bio and joined date, and add the users table.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    # ALTER TABLE members ADD COLUMN ...
    # The members already in the table keep their names. Their new
    # email and bio are empty (NULL), and joined_on is set to today.
    # (batch_alter_table also works on SQLite, which can't change
    # columns directly.)
    with op.batch_alter_table("members") as batch_op:
        batch_op.add_column(sa.Column("email", sa.String(length=120),
                                      nullable=True))
        batch_op.add_column(sa.Column("bio", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("joined_on", sa.Date(), nullable=False,
                                      server_default=sa.func.current_date()))

    # CREATE TABLE users (...): the people who can log in.
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(length=50), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.UniqueConstraint("username", name="users_username_key"),
    )


def downgrade():
    # Undo upgrade(), in reverse order.
    op.drop_table("users")
    with op.batch_alter_table("members") as batch_op:
        batch_op.drop_column("joined_on")
        batch_op.drop_column("bio")
        batch_op.drop_column("email")
