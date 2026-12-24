---
name: publish-news
description: Process inbox/urls.csv (url,lang), extract each article, watermark its lead image locally for review (upload + commit happen later in /finish-posts), translate into Telugu (te) or rewrite in UK English (en), and write Jekyll posts to _posts/. Logs to logs/. Never commits or pushes.
---

# publish-news

Run everything from the repository root with the venv interpreter:
`PY=.venv/bin/python3` (fall back to `python3` only if `.venv` is missing; if so, tell the user to run `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`).

Scripts live in `.claude/skills/publish-news/scripts/`:

| Script | Purpose |
| :--- | :--- |
| `pipeline.py pending` | Reads `inbox/urls.csv`, returns pending / skipped / invalid URLs as JSON |
| `extract.py "<url>"` | Article `title`, `date`, `text`, `image_url` as JSON |
| `pipeline.py meta --title ... --date ... [--slug ...]` | Slug, filename, front-matter date, `exists` flag |
| `process_image.py "<image_url>" "<slug>"` | Watermark (`images/ac-logo-watermark.png`) and save to `images/pending/<slug>.jpg` → `image_url` |
| `upload_images.py [--check \| --dry-run] [posts...]` | Used by `/finish-posts` only — never from this skill |
| `pipeline.py log --url ... --step N --title ... --state pass\|fail [--note ...]` | Appends to `logs/YYYY-MM-DD-Conversion-log.txt` |
| `pipeline.py validate <files...>` | Checks generated posts |
| `pipeline.py cleanup <posts...>` | Used by `/finish-posts` Step 13 only — deletes uploaded local images after commit |

Do not scrape HTML with curl/regex or manipulate images inline — use the scripts.

## Hard rules

- **Never** `git commit` or `git push`. The user validates and commits.
- **Never** delete or overwrite any file without the user's explicit OK. If `meta` returns `"exists": true`, log Step 6 as fail (`file already exists`) and move on.
- **Never** invent facts, figures, quotes or URLs. Translate/rewrite only what the extracted text says.
- Do not add a source/credit line to the post.
- **Never** upload images to Cloudinary from this skill. Upload happens only in `/finish-posts`.

## Pre-flight (once)

1. `$PY .claude/skills/publish-news/scripts/pipeline.py pending`. If `ok` is false or `pending` is empty, report and stop. Report any `invalid` lines.
2. Note whether `images/ac-logo-watermark.png` exists (warn in the final report if missing; images are still saved, unwatermarked).

## Per-URL loop (sequential, one URL at a time)

After every step, call `pipeline.py log` with that step's number, title and `pass`/`fail` (put the error in `--note`). On a fail, stop that URL and continue with the next one — never halt the batch. Exception: an image failure (Step 4) does not stop the URL.

**Step 2 — Extract Article Content**
`$PY .../extract.py "<url>"`. Fail if exit code ≠ 0 or `"ok": false`.

**Step 3 — Generate Slug & Normalize Date**
`$PY .../pipeline.py meta --title "<extracted title>" --date "<extracted date>"`.
If it returns `needs_slug: true` (non-English title), write a short English kebab-case slug that reflects the article's meaning — the source URL's slug is a good basis (e.g. `.../amaravati-construction-progress-43-240034.html` → `amaravati-construction-progress`) — and re-run with `--slug "<slug>"`. Keep `slug`, `path`, `front_matter_date`. If `exists` is true, log Step 6 fail later and skip writing.

**Step 4 — Watermark Lead Image (local)**
If `image_url` is non-empty: `$PY .../process_image.py "<image_url>" "<slug>"` — always pass the exact `slug` returned by `meta` in Step 3 (never retype it), or the image file name won't match the post. On success use the returned `image_url` (`/images/pending/<slug>.jpg`); on failure set image to `''`, log Step 4 fail with the error, and **continue**. If there is no `image_url`, log Step 4 pass with note `no image`.

