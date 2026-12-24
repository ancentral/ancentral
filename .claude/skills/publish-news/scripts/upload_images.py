#!/usr/bin/env python3
"""Upload reviewed, watermarked images to Cloudinary and update their posts.

Run ONLY when the user explicitly asks to upload images.

Usage:
  python upload_images.py --check              # read-only Cloudinary credentials ping
  python upload_images.py --dry-run            # list posts with pending images
  python upload_images.py                      # upload all pending images
  python upload_images.py _posts/<file>.md ... # upload only for these posts

For each post whose front matter has  image: '/images/pending/<slug>.jpg':
  Step 8 - the local file is uploaded straight into the CLOUDINARY_FOLDER
           folder (no sub-folders), public_id = <slug>, overwriting any
           earlier upload with the same slug.
  Step 9 - that single `image:` line is rewritten to the returned
           https://res.cloudinary.com/... URL. Nothing else in the post changes.
The local file in images/pending/ is left in place (not deleted).
Both steps are logged to logs/YYYY-MM-DD-Conversion-log.txt (url column = post path).
"""
import json
import re
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS.parents[3]
POSTS_DIR = REPO_ROOT / "_posts"
sys.path.insert(0, str(SCRIPTS))
from process_image import upload_image  # noqa: E402

IMAGE_LINE_RE = re.compile(r"^image:\s*['\"](/images/pending/([^'\"/]+)\.jpg)['\"]\s*$", re.M)


def find_pending(files):
    out = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        m = IMAGE_LINE_RE.search(text)
        if m:
            out.append((f, m))
    return out


STEP_TITLES = {8: "Upload Image to Cloudinary", 9: "Replace Image Path with Cloudinary URL"}


def log(post, step, state, note):
    subprocess.run(
        [sys.executable, str(SCRIPTS / "pipeline.py"), "log", "--url", post, "--step", str(step),
         "--title", STEP_TITLES[step], "--state", state, "--note", note],
        check=False, capture_output=True,
    )


def check() -> int:
    """Read-only credentials check: Cloudinary admin ping. Prints no secrets."""
    import os
    import cloudinary
    import cloudinary.api
    from process_image import load_env_file
    load_env_file()
    keys = ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET")
    missing = [k for k in keys if not os.environ.get(k) or os.environ[k].startswith("your_")]
    if missing:
        print(json.dumps({"ok": False, "error": "cloudinary_not_configured", "missing": missing}))
        return 1
    cloudinary.config(cloud_name=os.environ[keys[0]], api_key=os.environ[keys[1]],
                      api_secret=os.environ[keys[2]], secure=True)
    try:
        cloudinary.api.ping()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 1
    print(json.dumps({"ok": True, "cloud_name": os.environ[keys[0]],
                      "folder": os.environ.get("CLOUDINARY_FOLDER", "news")}))
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--check" in args:
        return check()
    dry = "--dry-run" in args
    paths = [a for a in args if a != "--dry-run"]
    files = [Path(p).resolve() for p in paths] if paths else sorted(POSTS_DIR.glob("*.md"))

    results, all_ok = [], True
    for post, m in find_pending(files):
        rel_post = post.relative_to(REPO_ROOT).as_posix()
        local = REPO_ROOT / m.group(1).lstrip("/")
        slug = m.group(2)
        entry = {"post": rel_post, "local_image": m.group(1)}
        if dry:
            entry["exists"] = local.exists()
            results.append(entry)
            continue
        step = 8
        try:
            if not local.exists():
                raise FileNotFoundError(f"{m.group(1)} not found")
            url = upload_image(local.read_bytes(), slug)
            entry["hosted_url"] = url
            log(rel_post, 8, "pass", url)

            step = 9
            text = post.read_text(encoding="utf-8")
            post.write_text(text[: m.start()] + f"image: '{url}'" + text[m.end():], encoding="utf-8")
            entry["ok"] = True
            log(rel_post, 9, "pass", f"{m.group(1)} -> {url}")
        except Exception as exc:
            all_ok = False
            entry.update(ok=False, failed_step=step, error=f"{type(exc).__name__}: {exc}")
            log(rel_post, step, "fail", entry["error"])
        results.append(entry)

    print(json.dumps({"ok": all_ok, "dry_run": dry, "results": results}, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
