import copy
import json
import unittest
from pathlib import Path

from generate_item_pages import load_csv, matching_manufacturer_notices, movicol_pack


class MovicolDetailTest(unittest.TestCase):
    def test_reviewed_pack_only(self):
        root = Path(__file__).resolve().parents[1]
        notices = json.loads((root / 'manufacturer_notices.json').read_text())['notices']
        for row in load_csv(root / 'drugs_app_ready.csv'):
            if row['YJコード'] not in ('2359110B1037', '2359110B2025'):
                continue
            matches = matching_manufacturer_notices(row, notices, {})
            reviewed = copy.deepcopy(row)
            reviewed['供給状況'] = '②限定出荷' if row['YJコード'].endswith('1037') else '⑤供給停止'
            third = [m for m in matches if 'third-202612' in m['notice']['id']]
            self.assertEqual(len(third), 1)
            self.assertIsNotNone(movicol_pack(reviewed, third, {}))
            self.assertIsNone(movicol_pack(reviewed, [dict(third[0], source_changed=True)], {}))
            self.assertIsNone(movicol_pack(row, matches, None))
            self.assertIsNone(movicol_pack(dict(row, 販売メーカー="別会社"), matches, {}))
            self.assertIsNone(movicol_pack(dict(row, 供給状況="①通常出荷"), matches, {}))
            self.assertIsNone(movicol_pack(row, matches + matches, {}))
            for field in ('sha256', 'url'):
                invalid = copy.deepcopy(matches)
                for m in invalid:
                    m['notice'][field] = 'changed'
                self.assertIsNone(movicol_pack(row, invalid, {}))
            for m in matches:
                m['target']['packages'] = [{'package': '別包装'}]
            self.assertIsNone(movicol_pack(row, matches, {}))
