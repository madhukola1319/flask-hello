# The database part of the app: what a "Member" and a "User" are.
#
# Changing a class here does NOT change the real table by itself.
# Table changes are made by migrations (the "migrations" folder):
#   python -m flask --app hello db migrate -m "what changed"   <- writes one
#   python -m flask --app hello db upgrade                     <- runs it

import re
from datetime import date

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func
from sqlalchemy.orm import deferred
from werkzeug.security import generate_password_hash, check_password_hash

def initials_of(name):
    """Initials for a round thumbnail without a photo: the first letters of
    the first and last words ("Ajay Kumar" -> "AK", "madhu.kola" -> "MK"),
    or one letter for a single word ("Alice" -> "A")."""
    words = re.findall(r"[^\W_]+", name)      # runs of letters and digits
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:1].upper()
    return (words[0][:1] + words[-1][:1]).upper()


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

    # An optional photo: a small square JPEG (see photos.py), kept in the
    # database because Render's free plan forgets uploaded files on every
    # restart. deferred(): the picture's bytes are only loaded when used,
    # so listing members doesn't fetch every photo.
    photo = deferred(db.Column(db.LargeBinary, nullable=True))
    # When the photo was last changed (empty = no photo). It goes in the
    # photo's address (?v=...), so browsers fetch a changed photo afresh.
    photo_updated_at = db.Column(db.DateTime(timezone=True), nullable=True)

    @property
    def has_photo(self):
        return self.photo_updated_at is not None

    @property
    def initials(self):
        return initials_of(self.name)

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

    # Where order emails go. Optional, because older accounts don't have one.
    email = db.Column(db.String(120), nullable=True)
    # Admins can change order statuses. server_default: new users are not.
    is_admin = db.Column(db.Boolean, nullable=False,
                         server_default=db.false())

    # The user's own photo, shown in the top-right corner of every page.
    # The same as a member's photo (see Member.photo).
    photo = deferred(db.Column(db.LargeBinary, nullable=True))
    photo_updated_at = db.Column(db.DateTime(timezone=True), nullable=True)

    @property
    def has_photo(self):
        return self.photo_updated_at is not None

    @property
    def initials(self):
        return initials_of(self.username)       # madhu.kola -> MK

    # The books in this user's cart, and the orders they have placed.
    cart_items = db.relationship("CartItem", back_populates="user",
                                 cascade="all, delete-orphan",
                                 order_by="CartItem.added_at")
    product_cart_items = db.relationship("ProductCartItem", back_populates="user",
                                         cascade="all, delete-orphan",
                                         order_by="ProductCartItem.added_at")
    orders = db.relationship("Order", back_populates="user",
                             order_by="Order.id.desc()")

    @property
    def cart_lines(self):
        """Everything in the cart, books and products, oldest first."""
        lines = list(self.cart_items) + list(self.product_cart_items)
        # Lines not saved yet have no added_at: put them last.
        return sorted(lines, key=lambda line: (line.added_at is None,
                                               line.added_at or 0))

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


# --- The shop: carts and orders ------------------------------------------------
#
#   users 1 ---< cart_items >--- 1 books     (what's in each cart)
#   users 1 ---< orders 1 ---< order_items   (what each order contained)

class CartItem(db.Model):
    """One book in one user's cart, with how many copies."""

    __tablename__ = "cart_items"

    # Both together are the primary key: a book appears once per cart
    # (adding it again just raises the quantity).
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
                        primary_key=True)
    book_id = db.Column(db.Integer, db.ForeignKey("books.id", ondelete="CASCADE"),
                        primary_key=True)
    quantity = db.Column(db.Integer, nullable=False)
    added_at = db.Column(db.DateTime(timezone=True), nullable=False,
                         server_default=func.now())

    user = db.relationship("User", back_populates="cart_items")
    book = db.relationship("Book")

    # The same names as ProductCartItem has, so the cart, checkout and
    # emails can treat a book line and a product line alike.
    kind = "book"

    @property
    def item_id(self):
        return self.book_id

    @property
    def title(self):
        return self.book.title

    @property
    def unit_price(self):
        return self.book.price

    @property
    def image(self):
        return self.book.image

    @property
    def line_total(self):
        # A @property is used like a column: item.line_total
        return self.unit_price * self.quantity


# --- Products (from DummyJSON) --------------------------------------------------
# Filled by "load-products" (products.py). Like books and their topics:
#
#   product_categories 1 ---< many products
#   users 1 ---< product_cart_items >--- 1 products

