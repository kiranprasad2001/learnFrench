"""
Live-site scraper. Source URLs come from config.py — see config.example.py.

Course pages (Reading/Grammar/Listening/Vocabulary) are SINGLE PAGES with
section accordions: <button id="section-N"> toggles a sibling content <div>.

Each section contains:
  - a passage <div> with <p class="whitespace-pre-wrap"> (text/transcript)
  - N question blocks (div.bg-white.rounded-xl.border-gray-100) each with:
      <p class="font-semibold"> question text
      4× <label> with <input type="radio" name="question-S-Q" value="0..3">
                     and a <span> containing the option text
  - a "Complete Section" button that enables once all questions are answered.

To detect correct answers we select option 0 on every question, click
Complete Section, then inspect which labels turned green/red. Listening
sections add an <audio> element (Reading has none).

Usage:
    pip3 install playwright reportlab requests
    playwright install chromium
    python3 live_scraper.py
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from urllib.parse import urlparse

import requests
from playwright.sync_api import sync_playwright, Page, BrowserContext, Locator

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak

ROOT = Path(__file__).parent.resolve()
OUT = ROOT / "output"
AUTH = ROOT / ".auth"
STATE_FILE = AUTH / "state.json"
AUDIO_DIR = OUT / "audio"
DEBUG_DIR = OUT / "debug"

from config import LOGIN_URL, DASHBOARD_URL, COURSE_URLS as COURSES  # type: ignore

AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".ogg", ".aac")


@dataclass
class MCQ:
    question: str
    options: list[str] = field(default_factory=list)
    correct_index: int | None = None
    selected_index: int | None = None
    correct_class_evidence: str = ""

@dataclass
class Section:
    index: int
    title: str
    passage: str = ""
    audio_files: list[str] = field(default_factory=list)
    audio_urls: list[str] = field(default_factory=list)
    mcqs: list[MCQ] = field(default_factory=list)
    submission_state: str = ""    # "submitted" | "skipped" | "error: ..."

@dataclass
class Course:
    name: str
    url: str
    sections: list[Section] = field(default_factory=list)


# ---------- auth ----------

def ensure_auth(playwright, headless: bool) -> tuple[BrowserContext, object]:
    AUTH.mkdir(exist_ok=True)
    browser = playwright.chromium.launch(headless=headless)
    if STATE_FILE.exists():
        ctx = browser.new_context(storage_state=str(STATE_FILE))
        page = ctx.new_page()
        page.goto(DASHBOARD_URL, wait_until="domcontentloaded")
        if "/login" not in page.url:
            print("[auth] reused saved session")
            page.close()
            return ctx, browser
        print("[auth] saved session expired, re-logging in")
        ctx.close()

    ctx = browser.new_context()
    page = ctx.new_page()
    page.goto(LOGIN_URL, wait_until="domcontentloaded")
    email = os.environ.get("FFF_EMAIL") or input("Email: ").strip()
    pw = os.environ.get("FFF_PASSWORD") or getpass.getpass("Password: ")

    for sel in ['input[type="email"]', 'input[name="email"]', 'input[name="username"]', 'input[type="text"]']:
        loc = page.locator(sel).first
        if loc.count() and loc.is_visible():
            loc.fill(email); break
    for sel in ['input[type="password"]', 'input[name="password"]']:
        loc = page.locator(sel).first
        if loc.count() and loc.is_visible():
            loc.fill(pw); break
    for sel in ['button[type="submit"]', 'button:has-text("Log in")', 'button:has-text("Sign in")', 'button:has-text("Login")']:
        loc = page.locator(sel).first
        if loc.count() and loc.is_visible():
            loc.click(); break

    page.wait_for_url(re.compile(r".*/student/.*"), timeout=60000)
    ctx.storage_state(path=str(STATE_FILE))
    print("[auth] logged in, session saved")
    page.close()
    return ctx, browser


# ---------- helpers ----------

def is_label_correct(page: Page, label: Locator) -> tuple[bool, str]:
    """Return (correct?, evidence_string). Combines class/style hints + RGB."""
    info = label.evaluate("""el => {
        const cs = getComputedStyle(el);
        const inner = Array.from(el.querySelectorAll('*')).map(c => ({
            cls: c.className || '',
            bg: getComputedStyle(c).backgroundColor,
            bord: getComputedStyle(c).borderColor,
            color: getComputedStyle(c).color,
        }));
        return {
            cls: el.className || '',
            bg: cs.backgroundColor,
            bord: cs.borderColor,
            color: cs.color,
            inner,
        };
    }""")
    blob_parts = [info["cls"], info["bg"], info["bord"], info["color"]]
    for c in info["inner"]:
        blob_parts += [c["cls"], c["bg"], c["bord"], c["color"]]
    blob = " ".join(str(x) for x in blob_parts).lower()

    if any(t in blob for t in ["correct", "success", "is-valid", "bg-green", "border-green", "text-green"]):
        return True, blob[:300]

    # RGB heuristic: any rgb(r, g, b) where g is dominant by a clear margin
    for m in re.finditer(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", blob):
        r, g, b = (int(x) for x in m.groups())
        if g >= 100 and g > r + 30 and g > b + 30:
            return True, f"green-rgb({r},{g},{b})"
    return False, blob[:300]


def is_label_wrong(blob: str) -> bool:
    if any(t in blob for t in ["incorrect", "wrong", "danger", "is-invalid", "bg-red", "border-red", "text-red"]):
        return True
    for m in re.finditer(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", blob):
        r, g, b = (int(x) for x in m.groups())
        if r >= 150 and r > g + 30 and r > b + 30:
            return True
    return False


# ---------- core scraping ----------

def scrape_section(page: Page, section_btn: Locator, abs_idx: int, course_name: str, cookies: list[dict]) -> Section:
    title = section_btn.locator('h3').inner_text().strip()
    print(f"  [section {abs_idx:03d}] {title}")
    panel = section_btn.locator('xpath=following-sibling::div[1]')

    # Expand if collapsed.
    if panel.evaluate("e => getComputedStyle(e).display === 'none'"):
        section_btn.click()
        page.wait_for_timeout(400)

    sec = Section(index=abs_idx, title=title)

    # passage (Reading) / transcript (Listening)
    try:
        sec.passage = panel.locator(
            'div.bg-gray-50 p.whitespace-pre-wrap'
        ).first.inner_text(timeout=2000).strip()
    except Exception:
        sec.passage = ""

    # audio files (Listening)
    audio_urls: list[str] = []
    try:
        srcs = panel.locator('audio, audio source').evaluate_all(
            "els => els.map(e => e.src || e.getAttribute('src')).filter(Boolean)"
        )
        audio_urls = list(dict.fromkeys(srcs))
    except Exception:
        pass
    sec.audio_urls = audio_urls
    sec.audio_files = download_audio(audio_urls, cookies, course_name, abs_idx)

    # questions
    q_blocks = panel.locator('div.bg-white.rounded-xl.border-gray-100')
    n = q_blocks.count()
    for qi in range(n):
        qb = q_blocks.nth(qi)
        try:
            qtext = qb.locator('p.font-semibold').first.inner_text().strip()
        except Exception:
            continue
        labels = qb.locator('label')
        m = labels.count()
        if m < 2:
            continue
        opts = []
        for li in range(m):
            try:
                opts.append(labels.nth(li).locator('span.ml-4').first.inner_text().strip())
            except Exception:
                opts.append(labels.nth(li).inner_text().strip())
        sec.mcqs.append(MCQ(question=qtext, options=opts, selected_index=0))

    if not sec.mcqs:
        sec.submission_state = "no-mcqs"
        return sec

    # Select option 0 on every question (click the input.sr-only via JS).
    for qi in range(len(sec.mcqs)):
        q_blocks.nth(qi).locator('input[type="radio"]').first.evaluate("e => e.click()")
        page.wait_for_timeout(60)

    # Click "Complete Section" within this panel.
    complete_btn = panel.locator('button:has-text("Complete Section")').first
    try:
        # wait until enabled
        for _ in range(40):
            if complete_btn.is_enabled():
                break
            page.wait_for_timeout(100)
        complete_btn.click(timeout=3000)
        page.wait_for_timeout(800)
        sec.submission_state = "submitted"
    except Exception as e:
        sec.submission_state = f"error: submit: {e}"
        return sec

    # Detect correct answer per question.
    for qi, mcq in enumerate(sec.mcqs):
        labels = q_blocks.nth(qi).locator('label')
        m = labels.count()
        for li in range(m):
            ok, blob = is_label_correct(page, labels.nth(li))
            if ok:
                mcq.correct_index = li
                mcq.correct_class_evidence = blob[:200]
                break
        if mcq.correct_index is None:
            # Fallback: dump first label's evidence so we can iterate selectors.
            try:
                _, blob = is_label_correct(page, labels.nth(0))
                mcq.correct_class_evidence = "NOT-DETECTED:" + blob[:200]
            except Exception:
                pass

    return sec


def download_audio(urls: list[str], cookies: list[dict], course_name: str, section_idx: int) -> list[str]:
    if not urls:
        return []
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    for c in cookies:
        s.cookies.set(c["name"], c["value"], domain=c.get("domain"), path=c.get("path", "/"))
    saved = []
    for i, url in enumerate(urls):
        try:
            ext = next((e for e in AUDIO_EXTS if url.lower().split("?")[0].endswith(e)), ".mp3")
            fname = f"{course_name}_s{section_idx:03d}_a{i+1}{ext}"
            fpath = AUDIO_DIR / fname
            if fpath.exists():
                saved.append(str(fpath.relative_to(OUT))); continue
            r = s.get(url, timeout=60)
            if r.status_code == 200 and len(r.content) > 1024:
                fpath.write_bytes(r.content)
                saved.append(str(fpath.relative_to(OUT)))
                print(f"    [audio] {fname} ({len(r.content)//1024} KB)")
            else:
                print(f"    [audio] FAILED {url} status={r.status_code}")
        except Exception as e:
            print(f"    [audio] error {url}: {e}")
    return saved


def expand_all_levels(page: Page) -> int:
    """Click every collapsed level band (A1/A2/B1/B2/Intensif/etc.) via JS so
    all their section panels become visible."""
    expanded = page.evaluate(r"""() => {
      const re = /^(A1|A2|B1|B2|C1|C2|Intensif|A1&A2|A2&B1|B1&B2)\s+\d+\s+Sections?/;
      let count = 0;
      for (const btn of document.querySelectorAll('button')) {
        const t = (btn.innerText || btn.textContent || '').trim().replace(/\s+/g, ' ');
        if (!re.test(t)) continue;
        const wrap = btn.parentElement;
        if (!wrap) continue;
        // Find the body sibling/descendant — look for a div that contains
        // section-N buttons (or would, once expanded).
        let body = null;
        for (const child of wrap.children) {
          if (child !== btn && child.tagName === 'DIV') { body = child; break; }
        }
        if (!body) continue;
        if (getComputedStyle(body).display === 'none' ||
            !wrap.querySelector('button[id^="section-"]') ||
            !Array.from(wrap.querySelectorAll('button[id^="section-"]'))
                  .some(b => b.offsetParent !== null)) {
          btn.click();
          count++;
        }
      }
      return count;
    }""")
    if expanded:
        print(f"  expanded {expanded} level band(s)")
        page.wait_for_timeout(1500)
    return expanded


def ensure_section_visible(page: Page, section_btn: Locator) -> None:
    """Walk up from a section button; if any ancestor is display:none, click
    that ancestor's nearest toggle button to expand it."""
    section_btn.evaluate(r"""el => {
      let cur = el;
      while (cur && cur !== document.body) {
        const cs = getComputedStyle(cur);
        if (cs.display === 'none') {
          const parent = cur.parentElement;
          if (parent) {
            // First button child of the parent is usually the toggle
            const toggle = Array.from(parent.children).find(c => c.tagName === 'BUTTON');
            if (toggle) toggle.click();
          }
        }
        cur = cur.parentElement;
      }
    }""")


