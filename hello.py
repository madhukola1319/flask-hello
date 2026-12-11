import logging
import os
import re
from datetime import datetime, timedelta, timezone
from functools import wraps

import click
import stripe
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from dotenv import load_dotenv
from flask import (Flask, render_template, redirect, url_for, request,
                   flash, abort, send_from_directory, make_response)
from flask_login import (LoginManager, login_user, logout_user,
                         login_required, current_user)
from flask_migrate import Migrate, upgrade
from flask_wtf.csrf import CSRFProtect
from markupsafe import Markup
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from werkzeug.middleware.proxy_fix import ProxyFix

from models import (db, Member, User, Category, Book,
                    CartItem, ProductCategory, Product, ProductCartItem,
                    Order, OrderItem, Review, ItemVideos, StockFacts,
                    IndiaStock, ORDER_STATUSES,
                    AWAITING_PAYMENT, add_starting_members)
from products import fetch_products, save_products
from youtube import (youtube_enabled, search_videos, pick_videos, main_title,
                     YouTubeError)
import sec
import india
from invoices import invoice_pdf, invoice_number
from photos import make_thumbnail, PhotoError, MAX_UPLOAD_BYTES
from emails import send_order_placed, send_status_changed
from payments import (payments_enabled, create_checkout_session,
                      fetch_checkout_session, session_paid_for)
from load_data import scrape_everything, save_everything

# Read settings from the .env file (on your computer only) into os.environ.
# On Render there is no .env file: the settings are set in the dashboard.
load_dotenv()

app = Flask(__name__)
# Show app.logger.info(...) messages (such as the printed emails) in the
# terminal and in Render's logs. Normally only warnings are shown.
app.logger.setLevel(logging.INFO)

# On Render, visitors reach the app through Render's own secure (https)
# front door, which passes requests on to gunicorn as plain http. ProxyFix
# reads the notes Render adds ("X-Forwarded-Proto: https"), so full links
# made with url_for(..., _external=True), as in emails and for Stripe,
# start with https:// as they should.
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)


def required_setting(name):
    """Read a setting from the environment, or stop with a clear message."""
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"{name} is not set. Put it in the .env file "
            "(on your computer) or in Render's Environment settings.")
    return value


# --- Secret key ------------------------------------------------------------
# Flask signs the login cookie with this key, so nobody can fake being
# logged in. Like the database password, it is secret and lives in .env.
app.config["SECRET_KEY"] = required_setting("SECRET_KEY")

# --- Database connection ---------------------------------------------------
# DATABASE_URL is the database's address, user name and password in one line:
#   postgresql://USER:PASSWORD@HOST/DATABASE
# It is secret, so it is never written in the code itself.
database_url = required_setting("DATABASE_URL")

# Render gives "postgresql://..." (or the older "postgres://..."), but
# SQLAlchemy needs to be told to use the psycopg driver: "postgresql+psycopg://".
database_url = database_url.replace("postgres://", "postgresql://", 1)
database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
# pool_pre_ping checks a saved connection still works before using it.
# Render closes connections that sit unused, so this avoids errors.
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
# The biggest request Flask accepts: a 5 MB photo plus the rest of the form.
# Anything bigger is stopped before it's read ("413 Content Too Large").
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES + 1024 * 1024

db.init_app(app)

# Flask-Migrate: changes the tables to match models.py, using the
# step-by-step scripts in the "migrations" folder.
migrate = Migrate(app, db)

# CSRF protection: every form gets a hidden secret token, and a POST
# without the right token is refused. This stops another website from
# tricking your browser into pressing "Delete" while you're logged in.
csrf = CSRFProtect(app)

# --- Logging in --------------------------------------------------------------
login_manager = LoginManager(app)
# Where to send someone who isn't logged in but tries a protected page.
login_manager.login_view = "login"
login_manager.login_message = "Please log in to change members."


@login_manager.user_loader
def load_user(user_id):
    # Flask-Login keeps only the user's id in the cookie. On each request
    # it calls this to turn the id back into a User from the database.
    return db.session.get(User, int(user_id))


def prepare_database():
    """Bring the tables up to date (run any new migrations), then add the
    starting members if the table is empty.

    Called by gunicorn when Render starts the app (gunicorn.conf.py), so
    new migrations are applied at the moment the new code goes live.

    NOT called by "python hello.py": your computer and Render share one
    database, so a migration run from here would change the live database
    before Render has the code that matches it (and the live site would
    fail on its next restart). Locally, apply migrations deliberately with
        python -m flask --app hello db upgrade
    and upload the code straight afterwards.
    """
    with app.app_context():
        if database_is_newer_than_code():
            # The shared database already has a migration this code doesn't
            # know (it was applied from your computer before uploading).
            # Skip upgrading instead of crashing. This is safe while the
            # new migration only ADDS things, as ours do.
            app.logger.warning(
                "The database is at a newer migration than this code knows. "
                "Skipping 'db upgrade'; upload the new code to match.")
        else:
            upgrade()           # same as: flask db upgrade
        add_starting_members()
        # Close the connections used here, so the web server starts fresh.
        db.session.remove()
        db.engine.dispose()


def database_is_newer_than_code():
    """True if the database's migration (in its alembic_version table) is
    one that isn't in this code's migrations folder."""
    scripts = ScriptDirectory.from_config(migrate.get_config())
    with db.engine.connect() as connection:
        current = MigrationContext.configure(connection).get_current_revision()
    if current is None:
        return False            # an empty database: nothing applied yet
    try:
        scripts.get_revision(current)
        return False            # we know this migration
    except CommandError:
        return True             # unknown: it must be newer than this code


# --- Command to create a login -----------------------------------------------
# Run in the terminal:  python -m flask --app hello create-user madhu
# It asks for a password (hidden as you type). Running it again for the
# same user name changes that user's password.
@app.cli.command("create-user")
@click.argument("username")
@click.password_option()
def create_user(username, password):
    if len(password) < 8:
        raise click.ClickException("Use at least 8 characters.")
    user = User.query.filter_by(username=username).first()
    if user is None:
        user = User(username=username)
        db.session.add(user)
        message = f"Created user {username}."
    else:
        message = f"Changed the password for {username}."
    user.set_password(password)
    db.session.commit()
    click.echo(message)


# --- Command to scrape the books (and products) into the database ------------
# Run in the terminal:  python -m flask --app hello load-data
# It takes about a minute. Run it again any time to refresh the data.
# (The Quotes page was removed; quotes already saved are left as they are.)
@app.cli.command("load-data")
def load_data_command():
    categories, book_lists = scrape_everything(echo=click.echo)
    counts = save_everything(categories, book_lists)
    click.echo("Saved {topics} topics and {books} books.".format(**counts))
    load_products_command.callback()     # and the products too


