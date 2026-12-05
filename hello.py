import os

from dotenv import load_dotenv
from flask import Flask, render_template, redirect, url_for, abort, request
from sqlalchemy.exc import IntegrityError

from models import db, Member, create_tables_and_starting_members
from scraper import (get_categories, get_categories_with_previews, get_books,
                     get_quotes, get_authors)

# Read settings from the .env file (on your computer only) into os.environ.
# On Render there is no .env file: the settings are set in the dashboard.
load_dotenv()

app = Flask(__name__)

# --- Database connection ---------------------------------------------------
# DATABASE_URL is the database's address, user name and password in one line:
#   postgresql://USER:PASSWORD@HOST/DATABASE
# It is secret, so it is never written in the code itself.
database_url = os.environ.get("DATABASE_URL")
if not database_url:
    raise RuntimeError(
        "DATABASE_URL is not set. Put it in the .env file "
        "(on your computer) or in Render's Environment settings.")

# Render gives "postgresql://..." (or the older "postgres://..."), but
# SQLAlchemy needs to be told to use the psycopg driver: "postgresql+psycopg://".
database_url = database_url.replace("postgres://", "postgresql://", 1)
database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
# pool_pre_ping checks a saved connection still works before using it.
# Render closes connections that sit unused, so this avoids errors.
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}

db.init_app(app)

# Make sure the members table exists when the app starts.
with app.app_context():
    create_tables_and_starting_members()

@app.route("/")
def index():
    return redirect(url_for("members"))

@app.route("/hello")
def hello():
    return "Hello World!"

def show_members_page(error=None, typed_name=""):
    """Show the Members page, optionally with an error message."""
    # SELECT * FROM members ORDER BY name
    member_list = Member.query.order_by(Member.name).all()
    status = 400 if error else 200   # 400 means "the request had a problem"
    return render_template("members.html", members=member_list,
                           error=error, typed_name=typed_name), status

@app.route("/members")
def members():
    return show_members_page()

@app.route("/members/add", methods=["POST"])
def add_member():
    # request.form holds what was typed into the form.
    # .strip() removes spaces from the start and end.
    name = request.form.get("name", "").strip()

    # Check the name before saving it.
    if not name:
        return show_members_page("Please type a name.")
    if len(name) > 50:
        return show_members_page("Names can be at most 50 characters.", name)
    if "/" in name:
        # A "/" would break the member's page address, /members/<name>/
        return show_members_page('Names can\'t contain "/".', name)

    # INSERT INTO members (name) VALUES (...)
    db.session.add(Member(name=name))
    try:
        db.session.commit()
    except IntegrityError:
        # The database refused it because the name is already used
        # (the column is unique=True). Undo the failed attempt.
        db.session.rollback()
        return show_members_page(f'"{name}" is already a member.', name)

    # After a successful POST, send the browser back to the list.
    # (Then refreshing the page doesn't submit the form a second time.)
    return redirect(url_for("members"))

@app.route("/members/<int:member_id>/delete", methods=["POST"])
def delete_member(member_id):
    # Find the member by id, or show "404 Not Found" if there isn't one.
    member = db.get_or_404(Member, member_id)

    # DELETE FROM members WHERE id = ...
    db.session.delete(member)
    db.session.commit()
    return redirect(url_for("members"))

@app.route("/members/<string:name>/")
def getMember(name):
    # SELECT * FROM members WHERE name = ... ; 404 if nobody has that name.
    member = Member.query.filter_by(name=name).first_or_404()
    return render_template("member.html", name=member.name)

@app.route("/books")
def books():
    # The Books page lists the topics (categories), each with a cover picture.
    category_list = get_categories_with_previews()
    return render_template("books.html", categories=category_list)

@app.route("/books/<string:slug>/")
def book_category(slug):
    # Find the topic whose slug matches the address, e.g. "travel_2".
    # This also checks the slug is a real topic before we use it.
    category = None
    for c in get_categories():
        if c["slug"] == slug:
            category = c

    # Not a real topic: show the "404 Not Found" page.
    if category is None:
        abort(404)

    book_list = get_books(slug)
    return render_template("book_category.html",
                           category=category, books=book_list)

@app.route("/quotes")
def quotes():
    # The Quotes page lists the authors, each with a photo.
    author_list = get_authors(get_quotes())
    return render_template("quotes.html", authors=author_list)

@app.route("/quotes/<string:author_slug>/")
def author_quotes(author_slug):
    # Keep only the quotes by this author (a list comprehension with "if").
    quote_list = [q for q in get_quotes() if q["author_slug"] == author_slug]

    # No quotes means this isn't a real author: show "404 Not Found".
    if not quote_list:
        abort(404)

    # Every quote in the list has the same author, so take the name and
    # photo from the first one.
    author = {"name": quote_list[0]["author"], "image": quote_list[0]["image"]}
    return render_template("author_quotes.html",
                           author=author, quotes=quote_list)

# This runs only when you type "python hello.py" on your own computer.
# Online, Render starts the app with gunicorn instead ("gunicorn hello:app"),
# which skips this part, so debug mode is never switched on there.
if __name__ == "__main__":
    app.run(debug=True)    