class ProductCategory(db.Model):
    """A product topic, such as Smartphones."""

    __tablename__ = "product_categories"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(100), nullable=False, unique=True)  # "smartphones"
    name = db.Column(db.String(100), nullable=False)               # "Smartphones"
    cover = db.Column(db.String(500), nullable=True)  # first product's picture

    products = db.relationship("Product", back_populates="category",
                               order_by="Product.id",
                               cascade="all, delete-orphan")

    def __repr__(self):
        return f"<ProductCategory {self.name}>"


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    # The product's number at DummyJSON, so a refresh can match it again.
    source_id = db.Column(db.Integer, nullable=False, unique=True)
    category_id = db.Column(db.Integer, db.ForeignKey("product_categories.id"),
                            nullable=False, index=True)
    title = db.Column(db.String(300), nullable=False)
    brand = db.Column(db.String(100), nullable=True)
    description = db.Column(db.Text, nullable=True)
    price = db.Column(db.Numeric(8, 2), nullable=False)
    rating = db.Column(db.Numeric(3, 2), nullable=True)     # 0.00 to 5.00
    stock = db.Column(db.Integer, nullable=False)
    thumbnail = db.Column(db.String(500), nullable=True)    # small picture
    # A list of picture addresses. JSON columns hold lists and dictionaries
    # (Postgres stores them as json; SQLite as text).
    images = db.Column(db.JSON, nullable=True)

    category = db.relationship("ProductCategory", back_populates="products")

    def __repr__(self):
        return f"<Product {self.title}>"


class ProductCartItem(db.Model):
    """One product in one user's cart: like CartItem, for products."""

    __tablename__ = "product_cart_items"

    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
                        primary_key=True)
    product_id = db.Column(db.Integer,
                           db.ForeignKey("products.id", ondelete="CASCADE"),
                           primary_key=True)
    quantity = db.Column(db.Integer, nullable=False)
    added_at = db.Column(db.DateTime(timezone=True), nullable=False,
                         server_default=func.now())

    user = db.relationship("User", back_populates="product_cart_items")
    product = db.relationship("Product")

    kind = "product"

    @property
    def item_id(self):
        return self.product_id

    @property
    def title(self):
        return self.product.title

    @property
    def unit_price(self):
        return self.product.price

    @property
    def image(self):
        return self.product.thumbnail

    @property
    def line_total(self):
        return self.unit_price * self.quantity


# --- Reviews -----------------------------------------------------------------------
#
#   users 1 ---< reviews >--- 1 book   OR   1 product
#
# One table for both: each review fills in book_id OR product_id, never
# both. The database itself enforces the rules (__table_args__ below), so
# even a bug in the app couldn't save a broken review.

class Review(db.Model):
    __tablename__ = "reviews"
    __table_args__ = (
        # One review per person per book, and per product. (Rows where
        # book_id is empty don't clash: in SQL, NULL never equals NULL.)
        db.UniqueConstraint("user_id", "book_id", name="reviews_user_book_key"),
        db.UniqueConstraint("user_id", "product_id",
                            name="reviews_user_product_key"),
        # CHECK constraints: the database refuses rows that break them.
        db.CheckConstraint("rating BETWEEN 1 AND 5", name="reviews_rating_check"),
        db.CheckConstraint("(book_id IS NULL) <> (product_id IS NULL)",
                           name="reviews_one_item_check"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
                        nullable=False)
    # ondelete="CASCADE": when "load-data" removes a book or product, the
    # database deletes its reviews too.
    book_id = db.Column(db.Integer, db.ForeignKey("books.id", ondelete="CASCADE"),
                        nullable=True, index=True)
    product_id = db.Column(db.Integer,
                           db.ForeignKey("products.id", ondelete="CASCADE"),
                           nullable=True, index=True)
    rating = db.Column(db.Integer, nullable=False)       # 1 to 5 stars
    comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False,
                           server_default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), nullable=True)

    user = db.relationship("User")

    def __repr__(self):
        return f"<Review {self.rating} by user {self.user_id}>"


# --- YouTube videos -----------------------------------------------------------------
# The result of ONE YouTube search for a book or product, saved so the
# next visitors don't use up the daily quota. One row per item; the
# videos themselves are a JSON list. YouTube's rules say saved data must
# be refreshed within 30 days, so hello.py searches again after that.

class ItemVideos(db.Model):
    __tablename__ = "item_videos"
    __table_args__ = (
        db.CheckConstraint("(book_id IS NULL) <> (product_id IS NULL)",
                           name="item_videos_one_item_check"),
    )

    id = db.Column(db.Integer, primary_key=True)
    # unique=True: at most one saved search per book, and per product.
    book_id = db.Column(db.Integer, db.ForeignKey("books.id", ondelete="CASCADE"),
                        nullable=True, unique=True)
    product_id = db.Column(db.Integer,
                           db.ForeignKey("products.id", ondelete="CASCADE"),
                           nullable=True, unique=True)
    # [{"id": "dQw4w9WgXcQ", "title": ..., "channel": ..., "thumbnail": ...}]
    # An empty list means "searched, nothing found" (don't search again yet).
    videos = db.Column(db.JSON, nullable=False)
    fetched_at = db.Column(db.DateTime(timezone=True), nullable=False)
    # The search words used, e.g. '"Paris" book review'. If the app later
    # searches differently, saved results with other words are refreshed.
    search = db.Column(db.String(300), nullable=True)


