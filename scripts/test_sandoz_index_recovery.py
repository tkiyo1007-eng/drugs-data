"""Offline checks for the Sandoz Japan host migration and listing-only hints."""
import datetime as dt
import json
from pathlib import Path
import unittest

from test_manufacturer_bulletins import NOW, PDF, Transport, mod, registry


OLD = 'https://www.sandoz.jp/medical/product-notice/?tab=tab2'
INDEX = 'https://www.sandoz.com/jp-ja/medical/product-notice/?tab=tab2'
ROBOTS = 'https://www.sandoz.com/robots.txt'
CMS = 'https://sandoz-jp.cms.sandoz.com'
DOCS = CMS + '/sites/default/files/Media%20Documents/'
EMPTY = {'schema_version': 1, 'notices': []}


def transport():
    table = f'''<table>
        <tr><td>2026/10/14</td><td>試験用錠 出荷停止（
          <a href="{DOCS}hcp.pdf">医療関係者様向け</a>・
          <a href="{DOCS}trade.pdf">特約店様向け</a>）</td></tr>
        <tr><td>2026/10/14</td><td><a href="{DOCS}hcp.pdf">試験用錠 出荷停止</a></td></tr>
        <tr><td>2026/10/11</td><td><a href="{DOCS}three.pdf">別の錠剤 限定出荷</a></td></tr>
        <tr><td>2026/10/10</td><td><a href="{DOCS}four.pdf">別の散剤 出荷停止</a></td></tr>
        <tr><td>2026/10/14</td><td><a href="https://other.test/a.pdf">対象外 出荷停止</a></td></tr>
    </table>'''
    data = json.dumps({'props': {'pageProps': {'table': table}}})
    html = f'<script type="application/json" id="__NEXT_DATA__">{data}</script>'.encode()
    http = Transport()
    http.responses.update({
        ROBOTS: (200, b'User-agent: *\nAllow: /\nDisallow: /*/api/\n', None),
        INDEX: (200, html, None),
        CMS + '/robots.txt': (200, b'User-agent: *\nDisallow: /\nAllow: /sites/*.pdf', None),
        DOCS + 'hcp.pdf': (200, PDF, None),
    })
    return http


class SandozRecoveryTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / 'manufacturer_feed_sources.json'
        self.config = json.loads(path.read_text(encoding='utf-8'))
        self.source = next(s for s in self.config['sources'] if s['id'] == 'sandoz')
        self.config['sources'] = [self.source]

    def test_new_japanese_index_keeps_restricted_cms_scope(self):
        self.assertEqual(self.source['index_url'], INDEX)
        self.assertEqual(self.source['parser'], 'sandoz_next')
        self.assertTrue(mod.in_scope(INDEX, self.source['index_scope']))
        self.assertFalse(mod.in_scope('https://www.sandoz.com/jp-ja/medical/', self.source['index_scope']))
        self.assertTrue(mod.in_scope(DOCS + 'hcp.pdf', self.source['document_scope']))
        self.assertFalse(mod.in_scope(CMS + '/sites/other.pdf', self.source['document_scope']))

    def test_migration_checks_new_host_once_and_preserves_historical_item(self):
        earlier = (NOW - dt.timedelta(hours=1)).isoformat()
        last_success = (NOW - dt.timedelta(days=5)).isoformat()
        previous = {
            'schema_version': 1,
            'sources': [{'id': 'sandoz', 'maker': 'サンド', 'index_url': OLD, 'status': 'failed',
                         'last_attempt_at': earlier, 'last_success_at': last_success,
                         'error': 'robots取得失敗 HTTP 301。許可未確認', 'skipped': 'daily_index_limit'}],
            'items': [{'id': 'historic', 'maker': 'サンド', 'source_id': 'sandoz',
                       'url': DOCS + 'history.pdf', 'title': '過去の供給案内', 'posted_at': '2026-10-08',
                       'first_seen': last_success, 'last_seen': last_success,
                       'review_status': 'needs_review', 'notice_ids': []}],
        }
        http = transport()
        result = mod.collect(self.config, EMPTY, previous, now=NOW, transport=http)
        source = result['sources'][0]
        self.assertEqual(source['index_url'], INDEX)
        self.assertEqual(source['last_success_at'], NOW.isoformat())
        self.assertFalse(source.get('error'))
        self.assertFalse(source.get('skipped'))
        self.assertEqual(source['latest_listing_date'], '2026-10-14')
        self.assertEqual(source['recent_unregistered_links'], 3)
        self.assertEqual([(i['id'], i['title']) for i in result['items']], [('historic', '過去の供給案内')])
        self.assertFalse(result['drafts'])
        self.assertNotIn('試験用錠', json.dumps(result, ensure_ascii=False))
        again = mod.collect(self.config, EMPTY, result, now=NOW + dt.timedelta(hours=1), transport=http)
        self.assertEqual([u for u, _ in http.calls], [ROBOTS, INDEX])
        self.assertEqual(again['sources'][0]['recent_unregistered_links'], 3)

    def test_registered_pdf_is_checked_and_excluded_from_unregistered_count(self):
        reg = registry(url=DOCS + 'hcp.pdf')
        reg['notices'][0]['maker'] = 'サンド'
        http = transport()
        result = mod.collect(self.config, reg, now=NOW, transport=http)
        self.assertEqual(result['sources'][0]['recent_unregistered_links'], 2)
        self.assertEqual([(i['url'], i['review_status']) for i in result['items']],
                         [(DOCS + 'hcp.pdf', 'confirmed')])
        self.assertEqual([u for u, _ in http.calls if u.endswith('.pdf')], [DOCS + 'hcp.pdf'])
        self.assertNotIn('trade.pdf', json.dumps(result['drafts']))

    def test_new_index_respects_robots_and_never_follows_redirects(self):
        for response in [(301, b'', 'https://other.test/robots.txt'),
                         (200, b'User-agent: *\nDisallow: /jp-ja/medical/', None)]:
            with self.subTest(response=response):
                http = transport()
                http.responses[ROBOTS] = response
                result = mod.collect(self.config, EMPTY, now=NOW, transport=http)
                self.assertEqual(result['sources'][0]['status'], 'failed')
                self.assertEqual([u for u, _ in http.calls], [ROBOTS])
                self.assertFalse(result['items'])

    def test_failed_followup_does_not_reuse_counts_as_fresh(self):
        current = mod.collect(self.config, EMPTY, transport=transport(), now=NOW)
        sources = {self.source['maker']: self.source}
        today = NOW.date().isoformat()
        summary = mod.source_diagnostics(current, [], sources, today)
        self.assertTrue(any('3本' in line and INDEX in line for line in summary))
        later = NOW + dt.timedelta(days=1)
        http = transport()
        http.responses[INDEX] = (200, b'<html>no data</html>', None)
        failed = mod.collect(self.config, EMPTY, current, transport=http, now=later)
        self.assertEqual(failed['sources'][0]['status'], 'failed')
        self.assertNotIn('recent_unregistered_links', failed['sources'][0])
        summary = mod.source_diagnostics(failed, [], sources, later.date().isoformat())
        self.assertTrue(any('一覧未確認' in line and today in line for line in summary))
        self.assertFalse(any('3本' in line for line in summary))
