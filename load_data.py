# Scrapes the practice book site ONCE and saves everything in the database.
# The Books pages then read from the database, which is fast, instead of
# downloading the site on every visit.
#
# (It used to scrape quotes.toscrape.com too, for a Quotes page that has
# since been removed. save_everything can still save quotes if given them.)
#
# Run it in the terminal (again any time you want fresh data):
#   python -m flask --app hello load-data

import re
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from models import db, Category, Book, Author, Quote
from scraper import get_categories_with_previews, get_books


def scrape_everything(echo=print):
    """Download all book topics and their books.
    Returns them as plain Python lists; nothing is saved yet."""
    echo("Downloading the book topics and their covers...")
    categories = get_categories_with_previews()

    echo(f"Downloading the books in {len(categories)} topics...")
    # Up to 10 topics at the same time, as for the covers.
    with ThreadPoolExecutor(max_workers=10) as pool:
        book_lists = list(pool.map(get_books, [c["slug"] for c in categories]))

    return categories, book_lists


def price_number(price_text):
    """Turn the price text "£51.77" into the exact number 51.77.
    re.sub removes every character that isn't a digit or a dot."""
    return Decimal(re.sub(r"[^\d.]", "", price_text))


def save_everything(categories, book_lists, quotes=None, authors=None):
    """Bring the saved books and quotes in line with freshly scraped ones.

    Rows that are already saved are UPDATED, not deleted and added again,
    so they keep their id. That matters because favourites point at those
    ids: a refresh must not wipe everyone's favourites.

    Each row is matched by something that doesn't change:
      a topic by its slug,  a book by its topic + title,
      an author by slug,    a quote by its author + text.
    Anything no longer on the website is deleted (with its favourites).

    Without quotes and authors (as load-data now does), the saved quotes
    are left exactly as they are.
    """
    # --- Topics and their books ---
    # A dictionary from slug to the saved topic, for quick lookups.
    old_topics = {t.slug: t for t in Category.query.all()}

    for c, books in zip(categories, book_lists):
        # .pop() takes the topic out of the dictionary, so whatever is
        # left at the end is no longer on the website.
        topic = old_topics.pop(c["slug"], None)
        if topic is None:
            topic = Category(slug=c["slug"])   # new topic: INSERT
            db.session.add(topic)
        topic.name = c["name"]                 # saved topic: UPDATE
        topic.cover = c["cover"]

        # A topic can list the same title twice (it happens!), so each
        # title maps to a LIST of saved books, matched first to first.
        old_books = {}
        for book in topic.books:
            old_books.setdefault(book.title, []).append(book)
        new_list = []
        for b in books:
            same_title = old_books.get(b["title"])
            book = same_title.pop(0) if same_title else Book(title=b["title"])
            book.price = price_number(b["price"])
            book.image = b["image"]
            new_list.append(book)
        # Books not in new_list are "orphans": delete-orphan deletes them.
        topic.books = new_list

    for gone in old_topics.values():
        db.session.delete(gone)                # and its books, by cascade

    if quotes is None or authors is None:
        db.session.commit()
        return {"topics": len(categories),
                "books": sum(len(books) for books in book_lists)}

    # --- Authors and their quotes ---
    old_authors = {a.slug: a for a in Author.query.all()}
    author_by_slug = {}
    for a in authors:
        author = old_authors.pop(a["slug"], None)
        if author is None:
            author = Author(slug=a["slug"])
            db.session.add(author)
        author.name = a["name"]
        author.image = a["image"]
        author_by_slug[a["slug"]] = author

    for gone in old_authors.values():
        db.session.delete(gone)

    # Group the scraped quotes by author, then match them like the books.
    new_quotes = {slug: [] for slug in author_by_slug}
    for q in quotes:
        new_quotes[q["author_slug"]].append(q["text"])
    for slug, texts in new_quotes.items():
        author = author_by_slug[slug]
        old_quotes = {}
        for quote in author.quotes:
            old_quotes.setdefault(quote.text, []).append(quote)
        author.quotes = [old_quotes[text].pop(0) if old_quotes.get(text)
                         else Quote(text=text) for text in texts]

    # Everything above is ONE transaction: it's all saved together here.
    # If anything had failed, nothing would change and the old data stays.
    db.session.commit()

    return {"topics": len(categories),
            "books": sum(len(books) for books in book_lists),
            "authors": len(authors), "quotes": len(quotes)}