# --- Command to download the products into the database ----------------------
# Run in the terminal:  python -m flask --app hello load-products
# It takes a few seconds (one request to DummyJSON's API).
@app.cli.command("load-products")
def load_products_command():
    click.echo("Downloading the products from DummyJSON...")
    counts = save_products(*fetch_products())
    click.echo("Saved {topics} product topics and {products} products."
               .format(**counts))

@app.route("/")
def index():
    # The landing page: visiting the site's plain address opens Books.
    return redirect(url_for("books"))

@app.route("/hello")
def hello():
    return "Hello World!"


# --- Installable app (PWA) ------------------------------------------------------
# Three files make the site installable on a phone's home screen:
#   /manifest.webmanifest  the app's name, icon and colours
#   /sw.js                 the service worker (see static/sw.js)
#   /offline               the page shown when there's no internet
# base.html links to the manifest and starts the service worker.

@app.route("/manifest.webmanifest")
def web_manifest():
    return send_from_directory(app.static_folder, "manifest.webmanifest",
                               mimetype="application/manifest+json")


@app.route("/sw.js")
def service_worker():
    # Served from the top of the site (not /static/) so it may control
    # every page. no-cache: browsers check for a new version each time.
    response = send_from_directory(app.static_folder, "sw.js",
                                   mimetype="application/javascript")
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.route("/offline")
def offline():
    return render_template("offline.html")

# --- Members -----------------------------------------------------------------

# A simple email check: something@something.something, with no spaces.
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def check_member(name, email="", bio=""):
    """Return an error message if the typed details aren't allowed,
    or None if they're fine."""
    if not name:
        return "Please type a name."
    if len(name) > 50:
        return "Names can be at most 50 characters."
    if "/" in name:
        # A "/" would break the member's page address, /members/<name>/
        return 'Names can\'t contain "/".'
    if email and (len(email) > 120 or not EMAIL_PATTERN.match(email)):
        return "That doesn't look like an email address."
    if len(bio) > 500:
        return "The bio can be at most 500 characters."
    return None


@app.route("/members")
def members():
    # SELECT * FROM members ORDER BY id   (oldest first, newest last)
    member_list = Member.query.order_by(Member.id).all()
    return render_template("members.html", members=member_list)


def read_member_form():
    """What was typed in the member form. .strip() removes spaces from the
    start and end."""
    return {"name": request.form.get("name", "").strip(),
            "email": request.form.get("email", "").strip(),
            "bio": request.form.get("bio", "").strip(),
            # A chosen photo file (empty filename = none chosen), and the
            # "Remove photo" tick box.
            "photo": request.files.get("photo"),
            "remove_photo": request.form.get("remove_photo") == "1"}


def member_form_values(member):
    """A member's saved details as text for the form ("" for no value)."""
    return {"name": member.name, "email": member.email or "",
            "bio": member.bio or ""}


def save_member(member, form):
    """Check the typed details and save them. Used by both Add and Edit.

    A brand-new member has no id yet, so it's added: INSERT INTO members ...
    An existing member is changed:              UPDATE members SET ... WHERE id = ...
    """
    is_new = member.id is None
    error = check_member(form["name"], form["email"], form["bio"])

    # A new photo: checked and shrunk to a thumbnail before anything is saved.
    thumbnail = None
    upload = form.get("photo")
    if not error and upload is not None and upload.filename:
        try:
            thumbnail = make_thumbnail(upload)
        except PhotoError as problem:
            error = str(problem)

    if not error:
        member.name = form["name"]
        # Empty boxes are saved as NULL ("no value") rather than "".
        member.email = form["email"] or None
        member.bio = form["bio"] or None
        if thumbnail is not None:
            member.photo = thumbnail
            member.photo_updated_at = datetime.now(timezone.utc)
        elif form.get("remove_photo"):
            member.photo = None
            member.photo_updated_at = None
        if is_new:
            db.session.add(member)
        try:
            db.session.commit()
            # Saved: show the member's page. (Redirecting after a POST means
            # refreshing the page doesn't send the form a second time.)
            return redirect(url_for("getMember", name=member.name))
        except IntegrityError:
            # The database refused it because the name is already used
            # (the column is unique=True). Undo the failed attempt.
            db.session.rollback()
            error = f'"{form["name"]}" is already a member.'

    # Something was wrong: show the form again, with what was typed.
    return render_template("member_form.html",
                           member=None if is_new else member,
                           form=form, error=error), 400


@app.route("/members/add", methods=["GET", "POST"])
@login_required   # Not logged in? Flask-Login sends you to the login page.
def add_member():
    if request.method == "GET":
        # An empty form. member=None tells the page it's "Add", not "Edit".
        return render_template("member_form.html", member=None,
                               form={"name": "", "email": "", "bio": ""})
    # joined_on is left out: the database fills in today's date.
    return save_member(Member(), read_member_form())


@app.route("/members/<int:member_id>/edit", methods=["GET", "POST"])
@login_required
def edit_member(member_id):
    # Find the member by id, or show "404 Not Found" if there isn't one.
    member = db.get_or_404(Member, member_id)
    if request.method == "GET":
        # The form, filled in with the member's current details.
        return render_template("member_form.html", member=member,
                               form=member_form_values(member))
    return save_member(member, read_member_form())


@app.route("/members/<int:member_id>/photo.jpg")
def member_photo(member_id):
    """A member's photo. Its address includes ?v=<when it changed>, so the
    browser can keep it for a year: a new photo gets a new address."""
    member = db.get_or_404(Member, member_id)
    if not member.has_photo or not member.photo:
        abort(404)
    response = make_response(member.photo)
    response.headers["Content-Type"] = "image/jpeg"
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


# --- My photo (the logged-in user's thumbnail, top right of every page) -------

@app.route("/account/photo", methods=["GET", "POST"])
@login_required
def my_photo():
    """Upload, change or remove your own photo."""
    error = None
    if request.method == "POST":
        upload = request.files.get("photo")
        if request.form.get("remove_photo") == "1":
            current_user.photo = None
            current_user.photo_updated_at = None
            db.session.commit()
            flash("Your photo was removed.")
            return redirect(url_for("my_photo"))
        if upload is None or not upload.filename:
            error = "Please choose a photo first."
        else:
            try:
                current_user.photo = make_thumbnail(upload)
            except PhotoError as problem:
                error = str(problem)
            else:
                current_user.photo_updated_at = datetime.now(timezone.utc)
                db.session.commit()
                flash("Your photo was saved.")
                return redirect(url_for("my_photo"))
    return render_template("my_photo.html", error=error), 400 if error else 200


