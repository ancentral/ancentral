#!/usr/bin/env python3
"""Gallery posts from inbox/galleries/<folder>/. Never touches git or Cloudinary.

Each folder = one gallery job:
  inbox/galleries/<folder>/post.yml   one of:
      title: "Vaibhavi Joshi sets Insta on fire"      -> NEW gallery post
      update: 2026-03-07-20260307-VaibhaviJoshi-LatestStills.md
                                                       -> ADD photos (on top) to that post
    optional:
      cover: 03.jpg      cover image (default: first image by file name)
  inbox/galleries/<folder>/*.jpg|jpeg|png|webp|gif|bmp|tif|tiff

Rules (user decisions 2026-12-23): no watermark; GIFs kept as GIF; every other
format converted to JPG at full size (no shrinking); tags [gallery]; date = run
time in local time; in update mode the post's date becomes the run time and its
cover becomes the first new image (or `cover:`).

Commands (JSON output):
  scan                 Plan for every folder; changes nothing.
  build <folder>       Prepare images into images/pending/<job>/ and write or
                       update the post (local image paths, for review). Upload,
                       URL swap, commit and cleanup happen in /finish-posts.
"""
import datetime as dt
import io
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

from PIL import Image, ImageOps

SKILL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[4]
INBOX = REPO_ROOT / "inbox" / "galleries"
POSTS_DIR = REPO_ROOT / "_posts"
PENDING = REPO_ROOT / "images" / "pending"
TEMPLATE = SKILL_DIR / "templates" / "gallery.md.tmpl"
PIPELINE = REPO_ROOT / ".claude" / "skills" / "publish-news" / "scripts" / "pipeline.py"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
GALLERY_OPEN = '<div class="gallery">'