def scrape_course(ctx: BrowserContext, name: str, url: str, max_sections: int | None) -> Course:
    print(f"\n=== {name} ===")
    page = ctx.new_page()
    page.goto(url, wait_until="networkidle", timeout=60000)
    try:
        page.wait_for_selector('button[id^="section-"]', timeout=45000)
    except Exception:
        shot = DEBUG_DIR / f"{name}_load_failure.png"
        html = DEBUG_DIR / f"{name}_load_failure.html"
        page.screenshot(path=str(shot), full_page=True)
        html.write_text(page.content())
        print(f"  [error] no section buttons found. URL={page.url}")
        print(f"  saved {shot} and {html} for inspection")
        page.close()
        return Course(name=name, url=url)
    page.wait_for_timeout(500)

    expand_all_levels(page)

    section_btns = page.locator('button[id^="section-"]')
    n = section_btns.count()
    print(f"  {n} sections found across all levels")
    if max_sections is not None:
        n = min(n, max_sections)

    cookies = ctx.cookies()
    course = Course(name=name, url=url)
    for i in range(n):
        btn = section_btns.nth(i)
        try:
            ensure_section_visible(page, btn)
            sec = scrape_section(page, btn, i, name, cookies)
            course.sections.append(sec)
        except Exception as e:
            print(f"  [section {i}] ERROR: {e}")
            course.sections.append(Section(index=i, title=f"(error: {e})"))
    page.close()
    return course