@app.route("/account/photo.jpg")
@login_required
def my_photo_file():
    """Your own photo: only you can see it, so the browser may keep it but
    shared caches may not ("private")."""
    if not current_user.has_photo or not current_user.photo:
        abort(404)
    response = make_response(current_user.photo)
    response.headers["Content-Type"] = "image/jpeg"
    response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    return response


@app.errorhandler(413)
def upload_too_big(error):
    """A request over MAX_CONTENT_LENGTH (a huge photo): back to the form
    with a message, instead of a bare error page."""
    flash("That file is too big: photos can be at most 5 MB.")
    return redirect(request.path)


@app.route("/members/<int:member_id>/delete", methods=["POST"])
@login_required
def delete_member(member_id):
    member = db.get_or_404(Member, member_id)

    # DELETE FROM members WHERE id = ...
    db.session.delete(member)
    db.session.commit()
    return redirect(url_for("members"))


@app.route("/members/<string:name>/")
def getMember(name):
    # SELECT * FROM members WHERE name = ... ; 404 if nobody has that name.
    member = Member.query.filter_by(name=name).first_or_404()
    return render_template("member.html", member=member)


# --- Log in and log out ---------------------------------------------------------

def is_safe_next(target):
    """Only follow "next" links to pages on this site, such as /members.
    Otherwise a link like /login?next=https://evil.example could send
    people to another website after logging in."""
    return (bool(target) and target.startswith("/")
            and not target.startswith("//") and "\\" not in target)


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("members"))

    next_page = request.args.get("next", "")
    if request.method == "GET":
        return render_template("login.html", username="")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    user = User.query.filter_by(username=username).first()

    # The same message for "no such user" and "wrong password", so the
    # page doesn't tell a stranger which user names exist.
    if user is None or not user.check_password(password):
        return render_template("login.html", username=username,
                               error="Wrong user name or password."), 401

    login_user(user)   # Puts the user's id in the signed login cookie.
    return redirect(next_page if is_safe_next(next_page)
                    else url_for("members"))


# User names: 3 to 50 letters, digits, dots, dashes or underscores.
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{3,50}$")


def check_registration(username, password, confirm):
    """Return an error message, or None if the new account is fine."""
    if not USERNAME_PATTERN.match(username):
        return ("User names need 3 to 50 characters: letters, numbers, "
                "dots (.), dashes (-) or underscores (_).")
    if len(password) < 8:
        return "Passwords need at least 8 characters."
    if password != confirm:
        return "The two passwords don't match."
    # func.lower compares without capitals, so "Madhu" and "madhu"
    # can't both be registered.
    taken = User.query.filter(
        func.lower(User.username) == username.lower()).first()
    if taken:
        return "That user name is taken. Please choose another."
    return None


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("members"))
    if request.method == "GET":
        return render_template("register.html", username="")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    confirm = request.form.get("confirm", "")

    error = check_registration(username, password, confirm)
    if not error:
        user = User(username=username)
        user.set_password(password)   # only the hash is saved
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            # Someone took the name a moment ago (between check and save).
            db.session.rollback()
            error = "That user name is taken. Please choose another."

    if error:
        return render_template("register.html", username=username,
                               error=error), 400

    # Log the new user straight in, and say hello on the next page.
    login_user(user)
    flash(f"Welcome, {username}! You can now add, edit and delete members.")
    return redirect(url_for("members"))


@app.route("/logout", methods=["POST"])
def logout():
    logout_user()
    return redirect(url_for("members"))


# --- Searching -----------------------------------------------------------------

def read_search():
    """The text typed in a page's search box (?q=...), trimmed."""
    return request.args.get("q", "").strip()[:100]


def contains(text):
    """A LIKE pattern meaning "contains this text".

    In SQL, LIKE '%love%' matches any text with "love" inside: % means
    "anything here". But a typed % or _ would also count as a wildcard,
    so we put a backslash before them to make them ordinary characters.
    """
    for special in ("\\", "%", "_"):
        text = text.replace(special, "\\" + special)
    return f"%{text}%"


@app.template_filter("highlight")
def highlight(text, word):
    """Jinja filter: wrap each place the word appears in <mark>...</mark>,
    which browsers show highlighted. Used as {{ book.title | highlight(q) }}.

    The text is split at the word ("(...)" keeps the matches in the list):
        "All you need is love" -> ["All you need is ", "love", ""]
    Every piece is escaped, so text can never turn into HTML by accident.
    """
    if not word:
        return text
    pieces = re.split(f"({re.escape(word)})", text, flags=re.IGNORECASE)
    return Markup("").join(
        Markup("<mark>{}</mark>").format(piece) if i % 2 else piece
        for i, piece in enumerate(pieces))


# --- Books ---------------------------------------------------------------------

@app.route("/books")
def books():
    q = read_search()
    if q:
        # Search all book titles. ilike is a LIKE that ignores capitals.
        # SELECT * FROM books JOIN categories ON ...
        #   WHERE books.title ILIKE '%...%' ORDER BY books.title
        found = (Book.query.join(Category)
                 .filter(Book.title.ilike(contains(q), escape="\\"))
                 .order_by(Book.title).all())
        return render_template("books.html", q=q, found=found,
                               fav_ids=favourite_ids("books"),
                               ratings=review_summaries("book", [b.id for b in found]))

    # The topics, each with how many books it has, in ONE query:
    # SELECT categories.*, COUNT(books.id) FROM categories
    #   LEFT JOIN books ON books.category_id = categories.id
    #   GROUP BY categories.id ORDER BY categories.id
    # (LEFT JOIN keeps a topic even if it has no books: its count is 0.)
    topics = (db.session.query(Category, func.count(Book.id))
              .outerjoin(Book).group_by(Category.id)
              .order_by(Category.id).all())
    return render_template("books.html", q=q, topics=topics)


@app.route("/books/<string:slug>/")
def book_category(slug):
    # SELECT * FROM categories WHERE slug = ... ; 404 if there isn't one.
    category = Category.query.filter_by(slug=slug).first_or_404()
    # category.books follows the link to this topic's books.
    return render_template("book_category.html",
                           category=category, books=category.books,
                           fav_ids=favourite_ids("books"),
                           ratings=review_summaries("book", [b.id for b in category.books]))


# --- Products --------------------------------------------------------------------

