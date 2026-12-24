---
name: finish-posts
description: Second half of the news and gallery workflows, run after the user has reviewed posts made by /publish-news or /publish-gallery. Uploads every local image in images/pending/ to Cloudinary (news → news/, galleries → Galleries/), replaces local image paths in the posts with the Cloudinary URLs, validates, shows the commit and waits for the user's yes before committing, then deletes the uploaded local images and used inbox/galleries folders. Never pushes.
---

# finish-posts

Run only when the user invokes `/finish-posts` (or explicitly asks to finish/upload/commit the posts). It assumes the user has already reviewed the posts written by `/publish-news` and/or `/publish-gallery` — translation, tags, description, dates, photo order — and edited them as needed. Never re-translate or rewrite post content here.

Run from the repository root. `PY=.venv/bin/python3`. Scripts are shared: `S=.claude/skills/publish-news/scripts`.

## Hard rules

- **Never push.** The user pushes.
- **Never commit without the user's explicit "yes"** after seeing the file list and message (Step 11).
- Commit **only** the `_posts/*.md` files whose images were uploaded in this run (plus any the user explicitly adds in Step 7). Never `git add -A` / `git add .`; never stage tooling, `images/pending/`, `inbox/`, `logs/`, `.env`.
- Never print or echo `.env` values.
- The **only** deletions allowed are Step 13's, via `pipeline.py cleanup` (user's standing permission, 2026-12-23): local copies in `images/pending/` and used folders inside `inbox/galleries/`. Never delete `inbox/` or `inbox/galleries/` themselves, or anything else.
- In a post, only local image paths (`image:` line, `<img src>`) may change; never alter other content the user reviewed.

## Steps

Log steps with `$PY $S/pipeline.py log --url <post path> --step N --title "<title>" --state pass|fail [--note ...]` (Steps 8, 9 and 13 log themselves).

**Step 7 — List pending posts**
0. `$PY $S/upload_images.py --check` — read-only Cloudinary ping (uploads nothing, prints no secrets). If it fails, stop and report (see *Errors* below) before doing anything else.
1. `$PY $S/upload_images.py --dry-run` → every post that still references `/images/pending/...` (news cover and/or gallery `<img>` tags), its layout, Cloudinary folder, image count and any missing local files.
2. Also check `git status --porcelain _posts/` for new/modified posts **not** in the dry-run list (e.g. uploaded in an interrupted earlier run, or a news post with `image: ''`). Do not include them automatically; list them separately and ask.
3. If nothing is pending and nothing else is found, report and stop.
4. `$PY $S/pipeline.py validate <each listed post>` **before** uploading. Errors → show them and stop (don't upload for broken posts unless the user says to skip them). `warnings` don't block — e.g. tag count, or an updated old gallery whose file name/date don't match; the user's reviewed edits win.
5. Show the list and proceed (invoking /finish-posts is the go-ahead for upload; only the commit needs a second yes).

**Step 8 — Upload Image to Cloudinary** and **Step 9 — Replace Image Path with Cloudinary URL**
`$PY $S/upload_images.py <post paths from Step 7>`
- Step 8 uploads every referenced local file. `layout: gallery` → Cloudinary folder **`Galleries`**; news → **`news`** (`CLOUDINARY_FOLDER`). No sub-folders. public_id = file name without extension (news `<slug>`, gallery `<job>-NN`). GIFs stay GIF.
- Step 9 replaces every local path in the post with its `https://res.cloudinary.com/acentral/...` URL.
- All-or-nothing per post: if any of a post's uploads fails, that post is left untouched (still local paths) and **excluded** from the commit. Images that did upload before the failure are simply re-uploaded (overwritten) on the next run.
- **Errors:** `cloudinary_not_configured` → ask the user to fill `.env` with `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, `CLOUDINARY_FOLDER=news`. `api_secret mismatch` / 401 → key/secret wrong; ask the user to re-copy them from Cloudinary console → Settings → API Keys (a secret is ~27 characters; 36 is usually the wrong field). `.env` values must be plain `KEY=value` — no inline `# comments`, no spaces. To diagnose without exposing secrets, report only each value's length and whether it contains spaces/quotes/`#`. Don't retry blindly.

**Step 10 — Validate**
`$PY $S/pipeline.py validate <uploaded posts>`; confirm no `/images/pending/` remains in them. Optionally `bundle exec jekyll build` and confirm `_site/latest/<slug>.html` exists for each (slug = file name minus the leading `YYYY-MM-DD-`, so it includes the `YYYYMMDD-` part, e.g. `20261223-jyoti-poorvaj-latest`). Any failure → exclude that post from the commit and report.

**Step 11 — Prepare commit**
- Files: the posts that passed Steps 8–10 (+ extras the user approved in Step 7).
- Subject: `News: <N> posts (<YYYY-MM-DD today>)` if only news; `Galleries: <N> posts (<date>)` if only galleries; `News & Galleries: <N> posts (<date>)` if both.
- Body: one line per post — `- <title exactly as in front matter>`, with ` (gallery)` for new galleries and ` (gallery, +<k> photos)` for updated ones — then any commit attribution trailer required by the session.
- Show the user: the file list, the full message, and any posts excluded with reasons. **Stop and wait for "yes".**

**Step 12 — Commit (only after "yes")**
- The shell is **zsh**: an unquoted `$FILES` string is *not* split. Use an array: `files=(a.md b.md)` → `git add -- "${files[@]}"`.
- Check `git diff --cached --name-only` shows exactly the intended files, then `git commit -F <message file in scratchpad>`, then `git show --stat HEAD`.
- Chain with `&&`; log Step 12 PASS for each post **only after** the commit succeeded (note: `git rev-parse --short HEAD`). Do **not** push.

**Step 13 — Clean Up Local Images (only after Step 12 succeeded)**
`$PY $S/pipeline.py cleanup "${files[@]}"` with exactly the committed posts. Per post it deletes, only if the post is committed, clean, and has no `/images/pending/` refs left:
- news: `images/pending/<slug>.jpg` (only if `image:` is the Cloudinary URL for that slug);
- gallery: each `images/pending/<job>/` whose `manifest.json` names the post, **and** that job's source folder `inbox/galleries/<folder>/` (photos + `post.yml`). `inbox/` and `inbox/galleries/` stay.
Otherwise it keeps the files and says why. Skip this step entirely if the commit was declined or failed.

## Final report

Table `Post | Type (news / new gallery / updated gallery) | Images | Upload | URL swap | Validate | Committed | Cleaned`, the commit hash, the log file path, and a reminder that pushing is up to the user.
