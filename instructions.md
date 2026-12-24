# Internal Tech News Blog — Localization & Publishing Instructions

## Introduction

This repository powers an internal GitHub Pages tech news blog published in **Telugu (`te`)** and **Hindi (`hi`)**.

Your role as Claude Code is to act as the **batch orchestrator and translator**. You do **not** scrape HTML with curl/regex, manipulate images with inline scripts, or run `git commit` inside the URL loop. All deterministic operations live in `.claude/skills/publish-news/scripts/`:

| Script / File | Purpose |
| :--- | :--- |
| `urls.csv` | Input queue — one article URL per line (lines starting with `#` are ignored) |
| `.state/news-run.json` | Idempotent batch state ledger (gitignored) |
| `.claude/skills/publish-news/scripts/extract.py` | Extracts clean article text, title, publish date, and lead image URL |
| `.claude/skills/publish-news/scripts/process_image.py` | Downloads image, applies `assets/watermark.png`, uploads to image host |
| `.claude/skills/publish-news/templates/article.md.tmpl` | Canonical Markdown + YAML frontmatter template |
| `.claude/skills/publish-news/scripts/validate_and_commit.py` | Validates all generated Markdown files and performs a single Git commit |

---

## Pre-Flight Checks (Run Once Before Starting the Loop)

1. Confirm `urls.csv` exists and contains at least one non-empty, non-comment URL.
2. Confirm `assets/watermark.png` exists (if missing, warn the user in the final report—do not abort, `process_image.py` handles the missing watermark gracefully).
3. Load `.state/news-run.json`. If it does not exist, initialize it as `{}`.
4. Confirm you are using the Python virtual environment if present (prefer `.venv/bin/python3` over system `python3`).
5. **Do not push** to the remote repository (`--push`) unless the user explicitly asks you to push in the current prompt.

---

## Execution Workflow

Process URLs **sequentially, one URL at a time**. Never commit inside the loop.

### Step 1 — Filter Queue
- Read `urls.csv`, strip whitespace, and skip blank lines or lines starting with `#`.
- Check `.state/news-run.json`. Skip any URL whose `status` is `"committed"`.
- Retry URLs whose `status` is `"failed"` only if the user explicitly asks to retry failed items.

### Step 2 — Extract Article Content
For each pending URL, run:
```bash
python3 .claude/skills/publish-news/scripts/extract.py "<url>"
```
- Parse the JSON stdout.
- If the exit code is non-zero or `"ok": false`:
  - Update `.state/news-run.json` for this URL with `"status": "failed"`, `"error": "<error>"`.
  - Log the failure and **continue to the next URL**. Do not halt the batch.

### Step 3 — Generate Slug & Normalize Date
- Derive `slug` from the English `title`: lowercase ASCII, alphanumeric + hyphens only, max 60 characters, no leading/trailing hyphens (e.g., `apple-announces-new-m5-chips`).
- Normalize `date` to `YYYY-MM-DD`. If `extract.py` returned an empty or invalid date, use today's date in `YYYY-MM-DD` format.

### Step 4 — Watermark & Upload Lead Image
- If `image_url` is non-null and non-empty, run:
```bash
python3 .claude/skills/publish-news/scripts/process_image.py "<image_url>" "<slug>"
```
- If it succeeds (`"ok": true`), capture `"hosted_url"`.
- If it fails (e.g., 403 hotlink block, unsupported MIME, oversized file):
  - Set `image` to `""` in the frontmatter.
  - Record the image error in `.state/news-run.json` under `"image_error"`, and **continue processing the article** (do not drop the post solely because the image failed).

### Step 5 — Translate into Telugu (`te`) or rewrite in English (`en-uk`)

The `urls.csv` file will have two columns. First column is the URL. Second column is the language it has to get translated into. If the second column in `te`, translate it into Telugu. If the second column is `en`, rewrite the article into `en-uk` with simple English with more clarity. 

Translate directly from the extracted JSON into localized payloads: `te`.

**Translation Rules:**
- **Technical fidelity:** Keep product names, brand names, libraries, CLI commands, code symbols, and standard acronyms in **English** (e.g., `Kubernetes`, `PostgreSQL`, `iOS`, `Swift`, `API`, `LLM`, `GitHub Pages`).
- **Tone:** Crisp, Political
- **Formatting:** Structure the translated `body` as clean Markdown (short paragraphs, subheadings `##` where natural, bullet lists for enumerations). Do not include the article title as an `# H1` inside the body—the template renders it from frontmatter.
- **Tags:** Produce 3–5 concise, lowercase tags per locale (English technical tags are acceptable if clearer than literal translations).
- **YAML safety:** Escape double quotes (`\"`) inside `title` if any exist. Format `tags` as a YAML list indented by 2 spaces (`  - tag-name`).

### Step 6 — Populate Markdown Templates
1. Read `.claude/skills/publish-news/templates/article.md.tmpl` and follow that template to create article markdown file.
2. Article markdown file name should be in `YYYY-MM-DD-article-name.md` format and it should be crated in `_posts` directory.
3. Replace every placeholder (`{{POST_TITLE}}`, `{{LANG}}`, `{{POST_DESCRIPTION}}`, {{POST_PUBLISHED_DATE}}`, `{{POST_IMAGE_URL}}`, `{{POST_TAGS}}`, `{{POST_BODY}}`).
4. Verify no unreplaced `{{...}}` placeholders remain in either file.

### Step 7 — Record Progress
1. Record the progress in current directory `YYYY-MM-DD-Conversion-log.txt`
2. Write timestamp, URL, and step number, step title, state (pass or fail)

---

## Guardrails & Error Handling

- **Never** invent or hallucinate missing facts, benchmarks, or URLs during translation.
- **Never** delete existing articles in `_posts/` unless explicitly instructed.
- **Never** delete any files unless explicitly instructed.
- **Never** git commit unless I ask you to
- **Never** run `git push` unless explicitly instructed in the prompt.

