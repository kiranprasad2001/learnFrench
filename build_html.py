"""Generate a self-contained interactive index.html: courses grid →
course detail with level bands → section accordions →
passage + audio + questions.

Reads output/*_data.json. Levels are inferred from section titles
by extracting the (A1)/(A2)/(B1)/(B2)/(Intensif) suffix.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

OUT = Path(__file__).parent / "output"
INDEX = OUT / "index.html"

COURSE_ORDER = ["Reading", "Grammar", "Listening", "Vocabulary", "Books", "LingoPie"]

COURSE_META = {
    "Reading": {
        "desc": "Practice reading short passages and answering questions to improve your comprehension, speed, and understanding of key details.",
        "category": "reading", "language": "French", "level": "Beginner",
        "count_label": "Readings", "gradient": "linear-gradient(135deg,#8b6f47,#cb8e4f)",
    },
    "Grammar": {
        "desc": "Study French grammar rules with structured practice that builds your accuracy and fluency.",
        "category": "grammar", "language": "French", "level": "Beginner",
        "count_label": "Lessons", "gradient": "linear-gradient(135deg,#7c5e3c,#b87b3c)",
    },
    "Listening": {
        "desc": "Listen to real-life conversations and audio clips, then answer questions to sharpen your listening skills.",
        "category": "listening", "language": "French", "level": "Intermediate",
        "count_label": "Listenings", "gradient": "linear-gradient(135deg,#3a5b8c,#5b7fb5)",
    },
    "Vocabulary": {
        "desc": "Learn and review essential vocabulary through targeted exercises that build your active word bank.",
        "category": "vocabulary", "language": "French", "level": "Beginner",
        "count_label": "Sets", "gradient": "linear-gradient(135deg,#a07842,#cb8e4f)",
    },
    "Books": {
        "desc": "Explore curated French learning books filled with structured lessons and exercises.",
        "category": "books", "language": "French", "level": "All Levels",
        "count_label": "Books", "gradient": "linear-gradient(135deg,#5b7e6e,#7fa090)",
    },
    "LingoPie": {
        "desc": "Watch real French TV shows and movies with interactive subtitles to learn naturally.",
        "category": "media", "language": "French", "level": "All Levels",
        "count_label": "Items", "gradient": "linear-gradient(135deg,#6b5b8a,#8e7eb0)",
    },
}

LEVEL_ORDER = ["A1", "A2", "B1", "B2", "Intensif"]
LEVEL_RE = re.compile(r"\(([AB][12]|Intensif)\)", re.IGNORECASE)

BOOKS_DIR = OUT / "Books"
# Cover gradient palette for books (cycled by index).
BOOK_GRADIENTS = [
    "linear-gradient(135deg,#3b82f6,#1e40af)",
    "linear-gradient(135deg,#f59e0b,#b45309)",
    "linear-gradient(135deg,#ef4444,#7f1d1d)",
    "linear-gradient(135deg,#10b981,#065f46)",
    "linear-gradient(135deg,#8b5cf6,#5b21b6)",
    "linear-gradient(135deg,#ec4899,#831843)",
    "linear-gradient(135deg,#f97316,#7c2d12)",
    "linear-gradient(135deg,#0ea5e9,#075985)",
    "linear-gradient(135deg,#84cc16,#3f6212)",
    "linear-gradient(135deg,#a855f7,#581c87)",
]
BOOK_LEVEL_RE = re.compile(r"\(([AB][12]|C[12]|Intensif)\)", re.IGNORECASE)


def collect_books() -> list[dict]:
    """Scan output/Books/ for PDFs and produce book entries."""
    if not BOOKS_DIR.exists():
        return []
    books = []
    for i, p in enumerate(sorted(BOOKS_DIR.glob("*.pdf"))):
        name = p.stem.strip()
        m = BOOK_LEVEL_RE.search(name)
        level = m.group(1).upper() if m else None
        # Strip leading "(A1) " or trailing " (A1)" if present
        clean = BOOK_LEVEL_RE.sub("", name).strip().strip("-").strip()
        books.append({
            "title": clean or name,
            "level": level,
            "path": f"Books/{p.name}",
            "size_mb": round(p.stat().st_size / (1024 * 1024), 1),
            "gradient": BOOK_GRADIENTS[i % len(BOOK_GRADIENTS)],
        })
    return books


def detect_level(title: str) -> str:
    m = LEVEL_RE.search(title or "")
    if not m:
        return "A1"
    v = m.group(1)
    return v[0].upper() + v[1:].lower() if v.lower() == "intensif" else v.upper()


def group_by_level(sections: list[dict]) -> list[dict]:
    by = {}
    for s in sections:
        lvl = (s.get("level") or "").strip() or detect_level(s.get("title", ""))
        by.setdefault(lvl, []).append(s)
    out = []
    for lvl in LEVEL_ORDER:
        if lvl in by:
            out.append({"level": lvl, "sections": by[lvl]})
    for lvl, secs in by.items():
        if lvl not in LEVEL_ORDER:
            out.append({"level": lvl, "sections": secs})
    return out


HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>French</title>
<meta name="robots" content="noindex,nofollow">
<meta name="referrer" content="no-referrer">
<style>
  :root {
    --bg: #f3f4f6;
    --panel: #fff;
    --ink: #111827;
    --ink-soft: #374151;
    --muted: #6b7280;
    --border: #e5e7eb;
    --border-soft: #f3f4f6;
    --orange: #cb8e4f;
    --orange-dark: #b87b3c;
    --orange-soft: #cb8e4f1a;
    --orange-light: #fdf6ec;
    --green: #16a34a;
    --green-ink: #15803d;
    --green-soft: #f0fdf4;
    --red: #dc2626;
    --red-soft: #fef2f2;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; }
  body { font: 15px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", sans-serif;
         background: var(--bg); color: var(--ink); -webkit-font-smoothing: antialiased; }
  button { font: inherit; }

  .icon { width: 18px; height: 18px; flex: 0 0 18px; }

  /* ---------- views ---------- */
  .view { display: none; }
  .view.active { display: block; }

  /* ---------- HOME ---------- */
  #view-home { padding: 32px 28px 80px; max-width: 1200px; margin: 0 auto; }
  .home-head { display: flex; justify-content: space-between; align-items: center;
               margin-bottom: 24px; }
  .home-head h1 { font-size: 30px; margin: 0; font-weight: 700; }
  .filter { padding: 8px 14px; border: 1px solid var(--border); border-radius: 8px;
            background: #fff; font: inherit; font-size: 14px; cursor: pointer; }

  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
          gap: 22px; }
  .card { background: var(--panel); border-radius: 14px; overflow: hidden;
          box-shadow: 0 1px 3px rgba(0,0,0,.05), 0 1px 2px rgba(0,0,0,.06);
          display: flex; flex-direction: column; transition: transform .15s, box-shadow .15s;
          cursor: pointer; }
  .card:hover { transform: translateY(-2px); box-shadow: 0 8px 24px rgba(0,0,0,.08); }
  .card[data-empty="1"] { cursor: default; opacity: .65; }
  .card[data-empty="1"]:hover { transform: none; box-shadow: 0 1px 3px rgba(0,0,0,.05); }
  .card-img { height: 175px; background-size: cover; background-position: center;
              position: relative; }
  .card-img::after { content: ''; position: absolute; inset: 0;
                     background: linear-gradient(180deg,rgba(0,0,0,0) 60%,rgba(0,0,0,.15)); }
  .card-body { padding: 18px 20px 20px; display: flex; flex-direction: column;
               flex: 1; gap: 10px; }
  .card-body h3 { margin: 0; font-size: 20px; font-weight: 700; }
  .card-body p { margin: 0; color: var(--muted); font-size: 13.5px; line-height: 1.5;
                 display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
                 overflow: hidden; }
  .progress-row { display: flex; justify-content: space-between; font-size: 12.5px;
                  color: var(--muted); margin-top: 6px; }
  .progress-bar { height: 4px; background: var(--border); border-radius: 2px; margin-top: 4px;
                  overflow: hidden; }
  .progress-bar > div { height: 100%; background: var(--orange); width: 0%; }
  .cta { margin-top: auto; padding: 11px 16px; background: var(--orange); color: #fff;
         border: none; border-radius: 8px; font-weight: 600; cursor: pointer;
         font-size: 14px; transition: filter .15s; }
  .cta:hover { filter: brightness(.95); }
  .cta[disabled] { background: #d1d5db; color: #9ca3af; cursor: not-allowed; }

  /* ---------- COURSE ---------- */
  .banner { position: relative; height: 280px; background-size: cover; background-position: center; }
  .banner::after { content: ''; position: absolute; inset: 0;
                   background: linear-gradient(180deg,rgba(0,0,0,.25),rgba(0,0,0,.4)); }
  .banner-inner { position: relative; z-index: 1; max-width: 940px; margin: 0 auto;
                  height: 100%; padding: 22px 24px; display: flex; flex-direction: column;
                  justify-content: space-between; }
  .back { align-self: flex-start; display: inline-flex; align-items: center; gap: 8px;
          padding: 8px 14px; background: rgba(255,255,255,.95); border: none;
          border-radius: 10px; cursor: pointer; font-size: 14px; font-weight: 600;
          color: var(--ink); box-shadow: 0 2px 6px rgba(0,0,0,.15); }
  .back:hover { background: #fff; }
  .banner h1 { color: #fff; font-size: 56px; margin: 0; font-weight: 700;
               text-shadow: 0 2px 8px rgba(0,0,0,.3); }

  .course-wrap { max-width: 940px; margin: 0 auto; padding: 18px 14px 80px; }

  .info-card { background: var(--panel); border-radius: 14px; padding: 18px 22px;
               margin-bottom: 16px; box-shadow: 0 1px 3px rgba(0,0,0,.04); }
  .info-head { display: flex; justify-content: space-between; align-items: center; }
  .info-head h2 { margin: 0; font-size: 22px; font-weight: 700; }
  .icon-btn { background: none; border: none; cursor: pointer; padding: 4px;
              color: var(--muted); display: inline-flex; align-items: center; }
  .icon-btn:hover { color: var(--ink); }
  .info-card.open .info-arrow { transform: rotate(180deg); }
  .info-arrow { transition: transform .2s; }
  .info-body { display: none; padding-top: 14px; margin-top: 14px;
               border-top: 1px solid var(--border); }
  .info-card.open .info-body { display: block; }
  .info-body p { margin: 0 0 16px; color: var(--ink-soft); font-size: 14.5px; line-height: 1.6; }
  .info-stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; }
  .info-stat .label { font-size: 12px; color: var(--muted); margin-bottom: 4px; }
  .info-stat .val { font-size: 14.5px; color: var(--ink-soft); }

  /* level bands (orange always) */
  .level { background: #fff; border-radius: 12px; margin-bottom: 14px; overflow: hidden;
           box-shadow: 0 1px 3px rgba(0,0,0,.05); }
  .level-head { width: 100%; padding: 16px 20px; background: var(--orange); color: #fff;
                border: none; cursor: pointer; display: flex; align-items: center; gap: 12px;
                text-align: left; }
  .level-head:hover { background: var(--orange-dark); }
  .level-name { font-size: 22px; font-weight: 700; }
  .level-count { background: rgba(255,255,255,.22); color: #fff; padding: 3px 10px;
                 border-radius: 6px; font-size: 12.5px; font-weight: 500; }
  .level-spacer { flex: 1; }
  .reset-btn { display: inline-flex; align-items: center; gap: 6px;
               background: rgba(255,255,255,.12); border: 1px solid rgba(255,255,255,.5);
               color: #fff; padding: 6px 12px; border-radius: 8px; font-size: 13px;
               font-weight: 500; cursor: pointer; }
  .reset-btn:hover { background: rgba(255,255,255,.22); }
  .level-arrow { transition: transform .2s; }
  .level.open .level-arrow { transform: rotate(180deg); }
  .level-body { display: none; padding: 14px; background: #fff; }
  .level.open .level-body { display: block; }

  /* sections inside level */
  .section { background: #fff; border: 1px solid var(--border); border-radius: 10px;
             margin-bottom: 10px; overflow: hidden; transition: box-shadow .15s; }
  .section:hover { box-shadow: 0 1px 4px rgba(0,0,0,.06); }
  .sec-head { width: 100%; padding: 14px 18px; border: none; background: #fff;
              display: flex; justify-content: space-between; align-items: center;
              cursor: pointer; text-align: left; }
  .sec-head:hover { background: #fafafa; }
  .sec-head-left { display: flex; flex-direction: column; gap: 6px; align-items: flex-start; }
  .sec-title { font-size: 15px; font-weight: 600; color: var(--ink); }
  .badge { font-size: 11px; padding: 3px 8px; border-radius: 4px; font-weight: 500;
           background: var(--orange-soft); color: var(--orange-dark); }
  .sec-arrow { transition: transform .2s; color: var(--muted); }
  .section.open .sec-arrow { transform: rotate(180deg); }
  .sec-body { display: none; padding: 18px 20px 22px; border-top: 1px solid var(--border-soft);
              background: #fff; }
  .section.open .sec-body { display: block; }

  .passage { background: #f9fafb; border: 1px solid var(--border); border-radius: 10px;
             padding: 18px 20px; white-space: pre-wrap; font-size: 14.5px;
             line-height: 1.75; color: var(--ink-soft); margin-bottom: 18px; }
  audio { width: 100%; }
  .audios { display: flex; flex-direction: column; gap: 10px; padding: 14px;
            background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 10px;
            margin-bottom: 18px; }
  .audio-label { font-size: 12px; color: #1d4ed8; font-weight: 600;
                 display: flex; align-items: center; gap: 6px; }
  .audio-row { background: #fff; padding: 10px 12px; border-radius: 8px;
               border: 1px solid #bfdbfe; }
  .audio-row .label { font-size: 12px; color: var(--muted); margin-bottom: 4px; }

  /* Word Bank */
  .vocab-layout { display: flex; gap: 18px; align-items: flex-start; }
  .vocab-layout > .word-bank { flex: 0 0 38%; max-width: 38%; }
  .vocab-layout > .vocab-quiz { flex: 1; min-width: 0; }
  @media (max-width: 820px) {
    .vocab-layout { flex-direction: column; }
    .vocab-layout > .word-bank { flex: 1; max-width: 100%; }
  }
  .word-bank { background: #fff; border: 1px solid var(--border); border-radius: 12px;
               padding: 0; margin-bottom: 18px; overflow: hidden; }
  .wb-head { display: flex; justify-content: space-between; align-items: center;
             padding: 14px 18px; border-bottom: 1px solid var(--border-soft); }
  .wb-title { font-size: 16px; font-weight: 700; color: var(--ink); }
  .wb-toggle { background: none; border: none; color: var(--orange);
               font-weight: 600; font-size: 13px; cursor: pointer;
               display: inline-flex; align-items: center; gap: 4px; padding: 0; }
  .wb-toggle:hover { color: var(--orange-dark); }
  .wb-toggle svg { transition: transform .2s; }
  .wb-toggle.shown svg { transform: rotate(180deg); }
  .wb-grid { display: grid; gap: 8px; padding: 16px;
             grid-template-columns: 1fr; }
  .wb-grid.hidden { display: none; }
  .wb-row { display: flex; justify-content: space-between; gap: 12px;
            background: #f9fafb; border: 1px solid var(--border); border-radius: 8px;
            padding: 10px 14px; font-size: 13.5px; }
  .wb-en { color: var(--ink); font-weight: 500; }
  .wb-fr { color: var(--orange-dark); font-weight: 500; }

  /* Vocab quiz */
  .vocab-quiz { background: #fff; border: 1px solid var(--border); border-radius: 12px;
                padding: 22px 24px; }
  .vq-question { font-size: 17px; font-weight: 600; color: var(--ink);
                 text-align: center; margin: 0 0 18px; line-height: 1.4; }
  .vq-options { display: grid; grid-template-columns: 1fr 1fr; gap: 12px;
                margin-bottom: 18px; }
  .vq-opt { padding: 14px 16px; border: 2px solid var(--border); border-radius: 12px;
            background: #f3f4f6; color: #374151; font: inherit; font-weight: 500;
            font-size: 14px; cursor: pointer; transition: all .15s; }
  .vq-opt:hover:not(:disabled):not(.locked) { border-color: var(--orange);
                                              background: var(--orange-light); }
  .vq-opt.correct { border-color: var(--green); background: var(--green-soft);
                    color: var(--green-ink); }
  .vq-opt.wrong { border-color: var(--red); background: var(--red-soft); color: var(--red); }
  .vq-opt.locked { cursor: default; }
  .vq-progress-text { text-align: center; color: var(--muted); font-size: 13px;
                      margin-bottom: 10px; }
  .vq-bar { height: 6px; background: #e5e7eb; border-radius: 3px; overflow: hidden;
            margin-bottom: 16px; }
  .vq-bar > div { height: 100%; background: var(--orange); transition: width .3s; }
  .vq-nav { display: flex; justify-content: space-between; gap: 12px; }
  .vq-nav button { padding: 10px 18px; border-radius: 10px; border: none;
                   font: inherit; font-weight: 600; font-size: 14px; cursor: pointer;
                   transition: all .15s; }
  .vq-nav .vq-prev { background: #f3f4f6; color: var(--muted); }
  .vq-nav .vq-prev:hover:not(:disabled) { background: #e5e7eb; color: var(--ink); }
  .vq-nav .vq-next { background: var(--orange); color: #fff; margin-left: auto; }
  .vq-nav .vq-next:hover:not(:disabled) { filter: brightness(.95); }
  .vq-nav button:disabled { background: #d1d5db; color: #9ca3af; cursor: not-allowed;
                            filter: none; }
  .vq-score { text-align: center; padding: 14px; margin-top: 10px;
              background: var(--green-soft); border: 1px solid #bbf7d0;
              border-radius: 10px; color: var(--green-ink); font-weight: 600; }

  .qs { display: flex; flex-direction: column; gap: 14px; }
  .q { background: #fff; border: 1px solid var(--border-soft); border-radius: 12px;
       padding: 18px 20px; box-shadow: 0 1px 3px rgba(0,0,0,.04); }
  .q-text { font-weight: 600; margin: 0 0 14px; font-size: 15px; line-height: 1.45; }
  .opts { display: flex; flex-direction: column; gap: 12px; }
  .opt { display: flex; align-items: center; gap: 14px; padding: 14px 16px;
         border: 2px solid var(--border-soft); border-radius: 12px;
         background: #fff; cursor: pointer; transition: all .15s;
         box-shadow: 0 1px 2px rgba(0,0,0,.03); }
  .opt:hover:not(.locked) { border-color: var(--orange); background: var(--orange-light); }
  .opt-radio { width: 22px; height: 22px; border-radius: 50%; border: 2px solid #d1d5db;
               background: #fff; flex: 0 0 22px; display: flex; align-items: center;
               justify-content: center; transition: all .15s; }
  .opt-radio::after { content: ''; width: 10px; height: 10px; border-radius: 50%;
                      background: transparent; transition: background .15s; }
  .opt.selected .opt-radio { border-color: var(--orange); }
  .opt.selected .opt-radio::after { background: var(--orange); }
  .opt-text { color: var(--ink-soft); font-size: 14px; }
  .opt.locked { cursor: default; }
  .opt.correct { border-color: var(--green); background: var(--green-soft); }
  .opt.correct .opt-radio { border-color: var(--green); }
  .opt.correct .opt-radio::after { background: var(--green); }
  .opt.correct .opt-text { color: var(--green-ink); font-weight: 500; }
  .opt.wrong { border-color: var(--red); background: var(--red-soft); }
  .opt.wrong .opt-radio { border-color: var(--red); }
  .opt.wrong .opt-radio::after { background: var(--red); }
  .opt.wrong .opt-text { color: var(--red); }

  .sec-controls { display: flex; align-items: center; gap: 12px; padding-top: 18px;
                  margin-top: 18px; border-top: 1px solid var(--border-soft); }
  .btn { padding: 10px 20px; border-radius: 10px; cursor: pointer; font: inherit;
         font-weight: 600; font-size: 14px; transition: all .15s; }
  .btn.ghost { background: #fff; color: var(--muted); border: 1px solid var(--border); }
  .btn.ghost:hover { background: #f9fafb; color: var(--ink); }
  .btn.primary { background: var(--orange); color: #fff; border: 1px solid var(--orange);
                 margin-left: auto; }
  .btn.primary:hover { filter: brightness(.95); }
  .btn.primary:disabled { background: #d1d5db; border-color: #d1d5db; color: #9ca3af;
                          cursor: not-allowed; filter: none; }
  .btn.primary.done { background: var(--green); border-color: var(--green); }
  .score { font-size: 13px; color: var(--muted); font-weight: 500; }
  .score.good { color: var(--green-ink); }

  .empty { color: var(--muted); font-style: italic; padding: 30px; text-align: center;
           background: #fff; border: 1px dashed var(--border); border-radius: 10px; }

  /* ---------- BOOKS ---------- */
  .books-banner { background: linear-gradient(135deg,#4c4569,#5b5378);
                  border-radius: 14px; padding: 38px 28px; margin-bottom: 28px;
                  color: #fff; text-align: center;
                  box-shadow: 0 4px 12px rgba(0,0,0,.06); }
  .books-banner h2 { margin: 0 0 8px; font-size: 28px; font-weight: 700; }
  .books-banner h2 span { color: var(--orange); }
  .books-banner p { margin: 0; font-size: 14.5px; opacity: .85; max-width: 540px;
                    margin: 0 auto; line-height: 1.6; }

  .books-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
                gap: 20px; }
  .book-card { background: #fff; border-radius: 12px; overflow: hidden;
               box-shadow: 0 1px 3px rgba(0,0,0,.06);
               transition: transform .15s, box-shadow .15s;
               cursor: pointer; display: flex; flex-direction: column;
               text-decoration: none; color: inherit; }
  .book-card:hover { transform: translateY(-3px); box-shadow: 0 8px 20px rgba(0,0,0,.1); }
  .book-cover { aspect-ratio: 3/4; position: relative; display: flex;
                align-items: center; justify-content: center;
                padding: 20px; text-align: center; }
  .book-cover .cover-text { color: #fff; font-size: 18px; font-weight: 700;
                            text-shadow: 0 2px 6px rgba(0,0,0,.4);
                            line-height: 1.3; }
  .book-level-tag { position: absolute; top: 10px; right: 10px;
                    background: rgba(255,255,255,.95); color: var(--ink);
                    font-size: 11px; font-weight: 700; padding: 3px 8px;
                    border-radius: 4px; }
  .book-info { padding: 14px 16px; display: flex; flex-direction: column; gap: 4px; }
  .book-info .title { font-size: 14.5px; font-weight: 600; line-height: 1.3;
                      color: var(--ink); }
  .book-info .meta { font-size: 12px; color: var(--muted); }

  @media (max-width: 700px) {
    #view-home { padding: 20px 16px 60px; }
    .home-head h1 { font-size: 24px; }
    .banner { height: 220px; }
    .banner h1 { font-size: 36px; }
    .info-stats { grid-template-columns: repeat(2, 1fr); }
    .level-head { padding: 14px; }
    .level-name { font-size: 18px; }
    .sec-head, .sec-body { padding: 14px; }
    .q { padding: 14px; }
  }
</style>
</head>
<body>

<!-- HOME VIEW -->
<div id="view-home" class="view active">
  <div class="home-head">
    <h1>My Courses</h1>
    <select class="filter"><option>All Status</option></select>
  </div>
  <div class="grid" id="home-grid"></div>
</div>

<!-- COURSE VIEW -->
<div id="view-course" class="view">
  <div class="banner" id="banner">
    <div class="banner-inner">
      <button class="back" onclick="showHome()">
        <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"
             stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5M12 19l-7-7 7-7"/></svg>
        Back to Courses
      </button>
      <h1 id="course-title"></h1>
    </div>
  </div>
  <div class="course-wrap">
    <div class="info-card open" id="info-card">
      <div class="info-head">
        <h2 id="info-title"></h2>
        <button class="icon-btn" onclick="this.closest('.info-card').classList.toggle('open')">
          <svg class="icon info-arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor"
               stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 15l-6-6-6 6"/></svg>
        </button>
      </div>
      <div class="info-body">
        <p id="info-desc"></p>
        <div class="info-stats" id="info-stats"></div>
      </div>
    </div>
    <div id="levels"></div>
  </div>
</div>

<script>
const DATA = __DATA__;
const META = __META__;

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  attrs = attrs || {};
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === 'class') e.className = v;
    else if (k === 'style') e.setAttribute('style', v);
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, '');
    else e.setAttribute(k, v);
  }
  for (const k of kids.flat()) {
    if (k == null || k === false) continue;
    e.append(k.nodeType ? k : document.createTextNode(k));
  }
  return e;
}

function svgIcon(d, cls) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'icon ' + (cls || ''));
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '2');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  p.setAttribute('d', d);
  svg.append(p);
  return svg;
}
const I_DOWN  = 'M6 9l6 6 6-6';
const I_RESET = 'M3 12a9 9 0 0 1 15-6.7L21 8M21 3v5h-5M21 12a9 9 0 0 1-15 6.7L3 16M3 21v-5h5';

function isCourseEmpty(course) {
  if (!course) return true;
  if (course.sections && course.sections.length) return false;
  if (course.books && course.books.length) return false;
  return true;
}

/* ---------- HOME ---------- */
function renderHome() {
  const grid = document.getElementById('home-grid');
  grid.innerHTML = '';
  Object.entries(META).forEach(([name, meta]) => {
    const course = DATA.find(c => c.name === name);
    const isEmpty = isCourseEmpty(course);
    const card = el('div', {class: 'card', 'data-empty': isEmpty ? '1' : '0'},
      el('div', {class: 'card-img', style: `background-image:${meta.gradient}`}),
      el('div', {class: 'card-body'},
        el('h3', {}, name),
        el('p', {}, meta.desc),
        el('div', {class: 'progress-row'},
          el('span', {}, 'Progress'), el('span', {}, '0%')),
        el('div', {class: 'progress-bar'}, el('div')),
        isEmpty
          ? el('button', {class: 'cta', disabled: true}, 'Coming soon')
          : el('button', {class: 'cta', onclick: (e) => {e.stopPropagation(); showCourse(name);}},
              'Continue Learning')
      )
    );
    if (!isEmpty) card.addEventListener('click', () => showCourse(name));
    grid.append(card);
  });
}

/* ---------- COURSE ---------- */
function showHome() {
  document.getElementById('view-course').classList.remove('active');
  document.getElementById('view-home').classList.add('active');
  window.scrollTo(0, 0);
}

function showCourse(name) {
  const course = DATA.find(c => c.name === name);
  const meta = META[name];
  const isBooks = (course.books && course.books.length);
  document.getElementById('course-title').textContent = name;
  document.getElementById('info-title').textContent = name;
  document.getElementById('info-desc').textContent = meta.desc;
  document.getElementById('banner').style.background = meta.gradient;
  document.getElementById('info-stats').innerHTML = '';
  const itemCount = isBooks ? course.books.length : (course.sections || []).length;
  const stats = [
    ['Category', meta.category],
    ['Language', meta.language],
    ['Level',    meta.level],
    [meta.count_label, String(itemCount)],
  ];
  stats.forEach(([k, v]) => {
    document.getElementById('info-stats').append(
      el('div', {class: 'info-stat'},
        el('div', {class: 'label'}, k),
        el('div', {class: 'val'}, v)));
  });

  const wrap = document.getElementById('levels');
  wrap.innerHTML = '';
  if (isBooks) {
    wrap.append(renderBooks(course.books));
  } else if (!course.levels || !course.levels.length) {
    wrap.append(el('div', {class: 'empty'}, 'No content captured for this course yet.'));
  } else {
    course.levels.forEach(lvl => wrap.append(renderLevel(lvl)));
  }

  document.getElementById('view-home').classList.remove('active');
  document.getElementById('view-course').classList.add('active');
  window.scrollTo(0, 0);
}

function renderLevel(lvl) {
  const body = el('div', {class: 'level-body'});
  const wrap = el('div', {class: 'level'},
    el('button', {class: 'level-head', onclick: () => wrap.classList.toggle('open')},
      el('span', {class: 'level-name'}, lvl.level),
      el('span', {class: 'level-count'}, `${lvl.sections.length} Sections`),
      el('span', {class: 'level-spacer'}),
      el('span', {class: 'reset-btn',
        onclick: (e) => { e.stopPropagation();
          wrap.querySelectorAll('.section.open').forEach(s => s.classList.remove('open'));
          wrap.querySelectorAll('.opt').forEach(o => o.classList.remove('selected', 'correct', 'wrong', 'locked'));
          wrap.querySelectorAll('.btn.primary').forEach(b => {
            b.disabled = true; b.textContent = 'Complete Section'; b.classList.remove('done');
          });
          wrap.querySelectorAll('.score').forEach(s => { s.textContent = ''; s.classList.remove('good'); });
        }},
        svgIcon(I_RESET), ' Reset Level'),
      svgIcon(I_DOWN, 'level-arrow')
    ),
    body
  );
  lvl.sections.forEach(s => body.append(renderSection(s)));
  return wrap;
}

function renderSection(sec) {
  const totalQ = (sec.mcqs || []).length;
  const state = { selected: {}, locked: false, questions: {}, onChange: () => {} };

  const passage = sec.passage ? el('div', {class: 'passage'}, sec.passage) : null;

  // Prefer downloaded local files; fall back to remote URLs (requires login).
  const audioSrcs = (sec.audio_files && sec.audio_files.length)
    ? sec.audio_files
    : (sec.audio_urls || []);
  const audios = audioSrcs.length
    ? el('div', {class: 'audios'},
        el('div', {class: 'audio-label'},
          svgIcon('M15.5 8.5a5 5 0 0 1 0 7M18.4 5.6a9 9 0 0 1 0 12.8'),
          `Audio Files (${audioSrcs.length})`),
        ...audioSrcs.map((src, i) =>
          el('div', {class: 'audio-row'},
            el('div', {class: 'label'}, `Audio ${i + 1}`),
            el('audio', {controls: true, src, preload: 'none'}))))
    : null;

  // Vocabulary: render Word Bank + generated quiz side-by-side, return early.
  if (sec.word_bank && sec.word_bank.length) {
    const wrap = el('div', {class: 'section'});
    const head = el('button', {class: 'sec-head', onclick: () => wrap.classList.toggle('open')},
      el('div', {class: 'sec-head-left'},
        el('span', {class: 'sec-title'}, sec.title),
        el('span', {class: 'badge'}, sec.courseName || 'Vocabulary')
      ),
      svgIcon(I_DOWN, 'sec-arrow')
    );
    const body = el('div', {class: 'sec-body'},
      passage,
      audios,
      el('div', {class: 'vocab-layout'},
        renderWordBank(sec.word_bank),
        renderVocabQuiz(sec.word_bank))
    );
    wrap.append(head, body);
    return wrap;
  }

  const wb = null;

  const qsWrap = el('div', {class: 'qs'});
  (sec.mcqs || []).forEach((q, qi) => qsWrap.append(renderQuestion(q, qi, state)));

  const score = el('div', {class: 'score'}, '');
  const completeBtn = el('button', {class: 'btn primary'}, 'Show Answers');
  const clearBtn = el('button', {class: 'btn ghost'}, 'Clear Answers');

  state.onChange = () => {
    const answered = Object.keys(state.selected).length;
    if (state.locked) return;
    completeBtn.textContent = answered === totalQ ? 'Complete Section'
                            : answered > 0     ? `Show Answers (${answered}/${totalQ})`
                                               : 'Show Answers';
  };
  completeBtn.addEventListener('click', () => {
    if (state.locked) return;
    state.locked = true;
    let correct = 0, attempted = 0;
    for (const qi in state.questions) {
      const { optEls, q } = state.questions[qi];
      const sel = state.selected[qi];
      optEls.forEach(o => o.classList.add('locked'));
      if (sel != null) attempted++;
      if (sel === q.correct_index) {
        optEls[sel].classList.remove('selected'); optEls[sel].classList.add('correct'); correct++;
      } else {
        if (sel != null) { optEls[sel].classList.remove('selected'); optEls[sel].classList.add('wrong'); }
        if (q.correct_index != null && optEls[q.correct_index]) optEls[q.correct_index].classList.add('correct');
      }
    }
    completeBtn.textContent = attempted ? 'Completed' : 'Answers Revealed';
    completeBtn.classList.add('done');
    completeBtn.disabled = true;
    score.textContent = attempted ? `Score: ${correct} / ${totalQ}` : '';
    if (correct === totalQ && attempted === totalQ) score.classList.add('good');
  });
  clearBtn.addEventListener('click', () => {
    state.locked = false; state.selected = {};
    for (const qi in state.questions)
      state.questions[qi].optEls.forEach(o => o.classList.remove('selected','correct','wrong','locked'));
    completeBtn.textContent = 'Complete Section';
    completeBtn.classList.remove('done');
    score.textContent = ''; score.classList.remove('good');
    state.onChange();
  });

  const controls = totalQ
    ? el('div', {class: 'sec-controls'}, clearBtn, score, completeBtn)
    : null;

  const wrap = el('div', {class: 'section'});
  const head = el('button', {class: 'sec-head', onclick: () => wrap.classList.toggle('open')},
    el('div', {class: 'sec-head-left'},
      el('span', {class: 'sec-title'}, sec.title),
      el('span', {class: 'badge'}, sec.courseName || '')
    ),
    svgIcon(I_DOWN, 'sec-arrow')
  );
  const body = el('div', {class: 'sec-body'}, passage, audios, wb, qsWrap, controls);
  wrap.append(head, body);
  return wrap;
}

function renderQuestion(q, qi, state) {
  const optEls = [];
  const opts = el('div', {class: 'opts'});
  q.options.forEach((text, i) => {
    const o = el('div', {class: 'opt'},
      el('div', {class: 'opt-radio'}),
      el('div', {class: 'opt-text'}, text)
    );
    o.addEventListener('click', () => {
      if (state.locked) return;
      optEls.forEach(x => x.classList.remove('selected'));
      o.classList.add('selected');
      state.selected[qi] = i;
      state.onChange();
    });
    opts.append(o); optEls.push(o);
  });
  state.questions[qi] = { optEls, q };
  return el('div', {class: 'q'},
    el('p', {class: 'q-text'}, q.question),
    opts);
}

function renderWordBank(words) {
  const grid = el('div', {class: 'wb-grid'});
  words.forEach(w => grid.append(
    el('div', {class: 'wb-row'},
      el('span', {class: 'wb-en'}, w.en),
      el('span', {class: 'wb-fr'}, w.fr))
  ));
  const toggle = el('button', {class: 'wb-toggle shown'},
    'Hide ', svgIcon('M6 15l6-6 6 6'));
  toggle.addEventListener('click', () => {
    grid.classList.toggle('hidden');
    const shown = !grid.classList.contains('hidden');
    toggle.classList.toggle('shown', shown);
    toggle.firstChild.textContent = shown ? 'Hide ' : 'Show ';
  });
  return el('div', {class: 'word-bank'},
    el('div', {class: 'wb-head'},
      el('span', {class: 'wb-title'}, 'Word Bank'),
      toggle),
    grid);
}

function renderVocabQuiz(words) {
  // Generate one question per word: "What is the French word for '<en>'?",
  // 4 options = correct + 3 random other French words from the same bank.
  const allFr = words.map(w => w.fr);
  const N = words.length;
  const qs = words.map((w, i) => {
    const distractors = [];
    const used = new Set([w.fr]);
    while (distractors.length < 3 && distractors.length < allFr.length - 1) {
      const cand = allFr[Math.floor(Math.random() * allFr.length)];
      if (!used.has(cand)) { used.add(cand); distractors.push(cand); }
    }
    const opts = [w.fr, ...distractors];
    // shuffle
    for (let j = opts.length - 1; j > 0; j--) {
      const k = Math.floor(Math.random() * (j + 1));
      [opts[j], opts[k]] = [opts[k], opts[j]];
    }
    return { en: w.en, fr: w.fr, options: opts, correct: opts.indexOf(w.fr),
             selected: null, };
  });

  let cur = 0;
  let correctCount = 0;

  const qText = el('p', {class: 'vq-question'});
  const optsWrap = el('div', {class: 'vq-options'});
  const progressTxt = el('div', {class: 'vq-progress-text'});
  const bar = el('div'); const barWrap = el('div', {class: 'vq-bar'}, bar);
  const prevBtn = el('button', {class: 'vq-prev'}, 'Previous');
  const nextBtn = el('button', {class: 'vq-next'}, 'Next');
  const scoreBox = el('div');

  function renderCurrent() {
    const q = qs[cur];
    qText.textContent = `What is the French word for '${q.en}'?`;
    optsWrap.innerHTML = '';
    q.options.forEach((opt, idx) => {
      const b = el('button', {class: 'vq-opt'}, opt);
      if (q.selected != null) {
        b.classList.add('locked');
        b.disabled = true;
        if (idx === q.correct) b.classList.add('correct');
        else if (idx === q.selected) b.classList.add('wrong');
      }
      b.addEventListener('click', () => {
        if (q.selected != null) return;
        q.selected = idx;
        if (idx === q.correct) correctCount++;
        renderCurrent();
        updateNav();
      });
      optsWrap.append(b);
    });
    progressTxt.textContent = `Question ${cur + 1} of ${N}`;
    bar.style.width = ((cur + 1) / N * 100) + '%';
    updateNav();
  }
  function updateNav() {
    prevBtn.disabled = cur === 0;
    const answered = qs[cur].selected != null;
    nextBtn.disabled = !answered || cur >= N - 1;
    if (cur === N - 1 && answered) {
      scoreBox.className = 'vq-score';
      scoreBox.textContent = `Score: ${correctCount} / ${N}`;
    } else {
      scoreBox.className = '';
      scoreBox.textContent = '';
    }
  }
  prevBtn.addEventListener('click', () => { if (cur > 0) { cur--; renderCurrent(); } });
  nextBtn.addEventListener('click', () => { if (cur < N - 1) { cur++; renderCurrent(); } });

  renderCurrent();

  return el('div', {class: 'vocab-quiz'},
    qText, optsWrap, progressTxt, barWrap,
    el('div', {class: 'vq-nav'}, prevBtn, nextBtn),
    scoreBox);
}

function renderBooks(books) {
  const wrap = document.createDocumentFragment();
  wrap.appendChild(el('div', {class: 'books-banner'},
    el('h2', {}, 'Our ', el('span', {}, 'Curated'), ' Books'),
    el('p', {}, 'Unlock a world of knowledge with our carefully selected collection of books and educational resources.')
  ));
  const grid = el('div', {class: 'books-grid'});
  books.forEach(b => {
    const card = el('a', {class: 'book-card', href: b.path, target: '_blank', rel: 'noopener'},
      el('div', {class: 'book-cover', style: `background:${b.gradient}`},
        b.level ? el('span', {class: 'book-level-tag'}, b.level) : null,
        el('div', {class: 'cover-text'}, b.title)
      ),
      el('div', {class: 'book-info'},
        el('div', {class: 'title'}, b.title),
        el('div', {class: 'meta'}, `PDF • ${b.size_mb} MB${b.level ? ' • ' + b.level : ''}`)
      )
    );
    grid.appendChild(card);
  });
  const container = document.createElement('div');
  container.appendChild(wrap);
  container.appendChild(grid);
  return container;
}

/* tag sections with course name for badges */
DATA.forEach(c => (c.sections || []).forEach(s => s.courseName = c.name));

renderHome();
</script>
</body>
</html>
"""


def main() -> None:
    files = sorted(OUT.glob("*_data.json"))
    courses = [json.loads(f.read_text()) for f in files]
    for c in courses:
        c["levels"] = group_by_level(c.get("sections", []))

    # Synthesize the Books "course" from the Books/ directory of PDFs.
    books = collect_books()
    if books:
        courses.append({
            "name": "Books",
            "url": "",
            "sections": [],
            "levels": [],
            "books": books,
        })
        print(f"books: {len(books)} PDF(s) found in {BOOKS_DIR}")

    if not courses:
        raise SystemExit(f"no *_data.json files in {OUT} and no Books/ — nothing to do")

    by_name = {c["name"]: c for c in courses}
    courses = [by_name[n] for n in COURSE_ORDER if n in by_name] + \
              [c for c in courses if c["name"] not in COURSE_ORDER]
    print(f"loaded {len(courses)} courses: " + ", ".join(c["name"] for c in courses))
    out = HTML.replace("__DATA__", json.dumps(courses, ensure_ascii=False))
    out = out.replace("__META__", json.dumps(COURSE_META, ensure_ascii=False))
    INDEX.write_text(out)
    print(f"wrote {INDEX}")
    print(f"open it: open '{INDEX}'")


if __name__ == "__main__":
    main()
