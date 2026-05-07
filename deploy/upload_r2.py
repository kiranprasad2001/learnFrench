"""Upload output/{index.html, audio/*, Books/*} to a Cloudflare R2
bucket using the S3-compatible API.

Env vars (export before running):
  CF_ACCOUNT_ID            your Cloudflare account ID
  R2_ACCESS_KEY_ID         R2 API token access key
  R2_SECRET_ACCESS_KEY     R2 API token secret
  R2_BUCKET                bucket name (default: learnfrench-content)

Install once:
  pip install boto3

Run:
  python3 deploy/upload_r2.py
"""

from __future__ import annotations

import mimetypes
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output"

EXTRA_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".js":   "application/javascript; charset=utf-8",
    ".css":  "text/css; charset=utf-8",
    ".mp3":  "audio/mpeg",
    ".pdf":  "application/pdf",
}

def content_type(p: Path) -> str:
    ext = p.suffix.lower()
    return EXTRA_TYPES.get(ext) or mimetypes.guess_type(p.name)[0] or "application/octet-stream"


def main() -> int:
    acct = os.environ.get("CF_ACCOUNT_ID")
    ak   = os.environ.get("R2_ACCESS_KEY_ID")
    sk   = os.environ.get("R2_SECRET_ACCESS_KEY")
    bucket = os.environ.get("R2_BUCKET", "learnfrench-content")
    if not (acct and ak and sk):
        print("missing CF_ACCOUNT_ID / R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY", file=sys.stderr)
        return 1

    s3 = boto3.client(
        "s3",
        endpoint_url=f"https://{acct}.r2.cloudflarestorage.com",
        aws_access_key_id=ak,
        aws_secret_access_key=sk,
        region_name="auto",
    )

    files: list[tuple[Path, str]] = []  # (local, key)
    if (OUT / "index.html").exists():
        files.append((OUT / "index.html", "index.html"))
    for sub in ("audio", "Books"):
        d = OUT / sub
        if d.exists():
            for p in sorted(d.iterdir()):
                if p.is_file() and not p.name.startswith("."):
                    files.append((p, f"{sub}/{p.name}"))

    if not files:
        print(f"nothing to upload from {OUT}")
        return 1

    print(f"uploading {len(files)} object(s) to r2://{bucket}/")
    def upload_one(args):
        p, key = args
        ct = content_type(p)
        s3.upload_file(str(p), bucket, key, ExtraArgs={"ContentType": ct})
        return key, p.stat().st_size

    with ThreadPoolExecutor(max_workers=8) as ex:
        for key, size in ex.map(upload_one, files):
            print(f"  → {key}  ({size//1024} KB)")
    print("done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