**Step 5 — Translate (`te`) or Rewrite (`en`)**
- `te`: translate into Telugu.
- `en`: rewrite in simple, clear UK English (en-GB spelling).
- Keep product names, brand names, libraries, CLI commands, code symbols and acronyms in English (`iOS`, `API`, `LLM`, `GitHub` …). Party acronyms (`DMK`, `AIADMK`, `TVK`, `YSRCP` …) and legal/programme terms (`Advance Parole`) stay in English.
- `te`: write people's names in Telugu script (ఉదయనిధి స్టాలిన్, పవన్ కళ్యాణ్).
- `te`: write film titles in Telugu script too, including acronym titles (ఓజీ, ఓజీ 2, 'వకీల్ సాబ్', 'బ్లడీ రోమియో').
- Drop site boilerplate that leaks into extracted text: bylines (`By: … Desk | date`, `Published on: …`), trailing `Tags …` lines or bracketed keyword lists, inline image markdown, share prompts, and cross-links such as `ఇది కూడా చదవండి: …` / `మీకు నచ్చవచ్చు: …` / `Also read: …`.
- **Source already in the target language** (e.g. a Telugu article with `te`): don't copy it verbatim — rewrite it cleanly in the house style (structure, `##` subheadings, bullets), fix the source's typos (e.g. అప్రతిమాతంగా → అప్రతిహతంగా), keep every fact, add none. Log Step 5 with note `source already Telugu: cleaned rewrite`.
- **Legal / crime / allegation stories:** keep the source's hedging exactly — "alleged", "reportedly", "accused", "police said" (ఆరోపణ, సమాచారం, నిందితుడు/నిందితురాలు). Never state an allegation as fact; keep both sides' arguments when the source gives them.
- Tone: crisp, political.
- Produce: `title`, `description` (one or two sentences, **single line**, no `\n`), `body`, 3–5 `tags`.
- Body: clean Markdown, short paragraphs, `##` subheadings where natural, bullet lists for enumerations. **No `# H1`** and no title in the body. No `<meta>`/og tags.
- Tags: lowercase, concise; English technical tags are fine.
- YAML safety: escape `"` as `\"` in `title` and `description`.

**Step 6 — Populate Markdown Template**
Read `.claude/skills/publish-news/templates/article.md.tmpl` and replace:

| Placeholder | Value |
| :--- | :--- |
| `{{POST_TITLE}}` | translated/rewritten title |
| `{{POST_DESCRIPTION}}` | one-line description |
| `{{POST_PUBLISHED_DATE}}` | `front_matter_date` from Step 3 — the source's own timestamp (e.g. `2026-12-23 12:18:36 +0000`) |
| `{{POST_IMAGE_URL}}` | `image_url` from Step 4 (`/images/pending/<slug>.jpg`) or empty |
| `{{POST_TAGS}}` | comma-separated, e.g. `politics, andhra-pradesh, janasena` → `tags: [politics, andhra-pradesh, janasena]` |
| `{{POST_BODY}}` | Markdown body |

Write to `path` from Step 3 (`_posts/YYYY-MM-DD-YYYYMMDD-<slug>.md`) with the Write tool. Then run `$PY .../pipeline.py validate <path>`; log Step 6 `pass` only if validation passes, otherwise `fail` with the errors. (A Step 6 PASS is what marks a URL as done for future runs.)

## Watermark spec (implemented in `process_image.py` → `watermark()`)

Agreed with the user on 2026-12-22. Do not change without asking.

- Logo: `images/ac-logo-watermark.png`.
- **Position: left side, vertically centred** — left gap = 8% of image width, top = `(image height − logo height) / 2`. (Previously bottom-right; that is no longer used.)
- **Size: 30% of image width** (min 80 px), aspect ratio kept.
- Opacity: 75%. Output: JPEG, quality 88.
- If the spec changes, re-generate the affected `images/pending/<slug>.jpg` files by re-running `process_image.py` with the original image URL and the same slug (the post does not need editing), then log Step 4 again with a note.

## Dates (keep the actual source date — user decision 2026-12-23)