@app.route("/products")
def products():
    q = read_search()
    if q:
        # Products whose title, brand or topic contains the search words.
        pattern = contains(q)
        found = (Product.query.join(ProductCategory)
                 .filter(or_(Product.title.ilike(pattern, escape="\\"),
                             Product.brand.ilike(pattern, escape="\\"),
                             ProductCategory.name.ilike(pattern, escape="\\")))
                 .order_by(Product.title).all())
        return render_template("products.html", q=q, found=found,
                               ratings=review_summaries("product", [p.id for p in found]))

    # The topics with their number of products, as on the Books page.
    topics = (db.session.query(ProductCategory, func.count(Product.id))
              .outerjoin(Product).group_by(ProductCategory.id)
              .order_by(ProductCategory.name).all())
    return render_template("products.html", q=q, topics=topics)


@app.route("/products/<string:slug>/")
def product_category(slug):
    category = ProductCategory.query.filter_by(slug=slug).first_or_404()
    return render_template("product_category.html", category=category,
                           products=category.products,
                           ratings=review_summaries("product", [p.id for p in category.products]))


@app.route("/product/<int:product_id>")
def product_detail(product_id):
    product = db.get_or_404(Product, product_id)
    # The title in quotes (YouTube prefers videos with those exact words),
    # with the brand in front unless the title already has it:
    #   Apple "iPhone 9" review      but      "Apple AirPods" review
    query = f'"{main_title(product.title)}" review'
    if product.brand and product.brand.lower() not in product.title.lower():
        query = f"{product.brand} {query}"
    return render_template("product.html", product=product,
                           videos=videos_for("product", product.id, query, product.title),
                           **review_details("product", product.id))


@app.route("/book/<int:book_id>")
def book_detail(book_id):
    book = db.get_or_404(Book, book_id)
    # e.g. "The Great Railway Bazaar" book review
    query = f'"{main_title(book.title)}" book review'
    return render_template("book.html", book=book,
                           fav_ids=favourite_ids("books"),
                           videos=videos_for("book", book.id, query, book.title),
                           **review_details("book", book.id))


# --- YouTube videos ----------------------------------------------------------------

VIDEOS_KEPT_FOR = timedelta(days=30)   # YouTube's rule for saved API data


def videos_for(kind, item_id, query, title):
    """The YouTube videos to show on a book's or product's page.

    The first visitor's page asks YouTube (100 units of the daily quota)
    for 10 results, keeps up to 6 whose titles contain the item's title
    (pick_videos), and saves them; everyone after that gets the saved
    copy, until it's 30 days old or the search words change. Without
    YOUTUBE_API_KEY, or if YouTube fails, the page just shows no videos:
    they're a nice extra, never a reason for the page to break.
    """
    column = ItemVideos.book_id if kind == "book" else ItemVideos.product_id
    saved = ItemVideos.query.filter(column == item_id).first()
    now = datetime.now(timezone.utc)
    still_fresh = False
    if saved is not None:
        fetched_at = saved.fetched_at
        if fetched_at.tzinfo is None:         # SQLite forgets the time zone
            fetched_at = fetched_at.replace(tzinfo=timezone.utc)
        still_fresh = now - fetched_at < VIDEOS_KEPT_FOR
        if still_fresh and saved.search == query:
            return saved.videos               # fresh and same search: no API call

    # Saved videos under 30 days old may still be shown if a new search
    # can't be made (no key, or YouTube failing).
    fallback = saved.videos if still_fresh else []
    if not youtube_enabled():
        return fallback
    try:
        videos = pick_videos(search_videos(query), title)
    except YouTubeError as error:
        app.logger.warning("No YouTube videos for %s %s: %s", kind, item_id, error)
        return fallback

    if saved is None:
        saved = ItemVideos(**{f"{kind}_id": item_id})
        db.session.add(saved)
    saved.videos = videos                     # [] is saved too: "none found"
    saved.fetched_at = now
    saved.search = query
    try:
        db.session.commit()
    except IntegrityError:
        # Two people opened the page at the same moment and both searched;
        # the other one's copy is already saved. Ours is just as good.
        db.session.rollback()
    return videos


# --- Reviews ---------------------------------------------------------------------
# One table holds the reviews of books AND products. Which column links a
# review to its item depends on the kind:
REVIEW_COLUMNS = {"book": Review.book_id, "product": Review.product_id}
REVIEW_ITEMS = {"book": Book, "product": Product}
MAX_COMMENT = 1000


def review_summaries(kind, item_ids):
    """The average stars and number of reviews for many items at once, as
    {item_id: (average, count)}, in ONE query:
        SELECT book_id, AVG(rating), COUNT(id) FROM reviews
          WHERE book_id IN (...) GROUP BY book_id
    Items without reviews aren't in the dictionary."""
    column = REVIEW_COLUMNS[kind]
    if not item_ids:
        return {}
    rows = (db.session.query(column, func.avg(Review.rating), func.count(Review.id))
            .filter(column.in_(item_ids)).group_by(column).all())
    return {item_id: (float(average), count) for item_id, average, count in rows}


def buyers_of(kind, item_id):
    """The ids of users who have a placed (not just awaiting payment)
    order containing this item: their reviews get a "Bought it" badge."""
    column = OrderItem.book_id if kind == "book" else OrderItem.product_id
    rows = (db.session.query(Order.user_id).join(OrderItem)
            .filter(column == item_id, Order.status != AWAITING_PAYMENT)
            .distinct().all())
    return {user_id for (user_id,) in rows}


def review_details(kind, item_id):
    """Everything a book or product page needs to show its reviews."""
    column = REVIEW_COLUMNS[kind]
    reviews = (Review.query.filter(column == item_id)
               .order_by(Review.created_at.desc(), Review.id.desc()).all())
    mine = None
    if current_user.is_authenticated:
        mine = next((r for r in reviews if r.user_id == current_user.id), None)
    count = len(reviews)
    average = sum(r.rating for r in reviews) / count if count else None
    return {"review_kind": kind, "review_item_id": item_id,
            "reviews": reviews, "my_review": mine,
            "review_count": count, "review_average": average,
            "buyer_ids": buyers_of(kind, item_id),
            "max_comment": MAX_COMMENT}


def item_page(kind, item_id):
    """The address of a book's or product's page, at its reviews."""
    endpoint = "book_detail" if kind == "book" else "product_detail"
    return url_for(endpoint, **{f"{kind}_id": item_id}) + "#reviews"


