"""Editorial section rendering and 2027 price-revision publication contract."""
import copy
import json
import unittest
from html.parser import HTMLParser
from pathlib import Path

from generate_curated_pages import topic_page, topic_sections_html
from validate_shared_content import valid_topic_sections


class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scopes = []
        self.captions = 0

    def handle_starttag(self, tag, attrs):
        if tag == "th":
            self.scopes.append(dict(attrs).get("scope"))
        if tag == "caption":
            self.captions += 1


class EditorialSectionsTests(unittest.TestCase):
    def setUp(self):
        self.section = {
            "heading": "基準 <script>",
            "paragraphs": ["説明 <img src=x onerror=alert(1)>"],
            "table": {"caption": "対象 & 基準", "headers": ["区分", "乖離率"],
                      "rows": [["長期収載品", "2.2％超"], ["後発品", "4.4％超"]]},
            "after": ["等号を含まない < という意味"]
        }

    def test_text_is_escaped_and_table_has_accessible_headers(self):
        self.assertTrue(valid_topic_sections([self.section]))
        output = topic_sections_html([self.section])
        self.assertNotIn("<script>", output)
        self.assertNotIn("<img ", output)
        self.assertIn("&lt;script&gt;", output)
        self.assertIn("対象 &amp; 基準", output)
        table = Tables()
        table.feed(output)
        self.assertEqual(table.captions, 1)
        self.assertEqual(table.scopes, ["col", "col", "row", "row"])

    def test_invalid_editorial_tables_are_rejected(self):
        invalid = []
        for key, value in (("heading", ""), ("paragraphs", [""]), ("after", "text")):
            section = copy.deepcopy(self.section)
            section[key] = value
            invalid.append([section])
        for key, value in (("caption", ""), ("headers", ["one"]), ("rows", [["incomplete"]])):
            section = copy.deepcopy(self.section)
            section["table"][key] = value
            invalid.append([section])
        invalid.extend([None, {}, [], [{"heading": "empty"}]])
        for sections in invalid:
            with self.subTest(sections=sections):
                self.assertFalse(valid_topic_sections(sections))

    def test_published_article_uses_the_existing_topic_page_and_sources(self):
        root = Path(__file__).resolve().parents[1]
        topics = json.loads((root / "industry_topics.json").read_text(encoding="utf-8"))["topics"]
        articles = [topic for topic in topics if topic["slug"] == "drug-price-revision-2027-20261224"]
        self.assertEqual(len(articles), 1)
        topic = articles[0]
        self.assertTrue(valid_topic_sections(topic["sections"]))
        output = topic_page(topic, [], set(), {}, topic["updated_at"])
        self.assertIn('topics/drug-price-revision-2027-20261224.html', output)
        self.assertIn("骨子（案）", output)
        self.assertIn("一律の値下げ率ではありません", output)
        self.assertIn("掲載・更新日は12月24日", output)
        self.assertIn('href="../"', output)
        table = Tables()
        table.feed(output)
        self.assertEqual(table.captions, 1)
        self.assertEqual(table.scopes.count("row"), 5)
        for source in [topic["source"], *topic["sources"]]:
            self.assertIn(source["url"], output)


if __name__ == "__main__":
    unittest.main()
