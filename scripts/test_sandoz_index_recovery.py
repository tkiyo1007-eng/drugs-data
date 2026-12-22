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
EMPTY_MESSAGE = '公式ページから供給案内を読み取れません（HTTP 200・一覧本文が空）'


def empty_index(**fields):
    page = dict(pageBlocks=[], pageAlias='medical/product-notice', nid='', paywall=False,
                paywallNotice=False, paywallRoles='', paywallText='', isPinProtectionEnabled=False,
                pinProtectionFallbackPageUrl='/', surrogateKey='',
                renderHcpModalPopUp={}, isInvalidToken=False, isHomepage=False, seoData={'title': '', 'canonical': ''})
    page.update(fields)
    return dict(props={'pageProps': page}, page='/[...slug]', locale='jp-ja', isFallback=False,
                query={'tab': 'tab2', 'slug': ['medical', 'product-notice']})


def render(data):
    return f'<script type="application/json" id="__NEXT_DATA__">{json.dumps(data)}</script>'.encode()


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

    def test_only_empty_public_listing_is_retryable(self):
        for data in [empty_index(), empty_index(paywallRoles=[])]:
            with self.assertRaises(mod.EmptySandozPage) as failure:
                mod.parse_index(render(data), self.source)
            self.assertEqual(str(failure.exception), EMPTY_MESSAGE)

    def test_confirmation_or_changed_page_is_not_an_empty_listing(self):
        variants = [empty_index(**{key: value}) for key, value in [
            ('nid', '7'), ('pageAlias', 'medical/login'), ('paywall', True),
            ('paywallRoles', ['specialist']), ('paywallNotice', True), ('paywallText', '医療関係者限定'),
            ('renderHcpModalPopUp', {'show': True}), ('isPinProtectionEnabled', True),
            ('isInvalidToken', True), ('isHomepage', True), ('pageBlocks', [{}]),
            ('pageBlocks', None), ('loginRequired', True), ('redirect', '/login'),
            ('seoData', {'title': '認証', 'canonical': '/login'})]]
        variants.extend([dict(empty_index(), **{key: value}) for key, value in [
            ('locale', 'en'), ('page', '/login'), ('isFallback', True), ('err', {'statusCode': 403}),
            ('query', {'slug': ['different-page'], 'tab': 'tab2'})]])
        redirect = empty_index()
        redirect['props']['__N_REDIRECT'] = '/login'
        variants.append(redirect)
        for data in variants:
            with self.subTest(data=data):
                try:
                    self.assertEqual(mod.parse_index(render(data), self.source), [])
                except mod.CollectionError as error:
                    self.assertNotIsInstance(error, mod.EmptySandozPage)

    def test_other_body_or_access_gate_is_not_retryable(self):
        missing = {'props': {'pageProps': {'pageBlocks': []}}}
        self.assertEqual(mod.parse_index(render(missing), self.source), [])
        for markup in [b'<table><tr><td>new format</td></tr></table>', b'<input type="password">',
                       b'<META HTTP-EQUIV="refresh" content="0;url=/login">']:
            with self.subTest(markup=markup):
                self.assertEqual(mod.parse_index(markup + render(empty_index()), self.source), [])
        for other in [dict(self.source, id='another'), dict(self.source, index_url=OLD)]:
            self.assertEqual(mod.parse_index(render(empty_index()), other), [])

    def test_small_fragment_does_not_replace_good_daily_count(self):
        good = mod.collect(self.config, EMPTY, transport=transport(), now=NOW)
        before = dict(good["sources"][0])
        http = transport()
        table = f'<table><tr><td>2026/10/14</td><td><a href="{DOCS}x.pdf">錠 出荷調整</a></td></tr></table>'
        http.responses[INDEX] = (200, render({"props": {"pageProps": {"table": table}}}), None)
        current = mod.collect(self.config, EMPTY, good, transport=http, now=NOW + dt.timedelta(days=1))
        row = current["sources"][0]
        self.assertEqual(row["status"], "failed")
        self.assertIn("半数未満", row["error"])
        for field in ["count", "index_sha256", "last_success_at"]:
            self.assertEqual(row[field], before[field])

    def test_empty_or_undated_daily_listing_keeps_last_success_and_checks_only_once(self):
        good = mod.collect(self.config, EMPTY, transport=transport(), now=NOW)
        first = good['sources'][0]
        first['last_success_at'] = NOW.astimezone(dt.timezone.utc).isoformat()
        later = NOW + dt.timedelta(days=1)
        for raw in [render(empty_index()), render({'props': {'pageProps': {'table':
                f'<table><tr><td><a href="{DOCS}other.pdf">試験用錠 出荷調整</a></td></tr></table>'}}})]:
            with self.subTest(raw=raw):
                http = transport()
                http.responses[INDEX] = (200, raw, None)
                failed = mod.collect(self.config, EMPTY, good, now=later, transport=http)
                repeated = mod.collect(self.config, EMPTY, failed, now=later + dt.timedelta(hours=1), transport=http)
                self.assertEqual([u for u, _ in http.calls], [ROBOTS, INDEX])
                state = repeated['sources'][0]
                self.assertEqual(state['status'], 'failed')
                for key in ['last_success_at', 'index_sha256', 'count']:
                    self.assertEqual(state[key], first[key])
                for key in ['latest_listing_date', 'recent_unregistered_links']:
                    self.assertNotIn(key, state)
                summary = ' '.join(mod.source_diagnostics(repeated, [], {'サンド': self.source}, later.date().isoformat()))
                for text in ['一覧未確認', INDEX, '2026-10-14 02:00', '日本時間', '4本']:
                    self.assertIn(text, summary)
                self.assertNotIn('0本', summary)
                if raw == render(empty_index()):
                    self.assertEqual(state['error'], EMPTY_MESSAGE)
                    self.assertIn('HTTP 200・一覧本文が空', summary)
                self.assertFalse(repeated['drafts'])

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