def slugify(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")[:60].strip("-")


def parse_yml_value(v: str) -> str:
    """One YAML scalar: "double" (\" escapes), 'single' ('' escape) or plain.
    A trailing `# comment` after the value is ignored."""
    v = v.strip()
    if v.startswith('"'):
        i, buf = 1, []
        while i < len(v):
            c = v[i]
            if c == "\\" and i + 1 < len(v):
                buf.append(v[i + 1]); i += 2; continue
            if c == '"':
                return "".join(buf)
            buf.append(c); i += 1
        return "".join(buf)  # unterminated: take what we have
    if v.startswith("'"):
        i, buf = 1, []
        while i < len(v):
            if v[i] == "'":
                if v[i + 1:i + 2] == "'":
                    buf.append("'"); i += 2; continue
                return "".join(buf)
            buf.append(v[i]); i += 1
        return "".join(buf)
    # plain value: a comment starts at " #"
    cut = v.find(" #")
    return (v[:cut] if cut >= 0 else v).strip()


def read_post_yml(folder: Path) -> dict:
    f = folder / "post.yml"
    if not f.exists():
        return {}
    out = {}
    for line in f.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
            continue
        k, v = line.split(":", 1)
        value = parse_yml_value(v)
        if value:
            out[k.strip().lower()] = value
    return out


def images_in(folder: Path) -> list:
    return sorted(
        (p for p in folder.iterdir()
         if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in IMAGE_EXTS),
        key=lambda p: p.name.lower(),
    )


def plan(folder: Path) -> dict:
    meta = read_post_yml(folder)
    imgs = images_in(folder)
    job = {"folder": folder.relative_to(REPO_ROOT).as_posix(), "images": [p.name for p in imgs]}
    others = [p.name for p in folder.iterdir()
              if p.is_file() and not p.name.startswith(".") and p.name != "post.yml"
              and p.suffix.lower() not in IMAGE_EXTS]
    if others:
        job["ignored_files"] = others
    errors = []
    if not meta:
        errors.append("post.yml missing or empty (needs `title:` or `update:`)")
    title, update = meta.get("title", ""), meta.get("update", "")
    if title and update:
        errors.append("post.yml has both `title:` and `update:` - use one")
    if not imgs:
        errors.append("no images in folder")
    cover = meta.get("cover", "")
    if cover and cover not in job["images"]:
        errors.append(f"cover '{cover}' is not an image in this folder")
    if update:
        job["mode"] = "update"
        matches = [p for p in POSTS_DIR.glob("*.md") if p.name == update or p.stem == update]
        if len(matches) != 1:
            errors.append(f"update target '{update}' matched {len(matches)} posts in _posts/ (need exactly 1)")
        else:
            post = matches[0]
            text = post.read_text(encoding="utf-8")
            job["post"] = post.relative_to(REPO_ROOT).as_posix()
            if not re.search(r"^layout:\s*gallery\s*$", text, re.M):
                errors.append("update target is not a `layout: gallery` post")
            if text.count(GALLERY_OPEN) != 1:
                errors.append(f'update target must contain exactly one {GALLERY_OPEN}')
            if "/images/pending/" in text:
                errors.append("update target already has pending (un-uploaded) images - run /finish-posts first")
    elif title:
        job["mode"] = "new"
        slug = slugify(folder.name)
        if len(slug) < 3:
            errors.append("folder name gives no usable slug - rename the folder (English, e.g. vaibhavi-joshi-stills)")
        else:
            today = dt.datetime.now().astimezone().date()
            # house naming (user decision 2026-12-23): YYYY-MM-DD-YYYYMMDD-<slug>.md
            post = POSTS_DIR / f"{today.isoformat()}-{today.strftime('%Y%m%d')}-{slug}.md"
            job["post"] = post.relative_to(REPO_ROOT).as_posix()
            if post.exists():
                errors.append(f"{job['post']} already exists")
            clash = [p.name for p in POSTS_DIR.glob(f"*-{slug}.md")]
            if clash and not post.exists():
                job["warning"] = f"another post already uses slug '{slug}' (same /latest/{slug} URL): {clash}"
    job["ok"] = not errors
    if errors:
        job["errors"] = errors
    return job


def prepare_images(folder: Path, imgs: list, job_id: str):
    """Copy/convert into images/pending/<job_id>/<job_id>-NN.(jpg|gif)."""
    out_dir = PENDING / job_id
    out_dir.mkdir(parents=True, exist_ok=False)
    mapping = []
    for i, src in enumerate(imgs, 1):
        ext = src.suffix.lower()
        stem = f"{job_id}-{i:02d}"
        if ext == ".gif":
            dst = out_dir / f"{stem}.gif"
            shutil.copyfile(src, dst)  # unchanged, keeps animation
        elif ext in (".jpg", ".jpeg"):
            dst = out_dir / f"{stem}.jpg"
            Image.open(src).verify()  # fail early on a broken file
            shutil.copyfile(src, dst)  # already JPG: no re-encode, no quality loss
        else:
            dst = out_dir / f"{stem}.jpg"
            im = ImageOps.exif_transpose(Image.open(src))
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.getchannel("A"))
                im = bg
            else:
                im = im.convert("RGB")
            im.save(dst, format="JPEG", quality=95)  # full size, no shrinking
        mapping.append({"source": src.name, "pending": "/" + dst.relative_to(REPO_ROOT).as_posix()})
    return out_dir, mapping


def img_lines(mapping) -> str:
    return "\n".join(f'    <img src="{m["pending"]}" loading="lazy">' for m in mapping)


def log(target, step, title, state, note=""):
    subprocess.run([sys.executable, str(PIPELINE), "log", "--url", target, "--step", str(step),
                    "--title", title, "--state", state, "--note", note], capture_output=True)


def cmd_scan(_args) -> int:
    INBOX.mkdir(parents=True, exist_ok=True)
    jobs = [plan(f) for f in sorted(INBOX.iterdir()) if f.is_dir() and not f.name.startswith(".")]
    print(json.dumps({"ok": True, "jobs": jobs}, ensure_ascii=False, indent=2))
    return 0