@app.route("/reviews/<any(book, product):kind>/<int:item_id>", methods=["POST"])
@login_required
def save_review(kind, item_id):
    """Write a review, or change your own: one per person per item."""
    db.get_or_404(REVIEW_ITEMS[kind], item_id)
    try:
        rating = int(request.form.get("rating", ""))
    except ValueError:
        rating = 0
    comment = request.form.get("comment", "").strip()
    if not 1 <= rating <= 5:
        flash("Please choose from 1 to 5 stars.")
        return redirect(item_page(kind, item_id))
    if len(comment) > MAX_COMMENT:
        flash(f"Please keep your review to {MAX_COMMENT} characters.")
        return redirect(item_page(kind, item_id))

    column = REVIEW_COLUMNS[kind]
    review = Review.query.filter(column == item_id,
                                 Review.user_id == current_user.id).first()
    if review is None:
        review = Review(user_id=current_user.id, **{f"{kind}_id": item_id})
        db.session.add(review)
        message = "Thank you for your review!"
    else:
        review.updated_at = datetime.now(timezone.utc)
        message = "Your review was updated."
    review.rating = rating
    review.comment = comment or None
    try:
        db.session.commit()
    except IntegrityError:
        # Two clicks at once could both try to add a review; the
        # database's one-per-person rule stops the second.
        db.session.rollback()
        message = "You've already reviewed this."
    flash(message)
    return redirect(item_page(kind, item_id))


@app.route("/reviews/<int:review_id>/delete", methods=["POST"])
@login_required
def delete_review(review_id):
    """Delete your own review. Admins can delete anyone's (moderation)."""
    review = db.get_or_404(Review, review_id)
    if review.user_id != current_user.id and not current_user.is_admin:
        abort(403)
    kind = "book" if review.book_id is not None else "product"
    item_id = review.book_id if kind == "book" else review.product_id
    db.session.delete(review)
    db.session.commit()
    flash("The review was deleted.")
    return redirect(item_page(kind, item_id))


# --- Stocks (company financials from the SEC) ----------------------------------------

STOCK_FACTS_KEPT_FOR = timedelta(days=7)
POPULAR_TICKERS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "JPM"]


@app.template_filter("usd")
def usd(amount):
    """Big amounts made readable: 394328000000 -> "$394.3B".
    None (not reported) -> "–". Negative numbers keep their minus sign."""
    if amount is None:
        return "–"
    sign = "-" if amount < 0 else ""
    amount = abs(amount)
    for size, letter in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if amount >= size:
            return f"{sign}${amount / size:.1f}{letter}"
    return f"{sign}${amount:,.0f}"


@app.template_filter("count_short")
def count_short(number):
    """14840390000 -> "14.84B" (for numbers of shares)."""
    if number is None:
        return "–"
    for size, letter in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(number) >= size:
            return f"{number / size:.2f}{letter}"
    return f"{number:,}"


@app.route("/stocks")
def stocks():
    q = read_search()
    found, error = [], None
    if q:
        try:
            found = sec.search_companies(q)
        except sec.SECError as problem:
            app.logger.warning("SEC search failed: %s", problem)
            error = "The SEC's company list couldn't be loaded just now. Please try again."
        # Typed an exact ticker (AAPL)? Go straight to its page.
        if found and found[0]["ticker"] == q.upper():
            return redirect(url_for("stock_detail", ticker=found[0]["ticker"]))
    recent = StockFacts.query.order_by(StockFacts.fetched_at.desc()).limit(12).all()
    return render_template("stocks.html", q=q, found=found, error=error,
                           popular=POPULAR_TICKERS, recent=recent)


@app.route("/stocks/<string:ticker>")
def stock_detail(ticker):
    ticker = ticker.upper()
    if not sec.TICKER_PATTERN.match(ticker):
        abort(404)
    saved = StockFacts.query.filter_by(ticker=ticker).first()
    now = datetime.now(timezone.utc)
    if saved is not None:
        fetched_at = saved.fetched_at
        if fetched_at.tzinfo is None:          # SQLite forgets the time zone
            fetched_at = fetched_at.replace(tzinfo=timezone.utc)
        if now - fetched_at < STOCK_FACTS_KEPT_FOR:
            return render_template("stock.html", stock=saved, data=saved.data)

    # Not saved, or over a week old: ask the SEC.
    try:
        company = sec.find_company(ticker)
        if company is None:
            abort(404)
        data = sec.company_financials(company)
    except sec.SECError as problem:
        app.logger.warning("SEC data for %s failed: %s", ticker, problem)
        if saved is not None:                  # an old copy beats nothing
            flash("Showing saved figures: the SEC couldn't be reached just now.")
            return render_template("stock.html", stock=saved, data=saved.data)
        return render_template("stock.html", stock=None, ticker=ticker,
                               error=str(problem)), 503

    # One row per company (cik): GOOGL and GOOG share Alphabet's row.
    cik = int(company["cik"])
    if saved is None:
        saved = StockFacts.query.filter_by(cik=cik).first()
    if saved is None:
        saved = StockFacts(cik=cik)
        db.session.add(saved)
    saved.ticker = company["ticker"]
    saved.name = data["name"][:200]
    saved.exchange = company.get("exchange")
    saved.data = data
    saved.fetched_at = now
    # What the page shows, read before saving (a failed save empties "saved").
    stock = {"ticker": saved.ticker, "name": saved.name,
             "exchange": saved.exchange, "cik": cik}
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()                  # saved at the same moment by someone else
    return render_template("stock.html", stock=stock, data=data)


# --- India stocks (prices and financials from Yahoo Finance) -------------------------

# Prices change every day, so a saved copy is kept for a day only.
INDIA_KEPT_FOR = timedelta(days=1)
POPULAR_INDIA = ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS",
                 "ICICIBANK.NS", "BHARTIARTL.NS", "ITC.NS", "SBIN.NS"]


def indian_grouping(whole):
    """Digits grouped the Indian way: 1057219 -> "10,57,219"
    (the last three digits, then pairs)."""
    text = str(whole)
    head, tail = text[:-3], text[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail])


@app.template_filter("inr")
def inr(amount, exact=False):
    """Rupees, as Indian finance pages write them: big amounts in crore
    (1 crore = 1,00,00,000): 10572190000000 -> "₹10,57,219 Cr".
    exact=True (share prices): 2670.1 -> "₹2,670.10"."""
    if amount is None:
        return "–"
    sign = "-" if amount < 0 else ""
    amount = abs(amount)
    if not exact and amount >= 1e9:               # 100 crore and up
        return f"{sign}₹{indian_grouping(round(amount / 1e7))} Cr"
    if not exact and amount >= 1e7:
        return f"{sign}₹{amount / 1e7:.1f} Cr"
    whole, paise = f"{amount:.2f}".split(".")
    return f"{sign}₹{indian_grouping(int(whole))}.{paise}"


