"""Check that the published JAN lookup contains only its curated public data."""
import hashlib
import json
from pathlib import Path
import unittest
from urllib.parse import urlsplit


class PublicJanIndexTests(unittest.TestCase):
    def test_lookups_have_matching_public_sources_and_packaging(self):
        directory = Path(__file__).resolve().parents[1] / "barcode-index"
        manifest = json.loads((directory / "manifest.json").read_bytes())
        self.assertEqual(manifest["schema"], 1)
        forward = {}
        reverse = {}
        item_codes = set()
        filenames = {"manifest.json"}

        def read_bucket(filename, prefix):
            payload = (directory / filename).read_bytes()
            self.assertEqual(filename, prefix + hashlib.sha256(payload).hexdigest() + ".json")
            filenames.add(filename)
            return json.loads(payload)

        for bucket, filename in manifest["shards"].items():
            for jan, record in read_bucket(filename, bucket + "-").items():
                self.assertRegex(jan, r"^(?:45|49)[0-9]{11}$")
                checksum = sum(int(digit) * (3 if offset % 2 else 1) for offset, digit in enumerate(jan))
                self.assertEqual(checksum % 10, 0)
                self.assertEqual(jan[-3:-1], bucket)
                self.assertNotIn(jan, forward)
                self.assertEqual(set(record), {"yj", "name", "maker", "seller", "spec",
                                               "package", "source", "version", "checked"})
                if record["source"] == "":
                    self.assertRegex(record["version"], r"^医薬品商品マスター（[^）]+）$")
                else:
                    source = urlsplit(record["source"])
                    self.assertEqual(source.scheme, "https")
                    self.assertTrue(source.netloc)
                forward[jan] = record

        for bucket, filename in manifest["items"].items():
            for yj, item in read_bucket(filename, "yj-" + bucket + "-").items():
                self.assertNotIn(yj, item_codes)
                item_codes.add(yj)
                boxes = item.pop("boxes")
                for box in boxes:
                    jan = box.pop("jan")
                    self.assertNotIn(jan, reverse)
                    reverse[jan] = dict(item, yj=yj, **box)

        self.assertEqual(item_codes, set(manifest["yj_codes"]))
        self.assertEqual(forward, reverse)
        self.assertEqual(filenames, {p.name for p in directory.iterdir()})
        # 顆粒はどれも100包。包装数の一致だけで別の含量のJANへ誘導しない。
        for jan, label in {
            "4987060008183": "250mg分包（0.265g×100包）",
            "4987060008190": "500mg分包（0.53g×100包）",
            "4987060008206": "1,000mg分包（1.06g×100包）",
            "4987060008213": "2,000mg分包（2.12g×100包）",
        }.items():
            self.assertEqual(forward[jan]["yj"], "2399009D2020")
            self.assertEqual(forward[jan]["package"], label)
        self.assertEqual(forward["4987051356125"]["yj"], "3999056M1026")
        self.assertEqual(forward["4987051356125"]["package"], "PTP 6カプセル×10")
        self.assertEqual(forward["4987058682036"]["package"], "PTP100錠")
        self.assertEqual(forward["4987058682036"]["yj"], "1172014F1027")
        self.assertEqual(forward["4987199324673"]["yj"], "2492423A1025")
        self.assertEqual(forward["4987199324673"]["package"], "10mL×1バイアル")


if __name__ == "__main__":
    unittest.main()