# ---------- output ----------

def write_json(course: Course) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fp = OUT / f"{course.name}_data.json"
    fp.write_text(json.dumps(asdict(course), indent=2, ensure_ascii=False))
    print(f"  wrote {fp.name}")


def escape(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def write_pdf(course: Course) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fp = OUT / f"{course.name}_course.pdf"
    doc = SimpleDocTemplate(str(fp), pagesize=letter,
                            leftMargin=0.7*inch, rightMargin=0.7*inch,
                            topMargin=0.7*inch, bottomMargin=0.7*inch)
    styles = getSampleStyleSheet()
    h1, h2, h3 = styles["Heading1"], styles["Heading2"], styles["Heading3"]
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=10, leading=14)
    correct = ParagraphStyle("correct", parent=body, textColor="#0a7c2f")
    story = [Paragraph(course.name, h1), Spacer(1, 12)]
    for sec in course.sections:
        story.append(Paragraph(escape(f"{sec.index+1}. {sec.title}"), h2))
        if sec.passage:
            story.append(Paragraph("Passage / Transcript", h3))
            for para in sec.passage.split("\n"):
                if para.strip():
                    story.append(Paragraph(escape(para), body))
        if sec.audio_files:
            story.append(Paragraph("Audio: " + ", ".join(escape(a) for a in sec.audio_files), body))
        if sec.mcqs:
            story.append(Spacer(1, 6))
            story.append(Paragraph("Questions", h3))
            for i, m in enumerate(sec.mcqs, 1):
                story.append(Paragraph(f"<b>Q{i}.</b> {escape(m.question)}", body))
                for j, opt in enumerate(m.options):
                    marker = "✓ " if m.correct_index == j else "  "
                    style = correct if m.correct_index == j else body
                    story.append(Paragraph(f"{marker}{chr(65+j)}. {escape(opt)}", style))
                if m.correct_index is None:
                    story.append(Paragraph(f'<font size=8 color="#999">[answer not detected]</font>', body))
                story.append(Spacer(1, 4))
        story.append(PageBreak())
    doc.build(story)
    print(f"  wrote {fp.name}")


# ---------- main ----------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="Subset of courses (Reading Listening Grammar Vocabulary)")
    ap.add_argument("--max-sections", type=int, default=None, help="Limit sections per course (debugging)")
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    DEBUG_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        ctx, browser = ensure_auth(p, headless=args.headless)
        try:
            targets = COURSES if not args.only else {k: v for k, v in COURSES.items() if k in args.only}
            all_courses: list[Course] = []
            for name, url in targets.items():
                c = scrape_course(ctx, name, url, args.max_sections)
                write_json(c)
                write_pdf(c)
                all_courses.append(c)
            (OUT / "all_courses.json").write_text(
                json.dumps([asdict(c) for c in all_courses], indent=2, ensure_ascii=False)
            )
        finally:
            ctx.close()
            browser.close()
    print(f"\nDone. Output in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
