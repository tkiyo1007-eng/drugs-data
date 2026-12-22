from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from public_data_manifest import GENERATED_NEWS, PUBLIC_FILES, build_manifest, fingerprint, validate_manifest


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

    def test_news_generated_during_deployment_without_changing_required_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in PUBLIC_FILES:
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_bytes(b"[]")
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
