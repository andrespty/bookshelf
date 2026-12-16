#!/usr/bin/env python3
"""Local Library Studio for My Digital Bookshelf.

Run: python3 edit_shelf.py
  Editor:  http://127.0.0.1:8793/
  Preview: http://127.0.0.1:8793/preview/

Edits books.js and downloads covers into covers/ directly. Your deployed site
(index.html, styles.css, app.js, books.js, covers/) stays 100% static.
"""

import base64
import json
import mimetypes
import os
import re
import subprocess
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
BOOKS_JS = os.path.join(ROOT, "books.js")
COVERS_DIR = os.path.join(ROOT, "covers")
PORT = 8793


def slugify(text):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:64] or "book"


def strip_series(title):
    return re.sub(r"\s*\([^)]*#\d+[^)]*\)\s*$", "", title or "").strip()


def load_books():
    with open(BOOKS_JS, "r", encoding="utf-8") as f:
        raw = f.read()
    m = re.search(r"window\.BOOKSHELF_DATA\s*=\s*(\{.*\})\s*;?\s*$", raw, re.DOTALL)
    if not m:
        raise RuntimeError("Could not parse window.BOOKSHELF_DATA from books.js")
    return raw[: m.start()], json.loads(m.group(1))


def save_books(header, data):
    payload = header + "window.BOOKSHELF_DATA = " + json.dumps(data, indent=2, ensure_ascii=False) + ";\n"
    with open(BOOKS_JS, "w", encoding="utf-8") as f:
        f.write(payload)


