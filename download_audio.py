"""Download all Listening audio files locally and rewrite Listening_data.json
to point to local relative paths (audio/<filename>) so the offline build no
longer depends on the live site being reachable.

Cookies come from the Playwright session at .auth/state.json (created by
live_scraper.py). If that file isn't present, paste a Cookie header string
into the SITE_COOKIE env var instead.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests

from config import COOKIE_DOMAIN  # type: ignore

ROOT = Path(__file__).parent.resolve()
OUT = ROOT / "output"
AUDIO_DIR = OUT / "audio"
STATE = ROOT / ".auth" / "state.json"


def cookies_from_state() -> dict[str, str]:
    if not STATE.exists():
        return {}
    state = json.loads(STATE.read_text())
    return {c["name"]: c["value"] for c in state.get("cookies", [])
            if COOKIE_DOMAIN in (c.get("domain") or "")}


def cookies_from_env() -> dict[str, str]:
    raw = os.environ.get("SITE_COOKIE", "").strip()
    if not raw:
        return {}
    out = {}
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def filename_from_url(u: str) -> str:
    return urlparse(u).path.rsplit("/", 1)[-1] or "audio.mp3"


def main() -> int:
    listening = OUT / "Listening_data.json"
    if not listening.exists():
        print(f"missing {listening} — run parse_html.py first", file=sys.stderr)
        return 1

    cookies = cookies_from_state() or cookies_from_env()
    if not cookies:
        print("no cookies found. Either run live_scraper.py once to create "
              ".auth/state.json, or set SITE_COOKIE='session=...; XSRF-TOKEN=...'",
              file=sys.stderr)
        return 1

    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    data = json.loads(listening.read_text())
    s = requests.Session()
    s.cookies.update(cookies)
    s.headers.update({"User-Agent": "Mozilla/5.0 archiver"})

    seen, urls = set(), []
    for sec in data.get("sections", []):
        for u in sec.get("audio_urls") or []:
            if u not in seen:
                seen.add(u); urls.append(u)
    print(f"{len(urls)} unique audio files to download")

    failures = 0
    for i, u in enumerate(urls, 1):
        fn = filename_from_url(u)
        fp = AUDIO_DIR / fn
        if fp.exists() and fp.stat().st_size > 1024:
            print(f"  [{i}/{len(urls)}] skip   {fn}"); continue
        try:
            r = s.get(u, timeout=60, allow_redirects=True)
        except Exception as e:
            print(f"  [{i}/{len(urls)}] ERROR  {fn}: {e}"); failures += 1; continue
        if r.status_code == 200 and len(r.content) > 1024:
            fp.write_bytes(r.content)
            print(f"  [{i}/{len(urls)}] saved  {fn} ({len(r.content)//1024} KB)")
        else:
            print(f"  [{i}/{len(urls)}] FAILED {fn} status={r.status_code}")
            failures += 1

    # Rewrite Listening_data.json: audio_files = relative local paths.
    rewritten = 0
    for sec in data.get("sections", []):
        files = []
        for u in sec.get("audio_urls") or []:
            fn = filename_from_url(u)
            if (AUDIO_DIR / fn).exists():
                files.append(f"audio/{fn}")
        if files:
            sec["audio_files"] = files
            rewritten += 1

    listening.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    print(f"\nupdated {listening.name}: {rewritten} sections now point to local audio")
    if failures:
        print(f"{failures} download(s) failed — check cookie freshness", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