- `extract.py` returns the page's publish timestamp with timezone (from `article:published_time` / `datePublished` via htmldate). trafilatura's own date is only a fallback — it proved wrong (returned `2026-12-01` for articles published 2026-12-23).
- `meta` keeps that timestamp **exactly as published — no timezone conversion** (not to IST, not to local). `2026-12-23T12:18:36+0000` → `date: 2026-12-23 12:18:36 +0000`, file `2026-12-23-20261223-<slug>.md`. A timestamp without an offset (a byline) is taken as IST (Telugu sites publish in IST). A bare date gets the current local time; nothing usable → now.
- **Sanity-check the extracted timestamp** against the visible byline in the text. If they disagree, the byline wins — e.g. teluguone.com's meta tags carry the page *render* time, not the publish time. Pass the byline to `meta` as `--date "YYYY-MM-DDTHH:MM:00"` (⇒ IST) and note it in the Step 2 log.
- Do not change `_config.yml` timezone. Do not re-date or rename posts that the user has already reviewed unless asked.
- Jekyll compares instants, so a real past publish time is never treated as "future".

## Image upload, URL swap and commit → `/finish-posts`

This skill stops after Step 6. The user then reviews the posts locally (translation, tags, description, dates) and edits them as needed. When they're happy they run **`/finish-posts`** (`.claude/skills/finish-posts/SKILL.md`), which does Steps 7–12: list pending posts → upload images to Cloudinary `news/` → replace the local `image:` path with the Cloudinary URL → validate → show commit and wait for "yes" → commit (never push) → delete the uploaded local images (Step 13). Do not do any of that from this skill.

## Project decisions (user-confirmed 2026-12-22 / 2026-12-23)

- Input: `inbox/urls.csv` (the `inbox/` folder is gitignored and excluded from the Jekyll build; it also holds `galleries/` for /publish-gallery), `url,lang`, no header. Only `te` (Telugu) and `en` (UK English rewrite) are supported — no Hindi.
- Output: `_posts/YYYY-MM-DD-YYYYMMDD-<slug>.md` (house naming since March 2024, user decision 2026-12-23; `meta` builds it); posts render at `/latest/YYYYMMDD-<slug>`. The image/Cloudinary name stays `<slug>` (no date). Posts already live with older names (e.g. the 2026-12-22/23 news posts) are never renamed — it would break their URLs.
- No `.state/` ledger: progress lives in `logs/YYYY-MM-DD-Conversion-log.txt` (format: `timestamp | url | Step N | title | PASS/FAIL | note`). A Step 6 PASS marks a URL done.
- Template has no `{{LANG}}`; tags are inline `[a, b]`; description is 1–2 sentences on a single line; no source/credit line; no `<meta>` og tags in the body (layout handles them).
- Images: watermarked locally into `images/pending/` (gitignored) for review; uploaded to Cloudinary only by `/finish-posts` — directly into the `news` folder (no sub-folders), public_id = slug, cloud `acentral`; credentials in gitignored `.env` (see `.env.example`).
- Posts must end up referencing the Cloudinary URL, never the local path; `/finish-posts` Step 9 swaps it.
- Commits happen only in `/finish-posts`, only for the uploaded posts, message `News: <N> posts (<date>)` with titles listed, and only after the user says yes. Never push.
- Deleting or overwriting files needs the user's explicit OK, even files Claude created earlier in the session. Standing exception: `/finish-posts` Step 13 deletes `images/pending/<slug>.jpg` after the post is uploaded and committed.
- Tags: generate 3–5, but `validate` only *warns* on other counts — the user may change tags during review and their edits win.

## Final report

Print a Markdown table: `URL | Lang | File | Image | Status | Error`, followed by the log file path and any warnings (missing watermark, invalid `inbox/urls.csv` lines). Remind the user that nothing was committed, images are still local (`images/pending/`, gitignored), and that after reviewing the posts they should run `/finish-posts` — posts must not be committed before that.
