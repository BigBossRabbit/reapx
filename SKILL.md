---
name: reapx
description: "Turn saved items from X, YouTube, Instagram and TikTok into reusable Hermes skills."
version: "1.2.0"
author: "BigBossRabbit"
license: "MIT"
tags: [x, youtube, instagram, tiktok, likes, bookmarks, skills, automation, export]
---

# ReapX

Turn the things you saved, liked or bookmarked on **X, YouTube, Instagram and
TikTok** into reusable Hermes skills. One plugin, **four separately
selectable sources** (the `sources` setting).

## When to use

- You want your X bookmarks, liked YouTube videos, saved Instagram posts or
  liked/favourited TikTok videos turned into runnable Hermes skills.
- You want a local pipeline that never asks for a platform API key or OAuth
  client.
- You have an export file (or inline items the agent collected) and want it
  mapped, categorized, assessed and generated into skills incrementally.

## The tools

| Tool | Use it for |
|---|---|
| `reapx_import` | The pipeline: `items` (inline array) or `path` inside `import_dir` (any enabled source's export). Optional `source` forces one enabled source. |
| `reapx_status` | Read-only: last run, ledger counts, generated/registered skills, pending review items, `sources`, `import_dir`. |
| `reapx_review` | Read-only, item by item: text head, category, both assessment tracks, the generated skill. |

## Sources

`sources` (setting, default `x,youtube,instagram,tiktok`; `all` = every
source) selects which sources are enabled. Each source has its own parser,
and every item keeps its source in its identity — the ledger key and the
skill key are `<source>:<id>` — so the same raw id on two sources stays two
items.

| Source | Accepted input |
|---|---|
| `x` | `reapx_bookmarks` JSON array: `[{id, author, text, created_at?, urls?}]` — image-only posts (no text, no links) are skipped |
| `youtube` | Takeout `Liked videos.csv` (`Video Id,Time Added` → `kind: liked`), YouTube Activity / `watch-history.json` (→ `kind: watched`), URL list, `saved_items.json` |
| `instagram` | `saved_posts.json` (any of the export shapes), URL list, `saved_items.json` |
| `tiktok` | `user_data_tiktok.json` (**saved and liked video sections only**), TXT like-list lines, URL list, `saved_items.json` |

File imports must resolve inside the owner-selected `import_dir` (symlinks
followed; Hermes file-read protections apply). Inline `items` need no folder.

## Normalized inline item shapes

```json
// youtube
{"id": "dQw4w9WgXcQ", "title": "Video title", "channel": "Channel",
 "description": "…", "tags": ["automation"], "liked_at": "2026-11-01T09:00:00Z", "kind": "liked"}
// instagram
{"id": "C123abcXYZ", "url": "https://www.instagram.com/p/C123abcXYZ/",
 "author": "someone", "caption": "caption text #tag", "saved_at": "…", "kind": "saved"}
// tiktok
{"id": "7400000000000000001", "url": "https://www.tiktok.com/@a/video/7400000000000000001",
 "author": "a", "caption": "…", "hashtags": ["tag"], "saved_at": "…", "kind": "liked"}
// x
{"id": "1234567890", "author": "someone", "text": "tweet text",
 "created_at": "2026-11-01T09:00:00Z", "urls": ["https://github.com/owner/repo"]}
```

An inline item may also carry `"source": "<name>"`; without it the shape (or
the URL host) picks the source, and an item matching no enabled source is a
clean `import_invalid` error.

## Sources: selection and identity

- `sources` selects the enabled sources; a disabled source's items are refused.
- An item's own `source` field is respected first (a disabled one is refused),
  then a call-level `source` arg, then shape detection. A file is parsed only
  by a source that detects it (or the forced `source`), never by another
  source's lenient parser.
- Identity is `<source>:<id>` in the ledger and the skills/review store. 1.0
  X keys (`tweet:<id>`) are migrated to `saved:x:<id>` on store open; the 1.0
  default input file `import_dir/x_bookmarks.json` still works when no
  path/items is passed.
- Requires **Hermes >= 1.1.0** for the file-read protection
  (`ctx.policy.check_read`).

## Settings (Desktop → Plugins → reapx)

- `import_dir` — owner-selected directory for all file imports (empty =
  file imports refused; inline items still work).
- `sources` — enabled sources, comma-separated (`x,youtube,instagram,tiktok`
  or `all`).
- `enrich` (`llm` | `rules`), `llm_max_items`, `generate_limit`,
  `register_generated_skills` (off by default — review, then turn it on and
  the reviewed skills register at the next plugin load).

## Security Notes

- **No network calls of its own** — no HTTP client in the plugin, no
  telemetry. Optional LLM enrichment goes through the Hermes host (`ctx.llm`)
  with host-owned credentials; `enrich: rules` disables it.
- **Reads only a file inside the owner-selected `import_dir`** (a path
  outside it, symlinks followed, is refused; Hermes' file-read protections
  apply; inline `items` need no folder).
- **No stored credentials.** The standalone X fetch scripts
  (`scripts/fetch_x_bookmarks.py` + helpers) are hand-run CLI tools that copy
  the browser cookie DB locally; the plugin path never imports them.
- **Nothing is uploaded** (except the optional LLM enrichment).
- All runtime data lives under `plugin-data/reapx/`; nothing personal is
  committed.

## Troubleshooting

- **"import_not_found"** → the path does not exist inside `import_dir`.
- **"import_invalid"** → no enabled source could parse the input, the path is
  outside `import_dir`, or an item matched no enabled source.
- **Source disabled** → the error names the `sources` setting; enable the
  source or pass an item from an enabled one.
- **0 new items** → the seen-ledger already has every item (keys are
  `<source>:<id>`); nothing was reprocessed.
- **Skills not loadable** → `register_generated_skills` is off by default;
  read `reapx_review` first, then turn it on.
