# Downloads the practice products from DummyJSON (https://dummyjson.com)
# and saves them in the database, for the Products pages and the shop.
#
# DummyJSON is an API: instead of a web page to scrape, it answers with
# JSON, data that Python turns straight into lists and dictionaries:
#   https://dummyjson.com/products?limit=0  ->  {"products": [{...}, ...]}
#
# Run it in the terminal (again any time you want fresh data):
#   python -m flask --app hello load-products

import json
from decimal import Decimal

import urllib3

from models import db, ProductCategory, Product

API = "https://dummyjson.com"
http = urllib3.PoolManager()


def get_json(path):
    """GET one DummyJSON address and return its answer as Python data."""
    response = http.request("GET", API + path, timeout=30.0)
    if response.status != 200:
        raise RuntimeError(f"DummyJSON answered {response.status} for {path}")
    return json.loads(response.data)


def fetch_products():
    """Download every topic and product. Nothing is saved yet.

    Returns two lists of dictionaries, such as
        categories: [{"slug": "smartphones", "name": "Smartphones", ...}]
        products:   [{"id": 121, "title": "iPhone 5s", "category":
                      "smartphones", "price": 199.99, ...}]
    """
    categories = get_json("/products/categories")
    # limit=0 means "all of them" (about 200), in one answer.
    products = get_json("/products?limit=0")["products"]
    return categories, products


def money(number):
    """DummyJSON's 9.99 (a float) as the exact amount Decimal("9.99").
    Going through str() avoids float rounding: Decimal(9.99) would be
    9.9900000000000002131628..."""
    return Decimal(str(number)).quantize(Decimal("0.01"))


def save_products(categories, products):
    """Bring the saved products in line with the downloaded ones.

    As for the books: saved rows are UPDATED, so they keep their id (carts
    and orders point at it). A topic is matched by its slug, a product by
    its DummyJSON id. Anything no longer at DummyJSON is deleted.
    """
    old_topics = {t.slug: t for t in ProductCategory.query.all()}
    old_products = {p.source_id: p for p in Product.query.all()}

    # The topics, in DummyJSON's order. A product whose topic isn't in the
    # list still gets one, named from its slug ("home-decoration" ->
    # "Home Decoration").
    names = {c["slug"]: c["name"] for c in categories}
    for p in products:
        names.setdefault(p["category"], p["category"].replace("-", " ").title())

    topics = {}
    for slug, name in names.items():
        topic = old_topics.pop(slug, None)
        if topic is None:
            topic = ProductCategory(slug=slug)
            db.session.add(topic)
        topic.name = name
        topics[slug] = topic

    lists = {slug: [] for slug in topics}
    for p in products:
        product = old_products.pop(p["id"], None) or Product(source_id=p["id"])
        product.title = p["title"][:300]
        product.brand = (p.get("brand") or "")[:100] or None
        product.description = p.get("description")
        product.price = money(p["price"])
        product.rating = money(p["rating"]) if p.get("rating") is not None else None
        product.stock = int(p.get("stock") or 0)
        product.thumbnail = p.get("thumbnail")
        product.images = (p.get("images") or [])[:6]
        lists[p["category"]].append(product)

    for slug, topic in topics.items():
        # Products moved to another topic, or gone, leave this list;
        # delete-orphan deletes the gone ones.
        topic.products = lists[slug]
        first = lists[slug][0] if lists[slug] else None
        topic.cover = first.thumbnail if first else None

    for gone in old_topics.values():
        db.session.delete(gone)
    for gone in old_products.values():
        db.session.delete(gone)       # if its old topic didn't already

    db.session.commit()               # ONE transaction, as for the books
    return {"topics": len(topics), "products": len(products)}
