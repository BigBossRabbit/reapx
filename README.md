![ReapX banner](assets/reapx-banner.svg)

# ReapX

**ReapX — harvest what you saved, liked or bookmarked.**
Turns your **X bookmarks**, **YouTube liked videos**, **Instagram saved
posts** and **TikTok likes/favourites** into reusable, ready-to-load Hermes
skills — locally, with no platform account connection, no OAuth client and
no paid API.

**ReapX** is one standalone plugin with **four separately selectable
sources** (the `sources` setting). It takes saved-item **data** (a platform
export inside the owner-selected `import_dir`, a `saved_items.json` array, or
inline items collected by the agent's own browser tool), maps each item into
a skill identity that keeps its source (`<source>:<id>`), categorizes it into
15 domains, runs a two-track assessment, and generates ready-to-load skills.

```
saved items in (x · youtube · instagram · tiktok) → map → categorize →
two-track assess → generate →
reapx_review → skill_view("reapx:<name>")
```

---

## What it does

| Tool | What it does |
|---|---|
| `reapx_import` | **The pipeline** (the one way in): takes the saved items as DATA — inline `items`, or a `path` (inside `import_dir`) to an enabled source's export — and maps, categorizes, assesses and generates skills, incrementally (a persistent seen-ledger). |
| `reapx_status` | Read-only: last run, ledger counts, generated/registered skills, assessment + LLM-enrichment state, pending review items. |
| `reapx_review` | Read-only, item by item: the title/caption text, category, both assessment tracks, the generated skill. Everything LLM-shaped lands here for the human — never silently in the ledger. |

### Sources (separately selectable)

The `sources` setting lists the enabled sources (default all four,
`x,youtube,instagram,tiktok`); only enabled sources parse and a disabled
source's items are refused. Every item keeps its source in its identity:
the ledger key and the skill key are `<source>:<id>`, so the same raw id on
two sources stays two items.

### Upgrading from ReaPX 1.0

- **X bookmarks keep their identity.** 1.0 keyed X items as `tweet:<id>`; the
  ledger, review and skills store migrate those rows to the multi-source
  identity `saved:x:<id>` when opened, so previously-synced bookmarks are not
  imported again and no duplicate skills are generated.
- **The old default filename keeps working.** A scheduled run (no `path` /
  `items`) with `import_dir/x_bookmarks.json` still finds that file.
- **YouTube likes vs watch history.** `Liked videos.csv` items are
  `kind: liked`; YouTube Activity / `watch-history.json` entries are
  `kind: watched` (they are things you watched, not liked).
- **Image-only X posts** (no text, no links) are skipped instead of failing
  the batch; a batch of only image-only posts is a clean `import_invalid`.
- **Hermes >= 1.1.0** is required (`ctx.policy.check_read` is the file-read
  protection the `import_dir` boundary applies on top of).

### Getting each export (no API key)

- **X** — run the standalone fetcher once (or produce the documented
  `reapx_bookmarks` array: `[{id, author, text, created_at, urls}]`) and drop
  the file in your `import_dir`.
- **YouTube** — [takeout.google.com](https://takeout.google.com) → keep
  **playlists** (that folder holds `Liked videos.csv`, `Video Id,Time
  Added`), or the **Activity → JSON** export (entries carry `title`,
  `titleUrl`, `subtitles`).
- **Instagram** — Accounts Center → *Export your information* → **Saved**,
  format **JSON** → `saved_posts.json`.
- **TikTok** — *Download your data* → JSON (`user_data_tiktok.json`); only
  the **saved and liked video sections** (`FavoriteVideoList` / `LikeList`)
  are parsed — unrelated lists in the same export are never imported. The
  TXT like-list also works.
- **YouTube watch history** (Activity → JSON) is supported and imported as
  `kind: watched` — keep it distinct from `Liked videos` (`kind: liked`).

Put the export inside your `import_dir` and point `reapx_import` at it (a
relative name resolves inside the directory), or collect items inline with
Hermes's own browser tool and pass them as `items`.

### The settings (Desktop → Plugins → reapx)

| Setting | Default | Meaning |
|---|---|---|
| `import_dir` | `""` | **Owner-selected directory for all file imports.** A `path` passed to reapx_import must resolve inside it with symlinks followed (plus Hermes' file-read protections, which need Hermes >= 1.1.0). With no `path`/`items` it reads `saved_items.json` when present, otherwise an enabled source's well-known default filename (`x_bookmarks.json` — the 1.0 default a scheduled run already uses — `saved_posts.json`, `user_data_tiktok.json`, `Liked videos.csv`, `watch-history.json`). Empty = file imports refused; inline `items` still work. |
| `sources` | `x,youtube,instagram,tiktok` | **Separately selectable sources.** Comma-separated list of enabled sources: any of `x`, `youtube`, `instagram`, `tiktok` (or `all`). Only enabled sources parse; a disabled source's items are refused. Empty = no source enabled (file imports refused). Every item's ledger/skill identity is `<source>:<id>`. An item that declares its own `source` keeps it (a disabled one is refused) — even when the call passes a `source` arg. |
| `enrich` | `llm` | `llm` = map/categorize/assess run through the host LLM (`ctx.llm` — your active provider and model, **host-owned credentials, zero keys in this plugin**) with the deterministic rules engine as the bit-for-bit fallback; `rules` = zero LLM calls. |
| `llm_max_items` | `50` | Per-run cap on items sent for LLM enrichment (a token-spend guard). `0` disables. |
| `generate_limit` | `5` | Max skills per category per run. `0` = assess-only. A call may lower it, never raise it. |
| `register_generated_skills` | `false` | Register generated skills (`reapx:<name>`, loaded with `skill_view`). Off by default — review first, then turn it on; the reviewed skills register at the next plugin load. |

The settings are **the user's**: a tool call cannot change them
(`runtime.setting()` reads the plugin config only). Per call, the entire
argument surface is `path` / `items` (data), `source` (which enabled source
to force — never outside the setting), `generate_limit` (may only lower the
setting) and `dry_run` on the import tool; read-only filters on review.

### Review, then register

`register_generated_skills` defaults to **false**: a run writes the skill
files, lists every one in `reapx_review` with its source item, and
stops there. Turn the setting on and the reviewed skills register at the
next plugin load — namespaced (`reapx:<name>`), loadable with
`skill_view` — and every skill generated while the setting stays on
registers at the end of its run. The CURRENT setting is the only gate on
the reload scan: while it is off, a reload registers NOTHING; switch it
back on and every reviewed skill in the registry registers again.

### The LLM layer (`ctx.llm`), and when there is no LLM

The rules engine (regex mapping, weighted-keyword categorizing, a two-track
assessor, Jinja2 generation) always runs. `ctx.llm` is an optional
**enrichment layer** over it: map (curated skill identity), categorize (the
LLM classifies what the keyword engine left `uncategorized`; a confident
disagreement is recorded as `llm_override` in `reapx_review`, never
applied), assess (keyword hits are the floor; LLM-derived Track-B hits land
in review only). Generate is never LLM. Zero override arguments are ever
passed; `task=` is only this plugin's own registered auxiliary task
(`reapx_enricher`). Every failure maps to the rules fallback — never a failure,
never a hang.

---

## What this plugin does on your machine (R13 disclosures)

> **In one sentence: the plugin takes saved-item data and never talks to a
> platform.**
>
> - **Network calls:** **none of its own.** No HTTP client in this plugin
>   opens a socket — not to X, YouTube, Instagram, TikTok, or any other
>   site.
>   No telemetry, no usage reporting. The only network traffic it can cause
>   is the **optional LLM enrichment** (`enrich: llm`, the default), sent
>   through the **Hermes host** (`ctx.llm`) to your active provider and
>   model with host-owned credentials — the plugin never sees or stores a
>   key. Per stage, in batches of 10, up to `llm_max_items` items
>   (default 50):
>
>   - **map** — each item's `{id, text}`, where text is the item's mapped
>     description (title + description + channel context, capped at 600
>     characters). This is the only stage a dry run runs.
>   - **categorize** — `{id, name, description (400-char cap), topics}`.
>   - **assess** — `{id, name, description (400-char cap), topics}`.
>
>   What the text contains depends on your input: a `saved_items.json`
>   carries the platform's fields (title + channel + description + tags for
>   YouTube; caption + author for Instagram/TikTok; text + author for X);
>   a platform export carries what that export holds (e.g. the Takeout
>   `Liked videos.csv` and a plain URL list carry only the video id).
>   Set `enrich: rules` for zero LLM calls.
>
>   **Dry runs** (`dry_run: true`) load, diff and run the map stage only,
>   then stop. Retained under `plugin-data/reapx/`:
>
>   - `saved_items.json` — the full normalized import (title/caption,
>     author and link for every item), written when the input loads;
>   - `mapped_items.json` — the mapped copy of that import, written by the
>     map stage;
>   - `new_items.json` — the new items, with any applied map overrides;
>   - `run_state.json` — the run summary (counts only).
>
>   The seen-ledger, the review rows, the registry and the skill files are
>   untouched — no generation, no registration, no ledger update.
> - **Reads outside the plugin's own data:** one file **inside the
>   owner-selected `import_dir`** — a `path` you pass must resolve inside
>   that directory (relative paths resolve inside it; symlinks are followed
>   and the resolved location is checked), and a call with no path/items
>   reads `<import_dir>/saved_items.json`. Hermes' own file-read
>   protections (`ctx.policy.check_read`: credential stores, `.env`, ...)
>   apply on top; a refusal is a clean `import_invalid` error before any
>   byte is read. With `import_dir` empty, file imports are refused and
>   inline `items` need no folder. Plus its own `plugin-data/reapx/` store.
>   **No browser profile, no cookies/keychain, no `auth.json`, no `.env`,
>   no platform credentials.**
> - **Standalone X browser scripts (hand-run only):** the repo also ships
>   `scripts/fetch_x_bookmarks.py` (with local helpers `cookie_store.py`,
>   `locate_browser.py`, `reapx_cdp_launcher.py`, `reapx_config.py`) that
>   produce the `reapx_bookmarks` array from your logged-in browser: they
>   copy your browser's Cookies database into a temp dir and drive it over
>   CDP. They are standalone CLI scripts — **never imported by the plugin
>   path** (the plugin is data-in only) — and only do anything when you run
>   them by hand. `reapx_import` never calls them.
> - **Shell commands / processes:** none. No subprocess, no browser launch.
> - **Background processes:** none of the plugin's own. A run happens inside
>   a bounded tool call. The bundled Automation Blueprint
>   (`reapx:import`, a ready-made cron job you must explicitly
>   schedule) runs the same pipeline non-interactively from the `import_dir`
>   file.
> - **Stored credentials:** none.
> - **Data + writes:** everything lives in
>   `<hermes home>/plugin-data/reapx/` (survives updates, follows the
>   active profile): the imported item set, the seen-ledger, generated
>   skills, assessment output. Nothing is uploaded anywhere (except the
>   optional LLM enrichment above).
> - **Skill bodies** are rendered from other people's video titles and
>   descriptions — that is why registration is opt-in.

---

## Part 2 — run the engine without Hermes (optional)

The same engine runs from the repo as plain scripts with a `--data-dir`:

```bash
# 1. put a normalized saved_items.json in a data dir
python3 scripts/map_items_to_repos.py --data-dir ./data
python3 scripts/categorize_repos.py ./data/new_items.json ./data/categorized_items.json
python3 scripts/assess_repos.py ./data/new_items.json ./data/opportunities.json
python3 scripts/generate_skills.py ./data/categorized_items.json ./generated_skills \
    --template plugin_skill.md.j2
python3 scripts/ledger.py report ./data/ledger.json
```

The plugin layer is the same code wired to the host: host-owned data dir,
host-owned LLM, handler-time `register_skill`, and the review store.

## Tests

```bash
pip install -r requirements.txt
python3 tests/test_plugin_surface.py
python3 tests/test_llm_fallback.py
python3 tests/test_settings.py
python3 tests/test_paths.py
python3 tests/test_sources.py
python3 tests/test_path_guard.py
python3 tests/test_ledger.py
python3 tests/test_grep_gate.py
python3 tests/test_harvest_driver.py   # needs a hermes checkout (HAVE_HERMES)
python3 tests/test_skills_out.py       # needs a hermes checkout (HAVE_HERMES)
bash tests/run_smoke.sh
```

## License

MIT — see [LICENSE](LICENSE).
