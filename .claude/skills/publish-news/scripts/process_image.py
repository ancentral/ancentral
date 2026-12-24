#!/usr/bin/env python3
"""Download a lead image, apply the AndhraCentral watermark, save it locally.

Usage: python process_image.py <image_url> <slug>

The watermarked JPEG is saved to images/pending/<slug>.jpg (gitignored) so the
post can be reviewed locally. Nothing is uploaded here; upload_images.py pushes
pending images to Cloudinary later, after the user has reviewed the posts.

Prints one JSON line:
  {"ok": true,  "local_path": "images/pending/<slug>.jpg", "image_url": "/images/pending/<slug>.jpg"}
  {"ok": false, "error": "..."}

Cloudinary credentials (used by upload_image(), called from upload_images.py) are read from environment variables, or from a `.env`
file in the repository root (gitignored). See `.env.example`:
  CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET
  CLOUDINARY_FOLDER  (optional, default "news")
"""
import io
import json
import os
import sys
from pathlib import Path

import requests
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[4]
WATERMARK_PATH = REPO_ROOT / "images" / "ac-logo-watermark.png"
ENV_FILE = REPO_ROOT / ".env"
PENDING_DIR = REPO_ROOT / "images" / "pending"
MAX_BYTES = 10 * 1024 * 1024  # 10 MB
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
PLACEHOLDER_PREFIX = "your_"


def load_env_file() -> None:
    """Minimal .env loader (KEY=VALUE lines). Real env vars take precedence."""
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def download(url: str) -> bytes:
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=15, stream=True)
    resp.raise_for_status()
    content_type = resp.headers.get("Content-Type", "")
    if not content_type.startswith("image/"):
        raise ValueError(f"Non-image Content-Type: {content_type or 'missing'}")
    declared = int(resp.headers.get("Content-Length") or 0)
    if declared > MAX_BYTES:
        raise ValueError(f"Image too large: {declared} bytes")

    buf = io.BytesIO()
    for chunk in resp.iter_content(64 * 1024):
        buf.write(chunk)
        if buf.tell() > MAX_BYTES:
            raise ValueError(f"Image too large: > {MAX_BYTES} bytes")
    return buf.getvalue()


def watermark(img_bytes: bytes) -> bytes:
    base = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    if WATERMARK_PATH.exists():
        wm = Image.open(WATERMARK_PATH).convert("RGBA")
        target_w = max(80, int(base.width * 0.30))  # 30% of image width
        ratio = target_w / wm.width
        wm = wm.resize((target_w, max(1, int(wm.height * ratio))), Image.LANCZOS)

        # Apply 75% alpha
        alpha = wm.getchannel("A").point(lambda p: int(p * 0.75))
        wm.putalpha(alpha)

        # Left side, vertically centred; left gap = 8% of image width.
        left = max(12, int(base.width * 0.08))
        pos = (left, (base.height - wm.height) // 2)
        base.alpha_composite(wm, dest=(max(0, pos[0]), max(0, pos[1])))

    out = io.BytesIO()
    base.convert("RGB").save(out, format="JPEG", quality=88, optimize=True)
    return out.getvalue()


def upload_image(jpeg_bytes: bytes, slug: str, folder: str = None) -> str:
    """Upload to Cloudinary. folder: None -> CLOUDINARY_FOLDER (news); galleries pass 'Galleries'."""
    load_env_file()
    import cloudinary
    import cloudinary.uploader

    cloud_name = os.environ.get("CLOUDINARY_CLOUD_NAME", "")
    api_key = os.environ.get("CLOUDINARY_API_KEY", "")
    api_secret = os.environ.get("CLOUDINARY_API_SECRET", "")
    if not all([cloud_name, api_key, api_secret]) or any(
        v.startswith(PLACEHOLDER_PREFIX) for v in (cloud_name, api_key, api_secret)
    ):
        raise RuntimeError(
            "cloudinary_not_configured: set CLOUDINARY_CLOUD_NAME, "
            "CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET in .env"
        )

    cloudinary.config(
        cloud_name=cloud_name, api_key=api_key, api_secret=api_secret, secure=True
    )
    result = cloudinary.uploader.upload(
        io.BytesIO(jpeg_bytes),
        public_id=slug,
        folder=folder or os.environ.get("CLOUDINARY_FOLDER", "news"),
        resource_type="image",
        overwrite=True,
        unique_filename=False,
    )
    return result["secure_url"]


def main() -> None:
    if len(sys.argv) != 3:
        print(json.dumps({"ok": False, "error": "usage: process_image.py <image_url> <slug>"}))
        sys.exit(2)
    url, slug = sys.argv[1], sys.argv[2]

    processed = watermark(download(url))
    PENDING_DIR.mkdir(parents=True, exist_ok=True)
    out = PENDING_DIR / f"{slug}.jpg"
    out.write_bytes(processed)
    rel = out.relative_to(REPO_ROOT).as_posix()
    print(json.dumps({"ok": True, "local_path": rel, "image_url": f"/{rel}"}))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        sys.exit(1)
