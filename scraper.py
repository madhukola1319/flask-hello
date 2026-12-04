# A Python 3 version of the IMDb tutorial's scraper, using a practice site
# (books.toscrape.com) that is built for learning web scraping.
#
# Run it on its own with:   python scraper.py
# The Flask app (hello.py) also uses get_books() for its /books page.

import json                        # reads JSON data (what Wikipedia's API sends back)
from concurrent.futures import ThreadPoolExecutor  # does several downloads at once
from urllib.parse import urljoin   # joins a page address and a link
from urllib.parse import urlencode # builds the "?a=1&b=2" part of an address
import urllib3                     # downloads web pages
from bs4 import BeautifulSoup      # reads and searches HTML
from tqdm import tqdm              # shows a progress bar in loops


def get_categories():
    """Scrape the list of book topics (categories) from the home page.

    Each category is a dictionary like:
        {"name": "Travel", "slug": "travel_2"}
    The slug is the part of the site's address that names the category:
        https://books.toscrape.com/catalogue/category/books/travel_2/index.html
    """
    # Steps 1-3: address, download, make soup.
    url = "https://books.toscrape.com/"
    page = urllib3.PoolManager().request('GET', url).data
    soup = BeautifulSoup(page, "lxml")

    # Step 4: the topics are in the sidebar, laid out like this:
    #   <div class="side_categories">
    #     <ul>
    #       <li><a>Books</a>            <- the "all books" link
    #         <ul>
    #           <li><a href="catalogue/category/books/travel_2/index.html">Travel</a></li>
    #           <li><a ...>Mystery</a></li>
    #           ...
    # So we go into the sidebar, then the first <li> (Books), then its inner <ul>.
    sidebar = soup.find('div', attrs={'class': 'side_categories'})
    inner_list = sidebar.find('ul').find('li').find('ul')

    # Step 5: loop over the topic links.
    categories = []
    for link in inner_list.find_all('a'):
        # .strip() removes the spaces and new lines around the name.
        name = link.text.strip()

        # The href is "catalogue/category/books/travel_2/index.html".
        # .split('/') cuts it into a list at each "/":
        #   ["catalogue", "category", "books", "travel_2", "index.html"]
        # and [-2] takes the second-to-last item: "travel_2".
        slug = link['href'].split('/')[-2]

        categories.append({"name": name, "slug": slug})

    return categories


# Remembers each topic's cover and book count after the first download,
# so later visits to the Books page don't download them all again.
# (It is emptied when the server restarts, e.g. after you edit a .py file.)
preview_cache = {}


def get_category_preview(slug):
    """Return a topic's first book cover and its number of books, like:
        {"cover": "https://books.toscrape.com/media/cache/...jpg", "count": 32}
    """
    # Already downloaded before? Then reuse the saved answer.
    if slug in preview_cache:
        return preview_cache[slug]

    # Download only the topic's FIRST page: that is enough for both values.
    url = ("https://books.toscrape.com/catalogue/category/books/"
           + slug + "/index.html")
    page = urllib3.PoolManager().request('GET', url).data
    soup = BeautifulSoup(page, "lxml")

    # The cover of the first book on the page (find gives the first match).
    first_image = soup.find('article', attrs={'class': 'product_pod'}).find('img')
    cover = urljoin(url, first_image['src'])

    # The number of books is in:
    #   <form class="form-horizontal"> <strong>32</strong> results ... </form>
    # int() turns the text "32" into the number 32.
    count = int(soup.find('form', attrs={'class': 'form-horizontal'}).find('strong').text)

    preview = {"cover": cover, "count": count}
    preview_cache[slug] = preview
    return preview


def get_categories_with_previews():
    """Return the topic list, with a cover and book count added to each topic."""
    categories = get_categories()

    # 50 topics means 50 downloads. One after another that is slow, so a
    # "thread pool" does up to 10 at the same time, like having 10 helpers.
    # pool.map(function, list) runs the function on every item in the list
    # and gives back the answers in the same order.
    slugs = [c["slug"] for c in categories]
    with ThreadPoolExecutor(max_workers=10) as pool:
        previews = list(pool.map(get_category_preview, slugs))

    # zip pairs each topic with its preview: (topic 1, preview 1), ...
    for category, preview in zip(categories, previews):
        category["cover"] = preview["cover"]
        category["count"] = preview["count"]

    return categories


