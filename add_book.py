#!/usr/bin/env python3
"""Interactive helper to add a book to books.js and download its cover into covers/."""

import datetime
import json
import os
import re
import subprocess
import urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
BOOKS_JS = os.path.join(ROOT, "books.js")
COVERS_DIR = os.path.join(ROOT, "covers")
HEADER = (
    "// Edit this file directly or run `python3 add_book.py` to add books.\n"
    "// Local covers live in covers/ for instant offline loading.\n"
)


def slugify(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:64] or "book"


def load_data():
    with open(BOOKS_JS, "r", encoding="utf-8") as f:
        raw = f.read()
    match = re.search(r"window\.BOOKSHELF_DATA\s*=\s*(\{.*\})\s*;?\s*$", raw, re.DOTALL)
    if not match:
        raise RuntimeError("Could not parse window.BOOKSHELF_DATA from books.js")
    return json.loads(match.group(1))


def save_data(data):
    payload = HEADER + "window.BOOKSHELF_DATA = " + json.dumps(data, indent=2, ensure_ascii=False) + ";\n"
    with open(BOOKS_JS, "w", encoding="utf-8") as f:
        f.write(payload)


def fetch_json(url):
    r = subprocess.run(
        ["curl", "-fsSL", "--max-time", "10", "-A", "PersonalBookshelf/1.0", url],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError(r.stderr.strip() or f"curl exited {r.returncode}")
    return json.loads(r.stdout)


def download_image(url, dest):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".part"
    r = subprocess.run(
        ["curl", "-fsSL", "--max-time", "15", "-A", "PersonalBookshelf/1.0", "-o", tmp, url],
        capture_output=True,
    )
    if r.returncode != 0 or not os.path.exists(tmp):
        if os.path.exists(tmp):
            os.remove(tmp)
        return False
    if os.path.getsize(tmp) < 2500:
        os.remove(tmp)
        return False
    os.replace(tmp, dest)
    return True


def search_open_library(query):
    url = "https://openlibrary.org/search.json?" + urllib.parse.urlencode(
        {"q": query, "limit": 5, "fields": "title,author_name,isbn,cover_i,first_publish_year"}
    )
    try:
        return fetch_json(url).get("docs", [])
    except Exception as e:
        print(f"  (Open Library lookup skipped: {e})")
        return []


def pick_isbn(doc):
    isbns = doc.get("isbn") or []
    isbn13 = [i for i in isbns if len(i) == 13 and i.isdigit()]
    return isbn13[0] if isbn13 else (isbns[0] if isbns else "")


def fetch_local_cover(title, isbn="", cover_i=None):
    slug = slugify(title)
    rel_path = f"covers/{slug}.jpg"
    abs_path = os.path.join(COVERS_DIR, f"{slug}.jpg")
    candidates = []
    if isbn:
        clean = re.sub(r"[^0-9Xx]", "", isbn)
        if clean:
            candidates.append(f"https://covers.openlibrary.org/b/isbn/{clean}-L.jpg?default=false")
    if cover_i:
        candidates.append(f"https://covers.openlibrary.org/b/id/{cover_i}-L.jpg?default=false")
    for url in candidates:
        try:
            if download_image(url, abs_path):
                return rel_path
        except Exception:
            continue
    return ""


def prompt_reads(status):
    today = datetime.date.today()
    reads = []
    idx = 1
    while True:
        prefix = f"Read #{idx} — " if idx > 1 else ""
        default_start = today.isoformat() if (idx == 1 and status == "reading") else ""
        ds = input(f"{prefix}Date started YYYY-MM-DD [{default_start}]: ").strip() or default_start
        default_end = today.isoformat() if (idx == 1 and status == "read") else ""
        de = input(f"{prefix}Date finished YYYY-MM-DD [{default_end}]: ").strip() or default_end
        if ds or de:
            reads.append({"started": ds, "finished": de})
        more = input("Add another read for this book? (y/N): ").strip().lower()
        if more != "y":
            break
        idx += 1
    return reads


def main():
    data = load_data()
    query = input("Search book title (or title + author): ").strip()
    if not query:
        print("Cancelled.")
        return

    matches = [b for b in data.get("books", []) if query.lower() in b.get("title", "").lower()]
    if matches:
        print("\nAlready on your shelf:")
        for i, b in enumerate(matches, 1):
            print(f"  [{i}] {b['title']} — {b['author']} ({len(b.get('reads', []))} reads)")
        existing_choice = input("Pick a number to log a re-read (or press Enter to add a new book): ").strip()
        if existing_choice.isdigit() and 1 <= int(existing_choice) <= len(matches):
            target = matches[int(existing_choice) - 1]
            status_in = input("Status for this read (read / reading) [read]: ").strip().lower() or "read"
            target["status"] = "reading" if status_in.startswith("reading") else "read"
            new_reads = prompt_reads(target["status"])
            target.setdefault("reads", []).extend(new_reads)
            if new_reads:
                last_date = new_reads[-1].get("finished") or new_reads[-1].get("started") or ""
                if len(last_date) >= 4 and last_date[:4].isdigit():
                    target["yearRead"] = int(last_date[:4])
            save_data(data)
            print(f"\nAdded {len(new_reads)} read(s) to '{target['title']}'.")
            return

    title = query
    author = ""
    isbn = ""
    cover_i = None

    docs = search_open_library(query)
    if docs:
        print("\nMatches from Open Library:")
        for idx, d in enumerate(docs, 1):
            t = d.get("title", "Unknown")
            a = ", ".join(d.get("author_name") or ["Unknown"])
            yr = d.get("first_publish_year", "")
            i = pick_isbn(d)
            print(f"  [{idx}] {t} — {a} ({yr}) {f'[ISBN: {i}]' if i else '[no ISBN]'}")
        choice = input("Pick a number (or press Enter to enter manually): ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(docs):
            chosen = docs[int(choice) - 1]
            title = chosen.get("title", title)
            author = ", ".join(chosen.get("author_name") or [])
            isbn = pick_isbn(chosen)
            cover_i = chosen.get("cover_i")

    title = input(f"Title [{title}]: ").strip() or title
    author = input(f"Author [{author}]: ").strip() or author
    isbn = input(f"ISBN (optional, for cover) [{isbn}]: ").strip() or isbn

    status_in = input("Status (read / reading) [read]: ").strip().lower() or "read"
    status = "reading" if status_in.startswith("reading") else "read"

    reads = prompt_reads(status)
    year_read = None
    if reads:
        last_date = reads[-1].get("finished") or reads[-1].get("started") or ""
        if len(last_date) >= 4 and last_date[:4].isdigit():
            year_read = int(last_date[:4])
    if year_read is None and status == "reading":
        year_read = datetime.date.today().year

    fmt = input("Format (Print / Audio / Ebook) [Print]: ").strip() or "Print"
    rating_str = input("Rating 0.5-5 (blank for none): ").strip()
    try:
        rating = float(rating_str) if rating_str else 0
        if not (0 < rating <= 5):
            rating = 0
    except ValueError:
        rating = 0

    tags_raw = input("Tags (comma-separated, e.g. Philosophy, Sci-Fi): ").strip()
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
    notes = input("Short takeaway / notes (optional): ").strip()

    print("Downloading cover to covers/ ...")
    local_cover = fetch_local_cover(title, isbn=isbn, cover_i=cover_i)
    if local_cover:
        print(f"  Saved {local_cover}")
    else:
        print("  No cover found (will use cloth-bound fallback).")

    entry = {
        "title": title,
        "author": author,
        "isbn": isbn,
        "cover": local_cover,
        "yearRead": year_read,
        "reads": reads,
        "status": status,
        "format": fmt,
        "rating": rating,
        "tags": tags,
        "notes": notes,
    }

    data.setdefault("books", []).insert(0, entry)
    save_data(data)
    print(f"\nAdded '{title}' to {BOOKS_JS}.")


if __name__ == "__main__":
    main()
