"""Add the favourites link tables: favourite_books and favourite_quotes.

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    # Each row links one user to one book. The two columns together are
    # the primary key, so a pair can only be saved once.
    op.create_table(
        "favourite_books",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "book_id",
                                name="favourite_books_pkey"),
        # ON DELETE CASCADE: deleting a user or book deletes its links.
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE",
                                name="favourite_books_user_id_fkey"),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete="CASCADE",
                                name="favourite_books_book_id_fkey"),
    )
    op.create_table(
        "favourite_quotes",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("quote_id", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "quote_id",
                                name="favourite_quotes_pkey"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE",
                                name="favourite_quotes_user_id_fkey"),
        sa.ForeignKeyConstraint(["quote_id"], ["quotes.id"], ondelete="CASCADE",
                                name="favourite_quotes_quote_id_fkey"),
    )


def downgrade():
    op.drop_table("favourite_quotes")
    op.drop_table("favourite_books")
