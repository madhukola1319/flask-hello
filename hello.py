import os
import re

import click
from dotenv import load_dotenv
from flask import (Flask, render_template, redirect, url_for, request,
                   flash)
from flask_login import (LoginManager, login_user, logout_user,
                         login_required, current_user)
from flask_migrate import Migrate, upgrade
from flask_wtf.csrf import CSRFProtect
from markupsafe import Markup
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from models import (db, Member, User, Category, Book, Author, Quote,
                    add_starting_members)
from load_data import scrape_everything, save_everything

# Read settings from the .env file (on your computer only) into os.environ.
# On Render there is no .env file: the settings are set in the dashboard.
load_dotenv()

app = Flask(__name__)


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

    Called when the server starts: by "python hello.py" (bottom of this file)
    and by gunicorn on Render (gunicorn.conf.py).
    """
    with app.app_context():
        upgrade()               # same as: flask db upgrade
        add_starting_members()
        # Close the connections used here, so the web server starts fresh.
        db.session.remove()
        db.engine.dispose()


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


# --- Command to scrape the books and quotes into the database ----------------
# Run in the terminal:  python -m flask --app hello load-data
# It takes about a minute. Run it again any time to refresh the data.
@app.cli.command("load-data")
def load_data_command():
    scraped = scrape_everything(echo=click.echo)
    counts = save_everything(*scraped)
    click.echo("Saved {topics} topics, {books} books, {authors} authors "
               "and {quotes} quotes.".format(**counts))

@app.route("/")
def index():
    # The landing page: visiting the site's plain address opens Books.
    return redirect(url_for("books"))

@app.route("/hello")
def hello():
    return "Hello World!"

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
            "bio": request.form.get("bio", "").strip()}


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

    if not error:
        member.name = form["name"]
        # Empty boxes are saved as NULL ("no value") rather than "".
        member.email = form["email"] or None
        member.bio = form["bio"] or None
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
    which browsers show highlighted. Used as {{ quote.text | highlight(q) }}.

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
                               fav_ids=favourite_ids("books"))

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
                           fav_ids=favourite_ids("books"))


# --- Quotes --------------------------------------------------------------------

@app.route("/quotes")
def quotes():
    q = read_search()
    if q:
        # Quotes whose text OR author's name contains the search words.
        found = (Quote.query.join(Author)
                 .filter(or_(Quote.text.ilike(contains(q), escape="\\"),
                             Author.name.ilike(contains(q), escape="\\")))
                 .order_by(Author.name, Quote.id).all())
        return render_template("quotes.html", q=q, found=found,
                               fav_ids=favourite_ids("quotes"))

    # The authors, each with their number of quotes (as for the topics).
    authors = (db.session.query(Author, func.count(Quote.id))
               .outerjoin(Quote).group_by(Author.id)
               .order_by(func.lower(Author.name)).all())
    return render_template("quotes.html", q=q, authors=authors)


@app.route("/quotes/<string:author_slug>/")
def author_quotes(author_slug):
    author = Author.query.filter_by(slug=author_slug).first_or_404()
    return render_template("author_quotes.html",
                           author=author, quotes=author.quotes,
                           fav_ids=favourite_ids("quotes"))


# --- Favourites -----------------------------------------------------------------

def favourite_ids(kind):
    """The ids of the logged-in user's favourite "books" or "quotes", as a
    set, so a page can show a full heart for each one: {17, 240, ...}.
    Nobody logged in means no favourites."""
    if not current_user.is_authenticated:
        return set()
    items = (current_user.favourite_books if kind == "books"
             else current_user.favourite_quotes)
    return {item.id for item in items}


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


@app.route("/quotes/<int:item_id>/favourite", methods=["POST"])
@login_required
def toggle_quote_favourite(item_id):
    return toggle_favourite(current_user.favourite_quotes,
                            db.get_or_404(Quote, item_id))


@app.route("/favourites")
@login_required
def favourites():
    # Everything on this page is a favourite, so every heart is full.
    return render_template(
        "favourites.html",
        books=current_user.favourite_books,
        quotes=current_user.favourite_quotes,
        book_fav_ids={b.id for b in current_user.favourite_books},
        quote_fav_ids={q.id for q in current_user.favourite_quotes})


# This runs only when you type "python hello.py" on your own computer.
# Online, Render starts the app with gunicorn instead ("gunicorn hello:app"),
# which skips this part, so debug mode is never switched on there.
if __name__ == "__main__":
    prepare_database()
    app.run(debug=True)    