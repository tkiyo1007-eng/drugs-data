from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from public_data_manifest import GENERATED_NEWS, PUBLIC_FILES, build_manifest, fingerprint, validate_manifest


def fixture_site(directory):
    root = Path(directory)
    for name in PUBLIC_FILES:
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_bytes(b"[]")
    return root


class PublicDataManifestTests(unittest.TestCase):
    def setUp(self):
        self.document = build_manifest(Path(__file__).resolve().parents[1], "a" * 40)

    def test_manifest_covers_existing_data_without_rewriting_it(self):
        self.assertEqual(validate_manifest(self.document), [])
        self.assertEqual(set(self.document["files"]), set(PUBLIC_FILES))
        self.assertIn("maker_collection_health.json", self.document["files"])
        self.assertIn("items/keys.json", self.document["files"])
        self.assertNotIn("generated_at", self.document)

    def test_invalid_commit_hash_size_and_file_set_are_rejected(self):
        for field, value in (("schema_version", True), ("source_commit", "main"),
                             ("files", {}), ("files", {"../secret": {}})):
            broken = copy.deepcopy(self.document)
            broken[field] = value
            self.assertTrue(validate_manifest(broken))
        for field, value in (("sha256", "bogus"), ("bytes", True), ("bytes", 0)):
            broken = copy.deepcopy(self.document)
            broken["files"]["version.json"][field] = value
            self.assertTrue(validate_manifest(broken))

    def test_generator_requires_immutable_commit(self):
        with self.assertRaises(ValueError):
            build_manifest(Path("."), "main")

    def test_screen_follows_the_inline_notice_not_the_commit_or_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            root = fixture_site(directory)
            page = root / "index.html"
            self.assertNotIn("supply_screen", build_manifest(root, "a" * 40))
            page.write_bytes(b"<script>old()</script>")
            legacy = build_manifest(root, "b" * 40)
            self.assertNotIn("supply_screen", legacy)
            body = '\r\n  const notice = "包装 &amp; 10錠";\r  '
            page.write_bytes(('<script>other()</script><script id="supplyScreen">' + body
                              + '</script><script>trailing()</script>').encode("utf-8-sig"))
            before = build_manifest(root, "a" * 40)
            self.assertEqual(validate_manifest(before), [])
            sig = fingerprint('\n  const notice = "包装 &amp; 10錠";\n  '.encode("utf-8"))
            self.assertEqual(before["supply_screen"], sig)
            self.assertEqual(build_manifest(root, "b" * 40)["supply_screen"], sig)
            page.write_bytes(page.read_bytes().replace(b"10", b"2"))
            after = build_manifest(root, "b" * 40)
            self.assertNotEqual(after["supply_screen"], sig)
            self.assertEqual(before["files"], after["files"])
            for invalid in (None, [], {}, {**sig, "bytes": True}, {**sig, "bytes": 0},
                            {**sig, "sha256": "invalid"}):
                self.assertTrue(validate_manifest({**after, "supply_screen": invalid}))

    def test_ambiguous_or_incomplete_screen_is_rejected(self):
        opening = '<script id="supplyScreen">'
        script = opening + 'start()</script>'
        with tempfile.TemporaryDirectory() as directory:
            root = fixture_site(directory)
            for content in (script * 2, opening + 'start()', opening + '  </script>',
                            '<script src="external.js" id="supplyScreen"></script>',
                            '<div id="supplyScreen">invalid</div>' + script,
                            '<script id="supplyScreen"'):
                with self.subTest(content=content):
                    (root / "index.html").write_text(content, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "supplyScreen"):
                        build_manifest(root, "a" * 40)

    def test_news_generated_during_deployment_without_changing_required_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = fixture_site(directory)
            legacy = build_manifest(root, "a" * 40)
            self.assertNotIn("generated", legacy)
            self.assertEqual(validate_manifest(legacy), [])
            content = b'{"items":[]}\n'
            (root / GENERATED_NEWS).write_bytes(content)
            current = build_manifest(root, "a" * 40)
            self.assertEqual(current["files"], legacy["files"])
            self.assertEqual(current["generated"], {GENERATED_NEWS: fingerprint(content)})
            self.assertEqual(validate_manifest(current), [])
            for bad in [None, [], {}, {"other.json": fingerprint(content)}, {GENERATED_NEWS: {"bytes": 10}}]:
                self.assertTrue(validate_manifest({**current, "generated": bad}))


if __name__ == "__main__":
    unittest.main()
