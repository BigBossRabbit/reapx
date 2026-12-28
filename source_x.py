"""source_x.py — the X (Twitter) bookmarks source for ReapX.

The documented ``reapx_bookmarks`` shape (the standalone fetcher's output, an
export the user points at, or an inline array the agent collected through
Hermes's own browser tool):

    [{"id": "1234567890", "author": "someone", "text": "tweet text",
      "created_at": "2026-11-01T09:00:00Z", "urls": ["https://..."]}]
"""
from __future__ import annotations

import json
from pathlib import Path

NAME = "x"
DEFAULT_FILENAMES = ("x_bookmarks.json",)

URL_RE_HINT = ("x.com/", "twitter.com/")


class ImportValidationError(ValueError):
    """An X bookmarks file/array is not a valid reapx_bookmarks payload."""


def normalize_item(idx: int, item) -> dict:
    """Validate one bookmark and return its normalized copy."""
    if not isinstance(item, dict):
        raise ImportValidationError(
            f"items[{idx}] must be an object, got {type(item).__name__}")
    raw_id = item.get("id")
    if isinstance(raw_id, int) and not isinstance(raw_id, bool):
        raw_id = str(raw_id)
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise ImportValidationError(
            f"items[{idx}].id must be a non-empty string "
            f"(the tweet/bookmark id)")
    author = item.get("author", "")
    if not isinstance(author, str):
        raise ImportValidationError(f"items[{idx}].author must be a string")
    text = item.get("text")
    if text is None:
        text = item.get("caption")
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise ImportValidationError(
            f"items[{idx}].text must be a string, got {type(text).__name__}")
    created = item.get("created_at")
    if created is not None and not isinstance(created, str):
        raise ImportValidationError(
            f"items[{idx}].created_at must be an ISO string or absent")
    urls = item.get("urls") or []
    if not isinstance(urls, list) or any(not isinstance(u, str) for u in urls):
        raise ImportValidationError(
            f"items[{idx}].urls must be an array of strings")
    if not text.strip() and not urls:
        raise ImportValidationError(
            f"items[{idx}] needs text or urls so the skill has a name")
    return {
        "id": raw_id.strip(),
        "author": author.strip(),
        "text": text,
        "created_at": created,
        "urls": [u.strip() for u in urls if u.strip()],
        "url": (f"https://x.com/{author.strip()}/status/{raw_id.strip()}"
                if author.strip() else ""),
    }


def usable(item) -> bool:
    """False for an image-only / media-only post: no text and no links, so
    it can carry no skill identity. Those are SKIPPED, never a batch failure."""
    if not isinstance(item, dict):
        return False
    text = item.get("text")
    if text is None:
        text = item.get("caption")
    urls = item.get("urls") or []
    has_text = isinstance(text, str) and bool(text.strip())
    has_urls = isinstance(urls, list) and any(
        isinstance(u, str) and u.strip() for u in urls)
    return has_text or has_urls


def load_items(items) -> list:
    """Inline items -> validated normalized items (image-only posts skipped)."""
    if not isinstance(items, list):
        raise ImportValidationError(
            f"expected a JSON array of saved items, got {type(items).__name__}")
    out, skipped = [], 0
    for idx, it in enumerate(items):
        if isinstance(it, dict) and not usable(it):
            skipped += 1
            continue
        out.append(normalize_item(idx, it))
    if not out and skipped:
        raise ImportValidationError(
            f"no X bookmarks with text or links ({skipped} image-only "
            f"post(s) skipped)")
    return out


def parse_file(text: str, filename: str = "") -> list:
    """Parse one X bookmarks JSON file (an array of bookmarks)."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ImportValidationError(
            f"import file is not valid JSON: {exc}") from exc
    if isinstance(data, dict):
        for key in ("bookmarks", "items", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    return load_items(data)


def detect(text: str, filename: str = "") -> bool:
    """Does this file look like an X bookmarks array?"""
    fn = str(filename).lower()
    if "bookmark" in fn or "tweet" in fn or "x_bookmarks" in fn:
        return True
    stripped = text.lstrip()
    if stripped[:1] not in "[{":
        return False
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return False
    if isinstance(data, dict):
        for key in ("bookmarks", "items", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list) or not data:
        return False
    return all(_is_bookmark_entry(e) for e in data)


def _is_bookmark_entry(e) -> bool:
    """An X bookmark shape — including an image-only post, which may lack
    the text/urls keys entirely (only id/author)."""
    if not isinstance(e, dict) or "id" not in e:
        return False
    if any(k in e for k in ("title", "caption", "hashtags")):
        return False
    return "text" in e or "urls" in e or "author" in e


def detect_item(item: dict) -> bool:
    if not isinstance(item, dict):
        return False
    url = str(item.get("url") or "").lower()
    if any(h in url for h in URL_RE_HINT):
        return True
    return _is_bookmark_entry(item)