@app.template_filter("money")
def money(amount, currency="USD", exact=False):
    """An amount in its own currency: rupees in crore, dollars as "$416.2B".
    (Infosys, for one, reports its results in US dollars.)"""
    if currency == "INR":
        return inr(amount, exact)
    if exact and amount is not None:
        return f"${amount:,.2f}" if currency == "USD" else f"{amount:,.2f} {currency}"
    text = usd(amount)
    return text if currency == "USD" or amount is None else f"{text.replace('$', '')} {currency}"


def is_fresh(saved, kept_for):
    fetched_at = saved.fetched_at
    if fetched_at.tzinfo is None:          # SQLite forgets the time zone
        fetched_at = fetched_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - fetched_at < kept_for


@app.route("/india-stocks")
def india_stocks():
    q = read_search()
    found, error = [], None
    if q:
        try:
            found = india.search_companies(q)
        except india.IndiaError as problem:
            app.logger.warning("Yahoo search failed: %s", problem)
            error = f"Sorry, the search didn't work: {problem}."
        # Typed a symbol (TCS, or TCS.BO)? Go straight to its page.
        symbol = india.normalise_symbol(q)
        if any(company["symbol"] == symbol for company in found):
            return redirect(url_for("india_stock_detail", symbol=symbol))
    recent = IndiaStock.query.order_by(IndiaStock.fetched_at.desc()).limit(12).all()
    return render_template("india_stocks.html", q=q, found=found, error=error,
                           popular=POPULAR_INDIA, recent=recent)


@app.route("/india-stocks/<string:symbol>")
def india_stock_detail(symbol):
    if symbol != symbol.upper() or "." not in symbol:
        # /india-stocks/tcs -> /india-stocks/TCS.NS (the NSE unless .BO is given)
        return redirect(url_for("india_stock_detail", symbol=india.normalise_symbol(symbol)))
    if not india.SYMBOL_PATTERN.match(symbol):
        abort(404)
    saved = IndiaStock.query.filter_by(symbol=symbol).first()
    if saved is not None and is_fresh(saved, INDIA_KEPT_FOR):
        return render_template("india_stock.html", stock=saved, data=saved.data)

    # Not saved, or over a day old: ask Yahoo.
    try:
        data = india.company_financials(symbol)
    except india.IndiaError as problem:
        app.logger.warning("Yahoo data for %s failed: %s", symbol, problem)
        if saved is not None:                  # an old copy beats nothing
            flash("Showing saved figures: Yahoo Finance couldn't be reached just now.")
            return render_template("india_stock.html", stock=saved, data=saved.data)
        return render_template("india_stock.html", stock=None, symbol=symbol,
                               error=str(problem)), 503
    if data is None:
        abort(404)

    if saved is None:
        saved = IndiaStock(symbol=symbol)
        db.session.add(saved)
    saved.name = data["name"][:200]
    saved.exchange = data["exchange"]
    saved.data = data
    saved.fetched_at = datetime.now(timezone.utc)
    # What the page shows, read before saving (a failed save empties "saved").
    stock = {"symbol": symbol, "name": saved.name, "exchange": saved.exchange}
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()                  # saved at the same moment by someone else
    return render_template("india_stock.html", stock=stock, data=data)


# --- Favourites -----------------------------------------------------------------

def favourite_ids(kind):
    """The ids of the logged-in user's favourite "books", as a set, so a
    page can show a full heart for each one: {17, 240, ...}.
    Nobody logged in means no favourites.
    (Favourite quotes are still in the database, but the Quotes page was
    removed, so they aren't shown.)"""
    if not current_user.is_authenticated or kind != "books":
        return set()
    return {book.id for book in current_user.favourite_books}


def toggle_favourite(favourites, item):
    """Save the item as a favourite, or un-save it if it already is one.

    favourites is a list such as current_user.favourite_books. append()
    adds a row to the link table:   INSERT INTO favourite_books ...
    remove() deletes that row:      DELETE FROM favourite_books WHERE ...
    """
    if item in favourites:
        favourites.remove(item)
    else:
        favourites.append(item)
    db.session.commit()

    # Go back to the page the heart was clicked on (sent in the form).
    next_page = request.form.get("next", "")
    return redirect(next_page if is_safe_next(next_page)
                    else url_for("favourites"))


@app.route("/books/<int:item_id>/favourite", methods=["POST"])
@login_required
def toggle_book_favourite(item_id):
    return toggle_favourite(current_user.favourite_books,
                            db.get_or_404(Book, item_id))


@app.route("/favourites")
@login_required
def favourites():
    # Everything on this page is a favourite, so every heart is full.
    return render_template(
        "favourites.html",
        books=current_user.favourite_books,
        book_fav_ids={b.id for b in current_user.favourite_books},
        ratings=review_summaries("book", [b.id for b in current_user.favourite_books]))


# --- Admins --------------------------------------------------------------------

def admin_required(view):
    """Like @login_required, but the user must also be an admin.

    A "decorator" wraps a view function in extra checks. Anyone else
    gets "403 Forbidden".
    """
    @wraps(view)            # keeps the view's name, which url_for needs
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


# Run in the terminal:  python -m flask --app hello make-admin madhu.kola
@app.cli.command("make-admin")
@click.argument("username")
def make_admin(username):
    user = User.query.filter_by(username=username).first()
    if user is None:
        raise click.ClickException(f"There is no user called {username}.")
    user.is_admin = True
    db.session.commit()
    click.echo(f"{username} is now an admin.")


# Run in the terminal:  python -m flask --app hello send-test-email you@example.com
@app.cli.command("send-test-email")
@click.argument("to")
def send_test_email_command(to):
    from emails import send_email
    with app.test_request_context():
        sent = send_email(to, "Test email from Flask Hello",
                          "Hello!\n\nIf you can read this, the shop's emails work.\n")
    click.echo("Sent! Check the inbox (and the Spam folder)." if sent
               else "Not sent: see the message above.")


# --- Shop: the cart -------------------------------------------------------------------

MAX_QUANTITY = 10   # the most of one book or product per order

# The cart has two kinds of line: books and products. For each kind:
# (its cart table, the thing being bought, the cart table's column for it).
CART_KINDS = {
    "book": (CartItem, Book, "book_id"),
    "product": (ProductCartItem, Product, "product_id"),
}


