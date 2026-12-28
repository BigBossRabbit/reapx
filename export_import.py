"""export_import.py — the input layer for ReapX (multi-source).

ReapX reads saved-item DATA only: never a browser profile, never a cookie
store, no platform API keys. Items arrive one of two ways:

  * ``items`` — an inline array the AGENT collected through the host's own
    browser tool (the host owns that consent and its own session), in the
    normalized shape of one of the enabled sources;
  * ``path`` — a file INSIDE the owner-selected ``import_dir`` directory
    (the plugin setting; a path outside it — symlinks resolved — is refused
    by :func:`resolve_import_path`), in any enabled source's export shape.

Sources (each a separate parser module; the ``sources`` setting selects
which are enabled — every source is separately selectable):

  * ``x``          — X (Twitter) bookmarks (``reapx_bookmarks`` array)
  * ``youtube``    — Takeout ``Liked videos.csv``, Activity JSON, URL list,
                     ``saved_items.json``
  * ``instagram``  — "Download your information" ``saved_posts.json``,
                     URL list, ``saved_items.json``
  * ``tiktok``     — ``user_data_tiktok.json`` (saved + liked video sections
                     ONLY), TXT export lines, URL list, ``saved_items.json``

Every normalized item carries ``source`` and its identity is source-qualified
downstream (``_saved_id = "<source>:<id>"``), so the same raw id on two
sources is two separate items in the ledger and in the skills registry.

Nothing is guessed silently: a file that yields no usable items raises
ImportValidationError, and every item is validated before it enters the
pipeline.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import source_instagram, source_tiktok, source_x, source_youtube

# The source registry. Order is the auto-detect order for inline items.
SOURCES = {
    "x": source_x,
    "youtube": source_youtube,
    "instagram": source_instagram,
    "tiktok": source_tiktok,
}
DEFAULT_SOURCES = ("x", "youtube", "instagram", "tiktok")

_SOURCE_ERRORS = tuple({m.ImportValidationError for m in SOURCES.values()}) \
    or (ValueError,)


class ImportValidationError(ValueError):
    """A saved-items input is not a usable payload for any enabled source."""


def enabled_sources(value=None) -> list:
    """Parse the ``sources`` setting (a comma-separated list of source names)
    into the ordered list of enabled sources.

    ``None`` (no setting read) = every source. An empty value = NO source
    enabled (file imports are refused until the user names one). ``all`` =
    every source. Unknown names are ignored.
    """
    if value is None:
        return list(DEFAULT_SOURCES)
    if isinstance(value, (list, tuple)):
        parts = [str(v).strip().lower() for v in value]
    else:
        parts = [p.strip().lower()
                 for p in str(value).replace(";", ",").split(",")]
    names = [p for p in parts if p]
    if "all" in names:
        return list(DEFAULT_SOURCES)
    return [n for n in DEFAULT_SOURCES if n in names]


def default_input(import_dir, sources=None) -> str:
    """The default input file for a run with no path/items.

    ``import_dir/saved_items.json`` when it exists; otherwise the well-known
    default filename of an ENABLED source (``x_bookmarks.json`` — the 1.0
    default a scheduled run already uses — ``saved_posts.json``,
    ``user_data_tiktok.json``, ``Liked videos.csv``, ``watch-history.json``).
    When none exists, returns ``saved_items.json`` so the error names it.
    """
    root = Path(str(import_dir)).expanduser()
    candidates = ["saved_items.json"]
    for name in enabled_sources(sources):
        candidates.extend(getattr(SOURCES[name], "DEFAULT_FILENAMES", ()))
    for name in candidates:
        try:
            if (root / name).is_file():
                return str(root / name)
        except OSError:
            continue
    return str(root / "saved_items.json")


def resolve_import_path(path, import_dir, check_read=None) -> Path:
    """Admit ONE file import (the path guard).

    The owner-selected directory — the ``import_dir`` plugin setting, which
    only the user edits in the plugin settings (a tool call can never set
    it) — is the boundary. The path must resolve INSIDE it: a relative path
    is taken inside the directory, every symlink is followed
    (``resolve(strict=True)``) and the resolved location is compared against
    the resolved directory, so ``..`` and a symlink pointing out both fail.
    With no directory configured, file imports are refused outright (inline
    ``items`` need no folder).

    ``check_read`` is the host's own read guard (Hermes' file-read
    protection via ``ctx.policy.check_read``: credential stores, ``.env``
    files, ...). Any non-empty answer refuses the read. ``None`` = the host
    exposes no policy facade (older Hermes / unit stubs).
    """
    raw_dir = str(import_dir or "").strip()
    if not raw_dir:
        raise ImportValidationError(
            "file imports need the owner-selected import_dir setting: set "
            "it in the plugin settings (Plugins -> this plugin -> "
            "import_dir), then pass a path inside it — or pass inline items")
    root = Path(raw_dir).expanduser()
    try:
        root_real = root.resolve(strict=True)
    except OSError as exc:
        raise ImportValidationError(
            f"import_dir is not readable: {root} ({exc})") from exc
    if not root_real.is_dir():
        raise ImportValidationError(
            f"import_dir is not a directory: {root_real}")
    candidate = Path(str(path)).expanduser()
    if not candidate.is_absolute():
        candidate = root_real / candidate
    try:
        real = candidate.resolve(strict=True)
    except OSError as exc:
        raise ImportValidationError(
            f"import file not found: {candidate} ({exc})") from exc
    if real == root_real or not real.is_relative_to(root_real):
        raise ImportValidationError(
            f"import file is outside the owner-selected import_dir "
            f"({root_real}): {path}")
    if check_read is not None:
        blocked = check_read(str(real))
        if blocked:
            raise ImportValidationError(
                f"import file refused by Hermes file-read protection: "
                f"{blocked}")
    return real


def _stamp(items: list, name: str) -> list:
    return [dict(item, source=name) for item in items]


def _load_file(path, import_dir, check_read, enabled: list, source):
    file_path = resolve_import_path(path, import_dir, check_read)
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportValidationError(
            f"import file {file_path} is not UTF-8 text: {exc}") from exc
    if not enabled:
        raise ImportValidationError(
            "no source is enabled: name at least one in the sources setting "
            f"({', '.join(DEFAULT_SOURCES)})")
    # a JSON array whose items carry their own "source" is routed item by
    # item — this outranks a call-level `source` arg too; items without a
    # declared source inherit the call-level arg (or are detected)
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        data = None
    if (isinstance(data, list) and data
            and all(isinstance(e, dict) for e in data)
            and any(isinstance(e.get("source"), str) and e["source"].strip()
                    for e in data)):
        return _load_items(data, enabled, source)
    if source is not None:
        candidates = [source]
    else:
        candidates = [n for n in enabled
                      if SOURCES[n].detect(text, file_path.name)]
        if not candidates:
            # never let one source's lenient parser swallow another source's
            # file: only a detected (or explicitly forced) source may parse
            raise ImportValidationError(
                "no enabled source recognises this file "
                f"(enabled: {', '.join(enabled)}): pass source= to force one, "
                "or use a file in a source's export shape")
    problems = []
    for name in candidates:
        module = SOURCES[name]
        try:
            items = module.parse_file(text, file_path.name)
        except _SOURCE_ERRORS as exc:
            problems.append(f"{name}: {exc}")
            continue
        return _stamp(items, name)
    raise ImportValidationError(
        "no enabled source could parse this file — " + "; ".join(problems))


def _item_source(item, enabled: list, source) -> str:
    """The source of one item: the item's OWN ``source`` field first (a
    per-item source is respected and a disabled one is refused), then the
    explicit call-level ``source`` arg, else shape detection over the enabled
    sources."""
    claimed = item.get("source") if isinstance(item, dict) else None
    if isinstance(claimed, str) and claimed.strip():
        name = claimed.strip().lower()
        # a known source name is a DECLARATION (honoured; a disabled one is
        # refused). Any other value is just metadata — real X bookmarks carry
        # source = the client app name ("Twitter Web App", "TweetDeck").
        if name in SOURCES:
            if name not in enabled:
                raise ImportValidationError(
                    f"source {name!r} is not enabled in the sources setting "
                    f"({', '.join(enabled) or 'none'})")
            return name
    if source is not None:
        return source
    for name in enabled:
        if SOURCES[name].detect_item(item):
            return name
    raise ImportValidationError(
        "this item matches no enabled source "
        f"({', '.join(enabled) or 'none'}) — pass source= or add its "
        f"\"source\" field ({', '.join(DEFAULT_SOURCES)})")


def _load_items(items, enabled: list, source) -> list:
    if not isinstance(items, list):
        raise ImportValidationError(
            f"expected a JSON array of saved items, got "
            f"{type(items).__name__}")
    out, skipped = [], 0
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            raise ImportValidationError(
                f"items[{idx}] must be an object, got {type(item).__name__}")
        name = _item_source(item, enabled, source)
        module = SOURCES[name]
        usable = getattr(module, "usable", None)
        if callable(usable) and not usable(item):
            # e.g. an image-only X post: skipped, never a batch failure
            skipped += 1
            continue
        try:
            out.append(dict(module.normalize_item(idx, item), source=name))
        except _SOURCE_ERRORS as exc:
            raise ImportValidationError(str(exc)) from exc
    if not out and skipped:
        raise ImportValidationError(
            f"no usable items: {skipped} skipped (no text or links)")
    return out


def load(path=None, items=None, import_dir=None, check_read=None,
         sources=None, source=None) -> list:
    """Exactly one of path/items (path wins); a validated saved-items list.

    File imports are limited to the owner-selected ``import_dir`` (see
    :func:`resolve_import_path`); inline ``items`` need no folder.
    ``sources`` is the ``sources`` setting value; ``source`` forces one
    enabled source for this call.
    """
    enabled = enabled_sources(sources)
    if source is not None:
        name = str(source).strip().lower()
        if name not in SOURCES:
            raise ImportValidationError(
                f"unknown source {source!r}; known sources: "
                f"{', '.join(DEFAULT_SOURCES)}")
        if name not in enabled:
            raise ImportValidationError(
                f"source {name!r} is not enabled in the sources setting "
                f"({', '.join(enabled) or 'none'})")
        source = name
    if path:
        return _load_file(path, import_dir, check_read, enabled, source)
    if items is not None:
        return _load_items(items, enabled, source)
    raise ImportValidationError(
        "reapx_import needs a saved-items file (path) or an inline "
        "array (items)")
