# Scrapes the two practice sites ONCE and saves everything in the database.
# The Books and Quotes pages then read from the database, which is fast,
# instead of downloading the sites on every visit.
#
# Run it in the terminal (again any time you want fresh data):
#   python -m flask --app hello load-data

import re
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from models import db, Category, Book, Author, Quote
from scraper import (get_categories_with_previews, get_books, get_quotes,
                     get_authors)


def scrape_everything(echo=print):
    """Download all topics, books, quotes and author photos.
    Returns them as plain Python lists; nothing is saved yet."""
    echo("Downloading the book topics and their covers...")
    categories = get_categories_with_previews()

    echo(f"Downloading the books in {len(categories)} topics...")
    # Up to 10 topics at the same time, as for the covers.
    with ThreadPoolExecutor(max_workers=10) as pool:
        book_lists = list(pool.map(get_books, [c["slug"] for c in categories]))

    echo("Downloading the quotes and author photos...")
    quotes = get_quotes()
    authors = get_authors(quotes)

    return categories, book_lists, quotes, authors


def price_number(price_text):
    """Turn the price text "£51.77" into the exact number 51.77.
    re.sub removes every character that isn't a digit or a dot."""
    return Decimal(re.sub(r"[^\d.]", "", price_text))


def save_everything(categories, book_lists, quotes, authors):
    """Replace the saved books and quotes with freshly scraped ones."""
    # Delete the old rows first. The "many" sides go first, because a book
    # can't point at a category that no longer exists.
    # DELETE FROM quotes; DELETE FROM authors; ...
    Quote.query.delete()
    Author.query.delete()
    Book.query.delete()
    Category.query.delete()

    for c, books in zip(categories, book_lists):
        category = Category(slug=c["slug"], name=c["name"], cover=c["cover"])
        # Adding books to category.books fills in each book's category_id
        # for us when it's saved.
        for b in books:
            category.books.append(Book(title=b["title"],
                                       price=price_number(b["price"]),
                                       image=b["image"]))
        db.session.add(category)

    author_by_slug = {}
    for a in authors:
        author = Author(slug=a["slug"], name=a["name"], image=a["image"])
        author_by_slug[a["slug"]] = author
        db.session.add(author)

    for q in quotes:
        db.session.add(Quote(text=q["text"],
                             author=author_by_slug[q["author_slug"]]))

    # Everything above is ONE transaction: it's all saved together here.
    # If anything had failed, nothing would change and the old data stays.
    db.session.commit()

    return {"topics": len(categories),
            "books": sum(len(books) for books in book_lists),
            "authors": len(authors), "quotes": len(quotes)}