def get_books(category="travel_2"):
    """Scrape every book in one category and return a list of books.

    category is a slug from get_categories(), e.g. "travel_2".

    Each book is a dictionary like:
        {"title": "It's Only the Himalayas", "price": "£45.17",
         "image": "https://books.toscrape.com/media/cache/.../....jpg"}
    """
    # Step 1: the web address to scrape, built from the category's slug.
    # (The tutorial builds its URL from a year in the same way.)
    url = ("https://books.toscrape.com/catalogue/category/books/"
           + category + "/index.html")

    books = []

    # Some categories have more than one page (Mystery has 2, for example).
    # "while url:" keeps going as long as there is another page to read.
    while url:
        # Step 2: download the page. .data is the page's HTML.
        ourUrl = urllib3.PoolManager().request('GET', url).data

        # Step 3: turn the HTML into a "soup" that Python can search.
        soup = BeautifulSoup(ourUrl, "lxml")

        # Step 4: find every book on the page.
        # Each book sits inside <article class="product_pod"> ... </article>,
        # the same way each IMDb movie sat inside <div class="lister-item mode-advanced">.
        # find_all returns a LIST of all the matching tags.
        # (The tutorial calls it findAll, which is the old name for the same thing.)
        bookList = soup.find_all('article', attrs={'class': 'product_pod'})

        # Step 5: loop over the list and pull out each book's details.
        for book in bookList:
            # The title is in <h3><a title="Full Book Title">...</a></h3>.
            # The link text is cut short ("A Light in the ..."), so we read the
            # full title from the <a> tag's title attribute instead.
            link = book.find('h3').find('a')
            title = link['title']

            # The price is in <p class="price_color">£51.77</p>.
            price = book.find('p', attrs={'class': 'price_color'}).text

            # The cover picture is in <img src="../../../../media/cache/...jpg">.
            # That src is relative to this page, so urljoin turns it into the
            # full address, https://books.toscrape.com/media/cache/...jpg
            image = urljoin(url, book.find('img')['src'])

            # Save this book as a dictionary and add it to the list.
            books.append({"title": title, "price": price, "image": image})

        # Step 6: is there a next page? It is linked like this:
        #   <li class="next"><a href="page-2.html">next</a></li>
        next_link = soup.find('li', attrs={'class': 'next'})
        if next_link:
            # urljoin turns "page-2.html" into the full address, using
            # the current page's address as the starting point.
            url = urljoin(url, next_link.find('a')['href'])
        else:
            # No next page, so set url to None and the while loop stops.
            url = None

    return books


# Remembers the quotes after the first download, like preview_cache above.
# The key is the number of pages, so get_quotes(2) and get_quotes(10)
# are remembered separately.
quotes_cache = {}


def get_quotes(pages=10):
    """Scrape the quotes practice site and return a list of quotes.

    pages is how many pages to read (each page has 10 quotes).
    The site has 10 pages, so the default of 10 reads every quote.

    Each quote is a dictionary like:
        {"text": "“The world as we have created it...”",
         "author": "Albert Einstein",
         "author_slug": "Albert-Einstein",
         "tags": ["change", "deep-thoughts", "thinking", "world"],
         "page": 1,
         "image": "https://thumb.wikimedia.org/...jpg"}
    """
    # Already downloaded before? Then reuse the saved answer.
    if pages in quotes_cache:
        return quotes_cache[pages]

    quotes = []

    # The outer loop goes through the page numbers.
    # range(1, pages + 1) counts 1, 2, ... up to pages.
    # (The IMDb tutorial loops over years in the same way.)
    for page_number in range(1, pages + 1):

        # Steps 1-3 are the same as for books: address, download, make soup.
        # Page 1 is https://quotes.toscrape.com/page/1/, page 2 is .../page/2/
        url = "https://quotes.toscrape.com/page/" + str(page_number) + "/"
        page = urllib3.PoolManager().request('GET', url).data
        soup = BeautifulSoup(page, "lxml")

        # Step 4: each quote sits inside <div class="quote"> ... </div>.
        quoteList = soup.find_all('div', attrs={'class': 'quote'})

        # Step 5: the inner loop goes through the quotes on this one page.
        for quote in quoteList:
            # The quote itself is in <span class="text">“...”</span>.
            text = quote.find('span', attrs={'class': 'text'}).text

            # The author is in <small class="author">Albert Einstein</small>.
            author = quote.find('small', attrs={'class': 'author'}).text

            # A quote has several tags, each in <a class="tag">change</a>.
            # find_all gives a list of those <a> tags; this line (a "list
            # comprehension") turns it into a list of just their text.
            tags = [tag.text for tag in quote.find_all('a', attrs={'class': 'tag'})]

            # The "(about)" link is <a href="/author/Albert-Einstein">.
            # The last part, "Albert-Einstein", makes a good web address
            # for the author's page in our app (no spaces or dots).
            author_slug = quote.find('a', href=True)['href'].split('/')[-1]

            quotes.append({"text": text, "author": author,
                           "author_slug": author_slug, "tags": tags,
                           "page": page_number})

    # The quotes site has no pictures, so look up each author's photo on
    # Wikipedia. set() removes duplicates, so each author is looked up once.
    authors = set(quote["author"] for quote in quotes)
    photos = get_author_photos(authors)

    # Add the photo to each quote. .get() gives None if there is no photo.
    for quote in quotes:
        quote["image"] = photos.get(quote["author"])

    quotes_cache[pages] = quotes
    return quotes


