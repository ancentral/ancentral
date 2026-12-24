#!/usr/bin/env python3
"""Upload reviewed local images to Cloudinary and point posts at them.

Used by /finish-posts only, after the user has reviewed the posts.

Usage:
  python upload_images.py --check              # read-only Cloudinary credentials ping
  python upload_images.py --dry-run            # list posts that still reference local images
  python upload_images.py                      # upload for all such posts
  python upload_images.py _posts/<file>.md ... # upload only for these posts

A post qualifies when it references any /images/pending/... file - the
`image:` line (news cover) and/or <img src="..."> tags (gallery posts).
  Step 8 - every referenced local file is uploaded. Folder: `Galleries` for
           `layout: gallery` posts, CLOUDINARY_FOLDER (`news`) otherwise; no
           sub-folders. public_id = file name without extension (news: <slug>,
           gallery: <job>-NN). GIFs upload as GIF, everything else is JPG.
  Step 9 - every occurrence of each local path in the post is replaced with its
           https://res.cloudinary.com/... URL. Nothing else changes.
All-or-nothing per post: if any upload fails, that post is left untouched.
Local files are kept; /finish-posts Step 13 (pipeline.py cleanup) removes them
after the commit. Both steps are logged (url column = post path).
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

PENDING_RE = re.compile(r"/images/pending/[a-z0-9-]+(?:/[a-z0-9-]+)?\.(?:jpg|gif)")
GALLERY_RE = re.compile(r"^layout:\s*gallery\s*$", re.M)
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
                      "news_folder": os.environ.get("CLOUDINARY_FOLDER", "news"),
                      "gallery_folder": "Galleries"}))
    return 0


def pending_refs(text: str) -> list:
    seen = []
    for ref in PENDING_RE.findall(text):
        if ref not in seen:
            seen.append(ref)
    return seen


def main() -> int:
    args = sys.argv[1:]
    if "--check" in args:
        return check()
    dry = "--dry-run" in args
    paths = [a for a in args if a != "--dry-run"]
    files = [Path(p).resolve() for p in paths] if paths else sorted(POSTS_DIR.glob("*.md"))

    results, all_ok = [], True
    for post in files:
        text = post.read_text(encoding="utf-8")
        refs = pending_refs(text)
        if not refs:
            continue
        rel_post = post.relative_to(REPO_ROOT).as_posix()
        gallery = bool(GALLERY_RE.search(text))
        folder = "Galleries" if gallery else None
        entry = {"post": rel_post, "layout": "gallery" if gallery else "news",
                 "cloudinary_folder": folder or "news (CLOUDINARY_FOLDER)", "images": len(refs)}
        missing = [r for r in refs if not (REPO_ROOT / r.lstrip("/")).exists()]
        if dry:
            entry["missing_local_files"] = missing
            results.append(entry)
            continue

        step, urls = 8, {}
        try:
            if missing:
                raise FileNotFoundError(f"local files missing: {missing}")
            for ref in refs:
                local = REPO_ROOT / ref.lstrip("/")
                urls[ref] = upload_image(local.read_bytes(), local.stem, folder=folder)
            log(rel_post, 8, "pass", f"{len(urls)} image(s) uploaded" if gallery else next(iter(urls.values())))

            step = 9
            text = post.read_text(encoding="utf-8")  # re-read right before writing
            for ref, url in urls.items():
                text = text.replace(ref, url)
            if pending_refs(text):
                raise RuntimeError("local paths still present after replacement")
            post.write_text(text, encoding="utf-8")
            entry.update(ok=True, uploaded=len(urls), cover=urls.get(refs[0]))
            log(rel_post, 9, "pass", f"{len(urls)} local path(s) -> Cloudinary URLs")
        except Exception as exc:
            all_ok = False
            entry.update(ok=False, failed_step=step, error=f"{type(exc).__name__}: {exc}",
                         uploaded_before_failure=len(urls))
            log(rel_post, step, "fail", entry["error"])
        results.append(entry)

    print(json.dumps({"ok": all_ok, "dry_run": dry, "results": results}, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
