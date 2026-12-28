#!/usr/bin/env python3
"""map_items_to_repos.py — map normalized saved items of ANY ReapX source
into the shared pipeline's ``mapped_items.json`` schema, so the categorize /
assess / generate / ledger stages run unchanged.

Each source has its own mapper (the same rules its platform plugin used);
the shared tail qualifies the identity by source:

    id        = "<source>:<local id>"
    _saved_id = "<source>:<local id>"      (ledger + review identity)

so the same raw id on two sources is two separate items — one ledger row and
one skill per (source, id) pair.

Reads <data-dir>/saved_items.json, writes <data-dir>/mapped_items.json
(default data dir: the repo's data/; see the paths module — the plugin layer
maps into its plugin-data dir).
"""
import argparse
import json
import re
import sys
from pathlib import Path

# The data-dir seam. Flat sibling import, standalone-style.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from reapx_paths import resolve_data_dir, add_data_dir_arg

HASHTAG_RE = re.compile(r"#([A-Za-z0-9_]+)")
MENTION_RE = re.compile(r"@([A-Za-z0-9_]+)")
GITHUB_REPO_RE = re.compile(r"github\.com/([^/]+)/([^/?#]+)", re.I)
SOURCES = ("x", "youtube", "instagram", "tiktok")


def slugify(text, fallback="item"):
    """Turn arbitrary text into a safe slug."""
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text or "").strip("-").lower()
    return s[:80] or fallback


# ── per-source mappers (bare local ids; map_item qualifies them) ────────────

def _map_youtube(it):
    vid = str(it.get("id") or "")
    title = re.sub(r"\s+", " ", (it.get("title") or "")).strip()
    channel = (it.get("channel") or "").strip()
    desc = re.sub(r"\s+", " ", (it.get("description") or "")).strip()
    haystack = f"{title} {desc}"

    name = slugify(title, f"youtube-{vid}")
    body = title or desc or f"YouTube video {vid}"
    description = body
    if desc and desc != title:
        description = f"{body} — {desc}" if body else desc
    description = description[:1000]

    topics = [str(t).strip().lower()[:40]
              for t in (it.get("tags") or []) if str(t).strip()]
    topics += sorted({h.lower() for h in HASHTAG_RE.findall(haystack)})
    topics = list(dict.fromkeys(topics))[:12]

    url = it.get("url") or f"https://www.youtube.com/watch?v={vid}"
    return {
        "id": vid,
        "name": name,
        "description": description,
        "language": None,
        "topics": topics,
        "html_url": url,
        "owner": {"login": channel or "unknown"},
        "stargazers_count": 0,
        "_saved_id": vid,
        "_saved_at": it.get("liked_at") or it.get("published_at"),
        "_kind": it.get("kind") or "liked",
    }


def _map_instagram(it):
    sid = str(it.get("id") or "")
    caption = re.sub(r"\s+", " ", (it.get("caption") or it.get("text")
                                   or "")).strip()
    author = (it.get("author") or "").strip()

    name = slugify(caption, f"instagram-{sid}")
    description = caption[:1000] or (
        "An Instagram post saved by the user"
        + (f" (@{author})" if author else "")
        + f" — {sid}")

    topics = sorted({h.lower() for h in HASHTAG_RE.findall(caption)})[:12]

    url = it.get("url") or f"https://www.instagram.com/p/{sid}/"
    return {
        "id": sid,
        "name": name,
        "description": description,
        "language": None,
        "topics": topics,
        "html_url": url,
        "owner": {"login": author or "unknown"},
        "stargazers_count": 0,
        "_saved_id": sid,
        "_saved_at": it.get("saved_at"),
        "_kind": it.get("kind") or "saved",
    }


