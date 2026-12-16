(() => {
  const data = window.BOOKSHELF_DATA || { owner: "", subtitle: "", books: [] };
  const books = Array.isArray(data.books) ? data.books : [];

  const state = {
    query: "",
    status: "all",
    year: "all",
    tag: "all",
    sort: "custom",
    view: "shelf",
  };

  const els = {
    title: document.getElementById("shelf-title"),
    stats: document.getElementById("stats"),
    search: document.getElementById("search-input"),
    status: document.getElementById("status-filter"),
    year: document.getElementById("year-filter"),
    tag: document.getElementById("tag-filter"),
    sort: document.getElementById("sort-select"),
    btnShelf: document.getElementById("btn-shelf"),
    btnTbr: document.getElementById("btn-tbr"),
    btnDnf: document.getElementById("btn-dnf"),
    btnFilterToggle: document.getElementById("btn-filter-toggle"),
    filterDrawer: document.getElementById("filter-drawer"),
    btnReset: document.getElementById("btn-reset"),
    root: document.getElementById("library-root"),
    backdrop: document.getElementById("modal-backdrop"),
    close: document.getElementById("modal-close"),
    modalCover: document.getElementById("modal-cover"),
    modalBadge: document.getElementById("modal-status-badge"),
    modalTitle: document.getElementById("modal-title"),
    modalAuthor: document.getElementById("modal-author"),
    modalMeta: document.getElementById("modal-meta"),
    modalTags: document.getElementById("modal-tags"),
    modalNotes: document.getElementById("modal-notes"),
  };

  function coverUrl(book) {
    if (book.cover) return book.cover;
    if (book.isbn) {
      const clean = String(book.isbn).replace(/[^0-9Xx]/g, "");
      if (clean) return `https://covers.openlibrary.org/b/isbn/${clean}-L.jpg?default=false`;
    }
    return "";
  }

  const STAR_FULL = `<svg class="star-svg" viewBox="0 0 20 20" aria-hidden="true"><path fill="currentColor" d="M10 1.5l2.6 5.3 5.9.8-4.2 4.1 1 5.8L10 14.8l-5.3 2.7 1-5.8-4.2-4.1 5.9-.8z"/></svg>`;
  const STAR_HALF = `<svg class="star-svg" viewBox="0 0 20 20" aria-hidden="true"><defs><linearGradient id="halfStar"><stop offset="50%" stop-color="currentColor"/><stop offset="50%" stop-color="var(--star-empty)"/></linearGradient></defs><path fill="url(#halfStar)" d="M10 1.5l2.6 5.3 5.9.8-4.2 4.1 1 5.8L10 14.8l-5.3 2.7 1-5.8-4.2-4.1 5.9-.8z"/></svg>`;
  const STAR_EMPTY = `<svg class="star-svg" viewBox="0 0 20 20" aria-hidden="true"><path fill="var(--star-empty)" d="M10 1.5l2.6 5.3 5.9.8-4.2 4.1 1 5.8L10 14.8l-5.3 2.7 1-5.8-4.2-4.1 5.9-.8z"/></svg>`;

  function renderStars(rating) {
    const val = Math.max(0, Math.min(5, Number(rating) || 0));
    if (!val) return "—";
    const full = Math.floor(val);
    const half = val - full >= 0.5 ? 1 : 0;
    const empty = 5 - full - half;
    return `<span class="star-row" title="${val}/5">${STAR_FULL.repeat(full)}${half ? STAR_HALF : ""}${STAR_EMPTY.repeat(empty)}</span>`;
  }

  function parseLocalDate(str) {
    if (!str || typeof str !== "string") return null;
    const m = str.trim().match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (!m) return null;
    return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  }

  function todayLocal() {
    const d = new Date();
    return new Date(d.getFullYear(), d.getMonth(), d.getDate());
  }

  function daysBetweenInclusive(a, b) {
    const ms = 86400000;
    const utcA = Date.UTC(a.getFullYear(), a.getMonth(), a.getDate());
    const utcB = Date.UTC(b.getFullYear(), b.getMonth(), b.getDate());
    return Math.max(1, Math.round((utcB - utcA) / ms) + 1);
  }

  function fmtLongDate(d) {
    return d.toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });
  }

  function getReads(book) {
    if (Array.isArray(book.reads) && book.reads.length) {
      return book.reads.map((r) => ({
        started: (r.started || "").trim(),
        finished: (r.finished || "").trim(),
      }));
    }
    const ds = (book.dateStarted || "").trim();
    const dr = (book.dateRead || "").trim();
    if (ds || dr) return [{ started: ds, finished: dr }];
    return [];
  }

  function readYears(book) {
    const years = new Set();
    getReads(book).forEach((r) => {
      const f = parseLocalDate(r.finished);
      const s = parseLocalDate(r.started);
      if (f) years.add(f.getFullYear());
      else if (s) years.add(s.getFullYear());
    });
    if (!years.size && book.yearRead) years.add(Number(book.yearRead));
    return [...years].sort((a, b) => b - a);
  }

  function latestReadDateStr(book) {
    const reads = getReads(book);
    let best = "";
    reads.forEach((r) => {
      const cand = r.finished || r.started || "";
      if (cand > best) best = cand;
    });
    if (!best && book.yearRead) best = `${book.yearRead}-00-00`;
    return best;
  }

  function formatReadEntry(read, isOngoing) {
    const s = parseLocalDate(read.started);
    const f = parseLocalDate(read.finished);
    const today = todayLocal();
    if (s && f) {
      const days = daysBetweenInclusive(s <= f ? s : f, s <= f ? f : s);
      return {
        text: `${fmtLongDate(s)} - ${fmtLongDate(f)}`,
        dur: `${days} ${days === 1 ? "day" : "days"}`,
      };
    }
    if (s && isOngoing) {
      const days = daysBetweenInclusive(s, today >= s ? today : s);
      return {
        text: `${fmtLongDate(s)} - Present`,
        dur: `${days} ${days === 1 ? "day" : "days"}`,
      };
    }
    if (f) {
      return { text: `Finished ${fmtLongDate(f)}`, dur: "" };
    }
    if (s) {
      return { text: `Started ${fmtLongDate(s)}`, dur: "" };
    }
    return { text: "—", dur: "" };
  }

  function latestDurationLabel(book) {
    const reads = getReads(book);
    if (!reads.length) return "—";
    const last = reads[reads.length - 1];
    const info = formatReadEntry(last, book.status === "reading" && !last.finished);
    if (!info.dur) return reads.length > 1 ? `${reads.length}×` : "—";
    return reads.length > 1 ? `${info.dur} (${reads.length}×)` : info.dur;
  }

  function ordinal(n) {
    const s = ["th", "st", "nd", "rd"];
    const v = n % 100;
    return n + (s[(v - 20) % 10] || s[v] || s[0]);
  }

  function shortTitle(title) {
    return title.replace(/\s*\([^)]*#\d+[^)]*\)\s*$/, "").split(":")[0].trim();
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function createCoverWrap(book, showReadingTag = true) {
    const wrap = document.createElement("div");
    wrap.className = "catalog-cover-wrap";

    const fallback = document.createElement("div");
    fallback.className = "cloth-cover";
    fallback.innerHTML = `<div class="cloth-title">${escapeHtml(book.title)}</div><div class="cloth-author">${escapeHtml(book.author)}</div>`;

    const url = coverUrl(book);
    if (url) {
      const img = document.createElement("img");
      img.src = url;
      img.alt = `${book.title} by ${book.author}`;
      img.loading = "lazy";
      img.addEventListener("error", () => img.replaceWith(fallback));
      img.addEventListener("load", () => {
        if (img.naturalWidth < 10) img.replaceWith(fallback);
      });
      wrap.appendChild(img);
    } else {
      wrap.appendChild(fallback);
    }

    if (showReadingTag && book.status === "reading") {
      const tag = document.createElement("span");
      tag.className = "catalog-reading-tag";
      tag.textContent = "Reading";
      wrap.appendChild(tag);
    }

    return wrap;
  }

  function initHeaderAndFilters() {
    els.title.textContent = "My Digital Bookshelf";
    document.title = "My Digital Bookshelf";

    const shelfBooks = books.filter((b) => b.status !== "tbr" && b.status !== "dnf");
    const finished = shelfBooks.filter((b) => b.status !== "reading").length;
    const reading = shelfBooks.filter((b) => b.status === "reading").length;
    els.stats.innerHTML = `${reading ? `<span>${reading} reading</span><span>·</span>` : ""}<span>${finished} read</span>`;

    const years = [...new Set(shelfBooks.flatMap((b) => readYears(b)))].sort((a, b) => b - a);
    years.forEach((y) => {
      const opt = document.createElement("option");
      opt.value = String(y);
      opt.textContent = String(y);
      els.year.appendChild(opt);
    });

    const tags = [...new Set(books.flatMap((b) => b.tags || []))].sort();
    if (tags.length >= 2) {
      els.tag.hidden = false;
      tags.forEach((tag) => {
        const opt = document.createElement("option");
        opt.value = tag;
        opt.textContent = tag;
        els.tag.appendChild(opt);
      });
    }
  }

  function updateFilterIndicator() {
    const active =
      state.query.trim() !== "" ||
      state.status !== "all" ||
      state.year !== "all" ||
      state.tag !== "all" ||
      state.sort !== "custom";
    els.btnFilterToggle.classList.toggle("has-active", active);
    els.btnReset.hidden = !active;
  }

  function sortList(list) {
    if (state.sort === "custom") return list.slice();
    return list.slice().sort((a, b) => {
      if (state.sort === "rating-desc") {
        const diff = (Number(b.rating) || 0) - (Number(a.rating) || 0);
        if (diff !== 0) return diff;
      } else if (state.sort === "rating-asc") {
        const ra = Number(a.rating) || 99;
        const rb = Number(b.rating) || 99;
        if (ra !== rb) return ra - rb;
      } else if (state.sort === "title") {
        return (a.title || "").localeCompare(b.title || "");
      }
      const da = latestReadDateStr(a);
      const db = latestReadDateStr(b);
      if (da !== db) return db.localeCompare(da);
      return (a.title || "").localeCompare(b.title || "");
    });
  }

  function filteredBooks() {
    const q = state.query.trim().toLowerCase();
    const isTbrView = state.view === "tbr";
    const isDnfView = state.view === "dnf";
    const matched = books.filter((b) => {
      const st = b.status || "read";
      if (isTbrView) {
        if (st !== "tbr") return false;
      } else if (isDnfView) {
        if (st !== "dnf") return false;
      } else {
        if (st === "tbr" || st === "dnf") return false;
        if (state.status !== "all" && st !== state.status) return false;
        if (state.year !== "all" && !readYears(b).map(String).includes(state.year)) return false;
      }
      if (state.tag !== "all" && !(b.tags || []).includes(state.tag)) return false;
      if (q) {
        const hay = [b.title, b.author, ...(b.tags || []), b.notes || ""].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (isTbrView) {
      const tbr = sortList(matched);
      return { reading: [], finished: [], tbr, dnf: [], all: tbr };
    }
    if (isDnfView) {
      const dnf = sortList(matched);
      return { reading: [], finished: [], tbr: [], dnf, all: dnf };
    }
    const reading = sortList(matched.filter((b) => b.status === "reading"));
    const finished = sortList(matched.filter((b) => b.status !== "reading"));
    return { reading, finished, tbr: [], dnf: [], all: [...reading, ...finished] };
  }

  function buildCatalogGrid(items, showReadingTag, isTbr = false) {
    const grid = document.createElement("div");
    grid.className = "catalog-grid";
    items.forEach((book) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "catalog-item";

      const coverWrap = createCoverWrap(book, showReadingTag);
      const reads = getReads(book);
      const yrs = readYears(book);
      const yearText = yrs.length ? String(yrs[0]) : "—";
      const countSuffix = reads.length > 1 ? ` · ${reads.length}×` : "";
      const leftMeta = isTbr
        ? (book.pages ? `${book.pages} pages` : (book.format || "TBR"))
        : (yearText + countSuffix);
      const rightMeta = isTbr ? "" : `<span class="stars">${renderStars(book.rating)}</span>`;

      const meta = document.createElement("div");
      meta.className = "catalog-meta";
      meta.innerHTML = `
        <div class="catalog-title">${escapeHtml(shortTitle(book.title))}</div>
        <div class="catalog-author">${escapeHtml(book.author)}</div>
        <div class="catalog-sub">
          <span>${escapeHtml(leftMeta)}</span>
          ${rightMeta}
        </div>
      `;

      btn.append(coverWrap, meta);
      btn.addEventListener("click", () => openModal(book));
      grid.appendChild(btn);
    });
    return grid;
  }

  function renderSingleSection(items, heading, isTbr = false) {
    const container = document.createElement("div");
    container.className = "catalog-sections";
    const sec = document.createElement("section");
    sec.innerHTML = `<h2 class="catalog-section-heading"><span>${escapeHtml(heading)}</span><span class="section-count">${items.length}</span></h2>`;
    sec.appendChild(buildCatalogGrid(items, false, isTbr));
    container.appendChild(sec);
    els.root.replaceChildren(container);
  }

  function renderCatalog({ reading, finished }) {
    const container = document.createElement("div");
    container.className = "catalog-sections";

    const bothGroups = reading.length > 0 && finished.length > 0;

    if (reading.length) {
      const sec = document.createElement("section");
      if (bothGroups) {
        sec.innerHTML = `<h2 class="catalog-section-heading"><span>Currently Reading</span><span class="section-count">${reading.length}</span></h2>`;
      }
      sec.appendChild(buildCatalogGrid(reading, !bothGroups));
      container.appendChild(sec);
    }

    if (finished.length) {
      const sec = document.createElement("section");
      if (bothGroups) {
        sec.innerHTML = `<h2 class="catalog-section-heading"><span>Finished</span><span class="section-count">${finished.length}</span></h2>`;
      }
      sec.appendChild(buildCatalogGrid(finished, false));
      container.appendChild(sec);
    }

    els.root.replaceChildren(container);
  }

  function render() {
    updateFilterIndicator();
    const isSubList = state.view === "tbr" || state.view === "dnf";
    els.status.hidden = isSubList;
    els.year.hidden = isSubList;
    const groups = filteredBooks();
    if (!groups.all.length) {
      const msg = state.view === "tbr"
        ? "Your TBR list is empty."
        : (state.view === "dnf" ? "Your DNF list is empty." : "No books match that filter.");
      els.root.innerHTML = `<div class="empty-state">${msg}</div>`;
      return;
    }
    if (state.view === "tbr") {
      renderSingleSection(groups.tbr, "To Be Read", true);
    } else if (state.view === "dnf") {
      renderSingleSection(groups.dnf, "Did Not Finish", false);
    } else {
      renderCatalog(groups);
    }
  }

  function openModal(book) {
    els.modalCover.replaceChildren(createCoverWrap(book, false));
    const reads = getReads(book);
    const statusLabel =
      book.status === "reading" ? "Currently Reading" :
      book.status === "tbr" ? "To Be Read" :
      book.status === "dnf" ? "Did Not Finish" : "Finished";
    const badgeParts = [statusLabel];
    if (reads.length > 1) badgeParts.push(`${reads.length} reads`);
    els.modalBadge.textContent = badgeParts.join(" · ");

    els.modalTitle.textContent = book.title;
    els.modalAuthor.textContent = `by ${book.author}`;

    const metaBits = [];
    if (book.status !== "tbr") {
      if (reads.length) {
        const rows = reads.map((r, i) => {
          const isOngoing = book.status === "reading" && i === reads.length - 1 && !r.finished;
          const info = formatReadEntry(r, isOngoing);
          const label = reads.length > 1 ? `<span class="modal-read-label">${ordinal(i + 1)} read:</span>` : "";
          const dur = info.dur ? `<span class="modal-read-dur">(${escapeHtml(info.dur)})</span>` : "";
          return `<div class="modal-read-row">${label}<span>${escapeHtml(info.text)}</span>${dur}</div>`;
        });
        metaBits.push(`<div class="modal-reads">${rows.join("")}</div>`);
      } else if (book.yearRead) {
        metaBits.push(`<div class="modal-reads"><div class="modal-read-row"><span>Read in ${escapeHtml(String(book.yearRead))}</span></div></div>`);
      } else {
        metaBits.push(`<div class="modal-reads"><div class="modal-read-row"><span>Dates: —</span></div></div>`);
      }
    }

    if (book.format) metaBits.push(`<span>Format: ${escapeHtml(book.format)}</span>`);
    if (book.pages) metaBits.push(`<span>${escapeHtml(String(book.pages))} pages</span>`);
    if (book.rating) metaBits.push(`<span class="modal-rating">Rating: ${renderStars(book.rating)} (${escapeHtml(String(book.rating))}/5)</span>`);
    els.modalMeta.innerHTML = metaBits.join("");

    els.modalTags.replaceChildren(
      ...(book.tags || []).map((t) => {
        const spanEl = document.createElement("span");
        spanEl.className = "tag";
        spanEl.textContent = t;
        return spanEl;
      })
    );

    els.modalNotes.textContent = book.notes || "No notes added yet.";
    els.backdrop.hidden = false;
    document.body.style.overflow = "hidden";
    els.close.focus();
  }

  function closeModal() {
    els.backdrop.hidden = true;
    document.body.style.overflow = "";
  }

  function setView(mode) {
    state.view = mode;
    els.btnShelf.classList.toggle("active", mode === "shelf");
    els.btnTbr.classList.toggle("active", mode === "tbr");
    els.btnDnf.classList.toggle("active", mode === "dnf");
    render();
  }

  els.search.addEventListener("input", (e) => { state.query = e.target.value; render(); });
  els.status.addEventListener("change", (e) => { state.status = e.target.value; render(); });
  els.year.addEventListener("change", (e) => { state.year = e.target.value; render(); });
  els.tag.addEventListener("change", (e) => { state.tag = e.target.value; render(); });
  els.sort.addEventListener("change", (e) => { state.sort = e.target.value; render(); });
  els.btnShelf.addEventListener("click", () => setView("shelf"));
  els.btnTbr.addEventListener("click", () => setView("tbr"));
  els.btnDnf.addEventListener("click", () => setView("dnf"));

  els.btnFilterToggle.addEventListener("click", () => {
    const opening = els.filterDrawer.hidden;
    els.filterDrawer.hidden = !opening;
    els.btnFilterToggle.classList.toggle("is-open", opening);
    els.btnFilterToggle.setAttribute("aria-expanded", String(opening));
    els.btnFilterToggle.textContent = opening ? "Filter −" : "Filter +";
    if (opening) els.search.focus();
  });

  els.btnReset.addEventListener("click", () => {
    state.query = "";
    state.status = "all";
    state.year = "all";
    state.tag = "all";
    state.sort = "custom";
    els.search.value = "";
    els.status.value = "all";
    els.year.value = "all";
    els.tag.value = "all";
    els.sort.value = "custom";
    render();
  });

  els.close.addEventListener("click", closeModal);
  els.backdrop.addEventListener("click", (e) => { if (e.target === els.backdrop) closeModal(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !els.backdrop.hidden) closeModal(); });

  initHeaderAndFilters();
  render();
})();