def get_authors(quotes):
    """Make a list of the authors in a list of quotes, sorted by name.

    Each author is a dictionary like:
        {"name": "Albert Einstein", "slug": "Albert-Einstein",
         "image": "https://thumb.wikimedia.org/...jpg", "count": 10}
    """
    # A dictionary from slug to author, so each author appears only once.
    authors = {}
    for quote in quotes:
        slug = quote["author_slug"]
        if slug not in authors:
            # First quote by this author: add them with a count of 0.
            authors[slug] = {"name": quote["author"], "slug": slug,
                             "image": quote["image"], "count": 0}
        authors[slug]["count"] += 1

    # sorted(..., key=...) sorts the authors by their name.
    # .lower() makes the sorting ignore capital letters.
    return sorted(authors.values(), key=lambda a: a["name"].lower())


def get_author_photos(names):
    """Look up a photo for each name on Wikipedia.

    Returns a dictionary from name to photo address, like:
        {"Albert Einstein": "https://thumb.wikimedia.org/...jpg", ...}
    Names that have no photo on Wikipedia are left out.

    This uses Wikipedia's API: an address that sends back data (as JSON)
    instead of a web page, so there is no HTML to scrape.
    """
    names = list(names)
    photos = {}

    # One request can ask about at most 50 names, so send them in groups
    # of 50. range(0, len(names), 50) counts 0, 50, 100, ... and
    # names[start:start + 50] takes the 50 names from that point (a "slice").
    for start in range(0, len(names), 50):
        group = names[start:start + 50]

        # The settings for the request. urlencode turns this dictionary into
        # "action=query&format=json&...&titles=Albert+Einstein|Mark+Twain|..."
        params = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "prop": "pageimages",       # we want each page's main image...
            "piprop": "thumbnail",      # ...as a small "thumbnail" version
            "pithumbsize": "200",       # about 200 pixels wide
            "redirects": "1",           # follow "Thomas A. Edison" -> "Thomas Edison"
            "titles": "|".join(group),  # the names, separated by "|"
        }
        url = "https://en.wikipedia.org/w/api.php?" + urlencode(params)

        # Wikipedia asks programs to say who they are in a User-Agent header.
        response = urllib3.PoolManager().request(
            'GET', url,
            headers={"User-Agent": "FlaskTutorialScraper/1.0 (learning project)"})

        # json.loads turns the JSON text into Python dictionaries and lists.
        data = json.loads(response.data)["query"]

        # 1. Collect the photo for each Wikipedia page title.
        photo_by_title = {}
        for page in data["pages"]:
            if "thumbnail" in page:
                photo_by_title[page["title"]] = page["thumbnail"]["source"]

        # 2. Wikipedia may have renamed some names, e.g. "J.K. Rowling" became
        #    "J. K. Rowling". It lists those changes under "normalized" and
        #    "redirects", each as {"from": old name, "to": new name}.
        renamed = {}
        for change in data.get("normalized", []) + data.get("redirects", []):
            renamed[change["from"]] = change["to"]

        # 3. For each original name, follow any renames, then find its photo.
        for name in group:
            title = name
            while title in renamed:
                title = renamed[title]
            if title in photo_by_title:
                photos[name] = photo_by_title[title]

    return photos


# This part runs only when you type "python scraper.py".
# It does NOT run when hello.py imports these functions.
if __name__ == "__main__":
    print("Topics:", ", ".join(c["name"] for c in get_categories()))
    print()

    i = 1
    for book in tqdm(get_books("travel_2")):
        # Python 3 print needs brackets. The tutorial's Python 2 version was:
        #   print 'Movie: ' + ...
        print(str(i) + '. Book: ' + book["title"] + '  (' + book["price"] + ')')
        i += 1

    print()
    i = 1
    for quote in get_quotes(2):
        print(str(i) + '. ' + quote["text"] + ' - ' + quote["author"])
        i += 1
