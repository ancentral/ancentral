#!/usr/bin/env python3
"""Deterministic helpers for the publish-news workflow. Never touches git.

Subcommands (all print JSON unless noted):

  pending
      Read urls.csv (`url,lang`, no header, `#` comments ignored) and list URLs
      that still need processing. A URL is skipped when any
      logs/*-Conversion-log.txt has a "Step 6 ... PASS" line for it.

  meta --title "<english title>" [--date "<raw date>"] [--slug "<slug>"]
      Build slug, post filename and front-matter date.
      If the title has no usable ASCII, returns needs_slug=true; re-run with
      --slug <english-kebab-slug>.

  log --url <url> --step <n> --title "<step title>" --state pass|fail [--note "..."]
      Append one line to logs/YYYY-MM-DD-Conversion-log.txt (today, local time).

  validate <file.md> [...]
      Validate generated posts (front matter, placeholders, formats).

  cleanup <post.md> [...]
      Step 13 (/finish-news, after a successful commit): delete
      images/pending/<slug>.jpg for each post, but ONLY if the post's image is
      already a res.cloudinary.com URL for that slug, the post is committed
      with no uncommitted changes, and no post still references the file.
      Uses git read-only (ls-files / status); never commits.
"""
import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[4]
URLS_FILE = REPO_ROOT / "urls.csv"
LOGS_DIR = REPO_ROOT / "logs"
POSTS_DIR = REPO_ROOT / "_posts"
SUPPORTED_LANGS = {"te", "en"}
SLUG_MAX = 60
IST = ZoneInfo("Asia/Kolkata")
LOG_SEP = " | "


# ---------------------------------------------------------------- pending
def completed_urls() -> set:
    done = set()
    if not LOGS_DIR.exists():
        return done
    for log in LOGS_DIR.glob("*-Conversion-log.txt"):
        for line in log.read_text(encoding="utf-8").splitlines():
            parts = line.split(LOG_SEP)
            if len(parts) >= 5 and parts[2].strip() == "Step 6" and parts[4].strip() == "PASS":
                done.add(parts[1].strip())
    return done


