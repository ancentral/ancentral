---
name: publish-gallery
description: Turn photo folders in inbox/galleries/ into Jekyll gallery posts (layout gallery) - either a new gallery post, or new photos added on top of an existing gallery post. Images are prepared locally (no watermark; GIF kept, everything else JPG at full size) for review; upload to Cloudinary Galleries/ and commit happen later in /finish-posts. Never commits or pushes.
---

# publish-gallery

Run from the repository root. `PY=.venv/bin/python3`. Script: `G=.claude/skills/publish-gallery/scripts/gallery.py`. Shared helpers: `S=.claude/skills/publish-news/scripts`.

## Input — one folder per gallery job

```
inbox/
  urls.csv                       # news queue (used by /publish-news)
  galleries/
    <folder>/                    # e.g. vaibhavi-joshi-stills  (English; becomes the slug)
      post.yml
      01.jpg  02.png  03.webp  04.gif ...
```

`post.yml` — one of:
- `title: "Vaibhavi Joshi sets Insta on fire"` → **new** gallery post `_posts/YYYY-MM-DD-YYYYMMDD-<folder-slug>.md` (today's date twice — house naming), URL `/latest/YYYYMMDD-<folder-slug>`.
- `update: 2026-03-07-20260307-VaibhaviJoshi-LatestStills.md` → **add photos to that existing gallery post** (file name in `_posts/`, with or without `.md`).
- optional `cover: 03.jpg` → cover image (default: first image by file name).

Photo order = file-name order (`01`, `02`, … recommended). Hidden files and non-image files are ignored (and reported).

A fully commented sample is in `templates/post.yml.example` (also copied to `inbox/galleries/post.yml.example` for convenience — loose files in `inbox/galleries/` are not jobs and are never deleted). `post.yml` accepts `# comments` (whole-line or after a value) and `\"` inside double-quoted titles. If `inbox/galleries/post.yml.example` is missing, copy it back from the template.

## Hard rules

- **Never** `git commit` / `git push`; never upload to Cloudinary from this skill — that's `/finish-posts`.
- **Never** name or guess who is in a photo from their face. Titles come only from `post.yml`; if it's missing, skip the job and report.
- **Never** delete or overwrite files. `build` never overwrites an existing post in new mode, and refuses to run on a folder whose job has errors.
- Never touch an existing post except through `gallery.py build` in update mode.

## Rules agreed with the user (2026-12-23)

- **No watermark** on gallery images.
- **Format:** GIFs stay GIF (keeps animation). Everything else → JPG; files already JPG are copied byte-for-byte (no re-encode); PNG/WebP/etc. are converted (EXIF rotation applied, transparency → white), quality 95. **No shrinking** — full original size.
- **File name (user decision 2026-12-23):** `YYYY-MM-DD-YYYYMMDD-<slug>.md`, like the user's posts since March 2024. Posts already live with other names are never renamed (it would change their URLs).
- **Front matter:** `layout: gallery`, title from `post.yml`, `date` = run time in local time, `author: "AndhraCentral Desk"`, `image:` = cover, `tags: [gallery]` (lowercase, matching the 56 existing gallery posts). No description, no `featured`.
- **Body:** `<div class="gallery-box"><div class="gallery">` with one `    <img src="..." loading="lazy">` per photo (template: `templates/gallery.md.tmpl`).
- **Update mode:** new photos are inserted **at the top** of the existing gallery; the post's `date` becomes the run time (moves it to the top of the site) and its cover becomes the first new photo (or `cover:`). Title, tags, existing photos and the file name (so its `/latest/<slug>` URL) stay unchanged.
- **Cloudinary** (in `/finish-posts`): folder `Galleries`, public_id `<folder-slug>-<YYYYMMDDHHMMSS>-NN` — unique per run, so updates never overwrite earlier photos.
- **After commit** (`/finish-posts` Step 13): the used `inbox/galleries/<folder>/` (photos + `post.yml`) and its `images/pending/<job>/` are deleted; `inbox/` and `inbox/galleries/` stay.

## Steps

**Step 1 — Scan**
`$PY $G scan` → one entry per folder: `mode` (new/update), target `post`, images, `ok`, `errors`, `warning`, `ignored_files`. Changes nothing. Report every job with errors (e.g. no `post.yml`, both `title` and `update`, update target not found / not a gallery / has no `<div class="gallery">` / already has pending images, new post file already exists) — those are skipped. If no job is ok, report and stop.

**Steps 2–6 — Build (one folder at a time)**
`$PY $G build <folder>` for each ok job. It:
- Step 2 re-checks the job; Step 3 prepares images into `images/pending/<job>/<job>-NN.jpg|gif` (+ `manifest.json` linking job → post → source folder);
- Step 6 writes the new post (never overwriting) or inserts the photos at the top of the existing post and updates its `date`/`image:`; then validates.
All steps log themselves to `logs/YYYY-MM-DD-Conversion-log.txt` (url column = the inbox folder). A failed job doesn't stop the others.

Validation warnings that are expected and fine: an **updated old gallery** whose file name isn't `YYYY-MM-DD-YYYYMMDD-slug.md` or whose new date doesn't match the file-name date. Real errors → report them.

## Final report

Table `Folder | Mode | Post | Photos | Cover | Status | Error`, the log file path, and: nothing was committed or uploaded; review with `bundle exec jekyll serve` (`/latest/YYYYMMDD-<folder-slug>`), reorder or remove `<img>` lines in the post if needed, then run **`/finish-posts`**.
