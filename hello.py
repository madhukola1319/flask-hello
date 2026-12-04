from flask import Flask, render_template, redirect, url_for, abort
from scraper import (get_categories, get_categories_with_previews, get_books,
                     get_quotes, get_authors)
app = Flask(__name__)

@app.route("/")
def index():
    return redirect(url_for("members"))

@app.route("/hello")
def hello():
    return "Hello World!"

@app.route("/members")
def members():
    member_list = ["Alice", "Ben", "Chloe", "Dev", "Ella"]
    return render_template("members.html", members=member_list)

@app.route("/members/<string:name>/")
def getMember(name):
    return render_template("member.html", name=name)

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