---
name: finish-news
description: Second half of the news workflow, run after the user has reviewed posts made by /publish-news. Uploads the watermarked images in images/pending/ to Cloudinary (news folder), replaces each post's local image path with the Cloudinary URL, validates, shows the commit and waits for the user's yes before committing, then deletes the uploaded local images. Never pushes.
---

# finish-news

Run only when the user invokes `/finish-news` (or explicitly asks to finish/upload/commit the news posts). It assumes the user has already reviewed the posts written by `/publish-news` — translation, tags, description, dates — and edited them as needed. Never re-translate or rewrite post content here.

Run from the repository root. `PY=.venv/bin/python3`. Scripts are shared with publish-news: `S=.claude/skills/publish-news/scripts`.

## Hard rules

- **Never push.** The user pushes.
- **Never commit without the user's explicit "yes"** after seeing the file list and message (Step 12).
- Commit **only** the `_posts/*.md` files whose images were uploaded in this run (plus any the user explicitly adds in Step 7). Never `git add -A` / `git add .`; never stage tooling, `images/pending/`, `logs/`, `.env`, `urls.csv`.
- Never print or echo `.env` values. The **only** files this skill may delete are the local `images/pending/<slug>.jpg` copies in Step 13, via `pipeline.py cleanup` (user's standing permission, 2026-12-23). Never delete anything else.
- Only the `image:` line of a post may change; never alter other content the user reviewed.

## Steps

Log every step with `$PY $S/pipeline.py log --url <post path> --step N --title "<title>" --state pass|fail [--note ...]` (Steps 8 and 9 are logged by `upload_images.py` itself).

**Step 7 — List pending posts**
0. `$PY $S/upload_images.py --check` — read-only Cloudinary ping (uploads nothing, prints no secrets). If it fails, stop and report (see *Errors* under Step 8) before doing anything else.
1. `$PY $S/upload_images.py --dry-run` → posts whose `image:` is `/images/pending/<slug>.jpg`, and whether the local file exists.
2. Also check `git status --porcelain _posts/` for new/modified posts that are **not** in the dry-run list (e.g. already uploaded in an interrupted earlier run, or posts with `image: ''`). Do not include them automatically; list them separately and ask whether to include them in the commit.
3. If nothing is pending and nothing else is found, report and stop.
4. Run `$PY $S/pipeline.py validate <each listed post>` **before** uploading. If any fails (the user's edits may have broken front matter), show the errors and stop — don't upload images for broken posts unless the user says to skip them. `warnings` (e.g. tag count outside 3–5) do **not** block — the user's reviewed edits win; just mention them.
5. Show the list and proceed (the user invoking /finish-news is the go-ahead for upload; only the commit needs a second yes).

**Step 8 — Upload Image to Cloudinary** and **Step 9 — Replace Image Path with Cloudinary URL**
`$PY $S/upload_images.py <post paths from Step 7>`
- Step 8 uploads `images/pending/<slug>.jpg` directly into the `news` folder (`CLOUDINARY_FOLDER`, no sub-folders), public_id `<slug>`; re-uploading the same slug overwrites.
- Step 9 rewrites that post's `image:` line to the returned `https://res.cloudinary.com/acentral/...` URL.
- Per-post results: `ok`, `hosted_url`, or `failed_step` + `error`. A failed post stays untouched (still points at the local image) and is **excluded** from the commit.
- Errors: `cloudinary_not_configured` → ask the user to fill `.env` (see `.env.example`). `api_secret mismatch` / 401 → the key/secret in `.env` are wrong; ask the user to re-copy them from Cloudinary console → Settings → API Keys (a Cloudinary API secret is ~27 characters; a 36-character value is usually the wrong field). `.env` values must be plain `KEY=value` — no inline `# comments`, no spaces. To diagnose without exposing secrets, report only each value's length and whether it contains spaces/quotes/`#`. Don't retry blindly.

**Step 10 — Validate**
`$PY $S/pipeline.py validate <uploaded posts>`. Also confirm each `image:` now starts with `'https://res.cloudinary.com/`. Optionally `bundle exec jekyll build` and confirm `_site/latest/<slug>.html` exists for each. Any failure → exclude that post from the commit and report.

**Step 11 — Prepare commit**
- Files: the posts that passed Steps 8–10 (+ any extras the user approved in Step 7).
- Message:
  ```
  News: <N> posts (<YYYY-MM-DD today>)

  - <post title 1>
  - <post title 2>
  ...
  ```
  (titles exactly as in each post's front matter), followed by any commit attribution trailer required by the session.
- Show the user: the file list, the full message, and any posts excluded with reasons. **Stop and wait for "yes".**

**Step 12 — Commit (only after "yes")**
`git add -- <file1> <file2> ...` then `git commit -F <message file in scratchpad>`. Then `git show --stat HEAD` to confirm. Log Step 12 pass/fail for each post. Do **not** push.
- The shell is **zsh**: an unquoted `$FILES` string is *not* split into separate paths. Use an array (`files=(a.md b.md)` → `git add -- "${files[@]}"`) or write each path out.
- Chain with `&&` and log Step 12 PASS **only after** `git commit` succeeded (use the new `git rev-parse --short HEAD` in the note). Check `git diff --cached --name-only` shows exactly the intended files before committing.

**Step 13 — Clean Up Local Image (only after Step 12 succeeded)**
`$PY $S/pipeline.py cleanup "${files[@]}"` with exactly the posts committed in Step 12. For each post it deletes `images/pending/<slug>.jpg` only if the post's `image:` is the Cloudinary URL for that slug, the post is committed with no uncommitted changes, and no post still references the local file; otherwise it keeps the file and reports why. It logs Step 13 itself. If the commit was declined or failed, skip this step — the local images stay for a retry. (`images/pending/` is gitignored either way.)

## Final report

Table `Post | Image (Cloudinary URL) | Upload | URL swap | Validate | Committed | Local image cleaned`, the commit hash, the log file path, and a reminder that pushing is up to the user.
