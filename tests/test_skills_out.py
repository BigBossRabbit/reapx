#!/usr/bin/env python3
"""test_skills_out.py — the generated-skills subsystem (spec A.7).

The money-shot layer's own law, unit-pinned (the driver tests cover the
end-to-end flows; these pin the A.7.2 mechanics):

  * naming — ``safe_skill_name`` (the generator's slug rules) +
    ``item_source_key`` (the one-identity law: saved:/id:/name:/hash:);
  * the collision law (A.7.2.2-3) — same source_key = idempotent (no
    rename); same skill_name + a different source_key = the deterministic
    sha256(source_key)[:6] suffix (resolved BEFORE generate; never
    overwrite, never drop), including against pre-existing REGISTRY rows;
  * write_and_register — the review rows' construction (the A.4.2
    review-visibility law: llm_a AND llm_c divergences both OR into
    llm_override; LLM Track-B stays review-only) + the registry rows +
    handler-time register_skill (the probe's WORLD-A mechanism) +
    ``register_generated_skills: false`` (files + rows, no calls);
  * register_all — the startup scan: the registry (never a walk of the
    data dir) is the index; the setting is the only gate, so rows
    written while it was off (registered=0) register once it is on;
    orphaned files on disk are not registered;
  * status / review_rows — pending_review = the llm_override rows;
    llm_flagged = llm_override (not engine); the filters.

Everything runs under a pinned tmp HERMES_HOME (plugin-data/plugin_db need
hermes; same skip pattern as the driver tests).
"""
import importlib.util
import json
import sqlite3
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

PLUGIN_PKG = "reapx_under_test"
HERMES_CHECKOUT = Path(os.environ.get("HERMES_CHECKOUT")
                       or (Path.home() / ".hermes" / "hermes-agent"))

if str(HERMES_CHECKOUT) not in sys.path and HERMES_CHECKOUT.is_dir():
    sys.path.insert(0, str(HERMES_CHECKOUT))
try:
    import hermes_constants  # noqa: F401
    HAVE_HERMES = True
except Exception:
    HAVE_HERMES = False


def _load_plugin(pkg=PLUGIN_PKG):
    if pkg in sys.modules:
        return sys.modules[pkg]
    spec = importlib.util.spec_from_file_location(
        pkg, REPO_ROOT / "__init__.py",
        submodule_search_locations=[str(REPO_ROOT)])
    module = importlib.util.module_from_spec(spec)
    module.__path__ = [str(REPO_ROOT)]
    sys.modules[pkg] = module
    spec.loader.exec_module(module)
    return module


class RecordingCtx:
    """The mock PluginContext (register_skill records; get_config)."""

    def __init__(self, settings=None):
        self._settings = settings or {}
        self.registered = []

    def get_config(self, key, default=None):
        return self._settings.get(key, default)

    def register_skill(self, name, path, *args, **kwargs):
        self.registered.append((str(name), str(path)))


@unittest.skipUnless(HAVE_HERMES,
                     "plugin-data/plugin_db need hermes (run under the "
                     "hermes venv)")
