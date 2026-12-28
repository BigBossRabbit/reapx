---
name: reapx-index
description: "ReapX index: the skills the plugin generated and how to open them."
---

# ReapX — index

This plugin turns your **X bookmarks, YouTube liked videos, Instagram saved
posts and TikTok likes/favourites** into generated Hermes skills,
incrementally, from saved-item DATA only. One plugin, four separately
selectable sources (the `sources` setting).

## The three tools

| Tool | Use it for |
|---|---|
| `reapx_import` | Run the pipeline: `items` (inline array) or `path` inside `import_dir` (any enabled source's export). Optional `source` forces one enabled source. No args = read `import_dir/saved_items.json`. |
| `reapx_status` | Read-only state: last run, ledger counts, generated + registered skills, pending review items. |
| `reapx_review` | Read-only, item by item: text head, category, two-track assessment, the generated skill. Read before registering. |

## How generated skills are named

Each generated skill is registered namespaced as `reapx:<name>` and is
listed by `reapx_status` / `reapx_review`. Load one with:

```
skill_view("reapx:<name>")
```

Registration is off by default (`register_generated_skills: false`): the files
are written and reviewable first. A plugin reload re-registers everything
generated before it from the plugin registry.

## Sources and identity

`sources` lists the enabled sources: `x`, `youtube`, `instagram`, `tiktok`
(default all four; `all` = every source). Only enabled sources parse. Every
item keeps its source in its ledger + skill identity (`<source>:<id>`), so
the same raw id on two sources stays two items.

## Where things live

- Imported item set, ledger, generated skills, assessment output:
  `<hermes home>/plugin-data/reapx/`
- Settings (Desktop → Plugins → reapx): `import_dir`, `sources`, `enrich`
  (`llm` | `rules`), `llm_max_items`, `generate_limit`,
  `register_generated_skills`.
