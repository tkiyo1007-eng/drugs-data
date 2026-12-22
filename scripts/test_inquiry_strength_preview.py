"""同じ品目・規格・剤形だけを比較候補、検索導線、変更表示に使う。"""
import tempfile
import unittest
from pathlib import Path

from generate_item_pages import (
    latest_changes_by_key, other_strength_links, page_html, strength_groups, verified_transitions,
)
from preview_strengths import candidate, preview


def item(n, name="試験錠", status="①通常出荷"):
    return {"YJコード": f"1234567F{n:04d}", "商品名": f"{name}{n}mg「ABC」", "規格": f"{n}mg1錠",
            "一般名": "試験成分", "供給状況": status, "製造メーカー": "製造社", "販売メーカー": "販売社"}


class InquiryTests(unittest.TestCase):
    def setUp(self):
        self.rows = [item(5), item(10), item(20), item(30, "試験OD錠")]
        self.keys = [r["YJコード"] for r in self.rows]
        self.label = "試験「ABC」"

    def test_draft_uses_one_exact_group_and_preserves_supplied_scope(self):
        definition, rows = candidate(self.rows, self.keys[:1], self.label)
        self.assertEqual(self.rows[:3], rows)
        self.assertEqual(definition[-1][self.keys[2]], ("錠20mg", "20mg1錠"))
        _, selected = candidate(self.rows, [self.keys[2], self.keys[0]], self.label)
        self.assertEqual([self.rows[0], self.rows[2]], selected)

    def test_cross_form_house_duplicate_and_inconsistent_rows_rejected(self):
        for keys in ([self.keys[0], self.keys[3]], [self.keys[0]] * 2, ["1234567"], []):
            with self.assertRaises(ValueError):
                candidate(self.rows, keys, self.label)
        for label in ("試験", "試「ABC」", "試験「別社」"):
            with self.assertRaises(ValueError):
                candidate(self.rows, self.keys[:1], label)
        for invalid in ([*self.rows, self.rows[0]], [self.rows[0], dict(self.rows[1], 製造メーカー="他社")],
                        [self.rows[0], dict(self.rows[1], 販売メーカー="")],
                        [self.rows[0], dict(self.rows[1], 供給状況="通常出荷予定")]):
            with self.assertRaises(ValueError):
                candidate(invalid, self.keys[:1], self.label)

    def test_local_preview_without_tracking_publication_or_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp)
            (site / "version.json").write_text('{"version":202612221913,"mhlw_excel_date":"2026-12-22"}')
            (site / "featured_products.json").write_text('{"products":[]}')
            (site / "manufacturer_notices.json").write_text('{"schema_version":1,"notices":[]}')
            (site / "manufacturer_bulletins.json").write_text('{"schema_version":1,"items":[]}')
            (site / "drugs_app_ready.csv").write_text(
                ",".join(self.rows[0]) + "\n" + "\n".join(",".join(r.values()) for r in self.rows))
            files = sorted(site.iterdir())
            html = preview(site, self.keys[:1], self.label, "test-drug")
            self.assertIn("noindex,nofollow", html)
            self.assertIn("2026-12-22", html)
            self.assertIn(self.keys[0], html)
            self.assertNotIn(self.keys[3], html)
            self.assertNotIn("<script", html)
            self.assertNotIn("goatcounter", html)
            self.assertEqual(sorted(site.iterdir()), files)
            for slug in ("pentasa", "../escape", ""):
                with self.assertRaises(ValueError):
                    preview(site, self.keys[:1], self.label, slug)

    def test_no_dangling_or_duplicate_dose_links(self):
        groups = strength_groups(self.rows, set(self.keys))
        links = other_strength_links(groups[self.keys[0]], set(self.keys[:2]))
        self.assertEqual(1, links.count('href="'))
        self.assertIn(f'href="../#item={self.keys[2]}"', links)
        self.assertIn("20mg", links)
        self.assertNotIn(self.keys[3], links)
        self.assertFalse(other_strength_links(groups[self.keys[0]], set(self.keys)))

    def changes(self, **updates):
        event = {"date": "2026/12/19", "yj": self.keys[0], "name": self.rows[0]["商品名"],
                 "from": "⑤供給停止", "to": "①通常出荷"}
        event.update(updates)
        latest = latest_changes_by_key([event], {row["YJコード"]: row for row in self.rows})
        return verified_transitions(self.rows, latest, "2026-12-22")

    def test_detection_is_not_a_package_status_or_a_release_date(self):
        change = self.changes()[self.keys[0]]
        self.assertEqual(("2026-12-19", "供給停止", "通常出荷"), change)
        page = page_html(self.rows[0], self.keys[0], "ok", "2026-12-22", [], set(self.keys), transition=change)
        self.assertIn("供給停止 → 通常出荷", page)
        self.assertIn("2026-12-19</time> 検知", page)
        self.assertNotIn("2026-12-19から出荷再開", page)
        for updates in ({"date": "2026/11/21"}, {"date": "2026/12/23"}, {"name": "別製品"},
                        {"from": "①通常出荷"}, {"from": "限定出荷予定"}, {"to": "⑤供給停止"}):
            self.assertFalse(self.changes(**updates))
        self.rows.append(self.rows[0])
        self.assertFalse(self.changes())

    def test_reason_only_change_does_not_mark_a_new_restriction(self):
        self.rows[0]["供給状況"] = "②限定出荷（自社の事情）"
        self.assertFalse(self.changes(**{"from": "③限定出荷（他社品の影響）", "to": self.rows[0]["供給状況"]}))
