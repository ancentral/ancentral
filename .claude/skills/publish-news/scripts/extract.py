#!/usr/bin/env python3
"""Usage: python extract.py <url>

Prints one JSON line: {"url", "ok", "title", "date", "text", "image_url"}
or {"url", "ok": false, "error"}. Exit code 0 on success, 1 on failure.
"""
import datetime as dt
import json
import sys

import trafilatura
from trafilatura.settings import use_config


def published_timestamp(html: str) -> str:
    """Original publish time with timezone (e.g. 2026-12-23T09:45:20+0530).

    trafilatura's own date can be wrong (it discards dates later than the local
    'today', which happens for IST articles read from US time zones), so use
    htmldate on the page metadata (article:published_time / datePublished).
    """
    try:
        from htmldate import find_date
        return find_date(
            html,
            original_date=True,
            outputformat="%Y-%m-%dT%H:%M:%S%z",
            max_date=(dt.date.today() + dt.timedelta(days=2)).isoformat(),
        ) or ""
    except Exception:
        return ""


def extract(url: str) -> dict:
    cfg = use_config()
    cfg.set("DEFAULT", "EXTRACTION_TIMEOUT", "15")

    downloaded = trafilatura.fetch_url(url, config=cfg)
    if not downloaded:
        return {"url": url, "ok": False, "error": "fetch_failed"}

    raw_json = trafilatura.extract(
        downloaded,
        output_format="json",
        include_images=True,
        include_links=False,
        with_metadata=True,
        config=cfg,
    )
    if not raw_json:
        return {"url": url, "ok": False, "error": "extraction_empty"}

    data = json.loads(raw_json)
    return {
        "url": url,
        "ok": True,
        "title": data.get("title") or "",
        "date": published_timestamp(downloaded) or data.get("date") or "",
        "text": data.get("text") or "",
        "image_url": data.get("image") or None,
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(json.dumps({"ok": False, "error": "usage: extract.py <url>"}))
        sys.exit(2)
    try:
        result = extract(sys.argv[1])
    except Exception as exc:
        result = {"url": sys.argv[1], "ok": False, "error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result["ok"] else 1)