def curl_json(url, timeout=10):
    r = subprocess.run(
        ["curl", "-fsSL", "--max-time", str(timeout), "-A", "PersonalBookshelf/1.0", url],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0 or not r.stdout:
        return {}
    try:
        return json.loads(r.stdout)
    except Exception:
        return {}


def curl_download(url, dest, timeout=15):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".part"
    r = subprocess.run(
        ["curl", "-fsSL", "--max-time", str(timeout), "-A", "PersonalBookshelf/1.0", "-o", tmp, url],
        capture_output=True,
    )
    if r.returncode != 0 or not os.path.exists(tmp):
        if os.path.exists(tmp):
            os.remove(tmp)
        return False
    if os.path.getsize(tmp) < 1500:
        os.remove(tmp)
        return False
    with open(tmp, "rb") as f:
        head = f.read(16)
    if not (head.startswith(b"\xff\xd8\xff") or head.startswith(b"\x89PNG") or head.startswith(b"RIFF")):
        os.remove(tmp)
        return False
    os.replace(tmp, dest)
    return True


def search_open_library_books(query):
    if not query.strip():
        return []
    q = urllib.parse.urlencode(
        {"q": query.strip(), "limit": 6, "fields": "title,author_name,isbn,cover_i,number_of_pages_median,first_publish_year"}
    )
    res = curl_json(f"https://openlibrary.org/search.json?{q}")
    out = []
    for doc in res.get("docs", []):
        isbns = doc.get("isbn") or []
        isbn13 = [i for i in isbns if len(i) == 13 and i.isdigit()]
        isbn = isbn13[0] if isbn13 else (isbns[0] if isbns else "")
        cid = doc.get("cover_i")
        out.append(
            {
                "title": doc.get("title", ""),
                "author": ", ".join(doc.get("author_name") or []),
                "isbn": isbn,
                "pages": doc.get("number_of_pages_median") or "",
                "year": doc.get("first_publish_year") or "",
                "coverUrl": f"https://covers.openlibrary.org/b/id/{cid}-L.jpg?default=false" if cid else "",
            }
        )
    return out


def find_cover_candidates(title, author, custom_query=""):
    seen = set()
    candidates = []

    def add(url, source):
        if url and url not in seen:
            seen.add(url)
            candidates.append({"url": url, "source": source})

    base_title = custom_query.strip() if custom_query.strip() else strip_series(title).split(":")[0].strip()
    if not base_title:
        return []

    q = urllib.parse.urlencode(
        {"title": base_title, "author": author if not custom_query.strip() else "", "limit": 8, "fields": "key,cover_i,edition_key"}
    )
    ol = curl_json(f"https://openlibrary.org/search.json?{q}")
    work_keys = []
    for doc in ol.get("docs", []):
        if doc.get("key") and len(work_keys) < 2:
            work_keys.append(doc["key"])
        cid = doc.get("cover_i")
        if cid:
            add(f"https://covers.openlibrary.org/b/id/{cid}-L.jpg?default=false", "Open Library")
        for ek in (doc.get("edition_key") or [])[:4]:
            add(f"https://covers.openlibrary.org/b/olid/{ek}-L.jpg?default=false", "Open Library Edition")

    for wk in work_keys[:1]:
        ed = curl_json(f"https://openlibrary.org{wk}/editions.json?limit=24")
        for entry in ed.get("entries", []):
            for cid in (entry.get("covers") or [])[:2]:
                if isinstance(cid, int) and cid > 0:
                    add(f"https://covers.openlibrary.org/b/id/{cid}-L.jpg?default=false", "Open Library Edition")

    gb_q = custom_query.strip() if custom_query.strip() else f'intitle:"{base_title}" inauthor:"{author}"'
    gb = curl_json("https://www.googleapis.com/books/v1/volumes?" + urllib.parse.urlencode({"q": gb_q, "maxResults": 12}))
    for item in gb.get("items", []):
        links = item.get("volumeInfo", {}).get("imageLinks") or {}
        thumb = links.get("large") or links.get("medium") or links.get("thumbnail") or ""
        if thumb:
            thumb = thumb.replace("http://", "https://").replace("&edge=curl", "")
            if "zoom=1" in thumb:
                thumb = thumb.replace("zoom=1", "zoom=2")
            add(thumb, "Google Books")

    return candidates[:24]


def infer_year(reads, fallback=None):
    best = None
    for r in reads or []:
        for key in ("finished", "started"):
            val = (r.get(key) or "").strip()
            if len(val) >= 4 and val[:4].isdigit():
                yr = int(val[:4])
                if best is None or yr > best:
                    best = yr
    return best if best is not None else fallback


def normalize_book_payload(payload, existing=None):
    reads = []
    for r in payload.get("reads") or []:
        s = (r.get("started") or "").strip()
        f = (r.get("finished") or "").strip()
        if s or f:
            reads.append({"started": s, "finished": f})

    rating_val = payload.get("rating", 0)
    try:
        rating = float(rating_val)
        if rating == int(rating):
            rating = int(rating)
        if not (0 < rating <= 5):
            rating = 0
    except (TypeError, ValueError):
        rating = 0

    pages_val = str(payload.get("pages") or "").strip()
    pages = int(pages_val) if pages_val.isdigit() else None

    tags = payload.get("tags")
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    elif not isinstance(tags, list):
        tags = []

    fallback_year = existing.get("yearRead") if existing else None
    year_read = infer_year(reads, fallback_year)

    raw_status = (payload.get("status") or "read").strip().lower()
    status = raw_status if raw_status in ("read", "reading", "tbr", "dnf") else "read"

    return {
        "title": (payload.get("title") or "").strip(),
        "author": (payload.get("author") or "").strip(),
        "isbn": (payload.get("isbn") or "").strip(),
        "cover": (payload.get("cover") or (existing.get("cover") if existing else "") or "").strip(),
        "yearRead": year_read,
        "reads": reads,
        "status": status,
        "format": (payload.get("format") or "Print").strip(),
        "pages": pages,
        "rating": rating,
        "tags": tags,
        "notes": (payload.get("notes") or "").strip(),
    }


HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Library Studio · My Digital Bookshelf</title>
<style>
  :root { --bg:#f9f8f4; --surface:#fff; --ink:#141413; --muted:#5c5b56; --soft:#8f8d86; --line:#d9d6cc; --accent:#a83824; --mono:ui-monospace,SFMono-Regular,Menlo,monospace; --serif:Georgia,serif; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--ink); font-family:-apple-system,BlinkMacSystemFont,sans-serif; }
  .layout { display:grid; grid-template-columns:320px 1fr; min-height:100vh; }
  .sidebar { border-right:1px solid var(--line); padding:18px 14px; display:flex; flex-direction:column; gap:10px; max-height:100vh; position:sticky; top:0; }
  .side-head { display:flex; justify-content:space-between; align-items:center; gap:8px; }
  .side-head h1 { margin:0; font-family:var(--serif); font-size:1.25rem; font-weight:400; }
  .btn { padding:6px 11px; border:1px solid var(--ink); background:var(--surface); color:var(--ink); font-family:var(--mono); font-size:11px; text-transform:uppercase; letter-spacing:.05em; cursor:pointer; text-decoration:none; display:inline-block; }
  .btn:hover { background:var(--ink); color:#fff; }
  .btn-primary { background:var(--ink); color:#fff; }
  .btn-primary:hover { background:#333; }
  .btn-danger { border-color:var(--accent); color:var(--accent); }
  .btn-danger:hover { background:var(--accent); color:#fff; }
  .side-search { width:100%; padding:7px 9px; border:1px solid var(--line); background:var(--surface); font-family:var(--mono); font-size:12px; }
  .book-list { overflow-y:auto; flex:1; }
  .book-row { display:flex; align-items:center; gap:8px; width:100%; border:none; border-bottom:1px solid #ece9e0; background:none; padding:7px 6px; text-align:left; cursor:pointer; color:inherit; }
  .book-row:hover { background:#f0eee7; }
  .book-row.active { background:var(--ink); color:var(--bg); }
  .book-row.drag-over { border-top:2px solid var(--accent); }
  .drag-handle { font-family:var(--mono); font-size:12px; opacity:.38; cursor:grab; user-select:none; padding:0 2px; }
  .book-row img { width:28px; height:42px; object-fit:cover; flex:0 0 28px; background:#e5e2d9; }
  .book-row .info { flex:1; min-width:0; }
  .book-row .t { font-size:12.5px; line-height:1.25; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .book-row .a { font-family:var(--mono); font-size:10px; opacity:.7; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .move-btns { display:flex; flex-direction:column; gap:2px; flex:0 0 auto; }
  .move-btn { border:1px solid transparent; background:none; color:inherit; opacity:.45; font-size:10px; line-height:1; padding:2px 4px; cursor:pointer; }
  .move-btn:hover { opacity:1; border-color:currentColor; }
  .side-hint { font-family:var(--mono); font-size:10px; color:var(--soft); margin:-4px 0 0; }
  .main { padding:26px 34px 64px; max-width:920px; }
  .topbar { display:flex; justify-content:space-between; align-items:center; gap:12px; padding-bottom:14px; border-bottom:1px solid var(--ink); margin-bottom:20px; flex-wrap:wrap; }
  .topbar h2 { margin:0; font-family:var(--serif); font-weight:400; font-size:1.55rem; }
  .topbar-actions { display:flex; gap:8px; align-items:center; }
  .toast { font-family:var(--mono); font-size:12px; color:var(--accent); min-height:18px; margin-bottom:14px; }
  .lookup-box { background:var(--surface); border:1px solid var(--line); padding:14px; margin-bottom:20px; }
  .lookup-row { display:flex; gap:8px; }
  .lookup-row input { flex:1; padding:7px 10px; border:1px solid var(--line); font-family:var(--mono); font-size:12px; }
  .lookup-results { margin-top:10px; display:flex; flex-direction:column; gap:6px; }
  .lookup-item { display:flex; justify-content:space-between; align-items:center; gap:10px; padding:7px 9px; border:1px solid #ece9e0; background:var(--bg); cursor:pointer; text-align:left; font-size:12.5px; }
  .lookup-item:hover { border-color:var(--ink); }
  .editor-grid { display:grid; grid-template-columns:150px 1fr; gap:24px; align-items:start; margin-bottom:24px; }
  .current-cover { width:150px; aspect-ratio:2/3; border:1px solid var(--line); background:#ece9e0; object-fit:cover; display:block; }
  .fields { display:grid; grid-template-columns:1fr 1fr; gap:12px 16px; }
  .field { display:flex; flex-direction:column; gap:4px; }
  .field.full { grid-column:1 / -1; }
  .field label { font-family:var(--mono); font-size:10.5px; text-transform:uppercase; letter-spacing:.07em; color:var(--muted); }
  .field input, .field select, .field textarea { padding:7px 9px; border:1px solid var(--line); background:var(--surface); color:var(--ink); font-family:inherit; font-size:13.5px; }
  .field textarea { min-height:86px; resize:vertical; font-family:var(--serif); font-size:15px; line-height:1.5; }
  .reads-box { grid-column:1 / -1; border-top:1px solid var(--line); padding-top:12px; margin-top:4px; }
  .reads-head { display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; }
  .reads-head span { font-family:var(--mono); font-size:10.5px; text-transform:uppercase; letter-spacing:.07em; color:var(--muted); }
  .read-row { display:flex; gap:8px; align-items:center; margin-bottom:6px; flex-wrap:wrap; }
  .read-row label { font-family:var(--mono); font-size:11px; color:var(--muted); }
  .read-row input[type="date"] { padding:5px 8px; border:1px solid var(--line); background:var(--surface); font-family:var(--mono); font-size:12px; }
  .form-actions { grid-column:1 / -1; display:flex; justify-content:space-between; align-items:center; gap:10px; padding-top:10px; border-top:1px solid var(--line); }
  .cover-section { border-top:1px solid var(--line); padding-top:20px; }
  .cover-section h3 { margin:0 0 12px; font-family:var(--serif); font-weight:400; font-size:1.25rem; }
  .cover-tools { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:14px; align-items:center; }
  .cover-tools input[type="text"] { padding:6px 9px; border:1px solid var(--line); background:var(--surface); font-family:var(--mono); font-size:12px; min-width:210px; }
  .cand-grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(126px, 1fr)); gap:14px; }
  .cand { border:1px solid var(--line); background:var(--surface); padding:6px; cursor:pointer; text-align:left; }
  .cand:hover { border-color:var(--ink); transform:translateY(-2px); }
  .cand img { width:100%; aspect-ratio:2/3; object-fit:cover; display:block; background:#eee; }
  .cand .src { font-family:var(--mono); font-size:9.5px; color:var(--muted); margin-top:4px; }
  @media (max-width:780px) { .layout { grid-template-columns:1fr; } .sidebar { position:static; max-height:300px; } .editor-grid { grid-template-columns:1fr; } }
</style>
</head>
<body>
<div class="layout">
  <aside class="sidebar">
    <div class="side-head">
      <h1>Library Studio</h1>
      <button id="btn-new" class="btn btn-primary" type="button">+ New</button>
    </div>
    <input id="side-search" class="side-search" type="search" placeholder="Filter books..." />
    <p class="side-hint">Drag rows or use ↑ ↓ to set custom shelf order</p>
    <div id="book-list" class="book-list"></div>
  </aside>

  <main class="main">
    <div class="topbar">
      <h2 id="editor-heading">Select a book or click + New</h2>
      <div class="topbar-actions">
        <a class="btn" href="/preview/" target="_blank">Preview Shelf ↗</a>
      </div>
    </div>

    <div id="toast" class="toast"></div>

    <div id="lookup-box" class="lookup-box" hidden>
      <div class="lookup-row">
        <input id="lookup-q" type="text" placeholder="Search Open Library to auto-fill title, author, ISBN, pages..." />
        <button id="btn-lookup" class="btn" type="button">Lookup</button>
      </div>
      <div id="lookup-results" class="lookup-results"></div>
    </div>

    <div id="editor-panel" hidden>
      <div class="editor-grid">
        <div>
          <img id="cur-cover" class="current-cover" alt="" />
        </div>
        <form id="book-form" class="fields">
          <div class="field full">
            <label for="f-title">Title</label>
            <input id="f-title" required />
          </div>
          <div class="field">
            <label for="f-author">Author</label>
            <input id="f-author" required />
          </div>
          <div class="field">
            <label for="f-status">Status</label>
            <select id="f-status">
              <option value="read">Finished</option>
              <option value="reading">Currently Reading</option>
              <option value="tbr">Want to Read (TBR)</option>
              <option value="dnf">Did Not Finish (DNF)</option>
            </select>
          </div>
          <div class="field">
            <label for="f-rating">Rating (0–5, 0.5 steps)</label>
            <input id="f-rating" type="number" min="0" max="5" step="0.5" placeholder="0" />
          </div>
          <div class="field">
            <label for="f-format">Format</label>
            <select id="f-format">
              <option value="Print">Print</option>
              <option value="Ebook">Ebook</option>
              <option value="Audio">Audio</option>
            </select>
          </div>
          <div class="field">
            <label for="f-pages">Pages</label>
            <input id="f-pages" type="number" min="1" placeholder="e.g. 302" />
          </div>
          <div class="field">
            <label for="f-isbn">ISBN</label>
            <input id="f-isbn" placeholder="Optional" />
          </div>
          <div class="field full">
            <label for="f-tags">Tags (comma-separated)</label>
            <input id="f-tags" placeholder="e.g. Philosophy, Sci-Fi, Focus" />
          </div>

          <div class="reads-box">
            <div class="reads-head">
              <span>Reads (multiple supported)</span>
              <button id="btn-add-read" class="btn" type="button">+ Add Read</button>
            </div>
            <div id="reads-list"></div>
          </div>

          <div class="field full">
            <label for="f-notes">Notes &amp; Takeaways</label>
            <textarea id="f-notes" placeholder="Your notes or favorite takeaways..."></textarea>
          </div>

          <div class="form-actions">
            <button id="btn-delete" class="btn btn-danger" type="button">Delete Book</button>
            <button class="btn btn-primary" type="submit">Save Changes</button>
          </div>
        </form>
      </div>

      <section id="cover-section" class="cover-section" hidden>
        <h3>Cover</h3>
        <div class="cover-tools">
          <input id="cover-q" type="text" placeholder="Search edition covers..." />
          <button id="btn-find-covers" class="btn" type="button">Find Covers</button>
          <input id="cover-url" type="text" placeholder="Or paste image URL..." />
          <button id="btn-use-url" class="btn" type="button">Use URL</button>
          <label class="btn">Upload File<input id="file-in" type="file" accept="image/*" hidden /></label>
        </div>
        <div id="cand-grid" class="cand-grid"></div>
      </section>
    </div>
  </main>
</div>

<script>
let books = [];
let selectedIdx = -1; // -1 = creating new book
let isNewMode = false;
let bust = Date.now();
let pendingCoverUrl = '';

const $ = (id) => document.getElementById(id);

function setToast(msg) { $('toast').textContent = msg; }

async function loadBooks() {
  const res = await fetch('/api/books');
  books = await res.json();
  renderSidebar();
}

let dragFromIdx = -1;

async function reorderBook(fromIdx, toIdx) {
  if (fromIdx === toIdx || fromIdx < 0 || toIdx < 0 || toIdx >= books.length) return;
  const res = await fetch('/api/reorder', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ fromIdx, toIdx }),
  });
  const out = await res.json();
  if (out.ok) {
    const [moved] = books.splice(fromIdx, 1);
    books.splice(toIdx, 0, moved);
    if (!isNewMode) {
      if (selectedIdx === fromIdx) selectedIdx = toIdx;
      else if (fromIdx < selectedIdx && toIdx >= selectedIdx) selectedIdx -= 1;
      else if (fromIdx > selectedIdx && toIdx <= selectedIdx) selectedIdx += 1;
    }
    renderSidebar();
    setToast('Saved custom shelf order to books.js.');
  }
}

function renderSidebar() {
  const q = $('side-search').value.trim().toLowerCase();
  const canReorder = !q;
  const el = $('book-list');
  el.innerHTML = '';
  books.forEach((b, idx) => {
    if (q && !(b.title + ' ' + b.author).toLowerCase().includes(q)) return;
    const row = document.createElement('div');
    row.className = 'book-row' + (!isNewMode && idx === selectedIdx ? ' active' : '');
    row.setAttribute('role', 'button');
    row.tabIndex = 0;
    const src = b.cover ? '/' + b.cover + '?v=' + bust : '';
    const badge =
      b.status === 'tbr' ? ' · TBR' :
      b.status === 'dnf' ? ' · DNF' :
      b.status === 'reading' ? ' · Reading' : '';
    row.innerHTML = `
      ${canReorder ? '<span class="drag-handle" title="Drag to reorder">⋮⋮</span>' : ''}
      <img src="${src}" alt="" />
      <div class="info"><div class="t">${b.title}</div><div class="a">${b.author}${badge}</div></div>
      ${canReorder ? '<div class="move-btns"><button type="button" class="move-btn" data-dir="-1" title="Move up">↑</button><button type="button" class="move-btn" data-dir="1" title="Move down">↓</button></div>' : ''}
    `;
    row.onclick = (e) => {
      if (e.target.closest('.move-btn')) return;
      openExisting(idx);
    };
    if (canReorder) {
      row.draggable = true;
      row.ondragstart = () => { dragFromIdx = idx; };
      row.ondragover = (e) => { e.preventDefault(); row.classList.add('drag-over'); };
      row.ondragleave = () => row.classList.remove('drag-over');
      row.ondrop = (e) => {
        e.preventDefault();
        row.classList.remove('drag-over');
        if (dragFromIdx >= 0 && dragFromIdx !== idx) reorderBook(dragFromIdx, idx);
        dragFromIdx = -1;
      };
      row.querySelectorAll('.move-btn').forEach((mb) => {
        mb.onclick = (e) => {
          e.stopPropagation();
          const dir = Number(mb.dataset.dir);
          reorderBook(idx, idx + dir);
        };
      });
    }
    el.appendChild(row);
  });
}

function renderReads(reads) {
  const list = $('reads-list');
  list.innerHTML = '';
  const items = (reads && reads.length) ? reads : [{ started: '', finished: '' }];
  items.forEach((r) => addReadRow(r.started || '', r.finished || ''));
}

function addReadRow(started = '', finished = '') {
  const row = document.createElement('div');
  row.className = 'read-row';
  row.innerHTML = `
    <label>Started</label><input type="date" class="r-start" value="${started}" />
    <label>Finished</label><input type="date" class="r-end" value="${finished}" />
    <button type="button" class="btn" title="Remove read">&times;</button>
  `;
  row.querySelector('button').onclick = () => row.remove();
  $('reads-list').appendChild(row);
}

function collectReads() {
  return Array.from(document.querySelectorAll('#reads-list .read-row'))
    .map((row) => ({
      started: row.querySelector('.r-start').value.trim(),
      finished: row.querySelector('.r-end').value.trim(),
    }))
    .filter((r) => r.started || r.finished);
}

function openExisting(idx) {
  isNewMode = false;
  selectedIdx = idx;
  pendingCoverUrl = '';
  const b = books[idx];
  renderSidebar();
  $('editor-heading').textContent = 'Edit Book';
  $('lookup-box').hidden = true;
  $('editor-panel').hidden = false;
  $('cover-section').hidden = false;
  $('btn-delete').hidden = false;
  $('cand-grid').innerHTML = '';
  $('cover-q').value = '';
  $('cover-url').value = '';
  setToast('');

  $('cur-cover').src = b.cover ? '/' + b.cover + '?v=' + bust : '';
  $('f-title').value = b.title || '';
  $('f-author').value = b.author || '';
  $('f-status').value = ['read', 'reading', 'tbr', 'dnf'].includes(b.status) ? b.status : 'read';
  $('f-rating').value = b.rating || '';
  $('f-format').value = b.format || 'Print';
  $('f-pages').value = b.pages || '';
  $('f-isbn').value = b.isbn || '';
  $('f-tags').value = (b.tags || []).join(', ');
  $('f-notes').value = b.notes || '';
  renderReads(b.reads || []);
}

function openNew() {
  isNewMode = true;
  selectedIdx = -1;
  pendingCoverUrl = '';
  renderSidebar();
  $('editor-heading').textContent = 'Add New Book';
  $('lookup-box').hidden = false;
  $('lookup-results').innerHTML = '';
  $('lookup-q').value = '';
  $('editor-panel').hidden = false;
  $('cover-section').hidden = true;
  $('btn-delete').hidden = true;
  setToast('Tip: Search Open Library above to auto-fill, or enter fields below. You can pick/swap the cover right after saving.');

  $('cur-cover').src = '';
  $('f-title').value = '';
  $('f-author').value = '';
  $('f-status').value = 'read';
  $('f-rating').value = '';
  $('f-format').value = 'Print';
  $('f-pages').value = '';
  $('f-isbn').value = '';
  $('f-tags').value = '';
  $('f-notes').value = '';
  renderReads([{ started: '', finished: new Date().toISOString().slice(0, 10) }]);
  $('lookup-q').focus();
}

$('btn-new').onclick = openNew;
$('btn-add-read').onclick = () => addReadRow('', '');
$('side-search').oninput = renderSidebar;

$('btn-lookup').onclick = async () => {
  const q = $('lookup-q').value.trim();
  if (!q) return;
  setToast('Searching Open Library...');
  const res = await fetch('/api/lookup?q=' + encodeURIComponent(q));
  const items = await res.json();
  const box = $('lookup-results');
  box.innerHTML = '';
  if (!items.length) { setToast('No Open Library matches found.'); return; }
  setToast('Click a match to auto-fill.');
  items.forEach((it) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'lookup-item';
    btn.innerHTML = `<span><strong>${it.title}</strong> — ${it.author} (${it.year || '—'})</span><span>${it.pages ? it.pages + 'p' : ''}</span>`;
    btn.onclick = () => {
      $('f-title').value = it.title || '';
      $('f-author').value = it.author || '';
      $('f-isbn').value = it.isbn || '';
      $('f-pages').value = it.pages || '';
      pendingCoverUrl = it.coverUrl || '';
      if (pendingCoverUrl) $('cur-cover').src = pendingCoverUrl;
      box.innerHTML = '';
      setToast('Auto-filled! Add your dates/rating and click Save Changes.');
    };
    box.appendChild(btn);
  });
};

$('book-form').onsubmit = async (e) => {
  e.preventDefault();
  const payload = {
    title: $('f-title').value.trim(),
    author: $('f-author').value.trim(),
    status: $('f-status').value,
    rating: $('f-rating').value,
    format: $('f-format').value,
    pages: $('f-pages').value,
    isbn: $('f-isbn').value.trim(),
    tags: $('f-tags').value,
    reads: collectReads(),
    notes: $('f-notes').value,
  };
  if (isNewMode) {
    setToast('Adding book...');
    const res = await fetch('/api/books', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ book: payload, coverUrl: pendingCoverUrl }),
    });
    const out = await res.json();
    if (out.ok) {
      await loadBooks();
      bust = Date.now();
      openExisting(out.idx);
      setToast(`Added "${payload.title}" to books.js! You can swap its cover below if needed.`);
    } else {
      setToast('Error: ' + (out.error || 'could not add book'));
    }
  } else {
    setToast('Saving...');
    const res = await fetch('/api/books/' + selectedIdx, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const out = await res.json();
    if (out.ok) {
      books[selectedIdx] = out.book;
      renderSidebar();
      setToast(`Saved "${out.book.title}" to books.js.`);
    } else {
      setToast('Error: ' + (out.error || 'save failed'));
    }
  }
};

$('btn-delete').onclick = async () => {
  if (isNewMode || selectedIdx < 0) return;
  const title = books[selectedIdx].title;
  if (!confirm(`Delete "${title}" from books.js?`)) return;
  const res = await fetch('/api/books/' + selectedIdx, { method: 'DELETE' });
  const out = await res.json();
  if (out.ok) {
    selectedIdx = -1;
    $('editor-panel').hidden = true;
    $('editor-heading').textContent = 'Select a book or click + New';
    await loadBooks();
    setToast(`Deleted "${title}".`);
  }
};

async function findCovers() {
  if (isNewMode || selectedIdx < 0) return;
  setToast('Searching Open Library & Google Books for covers...');
  $('cand-grid').innerHTML = '';
  const q = $('cover-q').value.trim();
  const res = await fetch(`/api/candidates?idx=${selectedIdx}&q=${encodeURIComponent(q)}`);
  const cands = await res.json();
  setToast(cands.length ? `Found ${cands.length} cover candidates — click any cover to save.` : 'No candidates found. Try pasting an image URL or uploading a file.');
  const grid = $('cand-grid');
  cands.forEach((c) => {
    const card = document.createElement('button');
    card.type = 'button';
    card.className = 'cand';
    card.innerHTML = `<img src="${c.url}" loading="lazy" /><div class="src">${c.source}</div>`;
    const img = card.querySelector('img');
    img.onerror = () => card.remove();
    img.onload = () => { if (img.naturalWidth < 20) card.remove(); };
    card.onclick = () => saveCover({ url: c.url });
    grid.appendChild(card);
  });
}

async function saveCover(body) {
  setToast('Downloading & saving cover...');
  const res = await fetch('/api/cover/' + selectedIdx, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const out = await res.json();
  if (out.ok) {
    books[selectedIdx].cover = out.cover;
    bust = Date.now();
    $('cur-cover').src = '/' + out.cover + '?v=' + bust;
    renderSidebar();
    setToast(`Saved cover to ${out.cover}.`);
  } else {
    setToast('Cover error: ' + (out.error || 'failed'));
  }
}

$('btn-find-covers').onclick = findCovers;
$('btn-use-url').onclick = () => {
  const url = $('cover-url').value.trim();
  if (url) saveCover({ url });
};
$('file-in').onchange = (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => saveCover({ dataUrl: reader.result });
  reader.readAsDataURL(file);
};

loadBooks();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def serve_static_file(self, rel_path):
        rel_path = rel_path.lstrip("/") or "index.html"
        full = os.path.normpath(os.path.join(ROOT, rel_path))
        if not full.startswith(ROOT) or not os.path.isfile(full):
            self.send_response(404)
            self.end_headers()
            return
        ctype, _ = mimetypes.guess_type(full)
        with open(full, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/":
            body = HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/preview" or path == "/preview/":
            self.serve_static_file("index.html")
            return

        if path.startswith("/preview/"):
            self.serve_static_file(path[len("/preview/"):])
            return

        if path.startswith("/covers/"):
            self.serve_static_file(path)
            return

        if path == "/api/reorder":
            payload = self.read_json()
            from_idx = int(payload.get("fromIdx", -1))
            to_idx = int(payload.get("toIdx", -1))
            header, data = load_books()
            books = data.get("books", [])
            if not (0 <= from_idx < len(books) and 0 <= to_idx < len(books)):
                self.send_json({"ok": False, "error": "Invalid indices"}, 400)
                return
            moved = books.pop(from_idx)
            books.insert(to_idx, moved)
            save_books(header, data)
            self.send_json({"ok": True})
            return

        if path == "/api/books":
            _, data = load_books()
            self.send_json(data.get("books", []))
            return

        if path == "/api/lookup":
            q = qs.get("q", [""])[0]
            self.send_json(search_open_library_books(q))
            return

        if path == "/api/candidates":
            idx = int(qs.get("idx", ["-1"])[0])
            custom_q = qs.get("q", [""])[0]
            _, data = load_books()
            books = data.get("books", [])
            if 0 <= idx < len(books):
                b = books[idx]
                self.send_json(find_cover_candidates(b["title"], b["author"], custom_q))
            else:
                self.send_json([], 404)
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/reorder":
            payload = self.read_json()
            from_idx = int(payload.get("fromIdx", -1))
            to_idx = int(payload.get("toIdx", -1))
            header, data = load_books()
            books = data.get("books", [])
            if not (0 <= from_idx < len(books) and 0 <= to_idx < len(books)):
                self.send_json({"ok": False, "error": "Invalid indices"}, 400)
                return
            moved = books.pop(from_idx)
            books.insert(to_idx, moved)
            save_books(header, data)
            self.send_json({"ok": True})
            return

        if path == "/api/books":
            payload = self.read_json()
            header, data = load_books()
            book = normalize_book_payload(payload.get("book") or {})
            if not book["title"]:
                self.send_json({"ok": False, "error": "Title is required"}, 400)
                return
            cover_url = (payload.get("coverUrl") or "").strip()
            if cover_url:
                rel = f"covers/{slugify(book['title'])}.jpg"
                if curl_download(cover_url, os.path.join(ROOT, rel)):
                    book["cover"] = rel
            data.setdefault("books", []).insert(0, book)
            save_books(header, data)
            self.send_json({"ok": True, "idx": 0, "book": book})
            return

        if path.startswith("/api/cover/"):
            idx = int(path.rsplit("/", 1)[-1])
            payload = self.read_json()
            header, data = load_books()
            books = data.get("books", [])
            if not (0 <= idx < len(books)):
                self.send_json({"ok": False, "error": "Invalid book index"}, 400)
                return
            book = books[idx]
            rel = book.get("cover") or f"covers/{slugify(book['title'])}.jpg"
            dest = os.path.join(ROOT, rel)
            if payload.get("url"):
                if not curl_download(payload["url"], dest):
                    self.send_json({"ok": False, "error": "URL did not return a valid image"}, 400)
                    return
            elif payload.get("dataUrl"):
                m = re.match(r"^data:image/[^;]+;base64,(.*)$", payload["dataUrl"], re.DOTALL)
                if not m:
                    self.send_json({"ok": False, "error": "Invalid image data"}, 400)
                    return
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "wb") as f:
                    f.write(base64.b64decode(m.group(1)))
            else:
                self.send_json({"ok": False, "error": "No image provided"}, 400)
                return
            if book.get("cover") != rel:
                book["cover"] = rel
                save_books(header, data)
            self.send_json({"ok": True, "cover": rel})
            return

        self.send_response(404)
        self.end_headers()

    def do_PUT(self):
        if self.path.startswith("/api/books/"):
            idx = int(self.path.rsplit("/", 1)[-1])
            payload = self.read_json()
            header, data = load_books()
            books = data.get("books", [])
            if not (0 <= idx < len(books)):
                self.send_json({"ok": False, "error": "Invalid book index"}, 400)
                return
            updated = normalize_book_payload(payload, existing=books[idx])
            books[idx] = updated
            save_books(header, data)
            self.send_json({"ok": True, "book": updated})
            return
        self.send_response(404)
        self.end_headers()

    def do_DELETE(self):
        if self.path.startswith("/api/books/"):
            idx = int(self.path.rsplit("/", 1)[-1])
            header, data = load_books()
            books = data.get("books", [])
            if not (0 <= idx < len(books)):
                self.send_json({"ok": False, "error": "Invalid book index"}, 400)
                return
            books.pop(idx)
            save_books(header, data)
            self.send_json({"ok": True})
            return
        self.send_response(404)
        self.end_headers()


if __name__ == "__main__":
    print(f"Library Studio running:")
    print(f"  Editor:  http://127.0.0.1:{PORT}/")
    print(f"  Preview: http://127.0.0.1:{PORT}/preview/")
    print("Press Ctrl+C to stop.")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