def cmd_build(args) -> int:
    folder = (INBOX / args[0]) if not Path(args[0]).is_absolute() and not args[0].startswith("inbox/") else Path(args[0])
    folder = folder if folder.is_absolute() else (REPO_ROOT / folder)
    folder = folder.resolve()
    if folder.parent != INBOX.resolve() or not folder.is_dir():
        print(json.dumps({"ok": False, "error": f"not a folder in inbox/galleries/: {args[0]}"}))
        return 1
    job = plan(folder)
    rel_folder = job["folder"]
    if not job["ok"]:
        log(rel_folder, 2, "Scan Gallery Folder", "fail", "; ".join(job["errors"]))
        print(json.dumps(job, ensure_ascii=False, indent=2))
        return 1
    log(rel_folder, 2, "Scan Gallery Folder", "pass", f"{job['mode']}: {len(job['images'])} images -> {job['post']}")

    meta = read_post_yml(folder)
    now = dt.datetime.now().astimezone().replace(microsecond=0)
    fm_date = now.strftime("%Y-%m-%d %H:%M:%S %z")
    job_id = f"{slugify(folder.name)}-{now.strftime('%Y%m%d%H%M%S')}"
    imgs = images_in(folder)
    try:
        out_dir, mapping = prepare_images(folder, imgs, job_id)
    except Exception as exc:
        log(rel_folder, 3, "Prepare Gallery Images", "fail", f"{type(exc).__name__}: {exc}")
        print(json.dumps({**job, "ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    log(rel_folder, 3, "Prepare Gallery Images", "pass", f"{len(mapping)} images -> {out_dir.relative_to(REPO_ROOT)}")

    cover_name = meta.get("cover") or imgs[0].name
    cover = next(m["pending"] for m in mapping if m["source"] == cover_name)
    post = REPO_ROOT / job["post"]
    try:
        if job["mode"] == "new":
            title = meta["title"].replace("\\", "\\\\").replace('"', '\\"')
            text = TEMPLATE.read_text(encoding="utf-8")
            for k, v in {"{{POST_TITLE}}": title, "{{POST_PUBLISHED_DATE}}": fm_date,
                         "{{POST_IMAGE_URL}}": cover, "{{GALLERY_IMAGES}}": img_lines(mapping)}.items():
                text = text.replace(k, v)
            with post.open("x", encoding="utf-8") as fh:  # never overwrite
                fh.write(text)
        else:
            text = post.read_text(encoding="utf-8")
            i = text.index(GALLERY_OPEN) + len(GALLERY_OPEN)
            text = text[:i] + "\n" + img_lines(mapping) + text[i:]
            text, n1 = re.subn(r"^date:.*$", f"date: {fm_date}", text, count=1, flags=re.M)
            text, n2 = re.subn(r"^image:.*$", f"image: '{cover}'", text, count=1, flags=re.M)
            if n1 != 1 or n2 != 1:
                raise ValueError("update target has no `date:` or `image:` line")
            post.write_text(text, encoding="utf-8")
    except Exception as exc:
        log(rel_folder, 6, "Write Gallery Post", "fail", f"{type(exc).__name__}: {exc}")
        print(json.dumps({**job, "ok": False, "error": f"{type(exc).__name__}: {exc}",
                          "pending_dir": out_dir.relative_to(REPO_ROOT).as_posix()}, ensure_ascii=False))
        return 1

    manifest = {"post": job["post"], "mode": job["mode"], "source": rel_folder,
                "created": fm_date, "images": mapping}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    val = subprocess.run([sys.executable, str(PIPELINE), "validate", job["post"]],
                         cwd=REPO_ROOT, capture_output=True, text=True)
    vres = json.loads(val.stdout)["results"][0]
    log(rel_folder, 6, "Write Gallery Post", "pass" if vres["ok"] else "fail",
        job["post"] if vres["ok"] else "; ".join(vres["errors"]))
    print(json.dumps({**job, "ok": vres["ok"], "cover": cover, "date": fm_date,
                      "pending_dir": out_dir.relative_to(REPO_ROOT).as_posix(),
                      "validation": vres}, ensure_ascii=False, indent=2))
    return 0 if vres["ok"] else 1


if __name__ == "__main__":
    argv = sys.argv[1:]
    if argv[:1] == ["scan"]:
        sys.exit(cmd_scan(argv[1:]))
    if argv[:1] == ["build"] and len(argv) == 2:
        sys.exit(cmd_build(argv[1:]))
    print(__doc__)
    sys.exit(2)