def _map_tiktok(it):
    vid = str(it.get("id") or "")
    caption = re.sub(r"\s+", " ", (it.get("caption") or it.get("text")
                                   or "")).strip()
    author = (it.get("author") or "").strip()

    name = slugify(caption, f"tiktok-{vid}")
    description = caption[:1000] or (
        "A TikTok video saved by the user"
        + (f" (@{author})" if author else "")
        + f" — {vid}")

    topics = [str(h).strip().lstrip("#").lower()[:40]
              for h in (it.get("hashtags") or []) if str(h).strip()]
    topics += sorted({h.lower() for h in HASHTAG_RE.findall(caption)})
    topics = list(dict.fromkeys(topics))[:12]

    url = it.get("url") or f"https://www.tiktok.com/video/{vid}"
    return {
        "id": vid,
        "name": name,
        "description": description,
        "language": None,
        "topics": topics,
        "html_url": url,
        "owner": {"login": author or "unknown"},
        "stargazers_count": 0,
        "_saved_id": vid,
        "_saved_at": it.get("saved_at"),
        "_kind": it.get("kind") or "liked",
    }


def _map_x(it):
    tid = str(it.get("id") or "")
    text = it.get("text") or ""
    author = (it.get("author") or "").strip()
    urls = it.get("urls") or []

    name = None
    for u in urls:
        m = GITHUB_REPO_RE.search(u or "")
        if m:
            name = m.group(2).rstrip("/")
            break
    if not name:
        name = slugify(text[:80], f"x-{tid}")

    description = re.sub(r"\s+", " ", text).strip()[:1000] or (
        "An X post bookmarked by the user"
        + (f" (@{author})" if author else "")
        + f" — {tid}")

    topics = sorted({h.lower() for h in HASHTAG_RE.findall(text)})
    topics += sorted({m for m in MENTION_RE.findall(text)})
    topics = list(dict.fromkeys(topics))[:12]

    url = (f"https://x.com/{author}/status/{tid}" if author and tid
           else (urls[0] if urls else ""))
    return {
        "id": tid,
        "name": name,
        "description": description,
        "language": None,
        "topics": topics,
        "html_url": url,
        "owner": {"login": author or "unknown"},
        "stargazers_count": 0,
        "_saved_id": tid,
        "_saved_at": it.get("created_at"),
        "_kind": "bookmark",
    }


_MAPPERS = {
    "x": _map_x,
    "youtube": _map_youtube,
    "instagram": _map_instagram,
    "tiktok": _map_tiktok,
}


def map_item(it):
    """Map ONE normalized saved item into the shared item schema, with the
    identity qualified by its source (``<source>:<local id>``)."""
    source = str(it.get("source") or "").strip().lower()
    fn = _MAPPERS.get(source)
    if fn is None:
        raise ValueError(
            f"unknown source {source!r} (known: {', '.join(SOURCES)})")
    mapped = fn(it)
    local = str(mapped.get("_saved_id") or "")
    if not local:
        raise ValueError(f"item has no id for source {source!r}")
    qualified = f"{source}:{local}"
    mapped["id"] = qualified
    mapped["_saved_id"] = qualified
    mapped["_source"] = source
    return mapped


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="map_items_to_repos",
        description="Map saved_items.json into the mapped_items.json schema.")
    add_data_dir_arg(parser)
    args = parser.parse_args(argv)

    input_file = resolve_data_dir(args.data_dir) / "saved_items.json"
    output_file = resolve_data_dir(args.data_dir) / "mapped_items.json"

    if not input_file.exists():
        sys.exit(f"ERROR: {input_file} not found.")
    with open(input_file, encoding="utf-8") as f:
        items = json.load(f)

    mapped = [map_item(it) for it in items]
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(mapped, f, indent=2, ensure_ascii=False)

    print(f"[map_items_to_repos] Mapped {len(mapped)} saved items -> "
          f"{output_file}")
    print(f"[map_items_to_repos] (target schema: mapped_items.json, "
          f"{len(mapped)} items)")


if __name__ == "__main__":
    main()
