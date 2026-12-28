"""schemas.py — the three registered tool schemas.

Every handler returns a JSON string always and never raises (tools.py). The
``description`` fields are how the model decides when to use a tool.

The arg surface is a DELIBERATE allowlist: settings (enrich, llm_max_items,
import_dir, sources, generate_limit, register_generated_skills) are the user's and are
read from the plugin config only. A call may pass per-call DATA (path/items),
which enabled source to use (source — never outside the sources setting),
and the two per-call knobs that can only narrow the configured run
(generate_limit, dry_run).
"""
from __future__ import annotations

IMPORT = {
    "name": "reapx_import",
    "description": (
        "Turn saved items from X, YouTube, Instagram and TikTok into "
        "ready-to-load Hermes skills. Sources are separately selectable via "
        "the `sources` setting (x, youtube, instagram, tiktok); each item "
        "keeps its source in its identity (ledger + skill key source:id). "
        "Takes the items as DATA — either an inline `items` array (the "
        "agent collected them through its own browser tool, with the "
        "user's consent) or a `path` to an export file INSIDE the "
        "owner-selected `import_dir` setting: an X bookmarks JSON, a "
        "YouTube Takeout Liked videos CSV / Activity JSON, an Instagram "
        "saved_posts.json, a TikTok user_data_tiktok.json (saved + liked "
        "video sections only), or a normalized saved_items.json array. The "
        "plugin never touches a platform, a browser profile or a cookie "
        "store. Then, INCREMENTALLY (a persistent seen-ledger): maps each "
        "NEW item to a skill schema, categorizes it into one of the fixed "
        "domains, runs a two-track assessment (worth integrating into the "
        "user's own makeup / business-opportunity value), and generates "
        "skill files that `reapx_review` lists (registered namespaced as "
        "reapx:<name> only when the register_generated_skills setting is "
        "on). Use when the user mentions their X bookmarks or likes/saves "
        "on YouTube, Instagram or TikTok, or refreshing their skill library "
        "from those."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "path":  {"type": "string",
                      "description": "Path to a saved-items export file: an X "
                                     "bookmarks JSON, a YouTube Takeout Liked "
                                     "videos CSV / Activity JSON, an Instagram "
                                     "saved_posts.json, a TikTok "
                                     "user_data_tiktok.json, or a normalized "
                                     "saved_items.json array. Must resolve "
                                     "inside the owner-selected import_dir "
                                     "setting (symlinks followed); required "
                                     "unless items is given, and the default "
                                     "file is import_dir/saved_items.json."},
            "items": {"type": "array", "items": {"type": "object"},
                      "description": "Inline saved-items array — what the "
                                     "agent collected itself. Each item's "
                                     "shape (or its 'source' field) picks "
                                     "the source; use instead of path (path "
                                     "wins if both are given)."},
            "source": {"type": "string",
                       "enum": ["x", "youtube", "instagram", "tiktok"],
                       "description": "Force ONE enabled source for this "
                                      "call (must be in the sources setting). "
                                      "An item's own \"source\" field takes "
                                      "precedence and a disabled declared "
                                      "source is refused. Omit to let ReapX "
                                      "detect it from the file or each item's "
                                      "shape."},
            "generate_limit": {"type": "integer", "minimum": 0,
                               "description": "Per-call cap on skills generated "
                                              "per category; may only LOWER the "
                                              "generate_limit setting, never "
                                              "raise it. 0 = assess only."},
            "dry_run": {"type": "boolean", "default": False,
                        "description": "Load + diff + enrich only; no "
                                       "generation, no ledger update, nothing "
                                       "registered."},
        },
        "required": [],
    },
}

STATUS = {
    "name": "reapx_status",
    "description": (
        "Read-only ReapX status: last run, ledger counts (total seen / "
        "new last run), skills generated + registered (namespaced names), last "
        "two-track assessment counts, LLM enrichment state (engine used, items, "
        "errors), and pending review items. Use before/after a run, or whenever "
        "the user asks what ReapX has done or what skills it gave them."
    ),
    "parameters": {"type": "object", "properties": {}, "required": []},
}

REVIEW = {
    "name": "reapx_review",
    "description": (
        "Review what the last run produced, item by item: each new saved item "
        "with its title/caption text, category, two-track assessment "
        "(integrate-into-makeup / business-opportunity + rationale), and the "
        "generated skill (namespaced name + frontmatter head). Supports "
        "since/category/opportunity filters. This is the human-in-the-loop "
        "surface of the two-track assessment — LLM-derived opportunities land "
        "here, never silently in the ledger. Read this before turning "
        "register_generated_skills on: skill bodies come from other people's "
        "post and video contents."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "since":      {"type": "string", "description": "ISO datetime; review items "
                                "first seen after this (default: last run)."},
            "category":   {"type": "string", "description": "One of the fixed domain keys."},
            "opportunities_only": {"type": "boolean", "default": False},
            "include_skill_md":   {"type": "boolean", "default": False,
                                   "description": "Include each generated SKILL.md's "
                                                  "first 40 lines."},
        },
        "required": [],
    },
}

ALL = {s["name"]: s for s in (IMPORT, STATUS, REVIEW)}
