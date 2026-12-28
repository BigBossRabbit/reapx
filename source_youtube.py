"""source_youtube.py — the youtube source for ReapX.

The parser is the tested bowerbird parser (same file shapes, same validation,
same clean errors); the dispatcher in ``export_import.py`` decides which source a
file belongs to and stamps every item with ``source: "youtube"``.
"""

from __future__ import annotations

NAME = "youtube"

import csv
import json
import re
from pathlib import Path

VIDEO_ID_RE = re.compile(r"(?:v=|youtu\.be/|/shorts/|/embed/)([A-Za-z0-9_-]{6,40})")
URL_RE = re.compile(r"https?://\S*youtu[^\s\"'<>]+", re.I)
KINDS = ("liked", "watch-later", "playlist", "watched")


class ImportValidationError(ValueError):
    """A saved-items input is not a usable YouTube saved-items payload."""


def _require_str(item: dict, field: str, idx: int, required: bool = False) -> str:
    value = item.get(field)
    if value is None:
        if required:
            raise ImportValidationError(
                f"items[{idx}].{field} must be a non-empty string")
        return ""
    if not isinstance(value, str):
        raise ImportValidationError(
            f"items[{idx}].{field} must be a string, got {type(value).__name__}")
    if required and not value.strip():
        raise ImportValidationError(
            f"items[{idx}].{field} must be a non-empty string")
    return value


def normalize_item(idx: int, item) -> dict:
    """Validate one saved item and return its normalized copy."""
    if not isinstance(item, dict):
        raise ImportValidationError(
            f"items[{idx}] must be an object, got {type(item).__name__}")
    raw_id = item.get("id")
    if isinstance(raw_id, int) and not isinstance(raw_id, bool):
        raw_id = str(raw_id)
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise ImportValidationError(
            f"items[{idx}].id must be a non-empty string (the video id)")
    video_id = raw_id.strip()
    title = _require_str(item, "title", idx).strip()
    channel = _require_str(item, "channel", idx).strip()
    description = _require_str(item, "description", idx).strip()
    if not title and not description:
        raise ImportValidationError(
            f"items[{idx}] needs a title or a description so the skill has a name")
    tags = item.get("tags") or []
    if not isinstance(tags, list) or any(not isinstance(t, str) for t in tags):
        raise ImportValidationError(
            f"items[{idx}].tags must be an array of strings")
    url = _require_str(item, "url", idx).strip()
    kind = (item.get("kind") or "liked")
    if not isinstance(kind, str) or kind.strip() not in KINDS:
        raise ImportValidationError(
            f"items[{idx}].kind must be one of {', '.join(KINDS)}")
    return {
        "id": video_id,
        "title": title,
        "channel": channel,
        "description": description,
        "tags": [t.strip() for t in tags if t.strip()],
        "url": url or f"https://www.youtube.com/watch?v={video_id}",
        "published_at": str(item.get("published_at") or "") or None,
        "liked_at": str(item.get("liked_at") or item.get("added_at")
                        or item.get("created_at") or "") or None,
        "kind": kind.strip(),
    }


def _video_id_from_url(url: str) -> str:
    m = VIDEO_ID_RE.search(url or "")
    return m.group(1) if m else ""


# ── the Takeout playlist CSV adapter (Liked videos.csv) ──────────────────────

def _parse_csv(text: str, filename: str) -> list:
    kind = "liked" if "liked" in filename.lower() else "playlist"
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ImportValidationError("the CSV file is empty")
    try:
        dialect = csv.Sniffer().sniff(lines[0][:200], delimiters=",;\t")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    rows = list(csv.reader(lines, delimiter=delimiter))

    def _cell(row, *candidates):
        """Index of the first header cell containing any candidate."""
        for i, cell in enumerate(row):
            low = cell.strip().lower()
            for cand in candidates:
                if cand in low:
                    return i
        return None

    header = [c.strip().lower() for c in rows[0]]
    id_col = _cell(header, "video id", "video id", "videoid", "video")
    if id_col is None:
        # no header: accept a first column of plausible video ids
        if all(len(r) >= 1 and re.fullmatch(r"[A-Za-z0-9_-]{6,40}", r[0].strip())
               for r in rows):
            id_col, body = 0, rows
        else:
            raise ImportValidationError(
                "unrecognized CSV: no Video Id column in the header row")
    else:
        body = rows[1:]
    time_col = _cell(header, "time", "timestamp", "added", "date")

    items = []
    for idx, row in enumerate(body):
        if not row or id_col >= len(row):
            continue
        vid = row[id_col].strip()
        if not vid:
            continue
        entry = {"id": vid, "title": vid, "kind": kind}
        if time_col is not None and time_col < len(row) and row[time_col].strip():
            entry["liked_at"] = row[time_col].strip()
        items.append(normalize_item(idx, entry))
    if not items:
        raise ImportValidationError("no video ids found in the CSV")
    return items


