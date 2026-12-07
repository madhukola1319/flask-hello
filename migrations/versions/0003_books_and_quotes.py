"""Add tables for the scraped data: categories, books, authors, quotes.

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    # The "one" sides come first, because books and quotes point at them.
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("cover", sa.String(length=500), nullable=True),
        sa.UniqueConstraint("slug", name="categories_slug_key"),
    )
    op.create_table(
        "authors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("image", sa.String(length=500), nullable=True),
        sa.UniqueConstraint("slug", name="authors_slug_key"),
    )

    # ForeignKeyConstraint: books.category_id must be the id of a real
    # category. The database refuses a book that points at nothing.
    op.create_table(
        "books",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("price", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column("image", sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"],
                                name="books_category_id_fkey"),
    )
    # An index makes "all books in category 5" fast, like a book's index.
    op.create_index("ix_books_category_id", "books", ["category_id"])

    op.create_table(
        "quotes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("author_id", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["author_id"], ["authors.id"],
                                name="quotes_author_id_fkey"),
    )
    op.create_index("ix_quotes_author_id", "quotes", ["author_id"])


def downgrade():
    # Undo upgrade() in reverse: the "many" sides first.
    op.drop_index("ix_quotes_author_id", table_name="quotes")
    op.drop_table("quotes")
    op.drop_index("ix_books_category_id", table_name="books")
    op.drop_table("books")
    op.drop_table("authors")
    op.drop_table("categories")
