# My Digital Bookshelf

A minimal, zero-build personal digital bookshelf. Static HTML/CSS/JS when deployed, paired with a local-only editor script when you want to add or update books.

## Edit Books & Covers Locally
Run the local Library Studio in Terminal:
```bash
cd ~/Code/projects/bookshelf
python3 edit_shelf.py
```
- **Editor:** `http://127.0.0.1:8793/` — add books (with Open Library auto-fill), edit metadata/notes, add multiple read dates, and browse/paste/upload covers directly into `covers/`.
- **Live static preview:** `http://127.0.0.1:8793/preview/` (or double-click `index.html` in Finder anytime).

*(CLI alternative: `python3 add_book.py`, or edit `books.js` directly.)*

## Deploy to GitHub Pages (Free, ~1 min)
1. Initialize git and push to a new GitHub repo (e.g. `bookshelf`):
   ```bash
   git init
   git add .
   git commit -m "Initial bookshelf"
   git branch -M main
   git remote add origin https://github.com/<your-username>/bookshelf.git
   git push -u origin main
   ```
2. On GitHub: **Settings → Pages → Build and deployment → Source: Deploy from a branch → `main` / `/ (root)` → Save**.
3. Your static shelf goes live at `https://<your-username>.github.io/bookshelf/`.

After any local edit in `edit_shelf.py`, publish with:
```bash
git add books.js covers && git commit -m "Update bookshelf" && git push
```