@app.context_processor
def cart_count():
    """Makes {{ cart_count }} available in every template, for the menu's
    "Cart (3)". A context processor runs before each page is drawn."""
    if not current_user.is_authenticated:
        return {"cart_count": 0}
    # SELECT SUM(quantity) FROM cart_items WHERE user_id = ...
    # and the same for product_cart_items, added together.
    count = 0
    for table, _, _ in CART_KINDS.values():
        count += (db.session.query(func.coalesce(func.sum(table.quantity), 0))
                  .filter(table.user_id == current_user.id).scalar())
    return {"cart_count": count}


def cart_line(kind, item_id):
    """The logged-in user's cart line for this book or product, or None."""
    table, _, _ = CART_KINDS[kind]
    return db.session.get(table, (current_user.id, item_id))


def put_in_cart(kind, item_id, quantity):
    """Add to the cart (as a new line, or onto the line already there),
    never above MAX_QUANTITY. Returns the line."""
    table, _, column = CART_KINDS[kind]
    line = cart_line(kind, item_id)
    if line is None:
        line = table(user_id=current_user.id, quantity=0, **{column: item_id})
        db.session.add(line)
    line.quantity = min(line.quantity + quantity, MAX_QUANTITY)
    return line


def back_to(default):
    """Where to go after a button press: the page it was pressed on (sent
    as "next" in the form), if it's on this site."""
    next_page = request.form.get("next", "")
    return redirect(next_page if is_safe_next(next_page) else default)


# Each route below has two addresses: one for books (as before) and one
# for products. "defaults" fills in kind, so one function serves both:
#   /cart/add/17           -> add_to_cart(kind="book", item_id=17)
#   /cart/add/product/5    -> add_to_cart(kind="product", item_id=5)
# url_for("add_to_cart", kind="product", item_id=5) picks the right one.
@app.route("/cart/add/<int:item_id>", methods=["POST"],
           defaults={"kind": "book"})
@app.route("/cart/add/product/<int:item_id>", methods=["POST"],
           defaults={"kind": "product"})
@login_required
def add_to_cart(kind, item_id):
    _, model, _ = CART_KINDS[kind]
    thing = db.get_or_404(model, item_id)
    if kind == "product" and thing.stock <= 0:
        flash(f'Sorry, "{thing.title}" is out of stock.')
        return back_to(url_for("cart"))

    # Already in the cart? Then add one more instead of a new row.
    line = cart_line(kind, item_id)
    if line is None:
        put_in_cart(kind, item_id, 1)
        flash(f'Added "{thing.title}" to your cart.')
    elif line.quantity < MAX_QUANTITY:
        put_in_cart(kind, item_id, 1)
        flash(f'You now have {line.quantity} of "{thing.title}" in your cart.')
    else:
        flash(f"You can order at most {MAX_QUANTITY} of one {kind}.")
    db.session.commit()
    return back_to(url_for("cart"))


@app.route("/cart")
@login_required
def cart():
    items = current_user.cart_lines
    total = sum((item.line_total for item in items), 0)
    return render_template("cart.html", items=items, total=total,
                           max_quantity=MAX_QUANTITY)


@app.route("/cart/<int:item_id>/update", methods=["POST"],
           defaults={"kind": "book"})
@app.route("/cart/product/<int:item_id>/update", methods=["POST"],
           defaults={"kind": "product"})
@login_required
def update_cart(kind, item_id):
    item = cart_line(kind, item_id) or abort(404)
    try:
        quantity = int(request.form.get("quantity", ""))
    except ValueError:
        quantity = item.quantity        # not a number: leave it as it was
    if quantity <= 0:
        db.session.delete(item)         # 0 means "remove"
    else:
        item.quantity = min(quantity, MAX_QUANTITY)
    db.session.commit()
    return redirect(url_for("cart"))


@app.route("/cart/<int:item_id>/remove", methods=["POST"],
           defaults={"kind": "book"})
@app.route("/cart/product/<int:item_id>/remove", methods=["POST"],
           defaults={"kind": "product"})
@login_required
def remove_from_cart(kind, item_id):
    item = cart_line(kind, item_id) or abort(404)
    db.session.delete(item)
    db.session.commit()
    return redirect(url_for("cart"))


# --- Shop: checkout and orders ----------------------------------------------------

def check_checkout(form):
    """Return an error message, or None if the delivery details are fine."""
    if not 1 <= len(form["ship_name"]) <= 100:
        return "Please type a name (up to 100 characters)."
    if not 5 <= len(form["ship_address"]) <= 300:
        return "Please type an address (5 to 300 characters)."
    if not 2 <= len(form["ship_postcode"]) <= 12:
        return "Please type a postcode (2 to 12 characters)."
    if len(form["email"]) > 120 or not EMAIL_PATTERN.match(form["email"]):
        return "Please type an email address for the confirmation."
    return None


@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    items = current_user.cart_lines
    if not items:
        flash("Your cart is empty.")
        return redirect(url_for("cart"))
    total = sum((item.line_total for item in items), 0)

    if request.method == "GET":
        form = {"ship_name": "", "ship_address": "", "ship_postcode": "",
                "email": current_user.email or ""}
        return render_template("checkout.html", items=items, total=total,
                               form=form, payments_on=payments_enabled())

    form = {key: request.form.get(key, "").strip()
            for key in ("ship_name", "ship_address", "ship_postcode", "email")}
    error = check_checkout(form)
    if error:
        return render_template("checkout.html", items=items, total=total,
                               form=form, error=error,
                               payments_on=payments_enabled()), 400

    # Make the order. The total is worked out HERE, on the server, from
    # the prices in our database: never trust prices sent by a browser.
    # With card payments on, it waits for payment before it's "placed".
    paying_by_card = payments_enabled()
    order = Order(user_id=current_user.id, total=total, **form,
                  status=AWAITING_PAYMENT if paying_by_card else "placed")
    for item in items:
        # Copy the title and price as they are right now, and which book
        # or product it was (book_id=... or product_id=...).
        _, _, column = CART_KINDS[item.kind]
        order.items.append(OrderItem(title=item.title,
                                     unit_price=item.unit_price,
                                     quantity=item.quantity,
                                     **{column: item.item_id}))
    db.session.add(order)
    current_user.email = form["email"]   # remember it for next time
    current_user.cart_items.clear()      # empty the cart: books
    current_user.product_cart_items.clear()   # and products

    # ONE commit: the order, its lines and the emptied cart are saved
    # together. If anything failed, none of it would be saved.
    db.session.commit()

    if paying_by_card:
        return start_card_payment(order)   # off to Stripe's payment page

    send_order_placed(order)
    flash(f"Thank you! Your order #{order.id} has been placed. "
          "A confirmation email is on its way.")
    return redirect(url_for("order_detail", order_id=order.id))


