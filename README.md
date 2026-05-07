# learnFrench

Personal offline study companion. Code is public; content stays in private storage.

The repo contains scripts that turn saved HTML pages of a course site into a
single self-contained interactive `index.html`, plus a Cloudflare Worker that
serves it from private R2 storage behind a password.

> **Nothing in this repo identifies the source site or includes any course
> content.** All passages, audio, PDFs, and quiz answers stay in the private
> R2 bucket and on local machines.

## Pieces

| File | What it does |
|---|---|
| `parse_html.py` | Read locally saved HTML pages → `output/<Course>_data.json` |
| `merge_answers.py` | Merge `<Course>_answers.json` (from `answers_snippet.js`) into the data |
| `download_audio.py` | Pull all audio files locally so the build is self-contained |
| `build_html.py` | Bake everything into `output/index.html` |
| `answers_snippet.js` | Paste into the live site's DevTools to capture correct answers |
| `worker/` | Cloudflare Worker: password gate + R2 reverse proxy |
| `deploy/upload_r2.py` | Push `index.html`, `audio/`, `Books/` to R2 |

## Local build

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install beautifulsoup4 reportlab requests boto3 playwright

# 1. Personal config (gitignored). Fill in the source-site URLs.
cp config.example.py config.py
$EDITOR config.py

# 2. Save the four course pages locally via "Save Page As → Webpage, Complete"
#    into <SAVED_HTML_DIR>/<Course>/<SAVED_PAGE_NAME>.

# 3. Build
python3 parse_html.py
python3 merge_answers.py ~/Downloads/*_answers.json   # optional; fills correct answers
python3 download_audio.py                              # downloads Listening MP3s
python3 build_html.py
open output/index.html                                 # works offline
```

## Cloudflare deployment

### Prereqs

- Cloudflare account with a zone you control (e.g. `kiranic.com`).
- `wrangler` CLI (`npm i -g wrangler` or use `npx`).
- An R2 API token: Cloudflare dashboard → R2 → Manage R2 API Tokens → "Object
  Read & Write" — note the access key, secret, and your account ID.

### One-time setup

```bash
# 1. Create R2 bucket
wrangler r2 bucket create learnfrench-content

# 2. Set Worker secrets
cd worker
wrangler secret put PASSWORD_HASH       # paste sha256 of your password (see below)
wrangler secret put COOKIE_SECRET       # paste output of `openssl rand -hex 32`
cd ..

# 3. Connect custom domain
#    Cloudflare dashboard → Workers & Pages → fk → Settings → Domains & Routes
#    → Add Custom Domain → french.kiranic.com
```

To compute `PASSWORD_HASH`:

```bash
printf '%s' 'YOUR_PASSWORD' | shasum -a 256 | awk '{print $1}'
```

### Each refresh

```bash
# regenerate index.html from latest data
python3 build_html.py

# push content to R2 (private, auth-gated)
export CF_ACCOUNT_ID=...
export R2_ACCESS_KEY_ID=...
export R2_SECRET_ACCESS_KEY=...
python3 deploy/upload_r2.py

# deploy worker code
cd worker && wrangler deploy
```

Visit `https://french.kiranic.com/` — password prompt with no labels, logos, or
hints. After login the cookie lasts 30 days. `/logout` clears it.

## Operational notes

- The login form has `<title> </title>`, no headers, no help text. The button
  says "·". Failure responses are identical to the form (no error message).
- Cookies are HMAC-signed (HS256), HttpOnly, Secure, SameSite=Lax.
- Worker supports HTTP Range requests so audio scrubbing works.
- R2 is region-less and free egress; Workers free tier covers personal use.
- Logs (`wrangler tail`) show only paths, not content.

## What is NOT in this repo

- `output/` (course data, audio, PDFs, generated index.html)
- `saved_html/` (source HTML downloads from the live site)
- `.auth/state.json` (browser session cookies)
- Any `.env`, `.dev.vars`, or secret material

These are all in `.gitignore`. Double-check with `git status` before pushing.