# ── the YouTube Activity JSON adapter (Takeout takeout-YYYYMMDD/…) ────────────

def _is_activity_entry(entry: dict) -> bool:
    return ("titleUrl" in entry or "subtitles" in entry) and "id" not in entry


def _from_activity(entry: dict, idx: int) -> dict:
    title_url = entry.get("titleUrl") or entry.get("url") or ""
    vid = _video_id_from_url(str(title_url))
    if not vid:
        raise ImportValidationError(
            f"activity entry[{idx}] has no YouTube video URL (titleUrl)")
    subs = entry.get("subtitles")
    channel = ""
    if isinstance(subs, list) and subs and isinstance(subs[0], dict):
        channel = str(subs[0].get("name") or "")
    return normalize_item(idx, {
        "id": vid,
        "title": str(entry.get("title") or vid),
        "channel": channel,
        "url": str(title_url),
        "liked_at": entry.get("time"),
        # a watch-history / Activity entry is something the user WATCHED,
        # not something they liked: keep the two kinds apart
        "kind": "watched",
    })


def _parse_json(data) -> list:
    if isinstance(data, dict):
        for key in ("items", "likes", "liked_videos", "videos", "saved_items"):
            value = data.get(key)
            if isinstance(value, list):
                return _from_entries(value)
        if _is_activity_entry(data):
            return [_from_activity(data, 0)]
        raise ImportValidationError(
            "JSON object has no items/likes/liked_videos/videos array")
    if isinstance(data, list):
        return _from_entries(data)
    raise ImportValidationError(
        f"expected a JSON array of saved items, got {type(data).__name__}")


def _from_entries(entries: list) -> list:
    items = []
    for idx, entry in enumerate(entries):
        if isinstance(entry, dict) and _is_activity_entry(entry):
            items.append(_from_activity(entry, idx))
        else:
            items.append(normalize_item(idx, entry))
    return items


def _parse_text_urls(text: str) -> list:
    urls = URL_RE.findall(text)
    items = []
    seen = set()
    for url in urls:
        vid = _video_id_from_url(url)
        if not vid or vid in seen:
            continue
        seen.add(vid)
        items.append(normalize_item(len(items), {
            "id": vid, "title": vid, "url": url, "kind": "liked"}))
    if not items:
        raise ImportValidationError("no YouTube video URLs found in the file")
    return items




# the well-known default filenames in import_dir (scheduled runs)
DEFAULT_FILENAMES = ("Liked videos.csv", "watch-history.json", "watch-history.csv")

# ── the source interface ────────────────────────────────────────────────────

def load_items(items) -> list:
    """Inline items -> validated normalized items."""
    if not isinstance(items, list):
        raise ImportValidationError(
            f"expected a JSON array of saved items, got {type(items).__name__}")
    return [normalize_item(idx, it) for idx, it in enumerate(items)]


def parse_file(text: str, filename: str = "") -> list:
    """Parse one YouTube export file's text (CSV, Activity JSON, saved_items
    JSON, or one-URL-per-line)."""
    suffix = Path(str(filename)).suffix.lower()
    if suffix == ".csv":
        return _parse_csv(text, filename)
    if suffix == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ImportValidationError(
                f"import file is not valid JSON: {exc}") from exc
        return _parse_json(data)
    try:
        return _parse_json(json.loads(text))
    except json.JSONDecodeError:
        return _parse_text_urls(text)


def detect(text: str, filename: str = "") -> bool:
    """Does this file look like a YouTube saved/liked input?"""
    fn = str(filename).lower()
    head = text[:400].lower()
    if "liked videos" in fn or "watch history" in fn or "watch-history" in fn:
        return True
    if fn.endswith(".csv") and "video id" in head:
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
    def _entry(d) -> bool:
        return isinstance(d, dict) and any(
            k in d for k in ("title", "channel", "titleUrl", "subtitles",
                             "videoId"))
    if isinstance(data, list):
        items = data
        if items and isinstance(items[0], dict) and "activity" in items[0]:
            return False
        return bool(items) and all(_entry(d) for d in items)
    if isinstance(data, dict):
        if any(k in data for k in ("saved_saved_media", "FavoriteVideoList",
                                   "LikeList", "string_map_data")):
            return False
        for v in data.values():
            if isinstance(v, list) and v and all(_entry(d) for d in v):
                return True
            if isinstance(v, dict) and any(k in v for k in ("titleUrl",
                                                            "subtitles")):
                return True
    return False


def detect_item(item: dict) -> bool:
    if not isinstance(item, dict):
        return False
    if "hashtags" in item or "caption" in item and "title" not in item:
        return False
    if "title" in item or "channel" in item or "tags" in item:
        return True
    url = str(item.get("url") or item.get("link") or "")
    return "youtu" in url.lower()