@app.route("/orders")
@login_required
def my_orders():
    return render_template("orders.html", orders=current_user.orders)


def own_order_or_404(order_id, admin_too=False):
    """The order, if it belongs to the logged-in user (or, with
    admin_too=True, if they're an admin). Otherwise "404 Not Found":
    404 rather than 403, so strangers can't even tell the order exists."""
    order = db.get_or_404(Order, order_id)
    if order.user_id != current_user.id and not (admin_too and current_user.is_admin):
        abort(404)
    return order


@app.route("/orders/<int:order_id>")
@login_required
def order_detail(order_id):
    order = own_order_or_404(order_id, admin_too=True)
    return render_template("order_detail.html", order=order,
                           statuses=ORDER_STATUSES,
                           payments_on=payments_enabled())


@app.route("/orders/<int:order_id>/invoice.pdf")
@login_required
def order_invoice(order_id):
    """The "Download invoice" button: a PDF, for paid orders only."""
    order = own_order_or_404(order_id, admin_too=True)
    if order.paid_at is None:
        abort(404)
    response = make_response(invoice_pdf(order))
    response.headers["Content-Type"] = "application/pdf"
    # "attachment": the browser saves the file instead of opening it.
    response.headers["Content-Disposition"] = (
        f'attachment; filename="{invoice_number(order)}.pdf"')
    response.headers["Cache-Control"] = "private, no-store"   # it has an address on it
    return response


# --- Shop: card payments (Stripe test mode) -------------------------------------

def start_card_payment(order):
    """Create a Stripe payment page for the order and send the browser there."""
    # {CHECKOUT_SESSION_ID} is filled in by Stripe when it sends the
    # customer back, so we know which payment to check.
    success_url = (url_for("card_payment_done", order_id=order.id, _external=True)
                   + "?session_id={CHECKOUT_SESSION_ID}")
    cancel_url = url_for("order_detail", order_id=order.id, _external=True)
    try:
        session = create_checkout_session(order, success_url, cancel_url)
    except stripe.StripeError as error:
        app.logger.error("Stripe couldn't start payment for order #%s: %s",
                         order.id, error)
        flash("Sorry, the payment page couldn't be opened. Please try "
              "again in a moment.")
        return redirect(url_for("order_detail", order_id=order.id))

    order.stripe_session_id = session.id
    db.session.commit()
    # 303 "See Other": go to this address with a normal GET.
    return redirect(session.url, code=303)


@app.route("/orders/<int:order_id>/pay", methods=["POST"])
@login_required
def pay_order(order_id):
    """The "Pay now" button, for an order that wasn't paid yet."""
    order = own_order_or_404(order_id)
    if not order.is_awaiting_payment or not payments_enabled():
        return redirect(url_for("order_detail", order_id=order.id))
    return start_card_payment(order)


@app.route("/orders/<int:order_id>/paid")
@login_required
def card_payment_done(order_id):
    """Where Stripe sends the customer back after paying.

    The address says which payment it was (?session_id=...), but anyone
    could type that, so we ask Stripe ourselves whether THIS order was paid.
    """
    order = own_order_or_404(order_id)
    session_id = request.args.get("session_id", "")
    if order.is_awaiting_payment and session_id:
        try:
            session = fetch_checkout_session(session_id)
        except stripe.StripeError as error:
            app.logger.error("Couldn't check payment for order #%s: %s",
                             order.id, error)
            flash("We couldn't check your payment just now. Please refresh "
                  "this page in a moment.")
            return redirect(url_for("order_detail", order_id=order.id))

        if session_paid_for(session, order):
            order.status = "placed"
            order.paid_at = datetime.now(timezone.utc)
            order.stripe_session_id = session.id
            db.session.commit()
            send_order_placed(order)
            flash(f"Thank you! Payment received and order #{order.id} "
                  "placed. A confirmation email is on its way.")
        else:
            flash("The payment wasn't completed. You can try again with "
                  "Pay now.")
    return redirect(url_for("order_detail", order_id=order.id))


@app.route("/orders/<int:order_id>/cancel", methods=["POST"])
@login_required
def cancel_order(order_id):
    """Cancel an unpaid order: its books and products go back in the cart."""
    order = own_order_or_404(order_id)
    if not order.is_awaiting_payment:
        flash("Only orders that haven't been paid can be cancelled.")
        return redirect(url_for("order_detail", order_id=order.id))

    for line in order.items:
        # Skip a line whose book or product no longer exists (its id was
        # emptied when "load-data" removed it).
        if line.book_id is not None:
            put_in_cart("book", line.book_id, line.quantity)
        elif line.product_id is not None:
            put_in_cart("product", line.product_id, line.quantity)
    db.session.delete(order)
    db.session.commit()
    flash(f"Order #{order_id} was cancelled. Its items are back in your cart.")
    return redirect(url_for("cart"))


# --- Shop: admin --------------------------------------------------------------------

@app.route("/admin/orders")
@admin_required
def admin_orders():
    # ?status=shipped shows only shipped orders; no status shows all.
    status = request.args.get("status", "")
    query = Order.query.order_by(Order.id.desc())
    if status:
        query = query.filter_by(status=status)
    return render_template("admin_orders.html", orders=query.all(),
                           statuses=ORDER_STATUSES, chosen=status)


@app.route("/admin/orders/<int:order_id>/status", methods=["POST"])
@admin_required
def change_order_status(order_id):
    order = db.get_or_404(Order, order_id)
    if order.is_awaiting_payment:
        flash(f"Order #{order.id} hasn't been paid yet, so its status "
              "can't be changed.")
        return back_to(url_for("admin_orders"))
    new_status = request.form.get("status", "")
    if new_status not in dict(ORDER_STATUSES):
        abort(400)
    if new_status != order.status:
        order.status = new_status
        order.status_changed_at = datetime.now(timezone.utc)
        db.session.commit()
        send_status_changed(order)      # an email on every change
        flash(f"Order #{order.id} is now: {order.status_label}. "
              "The customer has been emailed.")
    return back_to(url_for("admin_orders"))


# This runs only when you type "python hello.py" on your own computer.
# Online, Render starts the app with gunicorn instead ("gunicorn hello:app"),
# which skips this part, so debug mode is never switched on there.
if __name__ == "__main__":
    # (No prepare_database() here: see its explanation above.)
    app.run(debug=True)    