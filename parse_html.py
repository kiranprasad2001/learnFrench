"""Parse saved course pages (HTML, complete) into the JSON schema used by
build_html.py. Source URLs come from config.py — see config.example.py.

Reads HTML files saved via "Save Page As → Webpage, Complete" and produces
output/<Course>_data.json with all content extracted: section titles,
passages/transcripts, audio URLs, MCQs, and (for Vocabulary) word banks.

Correct answers are NOT extracted here — they only render after submitting
each section on the live site. Use the live scraper or a console snippet for
those; this parser fills in everything else cheaply and offline.

Usage:
    python3 parse_html.py
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

from bs4 import BeautifulSoup, Tag

from config import ORIGIN, COURSE_URLS, SAVED_HTML_DIR, SAVED_PAGE_NAME  # type: ignore

ROOT = Path(__file__).parent.resolve()
OUT = ROOT / "output"

# Saved-HTML folder lookup. The Vocabulary folder is sometimes lowercase; we
# tolerate both via fallback.
def _saved_path(course: str) -> Path:
    p = SAVED_HTML_DIR / course / SAVED_PAGE_NAME
    if p.exists():
        return p
    return SAVED_HTML_DIR / course.lower() / SAVED_PAGE_NAME

COURSE_FILES = {name: _saved_path(name) for name in COURSE_URLS}


@dataclass
class MCQ:
    question: str
    options: list[str] = field(default_factory=list)
    correct_index: int | None = None
    selected_index: int | None = None
    correct_class_evidence: str = ""

@dataclass
class WordPair:
    en: str
    fr: str

@dataclass
class Section:
    index: int
    title: str
    level: str = ""
    passage: str = ""
    audio_files: list[str] = field(default_factory=list)
    audio_urls: list[str] = field(default_factory=list)
    mcqs: list[MCQ] = field(default_factory=list)
    word_bank: list[WordPair] = field(default_factory=list)
    submission_state: str = "static-parse"

@dataclass
class Course:
    name: str
    url: str
    sections: list[Section] = field(default_factory=list)


# ---------- helpers ----------

def text(node: Tag | None) -> str:
    if node is None:
        return ""
    return node.get_text(separator=" ", strip=True)


def absolute_url(src: str) -> str:
    if not src:
        return src
    if src.startswith("//"):
        return "https:" + src
    if src.startswith("/"):
        return ORIGIN + src
    return src


def find_section_panel(section_btn: Tag) -> Tag | None:
    """Section button is followed by its content div as the next element sibling."""
    sib = section_btn.find_next_sibling()
    while sib is not None and not isinstance(sib, Tag):
        sib = sib.next_sibling
    return sib if isinstance(sib, Tag) else None


# ---------- per-feature extractors ----------

def extract_passage(panel: Tag) -> str:
    """Reading/Grammar: passage in div.bg-gray-50 > p.whitespace-pre-wrap.
    Listening: transcript inside the 'Reading Text' accordion's
    p.whitespace-pre-wrap (which lives in a similar bg-gray-50 wrapper)."""
    p = panel.select_one("div.bg-gray-50 p.whitespace-pre-wrap")
    if p:
        return p.get_text("\n", strip=False).strip()
    # Fallback: any p.whitespace-pre-wrap
    p = panel.select_one("p.whitespace-pre-wrap")
    return p.get_text("\n", strip=False).strip() if p else ""


def extract_audio(panel: Tag) -> list[str]:
    urls: list[str] = []
    for a in panel.select("audio"):
        src = a.get("src") or ""
        if not src:
            source = a.find("source")
            if source:
                src = source.get("src", "")
        if src:
            urls.append(absolute_url(src))
    # de-dup, preserve order
    seen, out = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u); out.append(u)
    return out


def extract_mcqs(panel: Tag) -> list[MCQ]:
    """Standard MCQ blocks: div.bg-white.rounded-xl.border-gray-100 with
    <p class='font-semibold'> question and 4 <label> options."""
    mcqs: list[MCQ] = []
    for qb in panel.select("div.bg-white.rounded-xl.border-gray-100"):
        qp = qb.select_one("p.font-semibold")
        labels = qb.select("label")
        if not qp or len(labels) < 2:
            continue
        opts = []
        for lab in labels:
            sp = lab.select_one("span.ml-4") or lab.select_one("span:last-of-type")
            opts.append(text(sp) or text(lab))
        mcqs.append(MCQ(question=text(qp), options=opts))
    return mcqs


def extract_vocab_quiz(panel: Tag) -> list[MCQ]:
    """Vocabulary quiz: question in p.text-center.text-lg, options as
    <button class='p-4 rounded-xl border-2 ...'>. Only the currently visible
    question is in the static DOM; others require pagination on the live site."""
    mcqs: list[MCQ] = []
    qp = panel.select_one("p.text-center.text-lg, p.font-semibold.text-center, p.font-semibold.text-lg")
    if not qp:
        # Try generic: any p.font-semibold inside a quiz card (rounded-xl border-gray-200)
        for card in panel.select("div.rounded-xl.border.border-gray-200"):
            qp2 = card.select_one("p.font-semibold")
            if qp2 and "What" in text(qp2) or (qp2 and "?" in text(qp2)):
                qp = qp2
                break
    if not qp:
        return mcqs
    parent = qp.parent
    btns = parent.select("button.p-4.rounded-xl.border-2") if parent else []
    if len(btns) < 2:
        # Broader search
        btns = panel.select("button.p-4.rounded-xl.border-2")
    if len(btns) < 2:
        return mcqs
    opts = [text(b) for b in btns[:8]]  # cap defensively
    mcqs.append(MCQ(question=text(qp), options=opts))
    return mcqs


def extract_word_bank(panel: Tag) -> list[WordPair]:
    """Vocabulary Word Bank: pairs of <span>English</span><span class includes
    'text-[#cb8e4f]'>French</span> wrapped in flex rows."""
    pairs: list[WordPair] = []
    # Each row is "div.flex.items-center.justify-between" with two spans.
    for row in panel.select("div.flex.items-center.justify-between"):
        spans = row.find_all("span", recursive=False)
        if len(spans) >= 2:
            en = text(spans[0])
            fr = text(spans[1])
            # Skip non-pair rows (e.g. header rows with "Hide" buttons)
            if not en or not fr or en.lower() in {"hide", "show", "word bank"}:
                continue
            # The French span should have orange class; English shouldn't.
            classes = " ".join(spans[1].get("class", []))
            if "#cb8e4f" not in classes and "text-[" not in classes:
                continue
            pairs.append(WordPair(en=en, fr=fr))
    return pairs


# ---------- per-course parsing ----------

# Match a level/category band header. Captures the prefix label
# (e.g. "A1", "Intensif", "Adjectives", "Tenses Moods", "A1&A2") followed by
# "<digits> Sections" and the "Reset Level" affordance that uniquely identifies
# these bands.
LEVEL_HEAD_RE = re.compile(
    r"^\s*(?P<label>.{1,40}?)\s+\d+\s+Sections?\s+Reset\s+Level",
    re.IGNORECASE,
)
CEFR_TOKENS = {"A1", "A2", "B1", "B2", "C1", "C2"}


def normalize_level_label(raw: str) -> str:
    raw = re.sub(r"\s+", " ", raw or "").strip()
    if not raw:
        return ""
    upper = raw.upper()
    # Pure CEFR tokens or compounds like "A1&A2"
    if upper in CEFR_TOKENS or re.fullmatch(r"[ABC][12](&[ABC][12])+", upper):
        return upper
    if raw.lower() == "intensif":
        return "Intensif"
    # Topic categories — keep original casing as displayed.
    return raw


def build_section_levels(soup: BeautifulSoup) -> dict[int, str]:
    """Walk the document in order, tracking the most recent level/category
    band header seen. For each section button encountered, record the current
    label keyed by its position-in-document index (0-based)."""
    out: dict[int, str] = {}
    current = ""
    seen_section_idx = 0
    for tag in soup.find_all("button"):
        if tag.has_attr("id") and str(tag.get("id", "")).startswith("section-"):
            out[seen_section_idx] = current
            seen_section_idx += 1
            continue
        t = re.sub(r"\s+", " ", tag.get_text(" ", strip=True))
        m = LEVEL_HEAD_RE.match(t)
        if m:
            current = normalize_level_label(m.group("label"))
    return out


def parse_course(name: str, html_path: Path) -> Course:
    print(f"\n=== {name} ===  ({html_path.name})")
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "html.parser")
    course = Course(name=name, url=COURSE_URLS[name])

    section_buttons = soup.select('button[id^="section-"]')
    section_levels = build_section_levels(soup)
    print(f"  {len(section_buttons)} section buttons found")

    is_vocab = name.lower().startswith("vocab")

    for i, btn in enumerate(section_buttons):
        title_node = btn.select_one("h3")
        title = text(title_node) or f"section-{i}"
        panel = find_section_panel(btn)
        if panel is None:
            print(f"  [section {i:03d}] {title}  (no panel)")
            course.sections.append(Section(index=i, title=title))
            continue

        sec = Section(index=i, title=title, level=section_levels.get(i, ""))
        sec.passage = extract_passage(panel)
        urls = extract_audio(panel)
        sec.audio_urls = urls
        # We don't download here; that's a separate concern.
        if is_vocab:
            sec.word_bank = extract_word_bank(panel)
            sec.mcqs = extract_vocab_quiz(panel)
        else:
            sec.mcqs = extract_mcqs(panel)

        course.sections.append(sec)

    # Stats
    total_q = sum(len(s.mcqs) for s in course.sections)
    total_audio = sum(len(s.audio_urls) for s in course.sections)
    total_words = sum(len(s.word_bank) for s in course.sections)
    print(f"  parsed: {len(course.sections)} sections, {total_q} MCQs, {total_audio} audio URLs, {total_words} word-bank entries")
    return course


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    all_courses = []
    for name, path in COURSE_FILES.items():
        if not path.exists():
            print(f"[skip] {name}: {path} not found")
            continue
        c = parse_course(name, path)
        out = OUT / f"{name}_data.json"
        out.write_text(json.dumps(asdict(c), indent=2, ensure_ascii=False))
        print(f"  wrote {out.name}")
        all_courses.append(c)
    (OUT / "all_courses.json").write_text(
        json.dumps([asdict(c) for c in all_courses], indent=2, ensure_ascii=False)
    )
    print(f"\nDone. {len(all_courses)} courses written to {OUT}")


if __name__ == "__main__":
    main()
