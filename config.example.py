"""Source-site configuration. Copy to `config.py` (which is gitignored) and
fill in real values. Nothing here ever lands in the public repo.

    cp config.example.py config.py
    # then edit config.py
"""

# Origin of the live site (no trailing slash).
ORIGIN = "https://example.com"

# Cookie domain substring used to filter the right cookies out of the
# Playwright session jar. Usually equal to the registrable domain.
COOKIE_DOMAIN = "example.com"

# Login + dashboard URLs (used only by live_scraper.py).
LOGIN_URL     = f"{ORIGIN}/student/login/"
DASHBOARD_URL = f"{ORIGIN}/student/dashboard/"

# Course landing pages.
COURSE_URLS = {
    "Reading":    f"{ORIGIN}/student/courses/5/reading/",
    "Listening":  f"{ORIGIN}/student/courses/8/listening/",
    "Grammar":    f"{ORIGIN}/student/courses/7/grammar/",
    "Vocabulary": f"{ORIGIN}/student/courses/9/vocabulary/",
}

# Where saved HTML pages live on this machine and the filename of each page
# inside its <Course>/ subfolder (browsers like to use long names).
import os
from pathlib import Path
SAVED_HTML_DIR  = Path(os.path.expanduser("~/Downloads/saved_pages"))
SAVED_PAGE_NAME = "page.html"
