# The database part of the app: what a "Member" and a "User" are.
#
# Changing a class here does NOT change the real table by itself.
# Table changes are made by migrations (the "migrations" folder):
#   python -m flask --app hello db migrate -m "what changed"   <- writes one
#   python -m flask --app hello db upgrade                     <- runs it

from datetime import date

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func
from werkzeug.security import generate_password_hash, check_password_hash

# "db" is our connection to the database. hello.py links it to the Flask app
# with db.init_app(app).
db = SQLAlchemy()


class Member(db.Model):
    """One row in the "members" table.

    Each class attribute below becomes a column in the table:

        id | name  | email             | joined_on  | bio
        ---+-------+-------------------+------------+-------------
         1 | Alice | alice@example.com | 2026-12-05 | Likes books
    """

    __tablename__ = "members"

    # A number that identifies each member. The database picks it
    # automatically (1, 2, 3, ...) when a member is added.
    id = db.Column(db.Integer, primary_key=True)

    # The member's name: up to 50 characters, must be filled in
    # (nullable=False), and no two members can have the same name (unique=True).
    name = db.Column(db.String(50), nullable=False, unique=True)

    # Optional (nullable=True): a member may have no email or bio.
    email = db.Column(db.String(120), nullable=True)
    bio = db.Column(db.Text, nullable=True)

    # The day the member was added. server_default means the DATABASE
    # fills it in with today's date, so we never have to.
    joined_on = db.Column(db.Date, nullable=False,
                          server_default=func.current_date())

    def __repr__(self):
        # How a Member looks when printed, e.g. <Member Alice>.
        return f"<Member {self.name}>"


class User(UserMixin, db.Model):
    """Someone who can log in and change the members list.

    The real password is never stored. We store a "hash": a scrambled
    version that can check a password but can't be turned back into it.
    UserMixin adds what Flask-Login needs (is_authenticated, get_id, ...).
    """

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)

    # The user's favourites, through the link tables below ("secondary").
    # user.favourite_books is a list: append() saves a favourite,
    # remove() un-saves it.
    favourite_books = db.relationship(
        "Book", secondary="favourite_books", back_populates="favourited_by",
        order_by="Book.title")
    favourite_quotes = db.relationship(
        "Quote", secondary="favourite_quotes", back_populates="favourited_by",
        order_by="Quote.id")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        # True if the typed password matches the stored hash.
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f"<User {self.username}>"


# --- Scraped data -------------------------------------------------------------
# Filled by the "load-data" command (load_data.py), read by the Books and
# Quotes pages. Two pairs of linked tables:
#
#   categories 1 ---< many books      (each book belongs to one topic)
#   authors    1 ---< many quotes     (each quote belongs to one author)
#
# The link is a "foreign key": books.category_id holds the id of a row in
# categories. db.relationship then lets Python follow the link both ways:
# category.books gives a topic's books, book.category gives a book's topic.

class Category(db.Model):
    """A book topic, such as Travel."""

    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(100), nullable=False, unique=True)  # "travel_2"
    name = db.Column(db.String(100), nullable=False)               # "Travel"
    cover = db.Column(db.String(500), nullable=True)   # first book's cover

    # order_by keeps the books in the order they were saved (site order).
    # cascade="all, delete-orphan": a book removed from category.books
    # (or whose category is deleted) is deleted too.
    books = db.relationship("Book", back_populates="category",
                            order_by="Book.id", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Category {self.name}>"


class Book(db.Model):
    __tablename__ = "books"

    id = db.Column(db.Integer, primary_key=True)
    # The foreign key: which topic this book belongs to.
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"),
                            nullable=False, index=True)
    title = db.Column(db.String(300), nullable=False)
    # Numeric(8, 2): an exact number with 2 decimal places, such as 51.77.
    # (Better for money than a float, which can be slightly off.)
    price = db.Column(db.Numeric(8, 2), nullable=False)
    image = db.Column(db.String(500), nullable=True)

    category = db.relationship("Category", back_populates="books")
    # The users who saved this book as a favourite.
    favourited_by = db.relationship(
        "User", secondary="favourite_books", back_populates="favourite_books")

    def __repr__(self):
        return f"<Book {self.title}>"


class Author(db.Model):
    """A quotes author, such as Albert Einstein."""

    __tablename__ = "authors"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(100), nullable=False, unique=True)  # "Albert-Einstein"
    name = db.Column(db.String(100), nullable=False)
    image = db.Column(db.String(500), nullable=True)   # Wikipedia photo

    quotes = db.relationship("Quote", back_populates="author",
                             order_by="Quote.id", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Author {self.name}>"


class Quote(db.Model):
    __tablename__ = "quotes"

    id = db.Column(db.Integer, primary_key=True)
    author_id = db.Column(db.Integer, db.ForeignKey("authors.id"),
                          nullable=False, index=True)
    text = db.Column(db.Text, nullable=False)

    author = db.relationship("Author", back_populates="quotes")
    favourited_by = db.relationship(
        "User", secondary="favourite_quotes", back_populates="favourite_quotes")

    def __repr__(self):
        return f"<Quote {self.text[:30]}>"


# --- Favourites: link tables -----------------------------------------------------
# A user can save many books, and a book can be saved by many users: a
# "many-to-many" link. That needs a table in the middle, where each row
# is one pair (this user saved this book):
#
#   users 1 ---< favourite_books >--- 1 books
#
#   user_id | book_id
#   --------+--------
#         1 |      17     <- user 1 saved book 17
#         1 |     240
#         2 |      17     <- user 2 saved book 17 too
#
# Both columns together are the primary key, so the same pair can't be
# saved twice. ondelete="CASCADE": if the book (or user) is deleted, the
# database deletes its rows here too.
# These are plain tables (db.Table), not classes: they only hold links.

favourite_books = db.Table(
    "favourite_books",
    db.Column("user_id", db.Integer,
              db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    db.Column("book_id", db.Integer,
              db.ForeignKey("books.id", ondelete="CASCADE"), primary_key=True),
)

favourite_quotes = db.Table(
    "favourite_quotes",
    db.Column("user_id", db.Integer,
              db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    db.Column("quote_id", db.Integer,
              db.ForeignKey("quotes.id", ondelete="CASCADE"), primary_key=True),
)


# The members the table starts with, the first time the app runs.
STARTING_MEMBERS = ["Alice", "Ben", "Chloe", "Dev", "Ella"]


def add_starting_members():
    """Fill an empty members table with the starting members."""
    if Member.query.count() == 0:
        for name in STARTING_MEMBERS:
            db.session.add(Member(name=name, joined_on=date.today()))
        # Nothing is saved until commit().
        db.session.commit()
