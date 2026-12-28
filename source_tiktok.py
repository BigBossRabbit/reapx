"""source_tiktok.py — the tiktok source for ReapX.

The parser is the tested hummingbird parser (same file shapes, same validation,
same clean errors); the dispatcher in ``export_import.py`` decides which source a
file belongs to and stamps every item with ``source: "tiktok"``.
"""

from __future__ import annotations

NAME = "tiktok"

import json
import re
from pathlib import Path

VIDEO_ID_RE = re.compile(r"/video/(\d+)")
SHORT_ID_RE = re.compile(r"/(?:v|vm)/([A-Za-z0-9]+)")
AUTHOR_RE = re.compile(r"tiktok\.com/@([A-Za-z0-9_.]+)")
URL_RE = re.compile(r"https?://\S*tiktok[^\s\"'<>]+", re.I)
HASHTAG_RE = re.compile(r"#([A-Za-z0-9_]+)")
KINDS = ("liked", "favorite")

# The export list keys -> the kind they represent (normalized: lowercase
# alphanumerics only).
_KIND_BY_KEY = {
    "favoritevideolist": "favorite",
    "favoritevideos": "favorite",
    "favoritelist": "favorite",
    "favouritevideolist": "favorite",
    "favouritevideos": "favorite",
    "likelist": "liked",
    "likes": "liked",
    "likedvideos": "liked",
    "likevideos": "liked",
}


class ImportValidationError(ValueError):
    """A saved-items input is not a usable TikTok saved-items payload."""


def _key_norm(key) -> str:
    return re.sub(r"[^a-z]", "", str(key).lower())


def _video_id_from_url(url: str) -> str:
    m = VIDEO_ID_RE.search(url or "")
    if m:
        return m.group(1)
    m = SHORT_ID_RE.search(url or "")
    return m.group(1) if m else ""


def _author_from_url(url: str) -> str:
    m = AUTHOR_RE.search(url or "")
    return m.group(1) if m else ""


def normalize_item(idx: int, item) -> dict:
    """Validate one saved video and return its normalized copy."""
    if not isinstance(item, dict):
        raise ImportValidationError(
            f"items[{idx}] must be an object, got {type(item).__name__}")
    raw_id = item.get("id")
    if isinstance(raw_id, int) and not isinstance(raw_id, bool):
        raw_id = str(raw_id)
    url = item.get("url") or item.get("link") or item.get("Link") or ""
    if not isinstance(url, str):
        raise ImportValidationError(f"items[{idx}].url must be a string")
    if raw_id is None or (isinstance(raw_id, str) and not raw_id.strip()):
        vid = _video_id_from_url(url)
        if not vid:
            raise ImportValidationError(
                f"items[{idx}] needs an id (the numeric video id) or a "
                f"tiktok.com/@user/video/<id> url")
        raw_id = vid
    if not isinstance(raw_id, str):
        raise ImportValidationError(f"items[{idx}].id must be a string")
    video_id = raw_id.strip()
    caption = item.get("caption")
    if caption is None:
        caption = item.get("text")
    if caption is None:
        caption = ""
    if not isinstance(caption, str):
        raise ImportValidationError(
            f"items[{idx}].caption must be a string, got "
            f"{type(caption).__name__}")
    author = item.get("author") or item.get("username") or ""
    if not isinstance(author, str):
        raise ImportValidationError(f"items[{idx}].author must be a string")
    author = author.strip() or _author_from_url(url)
    hashtags = item.get("hashtags") or []
    if not isinstance(hashtags, list) or any(not isinstance(h, str)
                                             for h in hashtags):
        raise ImportValidationError(
            f"items[{idx}].hashtags must be an array of strings")
    if not caption.strip() and not hashtags:
        # The export carries links and dates only — the id itself is enough
        # identity (the mapper builds a fallback description from it).
        caption = ""
    kind = item.get("kind") or "liked"
    if not isinstance(kind, str) or kind.strip() not in KINDS:
        raise ImportValidationError(
            f"items[{idx}].kind must be one of {', '.join(KINDS)}")
    saved_at = item.get("saved_at")
    if saved_at is None:
        saved_at = item.get("Date") or item.get("date")
    if saved_at is not None and not isinstance(saved_at, (str, int, float)):
        raise ImportValidationError(
            f"items[{idx}].saved_at must be a string or number")
    return {
        "id": video_id,
        "url": url or f"https://www.tiktok.com/video/{video_id}",
        "author": author,
        "caption": caption.strip(),
        "hashtags": sorted({h.strip().lstrip("#").lower() for h in hashtags
                            if h.strip()}),
        "saved_at": str(saved_at) if saved_at is not None else None,
        "kind": kind.strip(),
    }


# ── the TikTok "Download your data" JSON export adapter ─────────────────────

def _entry_from_export(idx: int, entry: dict, kind: str) -> dict:
    """One {Date, Link} record from FavoriteVideoList / LikeList."""
    link = entry.get("Link") or entry.get("link") or entry.get("url") or ""
    if not isinstance(link, str) or not link.strip():
        raise ImportValidationError(
            f"export entry[{idx}] has no Link")
    vid = _video_id_from_url(link)
    if not vid:
        raise ImportValidationError(
            f"export entry[{idx}] link is not a TikTok video link: {link}")
    return normalize_item(idx, {
        "id": vid,
        "url": link,
        "caption": entry.get("caption") or entry.get("Caption") or vid,
        "author": entry.get("author") or entry.get("username") or "",
        "saved_at": entry.get("Date") or entry.get("date"),
        "kind": kind,
    })