# --- Stocks (SEC EDGAR) ------------------------------------------------------------
# A company's figures as boiled down by sec.company_financials, saved so
# the next visitor doesn't download the SEC's multi-megabyte file again.
# Refreshed after a week (companies report yearly figures once a year).

class StockFacts(db.Model):
    __tablename__ = "stock_facts"

    id = db.Column(db.Integer, primary_key=True)
    cik = db.Column(db.Integer, nullable=False, unique=True)   # SEC's number
    ticker = db.Column(db.String(12), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    exchange = db.Column(db.String(30), nullable=True)
    # {"years": [{"end": "2025-09-27", "revenue": ..., ...}], "shares": ...}
    data = db.Column(db.JSON, nullable=False)
    fetched_at = db.Column(db.DateTime(timezone=True), nullable=False)


class IndiaStock(db.Model):
    """A saved copy of an Indian company's figures from Yahoo Finance, for
    the India stocks page (so we don't ask Yahoo on every visit)."""
    __tablename__ = "india_stocks"

    id = db.Column(db.Integer, primary_key=True)
    symbol = db.Column(db.String(30), nullable=False, unique=True)   # TCS.NS
    name = db.Column(db.String(200), nullable=False)
    exchange = db.Column(db.String(10), nullable=False)              # NSE / BSE
    # {"price": ..., "years": [...], "prices": [...], ...} (see india.py)
    data = db.Column(db.JSON, nullable=False)
    fetched_at = db.Column(db.DateTime(timezone=True), nullable=False)


# The order statuses, in order. The first item is what the database
# stores; the second is what people see.
ORDER_STATUSES = [
    ("placed", "Order placed"),
    ("processing", "In processing"),
    ("shipped", "Shipped"),
    ("delivered", "Delivery complete"),
]
STATUS_LABELS = dict(ORDER_STATUSES)   # {"placed": "Order placed", ...}

# Before the four steps above: the order is saved but not paid yet
# (the customer is on Stripe's payment page, or left it).
AWAITING_PAYMENT = "awaiting_payment"
STATUS_LABELS[AWAITING_PAYMENT] = "Awaiting payment"


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False,
                        index=True)
    status = db.Column(db.String(20), nullable=False, server_default="placed")
    placed_at = db.Column(db.DateTime(timezone=True), nullable=False,
                          server_default=func.now())
    status_changed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    # Delivery details and where to send emails, as typed at checkout.
    ship_name = db.Column(db.String(100), nullable=False)
    ship_address = db.Column(db.String(300), nullable=False)
    ship_postcode = db.Column(db.String(12), nullable=False)
    email = db.Column(db.String(120), nullable=False)

    # Worked out on the server when the order is placed, then never changed.
    total = db.Column(db.Numeric(10, 2), nullable=False)

    # Card payment (Stripe test mode). Both empty for orders that weren't
    # paid by card (the no-payment demo, or not paid yet).
    paid_at = db.Column(db.DateTime(timezone=True), nullable=True)
    stripe_session_id = db.Column(db.String(255), nullable=True)

    user = db.relationship("User", back_populates="orders")
    items = db.relationship("OrderItem", back_populates="order",
                            cascade="all, delete-orphan",
                            order_by="OrderItem.id")

    @property
    def status_label(self):
        return STATUS_LABELS.get(self.status, self.status)

    @property
    def is_awaiting_payment(self):
        return self.status == AWAITING_PAYMENT

    @property
    def item_count(self):
        return sum(item.quantity for item in self.items)


class OrderItem(db.Model):
    """One line of an order.

    The title and price are COPIED from the book when the order is placed.
    So if a price changes later, or "load-data" removes the book, the order
    still shows what was actually bought and paid.
    """

    __tablename__ = "order_items"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer,
                         db.ForeignKey("orders.id", ondelete="CASCADE"),
                         nullable=False, index=True)
    # ondelete="SET NULL": if the book is deleted, keep this line but
    # forget the link (book_id becomes empty).
    book_id = db.Column(db.Integer,
                        db.ForeignKey("books.id", ondelete="SET NULL"),
                        nullable=True)
    # Or a product (a line is one or the other), kept the same way.
    product_id = db.Column(db.Integer,
                           db.ForeignKey("products.id", ondelete="SET NULL"),
                           nullable=True)
    title = db.Column(db.String(300), nullable=False)
    unit_price = db.Column(db.Numeric(8, 2), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)

    order = db.relationship("Order", back_populates="items")
    book = db.relationship("Book")
    product = db.relationship("Product")

    @property
    def line_total(self):
        return self.unit_price * self.quantity


# The members the table starts with, the first time the app runs.
STARTING_MEMBERS = ["Alice", "Ben", "Chloe", "Dev", "Ella"]


def add_starting_members():
    """Fill an empty members table with the starting members."""
    if Member.query.count() == 0:
        for name in STARTING_MEMBERS:
            db.session.add(Member(name=name, joined_on=date.today()))
        # Nothing is saved until commit().
        db.session.commit()
