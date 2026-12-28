"""Validate both JAN lookup directions without printing record contents in CI."""
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import unicodedata
import unittest


IDENTITY = {"name", "maker", "seller", "spec"}
YJ = re.compile(r"(?:[0-9][A-Z0-9]{11}|X[0-9]{5})")
UNEXPECTED = re.compile(r"://|www\.|\.(?:xlsx?|csv|pdf)\b|出典|照合元|マスター?[(]|[A-Z]+_[0-9]{4,}_|[\x00-\x08\x0b\x0c\x0e-\x1f]", re.I)


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("JAN索引にキーの重複があります")
    return result


def public_text(key, value):
    return (isinstance(value, str) and (key == "seller" or bool(value.strip()))
            and not UNEXPECTED.search(unicodedata.normalize("NFKC", value)))


# The shipping app requires these three fields. They describe this distribution only.
DISTRIBUTION = {"checked", "version", "source"}


def valid_distribution(record):
    if (record.get("source") != "https://kyokyu-navi.jp/"
            or record.get("version") != "配信形式1（索引検査日）"):
        return False
    try:
        return date.fromisoformat(record["checked"]).isoformat() == record["checked"]
    except (TypeError, ValueError, KeyError):
        return False


class PublicJanIndexTests(unittest.TestCase):
    def test_lookup_shape_and_bidirectional_packaging(self):
        directory = Path(__file__).resolve().parents[1] / "barcode-index"
        manifest = json.loads((directory / "manifest.json").read_bytes(), object_pairs_hook=unique_object)
        self.assertTrue(set(manifest) == {"schema", "shards", "items", "yj_codes"})
        self.assertEqual(manifest["schema"], 1)
        verified = set()
        self.assertIsInstance(manifest["yj_codes"], list)
        forward = {}
        reverse = {}
        item_codes = set()
        filenames = {"manifest.json"}

        def read_bucket(filename, prefix):
            self.assertTrue(bool(re.fullmatch(prefix + r"[0-9a-f]{64}\.json", filename)))
            payload = (directory / filename).read_bytes()
            self.assertEqual(filename, prefix + hashlib.sha256(payload).hexdigest() + ".json")
            filenames.add(filename)
            return json.loads(payload, object_pairs_hook=unique_object)

        for bucket, filename in manifest["shards"].items():
            self.assertTrue(bool(re.fullmatch("[0-9]{2}", bucket)))
            for jan, record in read_bucket(filename, bucket + "-").items():
                self.assertRegex(jan, r"^(?:45|49)[0-9]{11}$")
                checksum = sum(int(digit) * (3 if offset % 2 else 1) for offset, digit in enumerate(jan))
                self.assertEqual(checksum % 10, 0)
                self.assertEqual(jan[-3:-1], bucket)
                self.assertTrue(jan not in forward)
                self.assertTrue(set(record) == IDENTITY | {"yj", "package"} | DISTRIBUTION)
                self.assertTrue(valid_distribution(record))
                verified.add(record["checked"])
                self.assertTrue(all(public_text(k, v) for k, v in record.items() if k not in DISTRIBUTION))
                self.assertTrue(bool(YJ.fullmatch(record["yj"])))
                forward[jan] = record

        for bucket, filename in manifest["items"].items():
            self.assertTrue(bool(re.fullmatch("[0-9]{2}", bucket)))
            for yj, item in read_bucket(filename, "yj-" + bucket + "-").items():
                self.assertTrue(bool(YJ.fullmatch(yj)) and yj not in item_codes)
                value = 0
                for ch in yj:
                    value = (value * 31 + ord(ch)) % 32
                self.assertEqual(bucket, f"{value:02d}")
                item_codes.add(yj)
                self.assertTrue(set(item) == IDENTITY | {"boxes"})
                boxes = item.pop("boxes")
                self.assertTrue(isinstance(boxes, list) and len(boxes) > 0)
                for box in boxes:
                    self.assertTrue(set(box) == {"jan", "package"} | DISTRIBUTION)
                    self.assertTrue(valid_distribution(box))
                    jan = box["jan"]
                    self.assertTrue(isinstance(jan, str) and jan not in reverse)
                    reverse[jan] = dict(item, yj=yj, **{k: v for k, v in box.items() if k != "jan"})

        self.assertEqual(len(verified), 1)
        self.assertTrue(item_codes == set(manifest["yj_codes"]))
        self.assertEqual(len(item_codes), len(manifest["yj_codes"]))
        self.assertTrue(forward == reverse, "JANと品目・包装の対応が一致しません")
        self.assertTrue(filenames == {p.name for p in directory.iterdir()})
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

    def test_only_this_distribution_and_a_valid_date_are_allowed(self):
        record = dict(checked="2026-01-01", version="配信形式1（索引検査日）", source="https://kyokyu-navi.jp/")
        self.assertTrue(valid_distribution(record))
        for change in (dict(source="https://example.invalid/"), dict(source=""), dict(version="other"),
                       dict(checked="2026-02-29"), dict(checked=None)):
            self.assertFalse(valid_distribution(record | change))

    def test_duplicate_keys_and_unexpected_values_are_rejected(self):
        with self.assertRaises(ValueError):
            json.loads('{"a":1,"a":2}', object_pairs_hook=unique_object)
        for value in ("", "  ", None, 1, {}, "https：／／example.invalid", "資料.xlsx", "出典"):
            self.assertFalse(public_text("package", value))
        self.assertTrue(public_text("seller", ""))
        self.assertTrue(public_text("package", "PTP100錠"))


if __name__ == "__main__":
    unittest.main()