class SkillsOutTests(unittest.TestCase):

    def setUp(self):
        for name in list(sys.modules):
            if name == PLUGIN_PKG or name.startswith(PLUGIN_PKG + "."):
                sys.modules.pop(name, None)
        self.tmp = tempfile.TemporaryDirectory(prefix="reapx-skillsout-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "hermes-home"
        self.home.mkdir(parents=True)
        from hermes_constants import (get_hermes_home,
                                      reset_hermes_home_override,
                                      set_hermes_home_override)
        self._token = set_hermes_home_override(self.home)
        self.addCleanup(lambda: reset_hermes_home_override(self._token))
        self.plugin = _load_plugin()
        from reapx_under_test import skills_out
        self.so = skills_out

    def tearDown(self):
        try:
            self.plugin.runtime.run_unload()
        except Exception:
            pass
        for name in list(sys.modules):
            if name == PLUGIN_PKG or name.startswith(PLUGIN_PKG + "."):
                sys.modules.pop(name, None)

    # ── naming + the identity law ────────────────────────────────────────
    def test_safe_skill_name(self):
        self.assertEqual(self.so.safe_skill_name("Sample-GPT"), "sample-gpt")
        self.assertEqual(self.so.safe_skill_name("a b c"), "a-b-c")
        # a non-letter lead gets the skill- prefix (the engine's rule)
        self.assertEqual(self.so.safe_skill_name("123-numbers"),
                         "skill-123-numbers")
        self.assertEqual(self.so.safe_skill_name(""), "unknown-skill")
        self.assertEqual(self.so.safe_skill_name(None), "unknown-skill")
        self.assertLessEqual(len(self.so.safe_skill_name("x" * 300)), 96)
        # register-safe: [a-zA-Z0-9_-]+ (no ':')
        import re
        for name in ("Sample-GPT", "a b c", "123", "x" * 300):
            self.assertRegex(self.so.safe_skill_name(name),
                             r"^[a-zA-Z0-9_-]+$")

    def test_item_source_key_the_one_identity_law(self):
        self.assertEqual(self.so.item_source_key(
            {"_saved_id": "42"}), "saved:42")
        self.assertEqual(self.so.item_source_key(
            {"id": "42", "name": "x"}), "id:42")
        self.assertEqual(self.so.item_source_key(
            {"name": "x"}), "name:x")
        key = self.so.item_source_key({"blob": True})
        self.assertTrue(key.startswith("hash:"))
        self.assertEqual(len(key), len("hash:") + 16)

    # ── the collision law (A.7.2) ────────────────────────────────────────
    def _blank_db(self):
        db = self.so._db()
        self.so._init_db(db)
        return db

    def test_same_source_key_is_idempotent(self):
        db = self._blank_db()
        items = [{"_saved_id": "1", "name": "same-name"}]
        renames = self.so.resolve_collisions(items, db)
        self.assertEqual(renames, {})  # rule 2: no rename
        self.assertEqual(items[0]["name"], "same-name")
        db.close()

    def test_same_name_different_key_gets_the_hash_suffix(self):
        import hashlib
        db = self._blank_db()
        items = [{"_saved_id": "1", "name": "collide-me"},
                 {"_saved_id": "2", "name": "collide-me"}]
        renames = self.so.resolve_collisions(items, db)
        # rule 3: the SECOND registration is the one that gets the
        # deterministic suffix (never overwrite, never drop):
        self.assertEqual(items[0]["name"], "collide-me")
        expected = "collide-me-" + hashlib.sha256(
            b"saved:2").hexdigest()[:6]
        self.assertEqual(items[1]["name"], expected)
        self.assertEqual(renames,
                         {"saved:2": {"from": "collide-me",
                                      "to": expected}})
        db.close()

    def test_registry_rows_win_over_new_names(self):
        # a previous run recorded "taken" under a different source key:
        db = self._blank_db()
        db.execute("INSERT INTO skills (skill_name, source_key, category, "
                   "first_seen, last_seen, rel_path, frontmatter_name, "
                   "registered) VALUES ('taken', 'saved:old', 'ai-ml', "
                   "'t', 't', 'ai-ml/taken/SKILL.md', 'taken', 1)")
        db.commit()
        items = [{"_saved_id": "new", "name": "taken"}]
        renames = self.so.resolve_collisions(items, db)
        self.assertTrue(items[0]["name"].startswith("taken-"))
        self.assertIn("saved:new", renames)
        # …but the SAME source key re-registers idempotently:
        items2 = [{"_saved_id": "old", "name": "taken"}]
        self.assertEqual(self.so.resolve_collisions(items2, db), {})
        db.close()

    # ── write_and_register (the review rows + the registry) ──────────────
    def _gen_file(self, category, skill_name):
        root = self.so.gen_root()
        skill_md = root / category / skill_name / "SKILL.md"
        skill_md.parent.mkdir(parents=True, exist_ok=True)
        skill_md.write_text(
            "---\nname: %s\ndescription: a test skill\n---\nbody\n"
            % skill_name, encoding="utf-8")
        return skill_md

    def _item(self, bid, name, desc="a test item"):
        return {"_saved_id": bid, "name": name, "description": desc,
                "topics": ["t"], "owner": {"login": "author"},
                "html_url": "https://x.com/author/status/%s" % bid}

    def test_write_and_register_and_the_a4_2_review_law(self):
        ctx = RecordingCtx()
        self._gen_file("ai-ml", "llm-named-skill")
        self._gen_file("dev-tools", "rules-named-skill")
        self._gen_file("travel", "photo-skill")
        items = [self._item("1", "llm-named-skill"),
                 self._item("2", "rules-named-skill"),
                 self._item("3", "photo-skill")]
        gen_stats = {"skills_generated": 3, "skills_unchanged": 0}
        # llm_map: item 1 re-identified (the LLM's name won);
        # llm_cat: item 1 = a confident DISAGREEMENT (never applied);
        #          item 3 = an APPLIED verdict (the uncategorized case);
        # llm_assess: item 2 = LLM-false on a rules-true (Track A);
        #             item 3 = an LLM-ONLY Track-B hit.
        out = self.so.write_and_register(
            ctx=ctx, items=items,
            categories={"saved:1": "ai-ml", "saved:2": "dev-tools",
                        "saved:3": "travel"},
            assess_data={
                "_by_key": {"saved:1": {"integrated": True,
                                        "opportunity": None},
                            "saved:2": {"integrated": True,
                                        "opportunity": None},
                            "saved:3": {"integrated": False,
                                        "opportunity": None}}},
            llm_map={"saved:1": {"name": "llm-named-skill",
                                 "description": "d", "topics": ["t"]}},
            llm_cat={"saved:1": {"category": "bitcoin-lightning",
                                 "confidence": 1.0, "_applied": False,
                                 "_llm_override": 1},
                     "saved:3": {"category": "travel",
                                 "confidence": 0.9, "_applied": True,
                                 "_llm_override": 0}},
            llm_assess={"saved:2": {"integrate": False,
                                    "integrate_rationale": "no",
                                    "opportunity": None,
                                    "opportunity_rationale": ""},
                        "saved:3": {"integrate": False,
                                    "integrate_rationale": "photo",
                                    "opportunity": "ecommerce",
                                    "opportunity_rationale": "LLM B"}},
            gen_stats=gen_stats, register_skills=True)
        self.assertEqual(out["registered"], ["reapx:llm-named-skill",
                                             "reapx:rules-named-skill",
                                             "reapx:photo-skill"])
        self.assertEqual(out["review_rows"], 3)
        self.assertEqual(out["errors"], [])
        self.assertEqual(len(ctx.registered), 3)
        # THE A.4.2 REVIEW-VISIBILITY LAW (pinned at the unit level):
        rows = self.so.review_rows()
        by_key = {i["id"]: i for i in rows["items"]}
        # item 1: a categorize DISAGREEMENT ORs into llm_override (the law
        # this fix closed — pre-fix this row was llm_override=0) — and
        # with NO assess verdict + nothing applied, engine stays "rules":
        # the flag is the divergence marker, the engine is what was
        # actually APPLIED:
        self.assertTrue(by_key["saved:1"]["llm_override"])
        self.assertEqual(by_key["saved:1"]["engine"], "rules")
        self.assertTrue(by_key["saved:1"]["integrate"])  # rules floor
        # item 2: the LLM-false-on-rules-true = flagged:
        self.assertTrue(by_key["saved:2"]["llm_override"])
        self.assertTrue(by_key["saved:2"]["integrate"])  # keyword floor
        # item 3: the LLM-ONLY Track-B hit = review-only …
        self.assertTrue(by_key["saved:3"]["llm_override"])
        self.assertIsNone(by_key["saved:3"]["opportunity"])
        # …and llm_flagged counts the FLAGS (not engine=llm rows):
        self.assertEqual(rows["counts"]["llm_flagged"], 3)
        # LLM Track-B never touches the opportunity column:
        rows = self.so.review_rows(opportunities_only=True)
        self.assertEqual(rows["counts"]["total"], 3)

    def test_register_generated_skills_false(self):
        ctx = RecordingCtx()
        self._gen_file("ai-ml", "unregistered-skill")
        out = self.so.write_and_register(
            ctx=ctx, items=[self._item("1", "unregistered-skill")],
            categories={"saved:1": "ai-ml"},
            assess_data={"_by_key": {}}, llm_map={}, llm_cat={},
            llm_assess={}, gen_stats={"skills_generated": 1},
            register_skills=False)
        self.assertEqual(out["registered"], [])
        self.assertEqual(ctx.registered, [])  # NEVER called
        self.assertEqual(out["review_rows"], 1)  # still reviewable
        db = sqlite3.connect(self.home / "plugin-data" / "reapx"
                             / "data.db")
        rows = db.execute("SELECT registered, COUNT(*) FROM skills "
                          "GROUP BY registered").fetchall()
        db.close()
        self.assertEqual(rows, [(0, 1)])

    def test_items_without_a_generated_file_get_review_rows_only(self):
        ctx = RecordingCtx()
        out = self.so.write_and_register(
            ctx=ctx, items=[self._item("9", "never-generated")],
            categories={"saved:9": "uncategorized"},
            assess_data={"_by_key": {}}, llm_map={}, llm_cat={},
            llm_assess={}, gen_stats={}, register_skills=True)
        self.assertEqual(out["registered"], [])
        self.assertEqual(out["review_rows"], 1)
        self.assertEqual(ctx.registered, [])

    # ── register_all (the startup scan) ──────────────────────────────────
    def test_register_all_the_registry_is_the_index(self):
        ctx = RecordingCtx(settings={"register_generated_skills": True})
        # in the registry, file on disk → registered:
        self._gen_file("ai-ml", "good-skill")
        # in the registry, file MISSING (drifted) → not registered:
        # (rel_path points nowhere)
        # NOT in the registry, file on disk (orphan) → not registered:
        self._gen_file("ai-ml", "orphan-skill")
        db = self.so._db()
        self.so._init_db(db)
        db.execute("INSERT INTO skills (skill_name, source_key, category, "
                   "first_seen, last_seen, rel_path, frontmatter_name, "
                   "registered) VALUES ('good-skill', 'saved:1', 'ai-ml', "
                   "'t', 't', 'ai-ml/good-skill/SKILL.md', 'good-skill', "
                   "1)")
        db.execute("INSERT INTO skills (skill_name, source_key, category, "
                   "first_seen, last_seen, rel_path, frontmatter_name, "
                   "registered) VALUES ('drifted', 'saved:2', 'ai-ml', "
                   "'t', 't', 'ai-ml/DRIFTED/SKILL.md', 'drifted', 1)")
        # registered=0 (written while the setting was off) → it has a
        # SKILL.md on disk and the setting is ON now, so it registers
        # too: registered=0 is not an opt-out (review round 3):
        db.execute("INSERT INTO skills (skill_name, source_key, category, "
                   "first_seen, last_seen, rel_path, frontmatter_name, "
                   "registered) VALUES ('muted', 'saved:3', 'ai-ml', "
                   "'t', 't', 'ai-ml/muted/SKILL.md', 'muted', 0)")
        self._gen_file("ai-ml", "muted")
        db.commit()
        db.close()
        n = self.so.register_all(ctx)
        self.assertEqual(n, 2)  # good-skill + the reviewed muted row
        self.assertEqual(sorted(name for name, _ in ctx.registered),
                         ["good-skill", "muted"])

    # ── the SKILL.md-path fix + the registration-setting gate ────────────
    def test_registry_stores_the_actual_skill_md_path(self):
        """Fix: write_and_register records the FILE path
        (category/skill/SKILL.md), not its directory — register_all must
        be able to open it on reload."""
        ctx = RecordingCtx(settings={"register_generated_skills": True})
        self._gen_file("ai-ml", "path-check")
        self.so.write_and_register(
            ctx=ctx, items=[self._item("1", "path-check")],
            categories={"saved:1": "ai-ml"},
            assess_data={"_by_key": {}}, llm_map={}, llm_cat={},
            llm_assess={}, gen_stats={"skills_generated": 1},
            register_skills=True)
        db = self.so._db()
        rows = db.execute("SELECT rel_path FROM skills "
                          "WHERE skill_name = 'path-check'").fetchall()
        db.close()
        self.assertEqual(rows, [("ai-ml/path-check/SKILL.md",)])

    def test_register_all_re_registers_after_reload(self):
        """THE GUARANTEED FORM, with the fix: a fresh process (a second
        register_all call) re-registers what write_and_register recorded —
        the stored path opens as a file, and the registered path IS the
        SKILL.md."""
        ctx1 = RecordingCtx(settings={"register_generated_skills": True})
        self._gen_file("ai-ml", "reload-me")
        self.so.write_and_register(
            ctx=ctx1, items=[self._item("1", "reload-me")],
            categories={"saved:1": "ai-ml"},
            assess_data={"_by_key": {}}, llm_map={}, llm_cat={},
            llm_assess={}, gen_stats={"skills_generated": 1},
            register_skills=True)
        ctx2 = RecordingCtx(settings={"register_generated_skills": True})
        n = self.so.register_all(ctx2)
        self.assertEqual(n, 1)
        self.assertEqual([name for name, _ in ctx2.registered],
                         ["reload-me"])
        self.assertTrue(ctx2.registered[0][1].endswith("/SKILL.md"))

    def test_register_all_old_directory_rows_still_register(self):
        """Shim: registry rows written before the SKILL.md-path fix stored
        the DIRECTORY; register_all must still register them."""
        ctx = RecordingCtx(settings={"register_generated_skills": True})
        self._gen_file("ai-ml", "legacy-row")
        db = self.so._db()
        self.so._init_db(db)
        db.execute("INSERT INTO skills (skill_name, source_key, category, "
                   "first_seen, last_seen, rel_path, frontmatter_name, "
                   "registered) VALUES ('legacy-row', 'saved:9', 'ai-ml', "
                   "'t', 't', 'ai-ml/legacy-row', 'legacy-row', 1)")
        db.commit()
        db.close()
        n = self.so.register_all(ctx)
        self.assertEqual(n, 1)
        self.assertEqual([name for name, _ in ctx.registered],
                         ["legacy-row"])

    def test_register_all_respects_the_current_setting(self):
        """Fix: turning register_generated_skills OFF actually stops
        re-registration — prior choices stay recorded but gated; switching
        it back on re-registers them."""
        self._gen_file("ai-ml", "gated-skill")
        db = self.so._db()
        self.so._init_db(db)
        db.execute("INSERT INTO skills (skill_name, source_key, category, "
                   "first_seen, last_seen, rel_path, frontmatter_name, "
                   "registered) VALUES ('gated-skill', 'saved:8', 'ai-ml', "
                   "'t', 't', 'ai-ml/gated-skill/SKILL.md', 'gated-skill', 1)")
        db.commit()
        db.close()
        off = RecordingCtx(settings={"register_generated_skills": False})
        self.assertEqual(self.so.register_all(off), 0)
        self.assertEqual(off.registered, [])
        on = RecordingCtx(settings={"register_generated_skills": True})
        self.assertEqual(self.so.register_all(on), 1)

    def test_reviewed_skills_register_when_the_setting_is_turned_on(self):
        """Review round 3 (the review step must work): a run with
        register_generated_skills=false writes the files + registry rows
        (registered=0) and registers nothing; turning the setting on
        registers those reviewed skills at the next plugin load."""
        off = RecordingCtx(settings={"register_generated_skills": False})
        self._gen_file("ai-ml", "review-me")
        out = self.so.write_and_register(
            ctx=off, items=[self._item("1", "review-me")],
            categories={"saved:1": "ai-ml"},
            assess_data={"_by_key": {}}, llm_map={}, llm_cat={},
            llm_assess={}, gen_stats={"skills_generated": 1},
            register_skills=False)
        self.assertEqual(out["registered"], [])
        self.assertEqual(off.registered, [])

        # while the setting is still off a load registers nothing:
        still_off = RecordingCtx(settings={"register_generated_skills": False})
        self.assertEqual(self.so.register_all(still_off), 0)
        self.assertEqual(still_off.registered, [])

        # turn the setting on: the reviewed skill registers on the next load
        on = RecordingCtx(settings={"register_generated_skills": True})
        self.assertEqual(self.so.register_all(on), 1)
        self.assertEqual([name for name, _ in on.registered],
                         ["review-me"])
        self.assertTrue(on.registered[0][1].endswith("/SKILL.md"))
        db = self.so._db()
        rows = db.execute("SELECT registered FROM skills "
                          "WHERE skill_name = 'review-me'").fetchall()
        db.close()
        self.assertEqual(rows, [(1,)])

    def test_setting_off_clears_the_registered_column(self):
        """The registered column states what the host currently holds:
        a load with the setting off registers nothing and clears it."""
        self._gen_file("ai-ml", "was-on")
        db = self.so._db()
        self.so._init_db(db)
        db.execute("INSERT INTO skills (skill_name, source_key, category, "
                   "first_seen, last_seen, rel_path, frontmatter_name, "
                   "registered) VALUES ('was-on', 'saved:7', 'ai-ml', "
                   "'t', 't', 'ai-ml/was-on/SKILL.md', 'was-on', 1)")
        db.commit()
        db.close()
        off = RecordingCtx(settings={"register_generated_skills": False})
        self.assertEqual(self.so.register_all(off), 0)
        db = self.so._db()
        rows = db.execute("SELECT registered FROM skills "
                          "WHERE skill_name = 'was-on'").fetchall()
        db.close()
        self.assertEqual(rows, [(0,)])

    def test_frontmatter_description_decodes_a_tojson_quoted_value(self):
        """The template writes description/author with | tojson, so a title
        containing a double quote stays a valid YAML scalar; the reader
        decodes the JSON string back."""
        root = self.so.gen_root()
        folder = root / "ai-ml" / "quoted-title"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(
            '---\nname: quoted-title\n'
            'description: "A \\"quoted\\" title"\n'
            'version: 1.0.0\nauthor: "someone"\n---\n', encoding="utf-8")
        self.assertEqual(
            self.so._frontmatter_description(folder / "SKILL.md"),
            'A "quoted" title')

    def test_reviewed_skills_register_when_the_setting_is_turned_on(self):
        """Review round 3 (the review step must work): a run with
        register_generated_skills=false writes the files + registry rows
        (registered=0) and registers nothing; turning the setting on
        registers those reviewed skills at the next plugin load."""
        off = RecordingCtx(settings={"register_generated_skills": False})
        self._gen_file("ai-ml", "review-me")
        out = self.so.write_and_register(
            ctx=off, items=[self._item("1", "review-me")],
            categories={"saved:1": "ai-ml"},
            assess_data={"_by_key": {}}, llm_map={}, llm_cat={},
            llm_assess={}, gen_stats={"skills_generated": 1},
            register_skills=False)
        self.assertEqual(out["registered"], [])
        self.assertEqual(off.registered, [])

        # while the setting is still off a load registers nothing:
        still_off = RecordingCtx(settings={"register_generated_skills": False})
        self.assertEqual(self.so.register_all(still_off), 0)
        self.assertEqual(still_off.registered, [])

        # turn the setting on: the reviewed skill registers on the next load
        on = RecordingCtx(settings={"register_generated_skills": True})
        self.assertEqual(self.so.register_all(on), 1)
        self.assertEqual([name for name, _ in on.registered],
                         ["review-me"])
        self.assertTrue(on.registered[0][1].endswith("/SKILL.md"))
        db = self.so._db()
        rows = db.execute("SELECT registered FROM skills "
                          "WHERE skill_name = 'review-me'").fetchall()
        db.close()
        self.assertEqual(rows, [(1,)])

    def test_setting_off_clears_the_registered_column(self):
        """The registered column states what the host currently holds:
        a load with the setting off registers nothing and clears it."""
        self._gen_file("ai-ml", "was-on")
        db = self.so._db()
        self.so._init_db(db)
        db.execute("INSERT INTO skills (skill_name, source_key, category, "
                   "first_seen, last_seen, rel_path, frontmatter_name, "
                   "registered) VALUES ('was-on', 'saved:7', 'ai-ml', "
                   "'t', 't', 'ai-ml/was-on/SKILL.md', 'was-on', 1)")
        db.commit()
        db.close()
        off = RecordingCtx(settings={"register_generated_skills": False})
        self.assertEqual(self.so.register_all(off), 0)
        db = self.so._db()
        rows = db.execute("SELECT registered FROM skills "
                          "WHERE skill_name = 'was-on'").fetchall()
        db.close()
        self.assertEqual(rows, [(0,)])

    def test_frontmatter_description_decodes_a_tojson_quoted_value(self):
        """The template writes description/author with | tojson, so a title
        containing a double quote stays a valid YAML scalar; the reader
        decodes the JSON string back."""
        root = self.so.gen_root()
        folder = root / "ai-ml" / "quoted-title"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(
            '---\nname: quoted-title\n'
            'description: "A \\"quoted\\" title"\n'
            'version: 1.0.0\nauthor: "someone"\n---\n', encoding="utf-8")
        self.assertEqual(
            self.so._frontmatter_description(folder / "SKILL.md"),
            'A "quoted" title')

    # ── status ────────────────────────────────────────────────────────────
    def test_status_counts_pending_review(self):
        ctx = RecordingCtx()
        self._gen_file("ai-ml", "flagged-skill")
        self._gen_file("ai-ml", "clean-skill")
        self.so.write_and_register(
            ctx=ctx,
            items=[self._item("1", "flagged-skill"),
                   self._item("2", "clean-skill")],
            categories={"saved:1": "ai-ml", "saved:2": "ai-ml"},
            assess_data={"_by_key": {"saved:1": {"integrated": True,
                                                 "opportunity": None}}},
            llm_map={}, llm_cat={"saved:1": {"category": "x",
                                             "confidence": 1.0,
                                             "_applied": False,
                                             "_llm_override": 1}},
            llm_assess={}, gen_stats={"skills_generated": 2},
            register_skills=True)
        status = self.so.status()
        self.assertEqual(status["count"], 2)
        self.assertEqual(sorted(status["registered"]),
                         ["reapx:clean-skill", "reapx:flagged-skill"])
        self.assertEqual(status["pending_review"], 1)  # the llm_override


if __name__ == "__main__":
    unittest.main(verbosity=2)