def cmd_pending(_args) -> int:
    if not URLS_FILE.exists():
        print(json.dumps({"ok": False, "error": "urls.csv not found"}))
        return 1
    done = completed_urls()
    pending, skipped, invalid = [], [], []
    seen = set()
    for n, raw in enumerate(URLS_FILE.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "," not in line:
            invalid.append({"line": n, "raw": line, "error": "missing language column"})
            continue
        url, lang = (s.strip() for s in line.rsplit(",", 1))
        lang = lang.lower()
        if not url.startswith(("http://", "https://")):
            invalid.append({"line": n, "raw": line, "error": "not an http(s) URL"})
        elif lang not in SUPPORTED_LANGS:
            invalid.append({"line": n, "raw": line, "error": f"unsupported lang '{lang}'"})
        elif url in done:
            skipped.append({"url": url, "lang": lang, "reason": "already converted (Step 6 PASS in logs)"})
        elif url in seen:
            skipped.append({"url": url, "lang": lang, "reason": "duplicate in urls.csv"})
        else:
            pending.append({"url": url, "lang": lang})
        seen.add(url)
    print(json.dumps({"ok": True, "pending": pending, "skipped": skipped, "invalid": invalid},
                     ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------- meta
def slugify(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    if len(slug) > SLUG_MAX:
        slug = slug[:SLUG_MAX].rsplit("-", 1)[0] if "-" in slug[:SLUG_MAX] else slug[:SLUG_MAX]
    return slug.strip("-")


def parse_date(raw: str):
    """Return (datetime, used_today_fallback, has_source_time).

    User decision 2026-12-23: keep the ACTUAL source date - no timezone
    conversion. A timestamp with an offset is used exactly as published
    (2026-12-23T12:18:36+0000 -> 2026-12-23 12:18:36 +0000). A timestamp
    without an offset (a byline) is taken as IST, since Telugu sites publish
    in IST. A bare date gets the current local time of day; nothing usable
    -> now (local).
    """
    raw = (raw or "").strip()
    now = dt.datetime.now().astimezone().replace(microsecond=0)
    try:
        ts = dt.datetime.fromisoformat(raw)
        if "T" in raw or " " in raw:
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=IST)
            return ts.replace(microsecond=0), False, True
    except ValueError:
        pass
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        try:
            day = dt.date(int(m[1]), int(m[2]), int(m[3]))
            return dt.datetime.combine(day, now.timetz()), False, False
        except ValueError:
            pass
    return now, True, False


def cmd_meta(args) -> int:
    slug = slugify(args.slug) if args.slug else slugify(args.title)
    if len(slug) < 3:
        print(json.dumps({"ok": False, "needs_slug": True,
                          "error": "title has no usable ASCII; supply --slug"}))
        return 1
    fm_date, used_today, has_time = parse_date(args.date)
    day = fm_date.date()
    filename = f"{day.isoformat()}-{slug}.md"
    path = POSTS_DIR / filename
    print(json.dumps({
        "ok": True,
        "slug": slug,
        "date": day.isoformat(),
        "date_fallback_today": used_today,
        "source_time_used": has_time,
        "front_matter_date": fm_date.strftime("%Y-%m-%d %H:%M:%S %z"),
        "filename": filename,
        "path": str(path.relative_to(REPO_ROOT)),
        "exists": path.exists(),
    }, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- log
def cmd_log(args) -> int:
    LOGS_DIR.mkdir(exist_ok=True)
    now = dt.datetime.now().astimezone()
    log_file = LOGS_DIR / f"{now.date().isoformat()}-Conversion-log.txt"
    fields = [
        now.strftime("%Y-%m-%d %H:%M:%S %z"),
        args.url,
        f"Step {args.step}",
        args.title,
        args.state.upper(),
    ]
    if args.note:
        fields.append(" ".join(args.note.split()))
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write(LOG_SEP.join(fields) + "\n")
    print(json.dumps({"ok": True, "log_file": str(log_file.relative_to(REPO_ROOT))}))
    return 0


# ---------------------------------------------------------------- validate
REQUIRED_KEYS = ["layout", "title", "description", "date", "author", "image", "tags", "featured"]
FILENAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} [+-]\d{4}$")
TAGS_RE = re.compile(r"^\[[^\[\]\n]+\]$")


def validate_file(path: Path) -> list:
    errors = []
    if not FILENAME_RE.match(path.name):
        errors.append("filename not YYYY-MM-DD-slug.md")
    text = path.read_text(encoding="utf-8")
    if re.search(r"\{\{\s*[A-Z_]+\s*\}\}", text):
        errors.append("unreplaced {{PLACEHOLDER}} found")
    if not text.startswith("---\n"):
        return errors + ["missing front matter"]
    try:
        fm_raw, body = text[4:].split("\n---\n", 1)
    except ValueError:
        return errors + ["front matter not closed"]

    fm = {}
    for line in fm_raw.splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip()
    for key in REQUIRED_KEYS:
        if key not in fm:
            errors.append(f"missing key: {key}")

    for key in ("title", "description"):
        v = fm.get(key, "")
        if not (len(v) >= 2 and v[0] == v[-1] == '"'):
            errors.append(f"{key} must be a double-quoted string on one line")
        elif re.search(r'(?<!\\)"', v[1:-1]):
            errors.append(f"{key} has unescaped double quote")
    if fm.get("title", '""') == '""':
        errors.append("title is empty")
    if fm.get("description", '""') == '""':
        errors.append("description is empty")
    if "date" in fm and not DATE_RE.match(fm["date"]):
        errors.append("date not 'YYYY-MM-DD HH:MM:SS +ZZZZ'")
    if "date" in fm and fm["date"][:10] != path.name[:10]:
        errors.append("front-matter date does not match filename date")
    if "tags" in fm:
        if not TAGS_RE.match(fm["tags"]):
            errors.append("tags must be inline list: [a, b]")
        else:
            n = len([t for t in fm["tags"][1:-1].split(",") if t.strip()])
            if not 3 <= n <= 5:
                # Warning only: 3-5 is the generation target, but the user's review may change it.
                errors.append(f"WARN: {n} tags (generation target is 3-5)")
    img = fm.get("image", "")
    if img not in ("''", '""') and not re.match(r"^'(https://[^']+|/images/pending/[a-z0-9-]+\.jpg)'$", img):
        errors.append("image must be '', a quoted https URL, or '/images/pending/<slug>.jpg'")
    elif img.startswith("'/images/pending/") and not (REPO_ROOT / img.strip("'").lstrip("/")).exists():
        errors.append(f"pending image file missing: {img}")
    if not body.strip():
        errors.append("body is empty")
    if re.search(r"^# ", body, re.M):
        errors.append("body contains an H1 (title comes from front matter)")
    return errors


def cmd_validate(args) -> int:
    results, all_ok = [], True
    for f in args.files:
        p = Path(f)
        if not p.is_absolute():
            p = (Path.cwd() / p)
        found = ["file not found"] if not p.exists() else validate_file(p)
        warns = [e[6:] for e in found if e.startswith("WARN: ")]
        errs = [e for e in found if not e.startswith("WARN: ")]
        all_ok &= not errs
        results.append({"file": f, "ok": not errs, "errors": errs, "warnings": warns})
    print(json.dumps({"ok": all_ok, "results": results}, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


# ---------------------------------------------------------------- cleanup
def git_clean(rel: str):
    """True if rel is tracked and has no uncommitted changes."""
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", "--", rel],
                             cwd=REPO_ROOT, capture_output=True).returncode == 0
    dirty = subprocess.run(["git", "status", "--porcelain", "--", rel],
                           cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()
    return tracked and not dirty


def cmd_cleanup(args) -> int:
    pending_dir = REPO_ROOT / "images" / "pending"
    all_posts = list(POSTS_DIR.glob("*.md"))
    results, all_ok = [], True
    for f in args.files:
        post = Path(f) if Path(f).is_absolute() else REPO_ROOT / f
        rel = post.relative_to(REPO_ROOT).as_posix()
        slug = post.stem[11:]  # strip YYYY-MM-DD-
        img = pending_dir / f"{slug}.jpg"
        local_ref = f"/images/pending/{slug}.jpg"
        entry = {"post": rel, "image": img.relative_to(REPO_ROOT).as_posix()}
        reason = None
        if not post.exists():
            reason = "post not found"
        elif not img.exists():
            reason = "no local image (already cleaned?)"
        else:
            m = re.search(r"^image:\s*'([^']*)'", post.read_text(encoding="utf-8"), re.M)
            url = m.group(1) if m else ""
            if not (url.startswith("https://res.cloudinary.com/") and url.endswith(f"/{slug}.jpg")):
                reason = f"post image is not the Cloudinary URL for this slug: {url or 'missing'}"
            elif not git_clean(rel):
                reason = "post is not committed or has uncommitted changes"
            elif any(local_ref in q.read_text(encoding="utf-8") for q in all_posts):
                reason = "a post still references the local image"
        if reason:
            entry.update(deleted=False, reason=reason)
            if not reason.startswith("no local image"):
                all_ok = False
        else:
            img.unlink()
            entry["deleted"] = True
        state = "pass" if entry["deleted"] or reason.startswith("no local image") else "fail"
        note = f"deleted {entry['image']}" if entry["deleted"] else f"kept: {reason}"
        subprocess.run([sys.executable, __file__, "log", "--url", rel, "--step", "13",
                        "--title", "Clean Up Local Image", "--state", state, "--note", note],
                       capture_output=True)
        results.append(entry)
    print(json.dumps({"ok": all_ok, "results": results}, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pending").set_defaults(fn=cmd_pending)

    m = sub.add_parser("meta")
    m.add_argument("--title", required=True)
    m.add_argument("--date", default="")
    m.add_argument("--slug", default="")
    m.set_defaults(fn=cmd_meta)

    lg = sub.add_parser("log")
    lg.add_argument("--url", required=True)
    lg.add_argument("--step", required=True, type=int)
    lg.add_argument("--title", required=True)
    lg.add_argument("--state", required=True, choices=["pass", "fail"])
    lg.add_argument("--note", default="")
    lg.set_defaults(fn=cmd_log)

    v = sub.add_parser("validate")
    v.add_argument("files", nargs="+")
    v.set_defaults(fn=cmd_validate)

    c = sub.add_parser("cleanup")
    c.add_argument("files", nargs="+")
    c.set_defaults(fn=cmd_cleanup)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