def _walk_export(node, out: list, depth: int = 0) -> None:
    """Walk the export tree collecting ONLY the saved and liked video
    sections (FavoriteVideoList / LikeList and their documented spellings).

    A full TikTok export carries many unrelated lists (comments, search and
    login history, shared links, ...) whose entries also hold links or ids.
    Only a known section key collects: an unknown list is walked for a
    nested known section at most, never parsed for items. A canonical
    ``saved_items`` wrapper (every entry an object with an ``id``) is the
    one non-export shape walked, so ``{"saved_items": [...]}`` still loads.
    """
    if depth > 10:
        return
    if isinstance(node, dict):
        for key, value in node.items():
            kind = _KIND_BY_KEY.get(_key_norm(key))
            if kind and isinstance(value, list):
                for entry in value:
                    if isinstance(entry, dict):
                        out.append(_entry_from_export(len(out), entry, kind))
                continue
            if kind and isinstance(value, dict):
                _walk_export(value, out, depth + 1)
                continue
            if (_key_norm(key) == "saveditems"
                    and isinstance(value, list)
                    and all(isinstance(e, dict) and "id" in e for e in value)):
                for entry in value:
                    out.append(normalize_item(len(out), entry))
                continue
            if isinstance(value, (dict, list)):
                _walk_export(value, out, depth + 1)
    elif isinstance(node, list):
        # an unknown list is only walked for a nested known section; its own
        # entries are never collected
        for entry in node:
            if isinstance(entry, (dict, list)):
                _walk_export(entry, out, depth + 1)


def _parse_json(data) -> list:
    if isinstance(data, list):
        if data and all(isinstance(e, dict) and "id" in e for e in data):
            return [normalize_item(idx, e) for idx, e in enumerate(data)]
        raise ImportValidationError(
            "expected a normalized saved_items array (every entry an object "
            "with an id) or a TikTok export object with saved / liked video "
            "sections")
    if isinstance(data, dict):
        out: list = []
        _walk_export(data, out)
        if not out:
            raise ImportValidationError(
                "no FavoriteVideoList or LikeList entries found in the JSON")
        return out
    raise ImportValidationError(
        f"expected a JSON array or object, got {type(data).__name__}")


def _parse_text(text: str) -> list:
    """TXT export lines (date + link) or one TikTok URL per line."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    items, seen = [], set()
    for line in lines:
        m = URL_RE.search(line)
        if not m:
            continue
        url = m.group(0)
        vid = _video_id_from_url(url)
        if not vid or vid in seen:
            continue
        seen.add(vid)
        date = line[:m.start()].strip(" \t,;|-") or None
        items.append(normalize_item(len(items), {
            "id": vid,
            "url": url,
            "caption": vid,
            "saved_at": date,
            "kind": "favorite" if "favorite" in text[:200].lower() else "liked",
        }))
    if not items:
        raise ImportValidationError("no TikTok video links found in the file")
    return items




# the well-known default filename in import_dir (scheduled runs)
DEFAULT_FILENAMES = ("user_data_tiktok.json",)

# ── the source interface ────────────────────────────────────────────────────

def load_items(items) -> list:
    """Inline items -> validated normalized items."""
    if not isinstance(items, list):
        raise ImportValidationError(
            f"expected a JSON array of saved items, got {type(items).__name__}")
    return [normalize_item(idx, it) for idx, it in enumerate(items)]


def parse_file(text: str, filename: str = "") -> list:
    """Parse one TikTok saved/liked file's text (user_data_tiktok JSON, the
    TXT export lines, or one-URL-per-line)."""
    suffix = Path(str(filename)).suffix.lower()
    if suffix == ".json":
        try:
            return _parse_json(json.loads(text))
        except json.JSONDecodeError as exc:
            raise ImportValidationError(
                f"import file is not valid JSON: {exc}") from exc
    try:
        return _parse_json(json.loads(text))
    except json.JSONDecodeError:
        return _parse_text(text)


def detect(text: str, filename: str = "") -> bool:
    """Does this file look like a TikTok saved/liked input?"""
    fn = str(filename).lower()
    if "user_data_tiktok" in fn or "like list" in fn:
        return True
    if URL_RE.search(text):
        return True
    stripped = text.lstrip()
    if stripped[:1] in "[{":
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            return False
        return _looks_like_data(data)
    return False


def _looks_like_data(data) -> bool:
    def _entry(e) -> bool:
        if not isinstance(e, dict):
            return False
        url = str(e.get("url") or e.get("link") or "").lower()
        return "tiktok" in url or "hashtags" in e

    if isinstance(data, list) and data and all(_entry(e) for e in data):
        return True
    found = {"hit": False}

    def walk(node, depth=0):
        if depth > 10 or found["hit"]:
            return
        if isinstance(node, dict):
            for key, value in node.items():
                if _KIND_BY_KEY.get(_key_norm(key)) and isinstance(
                        value, (list, dict)):
                    found["hit"] = True
                    return
                if isinstance(value, (dict, list)):
                    walk(value, depth + 1)
        elif isinstance(node, list):
            for entry in node:
                if isinstance(entry, (dict, list)):
                    walk(entry, depth + 1)

    walk(data)
    return found["hit"]


def detect_item(item: dict) -> bool:
    if not isinstance(item, dict):
        return False
    url = str(item.get("url") or item.get("link") or "").lower()
    if "tiktok" in url:
        return True
    return "hashtags" in item
