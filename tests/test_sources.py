#!/usr/bin/env python3
"""test_sources.py — the multi-source input layer (Hermes-free).

Every source's accepted shapes are proven here (the parser code is the
platform plugins' tested parser), plus the dispatcher's rules: the `sources`
setting gates which sources parse, a file is detected (or forced with
`source=`), and every normalized item carries its `source`.
"""
import importlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

PLUGIN_PKG = "reapx_under_test"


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


class YoutubeSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        import importlib
        cls.ei = importlib.import_module(PLUGIN_PKG + ".source_youtube")

    def test_inline_items_normalize(self):
        items = self.ei.load_items([{"id": "abc123", "title": "T",
                                     "channel": "C", "tags": ["x"]}])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"],
                         "https://www.youtube.com/watch?v=abc123")
        self.assertEqual(items[0]["kind"], "liked")

    def test_inline_missing_identity_is_invalid(self):
        with self.assertRaises(self.ei.ImportValidationError):
            self.ei.load_items([{"title": "no id"}])

    def test_inline_missing_text_is_invalid(self):
        with self.assertRaises(self.ei.ImportValidationError):
            self.ei.load_items([{"id": "abc123"}])

    def test_csv_takeout_liked_videos(self):
        csv_text = ("Video Id,Time Added\n"
                    "dQw4w9WgXcQ,2026-11-01T09:00:00Z\n"
                    "9bZkp7q19f0,2026-11-02T10:00:00Z\n")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "Liked videos.csv"
            p.write_text(csv_text, encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["id"], "dQw4w9WgXcQ")
        self.assertEqual(items[0]["liked_at"], "2026-11-01T09:00:00Z")
        self.assertEqual(items[0]["kind"], "liked")
        self.assertEqual(items[0]["url"],
                         "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    def test_csv_dataportability_header(self):
        csv_text = ("Video ID,Playlist Video Creation Timestamp,Playlist ID\n"
                    "dQw4w9WgXcQ,2026-01-02T03:04:05+00:00,PLxyz\n")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "playlist.csv"
            p.write_text(csv_text, encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual(items[0]["id"], "dQw4w9WgXcQ")
        self.assertEqual(items[0]["kind"], "playlist")
        self.assertEqual(items[0]["liked_at"], "2026-01-02T03:04:05+00:00")

    def test_activity_json(self):
        data = [{"title": "A video", "titleUrl":
                 "https://www.youtube.com/watch?v=abcdefghijk",
                 "subtitles": [{"name": "A Channel"}],
                 "time": "2026-11-01T09:00:00Z"}]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "activity.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual(items[0]["id"], "abcdefghijk")
        self.assertEqual(items[0]["channel"], "A Channel")
        self.assertEqual(items[0]["title"], "A video")

    def test_saved_items_json_wrapped(self):
        data = {"likes": [{"id": "abc123", "title": "One"}]}
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual(items[0]["id"], "abc123")

    def test_text_url_list(self):
        text = ("watch this https://youtu.be/dQw4w9WgXcQ\n"
                "and https://www.youtube.com/watch?v=9bZkp7q19f0\n")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "list.txt"
            p.write_text(text, encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual([i["id"] for i in items],
                         ["dQw4w9WgXcQ", "9bZkp7q19f0"])

    def test_empty_input_is_invalid(self):
        with self.assertRaises(self.ei.ImportValidationError):
            self.ei.parse_file("", "empty.txt")

    def test_empty_csv_is_invalid(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "Liked videos.csv"
            p.write_text("Video Id,Time Added\n", encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError):
                self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)


class YoutubeMapperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        import importlib
        cls.mapper = importlib.import_module("map_items_to_repos")

    def test_map_item_shape(self):
        mapped = self.mapper.map_item({
            "source": "youtube",
            "id": "abc123", "title": "My Video Title", "channel": "Chan",
            "description": "some text", "tags": ["One"],
            "liked_at": "2026-11-01T09:00:00Z", "kind": "liked"})
        self.assertEqual(mapped["_saved_id"], "youtube:abc123")
        self.assertEqual(mapped["id"], "youtube:abc123")
        self.assertEqual(mapped["html_url"],
                         "https://www.youtube.com/watch?v=abc123")
        self.assertEqual(mapped["owner"]["login"], "Chan")
        self.assertIn("one", mapped["topics"])
        self.assertEqual(mapped["stargazers_count"], 0)


class InstagramSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        cls.ei = importlib.import_module(PLUGIN_PKG + ".source_instagram")

    def test_inline_items_normalize(self):
        items = self.ei.load_items([{"id": "CxAbCdEfGhI", "author": "a",
                                     "caption": "hello #tag"}])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["kind"], "saved")
        self.assertEqual(items[0]["url"],
                         "https://www.instagram.com/p/CxAbCdEfGhI/")

    def test_inline_url_only_derives_the_shortcode(self):
        items = self.ei.load_items([{"url":
                 "https://www.instagram.com/reel/AbC123xyz/"}])
        self.assertEqual(items[0]["id"], "AbC123xyz")

    def test_inline_missing_identity_is_invalid(self):
        with self.assertRaises(self.ei.ImportValidationError):
            self.ei.load_items([{"caption": "no id no url"}])

    def test_text_alias_for_caption(self):
        items = self.ei.load_items([{"id": "x1", "text": "caption body"}])
        self.assertEqual(items[0]["caption"], "caption body")

    def test_export_string_map_data_shape(self):
        data = {"saved_saved_media": [{
            "title": "creator_name",
            "string_map_data": {"Saved on": {
                "href": "https://www.instagram.com/reel/ABC123xyz/",
                "timestamp": 1726000000}}}]}
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "saved_posts.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "ABC123xyz")
        self.assertEqual(items[0]["author"], "creator_name")
        self.assertEqual(items[0]["saved_at"], "1726000000")
        self.assertEqual(items[0]["url"],
                         "https://www.instagram.com/reel/ABC123xyz/")

    def test_export_label_values_shape(self):
        data = [{
            "timestamp": 1790000000,
            "media": [],
            "label_values": [
                {"label": "URL",
                 "value": "https://www.instagram.com/reel/AbCdEfGhIjk/",
                 "href": "https://www.instagram.com/reel/AbCdEfGhIjk/"},
                {"label": "Caption", "value": "Dinner at the cafe #pasta"},
                {"label": "Username", "value": "some.creator"},
            ]}]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "saved_posts.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual(items[0]["id"], "AbCdEfGhIjk")
        self.assertEqual(items[0]["author"], "some.creator")
        self.assertEqual(items[0]["caption"], "Dinner at the cafe #pasta")
        self.assertEqual(items[0]["saved_at"], "1790000000")

    def test_export_string_list_data_shape(self):
        data = {"saved_saved_media": [{
            "title": "someone",
            "string_list_data": [{
                "href": "https://www.instagram.com/p/XyZ98765432/",
                "value": "someone",
                "timestamp": 1718409600}]}]}
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "saved_posts.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual(items[0]["id"], "XyZ98765432")
        self.assertEqual(items[0]["author"], "someone")

    def test_text_url_list(self):
        text = ("https://www.instagram.com/p/C0000000001/\n"
                "https://www.instagram.com/reel/C0000000002/\n")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "list.txt"
            p.write_text(text, encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual([i["id"] for i in items],
                         ["C0000000001", "C0000000002"])

    def test_empty_input_is_invalid(self):
        with self.assertRaises(self.ei.ImportValidationError):
            self.ei.parse_file("", "empty.txt")

    def test_export_without_links_is_invalid(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "saved_posts.json"
            p.write_text(json.dumps({"saved_saved_media": [{"title": "x"}]}),
                         encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError):
                self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)


class InstagramMapperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        cls.mapper = importlib.import_module("map_items_to_repos")

    def test_map_item_shape(self):
        mapped = self.mapper.map_item({
            "source": "instagram",
            "id": "C0000000001",
            "url": "https://www.instagram.com/p/C0000000001/",
            "author": "someone", "caption": "A nice caption #tag",
            "saved_at": "2026-11-01T09:00:00Z", "kind": "saved"})
        self.assertEqual(mapped["_saved_id"], "instagram:C0000000001")
        self.assertEqual(mapped["id"], "instagram:C0000000001")
        self.assertEqual(mapped["owner"]["login"], "someone")
        self.assertEqual(mapped["topics"], ["tag"])
        self.assertIn("A nice caption", mapped["description"])


class TiktokSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        cls.ei = importlib.import_module(PLUGIN_PKG + ".source_tiktok")

    def test_inline_items_normalize(self):
        items = self.ei.load_items([{"id": "7400000000000000001",
                                     "caption": "hello #tag"}])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["kind"], "liked")
        self.assertEqual(items[0]["url"],
                         "https://www.tiktok.com/video/7400000000000000001")

    def test_inline_url_only_derives_id_and_author(self):
        items = self.ei.load_items([{"url":
                 "https://www.tiktok.com/@someone/video/7431552901234567890"}])
        self.assertEqual(items[0]["id"], "7431552901234567890")
        self.assertEqual(items[0]["author"], "someone")

    def test_inline_missing_identity_is_invalid(self):
        with self.assertRaises(self.ei.ImportValidationError):
            self.ei.load_items([{"caption": "no id no url"}])

    def test_inline_without_caption_is_valid(self):
        items = self.ei.load_items([{"id": "7400000000000000001"}])
        self.assertEqual(items[0]["caption"], "")
        self.assertEqual(items[0]["id"], "7400000000000000001")

    def test_export_favorite_and_like_lists(self):
        data = {
            "Your Activity": {
                "Favorite Videos": {
                    "FavoriteVideoList": [
                        {"Date": "2026-11-03 21:14:09",
                         "Link": "https://www.tiktokv.com/share/video/7431552901234567890/"}]},
                "Like List": {
                    "LikeList": [
                        {"Date": "2026-11-02 10:00:00",
                         "Link": "https://www.tiktok.com/@someone/video/7400000000000000002"}]},
            }
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "user_data_tiktok.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual(len(items), 2)
        kinds = {i["id"]: i["kind"] for i in items}
        self.assertEqual(kinds["7431552901234567890"], "favorite")
        self.assertEqual(kinds["7400000000000000002"], "liked")
        self.assertEqual(items[0]["saved_at"], "2026-11-03 21:14:09")

    def test_export_top_level_list(self):
        data = {"FavoriteVideoList": [
            {"Date": "2026-11-03 21:14:09",
             "Link": "https://www.tiktok.com/@someone/video/7431552901234567890"}]}
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "user_data_tiktok.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual(items[0]["id"], "7431552901234567890")
        self.assertEqual(items[0]["kind"], "favorite")

    def test_txt_export_lines(self):
        text = ("2026-11-03 21:14:09\thttps://www.tiktok.com/@someone/video/7431552901234567890\n"
                "2026-11-04 08:00:00\thttps://www.tiktok.com/@other/video/7400000000000000002\n")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "Like List.txt"
            p.write_text(text, encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual([i["id"] for i in items],
                         ["7431552901234567890", "7400000000000000002"])
        self.assertEqual(items[0]["saved_at"], "2026-11-03 21:14:09")

    def test_text_url_list(self):
        text = ("https://www.tiktok.com/@a/video/7431552901234567890\n"
                "https://www.tiktok.com/@b/video/7400000000000000002\n")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "list.txt"
            p.write_text(text, encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual(len(items), 2)

    def test_export_ignores_unrelated_lists_with_links(self):
        """Only the saved and liked video sections parse: an unrelated list
        of links or ids elsewhere in the export is never imported."""
        data = {
            "Activity": {
                "Like List": {"LikeList": [
                    {"Date": "2026-11-02 10:00:00",
                     "Link": "https://www.tiktok.com/@someone/video/7400000000000000002"}]},
                "Search History": {"SearchList": [
                    {"Search Term": "cats",
                     "Link": "https://www.tiktok.com/@x/video/7431552901234567890"}]},
                "Comment History": {"Comments": [
                    {"Link": "https://www.tiktok.com/@y/video/7400000000000000009",
                     "id": "7400000000000000009", "text": "nice"}]},
            }
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "user_data_tiktok.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual([i["id"] for i in items],
                         ["7400000000000000002"])

    def test_top_level_link_list_is_not_a_tiktok_export(self):
        data = [{"Link": "https://www.tiktok.com/@someone/video/7400000000000000002"},
                {"Link": "https://www.tiktok.com/@other/video/7431552901234567890"}]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "user_data_tiktok.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError):
                self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)

    def test_unknown_list_of_links_is_not_parsed(self):
        data = {"Video Browsing History": {"VideoList": [
            {"Link": "https://www.tiktok.com/@a/video/7400000000000000002"}]}}
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "user_data_tiktok.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError):
                self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)

    def test_wrapped_saved_items_array_still_loads(self):
        data = {"saved_items": [{"id": "7400000000000000001",
                                 "caption": "hi"}]}
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "wrapped.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            items = self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)
        self.assertEqual(items[0]["id"], "7400000000000000001")

    def test_empty_input_is_invalid(self):
        with self.assertRaises(self.ei.ImportValidationError):
            self.ei.parse_file("", "empty.txt")

    def test_export_without_lists_is_invalid(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "user_data_tiktok.json"
            p.write_text(json.dumps({"Profile": {"Username": "x"}}),
                         encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError):
                self.ei.parse_file(p.read_text(encoding="utf-8-sig"), p.name)


class TiktokMapperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        cls.mapper = importlib.import_module("map_items_to_repos")

    def test_map_item_shape(self):
        mapped = self.mapper.map_item({
            "source": "tiktok",
            "id": "7400000000000000001",
            "url": "https://www.tiktok.com/@someone/video/7400000000000000001",
            "author": "someone", "caption": "A nice caption #tag",
            "hashtags": ["other"], "saved_at": "2026-11-01 09:00:00",
            "kind": "favorite"})
        self.assertEqual(mapped["_saved_id"], "tiktok:7400000000000000001")
        self.assertEqual(mapped["id"], "tiktok:7400000000000000001")
        self.assertEqual(mapped["owner"]["login"], "someone")
        self.assertEqual(mapped["topics"], ["other", "tag"])
        self.assertIn("A nice caption", mapped["description"])


class XSourceTests(unittest.TestCase):
    """The X (bookmarks) source: the documented reapx_bookmarks array."""

    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        cls.ei = importlib.import_module(PLUGIN_PKG + ".source_x")

    def test_bookmarks_normalize(self):
        items = self.ei.load_items([
            {"id": "1234567890", "author": "someone",
             "text": "A thread about local LLMs #ai @friend",
             "urls": ["https://github.com/owner/repo"]}])
        self.assertEqual(items[0]["id"], "1234567890")
        self.assertEqual(items[0]["url"],
                         "https://x.com/someone/status/1234567890")

    def test_numeric_id_coerced_to_string(self):
        items = self.ei.load_items([{"id": 1234567890, "author": "a",
                                     "text": "hi"}])
        self.assertEqual(items[0]["id"], "1234567890")

    def test_missing_id_is_invalid(self):
        with self.assertRaises(self.ei.ImportValidationError):
            self.ei.load_items([{"author": "a", "text": "hi"}])

    def test_parse_file_array(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x_bookmarks.json"
            p.write_text(json.dumps([
                {"id": "1", "author": "a", "text": "one"},
                {"id": "2", "author": "b", "text": "two"}]), encoding="utf-8")
            items = self.ei.parse_file(
                p.read_text(encoding="utf-8"), p.name)
        self.assertEqual([i["id"] for i in items], ["1", "2"])

    def test_x_map_item_shape(self):
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        mapper = importlib.import_module("map_items_to_repos")
        mapped = mapper.map_item({
            "source": "x", "id": "1234567890", "author": "someone",
            "text": "Check this tool #ai @friend",
            "urls": ["https://github.com/owner/repo"]})
        self.assertEqual(mapped["_saved_id"], "x:1234567890")
        self.assertEqual(mapped["id"], "x:1234567890")
        self.assertEqual(mapped["name"], "repo")
        self.assertEqual(mapped["html_url"],
                         "https://x.com/someone/status/1234567890")
        self.assertIn("ai", mapped["topics"])


class DispatcherTests(unittest.TestCase):
    """The dispatcher: `sources` gating, detection, source stamping and
    source-qualified identities."""

    YT = [{"id": "dQw4w9WgXcQ", "title": "A YouTube video"}]
    IG = [{"id": "CxAbCdEfGhI", "caption": "An Instagram post #tag",
           "url": "https://www.instagram.com/p/CxAbCdEfGhI/"}]
    TT = [{"id": "7400000000000000001", "caption": "A TikTok video #tag",
           "url": "https://www.tiktok.com/@a/video/7400000000000000001"}]
    XX = [{"id": "1234567890", "author": "someone", "text": "A tweet"}]

    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        cls.ei = importlib.import_module(PLUGIN_PKG + ".export_import")

    def _write(self, td, name, data):
        p = Path(td) / name
        p.write_text(json.dumps(data), encoding="utf-8")
        return p

    def test_enabled_sources_parses_the_setting(self):
        es = self.ei.enabled_sources
        self.assertEqual(es(None), ["x", "youtube", "instagram", "tiktok"])
        self.assertEqual(es("tiktok, x"), ["x", "tiktok"])
        self.assertEqual(es("all"), ["x", "youtube", "instagram", "tiktok"])
        self.assertEqual(es(""), [])
        self.assertEqual(es("unknown"), [])

    def test_each_source_file_is_detected_and_stamped(self):
        cases = [
            ("youtube", "Liked videos.csv",
             "Video Id,Time Added\ndQw4w9WgXcQ,2026-11-01 09:00:00\n", "csv"),
            ("youtube", "saved_items.json", json.dumps(self.YT), "json"),
            ("instagram", "saved_items.json", json.dumps(self.IG), "json"),
            ("tiktok", "saved_items.json", json.dumps(self.TT), "json"),
            ("x", "saved_items.json", json.dumps(self.XX), "json"),
        ]
        for expected, name, text, _kind in cases:
            with tempfile.TemporaryDirectory() as td:
                (Path(td) / name).write_text(text, encoding="utf-8")
                items = self.ei.load(path=name, import_dir=td)
            self.assertEqual(len(items), 1, (expected, name))
            self.assertEqual(items[0]["source"], expected, (expected, name))

    def test_file_from_a_disabled_source_is_refused_or_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            self._write(td, "saved_items.json", self.TT)
            # only youtube enabled: the tiktok array matches no enabled
            # source's shape, so nothing can parse it
            with self.assertRaises(self.ei.ImportValidationError):
                self.ei.load(path="saved_items.json", import_dir=td,
                             sources="youtube")
            # ... and an explicit forced source outside the setting is refused
            with self.assertRaises(self.ei.ImportValidationError) as cm:
                self.ei.load(path="saved_items.json", import_dir=td,
                             sources="youtube", source="tiktok")
            self.assertIn("not enabled", str(cm.exception))

    def test_no_enabled_source_refuses_a_file(self):
        with tempfile.TemporaryDirectory() as td:
            self._write(td, "saved_items.json", self.YT)
            with self.assertRaises(self.ei.ImportValidationError) as cm:
                self.ei.load(path="saved_items.json", import_dir=td,
                             sources="")
            self.assertIn("no source is enabled", str(cm.exception))

    def test_inline_items_of_every_source_are_stamped(self):
        for expected, items in (("youtube", self.YT), ("instagram", self.IG),
                                ("tiktok", self.TT), ("x", self.XX)):
            out = self.ei.load(items=items)
            self.assertEqual(out[0]["source"], expected)
        out = self.ei.load(items=[dict(self.XX[0], source="x"),
                                  dict(self.YT[0], source="youtube")])
        self.assertEqual([i["source"] for i in out], ["x", "youtube"])

    def test_ambiguous_caption_only_item_needs_a_source(self):
        """A caption with no url and no source-specific field matches no
        source: ReapX asks for the source instead of guessing."""
        with self.assertRaises(self.ei.ImportValidationError) as cm:
            self.ei.load(items=[{"id": "CxAbCdEfGhI", "caption": "hello"}])
        self.assertIn("no enabled source", str(cm.exception))
        # named explicitly, it normalizes with that source
        out = self.ei.load(items=[{"id": "CxAbCdEfGhI", "caption": "hello",
                                   "source": "instagram"}])
        self.assertEqual(out[0]["source"], "instagram")

    def test_inline_item_of_a_disabled_source_is_refused(self):
        with self.assertRaises(self.ei.ImportValidationError) as cm:
            self.ei.load(items=self.TT, sources="youtube")
        self.assertIn("no enabled source", str(cm.exception))
        with self.assertRaises(self.ei.ImportValidationError) as cm:
            self.ei.load(items=[dict(self.TT[0], source="tiktok")],
                         sources="youtube")
        self.assertIn("not enabled", str(cm.exception))

    def test_forced_source_must_be_enabled(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "file.json").write_text(
                json.dumps(self.YT), encoding="utf-8")
            ok = self.ei.load(path="file.json", import_dir=td,
                              sources="youtube", source="youtube")
            self.assertEqual(ok[0]["source"], "youtube")

    def test_ids_stay_separate_by_source(self):
        """The same raw id on two sources is two items with two ledger keys
        (source-qualified identity)."""
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        mapper = importlib.import_module("map_items_to_repos")
        same_id = "123456"
        yt = mapper.map_item({"source": "youtube", "id": same_id,
                              "title": "A video"})
        tk = mapper.map_item({"source": "tiktok", "id": same_id,
                              "caption": "A tiktok"})
        self.assertEqual(yt["_saved_id"], f"youtube:{same_id}")
        self.assertEqual(tk["_saved_id"], f"tiktok:{same_id}")
        self.assertNotEqual(yt["_saved_id"], tk["_saved_id"])
        from reapx_under_test import skills_out
        self.assertNotEqual(skills_out.item_source_key(yt),
                            skills_out.item_source_key(tk))
        self.assertEqual(skills_out.item_source_key(yt),
                         f"saved:youtube:{same_id}")

    def test_unknown_source_is_a_clean_error(self):
        with self.assertRaises(self.ei.ImportValidationError):
            self.ei.load(items=self.YT, source="myspace")




class ReviewRound5Tests(unittest.TestCase):
    """The re-review findings at 6f3c188: per-item source, no cross-source
    swallowing, YouTube watched vs liked, image-only X posts, legacy default
    input filename, legacy key migration in the skills store."""

    YT = [{"id": "abc12345678", "title": "A video", "channel": "Chan"}]
    YT_WATCH = [{"title": "Watched vid",
                 "titleUrl": "https://www.youtube.com/watch?v=aaaaaaaaaaa",
                 "subtitles": [{"name": "Chan"}],
                 "time": "2026-11-03T10:00:00Z"}]
    IG = [{"id": "CxAbCdEfGhI", "caption": "post",
           "url": "https://www.instagram.com/p/CxAbCdEfGhI/"}]
    XX = [{"id": "1111111111", "author": "a", "text": "hello"}]

    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        cls.ei = importlib.import_module(PLUGIN_PKG + ".export_import")

    def test_youtube_watch_history_is_watched_not_liked(self):
        yt = importlib.import_module(PLUGIN_PKG + ".source_youtube")
        watched = yt.parse_file(json.dumps(self.YT_WATCH), "watch-history.json")
        self.assertEqual(watched[0]["kind"], "watched")
        liked = yt.parse_file(
            "Video Id,Time Added\nabc12345678,2026-11-01 09:00:00\n",
            "Liked videos.csv")
        self.assertEqual(liked[0]["kind"], "liked")

    def test_youtube_file_is_never_swallowed_by_instagram(self):
        """The 6f3c188 bug: with only Instagram enabled (or no detection) a
        YouTube list was parsed as Instagram."""
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "Liked videos.csv").write_text(
                "Video Id,Time Added\nabc12345678,2026-11-01 09:00:00\n",
                encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError):
                self.ei.load(path="Liked videos.csv", import_dir=td,
                             sources="instagram")
            # an undetected YouTube-shaped array is refused, not re-labelled
            (Path(td) / "list.json").write_text(json.dumps(
                [{"id": "abc12345678",
                  "url": "https://www.youtube.com/watch?v=abc12345678"}]),
                encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError) as cm:
                self.ei.load(path="list.json", import_dir=td)
            # refused by YouTube's own validation — never re-labelled
            self.assertIn("no enabled source", str(cm.exception))

    def test_per_item_source_is_respected_over_the_call_arg(self):
        items = [dict(self.XX[0], source="x"), dict(self.YT[0], source="youtube")]
        out = self.ei.load(items=items, source="instagram")
        self.assertEqual([i["source"] for i in out], ["x", "youtube"])

    def test_per_item_disabled_source_is_refused(self):
        with self.assertRaises(self.ei.ImportValidationError) as cm:
            self.ei.load(items=[dict(self.YT[0], source="youtube")],
                         sources="instagram")
        self.assertIn("not enabled", str(cm.exception))

    def test_json_array_with_per_item_sources_routes_each(self):
        data = [dict(self.XX[0], source="x"), dict(self.YT[0], source="youtube"),
                dict(self.IG[0], source="instagram")]
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "mixed.json").write_text(json.dumps(data),
                                                 encoding="utf-8")
            out = self.ei.load(path="mixed.json", import_dir=td)
        self.assertEqual([i["source"] for i in out],
                         ["x", "youtube", "instagram"])
        # a disabled declared source refuses the file
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "mixed.json").write_text(json.dumps(data),
                                                 encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError) as cm:
                self.ei.load(path="mixed.json", import_dir=td,
                             sources="x,youtube")
            self.assertIn("not enabled", str(cm.exception))

    def test_x_image_only_posts_are_skipped_not_fatal(self):
        items = [self.XX[0],
                 {"id": "2222222222", "author": "b", "text": ""},
                 {"id": "3333333333", "author": "c", "text": "with text"}]
        out = self.ei.load(items=items)
        self.assertEqual([i["id"] for i in out], ["1111111111", "3333333333"])
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "x_bookmarks.json").write_text(json.dumps(items),
                                                       encoding="utf-8")
            out_file = self.ei.load(path="x_bookmarks.json", import_dir=td)
        self.assertEqual(len(out_file), 2)
        with self.assertRaises(self.ei.ImportValidationError):
            self.ei.load(items=[{"id": "2222222222", "author": "b",
                                 "text": ""}])

    def test_default_input_keeps_the_old_x_bookmarks_default(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "x_bookmarks.json").write_text(json.dumps(self.XX),
                                                       encoding="utf-8")
            self.assertEqual(
                Path(self.ei.default_input(td, "x,youtube")).name,
                "x_bookmarks.json")
            # saved_items.json still wins when present
            (Path(td) / "saved_items.json").write_text(json.dumps(self.YT),
                                                       encoding="utf-8")
            self.assertEqual(
                Path(self.ei.default_input(td, "x,youtube")).name,
                "saved_items.json")
            # a disabled source's default filename is not considered
            with tempfile.TemporaryDirectory() as td2:
                (Path(td2) / "x_bookmarks.json").write_text(
                    json.dumps(self.XX), encoding="utf-8")
                self.assertEqual(
                    Path(self.ei.default_input(td2, "youtube")).name,
                    "saved_items.json")


class Round5GapTests(unittest.TestCase):
    """The follow-up gaps found re-checking 1.2.0: per-item source routing
    must also apply when a call-level `source` arg is passed, and an
    image-only X post may lack the text/urls KEYS entirely."""

    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        cls.ei = importlib.import_module(PLUGIN_PKG + ".export_import")

    def test_file_per_item_source_outranks_the_call_arg(self):
        data = [
            {"id": "1111111111", "author": "a", "text": "x post", "source": "x"},
            {"id": "abc12345678", "title": "yt video", "source": "youtube"},
            {"id": "CxAbCdEfGhI", "caption": "ig post",
             "url": "https://www.instagram.com/p/CxAbCdEfGhI/"},
        ]
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "mixed.json").write_text(json.dumps(data),
                                                 encoding="utf-8")
            out = self.ei.load(path="mixed.json", import_dir=td,
                               source="instagram")
        self.assertEqual([i["source"] for i in out],
                         ["x", "youtube", "instagram"])
        # a declared source that is DISABLED is refused even with a call arg
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "mixed.json").write_text(json.dumps(data),
                                                 encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError) as cm:
                self.ei.load(path="mixed.json", import_dir=td,
                             source="instagram", sources="x,instagram")
            self.assertIn("not enabled", str(cm.exception))

    def test_x_image_only_without_text_or_urls_keys_is_skipped(self):
        items = [
            {"id": "1111111111", "author": "a", "text": "hello"},
            {"id": "2222222222", "author": "b"},           # no text, no urls keys
            {"id": "3333333333", "author": "c", "text": "with text"},
        ]
        out = self.ei.load(items=items)
        self.assertEqual([i["id"] for i in out], ["1111111111", "3333333333"])
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "x_bookmarks.json").write_text(json.dumps(items),
                                                       encoding="utf-8")
            out_file = self.ei.load(path="x_bookmarks.json", import_dir=td)
        self.assertEqual([i["id"] for i in out_file],
                         ["1111111111", "3333333333"])
        # and a whole file of image-only posts is a clean refusal
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "x_bookmarks.json").write_text(json.dumps(
                [{"id": "2222222222", "author": "b"}]), encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError):
                self.ei.load(path="x_bookmarks.json", import_dir=td)


class SourceMetadataTests(unittest.TestCase):
    """Real X bookmarks carry `source` = the client app name, not the
    platform. Only a KNOWN source name is a declaration; anything else is
    metadata and must not reject the item."""

    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        cls.ei = importlib.import_module(PLUGIN_PKG + ".export_import")

    def test_x_client_source_field_is_metadata(self):
        items = [{"id": "1111111111", "author": "a", "text": "hello",
                  "source": "Twitter Web App"},
                 {"id": "2222222222", "author": "b", "text": "second",
                  "source": "TweetDeck"}]
        out = self.ei.load(items=items)
        self.assertEqual([i["source"] for i in out], ["x", "x"])

    def test_unknown_declared_source_falls_back_to_detection(self):
        out = self.ei.load(items=[{"id": "abc12345678", "title": "video",
                                   "channel": "Chan", "source": "twitch"}])
        self.assertEqual(out[0]["source"], "youtube")

    def test_known_but_disabled_declared_source_still_refused(self):
        with self.assertRaises(self.ei.ImportValidationError) as cm:
            self.ei.load(items=[{"id": "1111111111", "author": "a",
                                 "text": "hi", "source": "x"}],
                         sources="youtube")
        self.assertIn("not enabled", str(cm.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
