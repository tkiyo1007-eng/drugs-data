"""One reviewed manufacturer notice per day; no medical inference or backlog."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import os
import subprocess
import re
from collections import Counter
import fetch_manufacturer_bulletins as feeds
from validate_manufacturer_notices import companion_document_errors
import urllib.request
from pathlib import Path

SITE = 'https://kyokyu-navi.jp/'

def sources_by_maker(base):
    config = feeds.validate_config(json.loads((base / 'manufacturer_feed_sources.json').read_text()))
    return {s['maker']: s for s in config['sources']}


def document_blocker(n, bulletins, sources, day):
    manual = n.get('collection_mode') == 'manual'
    if 'collection_mode' in n and not manual:
        return '不明な登録区分'
    if manual and not feeds.manual_pdf_allowed(n, sources.get(n['maker'])):
        return '手動登録の自動取得許可なし'
    definition = sources.get(n['maker'], {})
    paired = 'companion_document' in n
    documents = [n]
    if paired:
        companion = n['companion_document']
        if not all(feeds.in_scope(doc['url'], definition.get('document_scope', [])) for doc in (n, companion)):
            return '併記する原典の登録内容を要確認'
        documents.append(companion)
    for doc in documents:
        if feeds.normalized_url(doc['url']) == definition.get('monitor_pdf_url'):
            return '改訂監視専用のPDF'
        reason = check_blocker(doc, n['maker'], bulletins, day, strict=manual or paired)
        if reason:
            return reason
    if manual:
        return None
    url = feeds.normalized_url(n['url'])
    for item in bulletins['items']:
        if item.get('url') != url or item.get('maker', n['maker']) != n['maker']:
            continue
        if item.get('hash_status') == 'daily_limit': return 'PDF照合の日次上限'
        if (item.get('review_status') == 'confirmed' and item.get('sha256') == n['sha256']
                and n['id'] in item.get('notice_ids', [n['id']])
                and feeds.iso_day(item.get('document_checked_at')) == day):
            return None
    return '当日の登録原文との一致を確認できず'


def check_blocker(doc, maker, bulletins, day, *, strict):
    url = feeds.normalized_url(doc['url'])
    checks = [c for c in bulletins.get('document_checks', [])
              if c.get('maker') == maker and c.get('url') == url
              and feeds.iso_day(c.get('checked_at')) == day]
    if len(checks) > 1:
        return '照合記録の重複'
    if checks:
        check = checks[0]
        if check.get('purpose') == 'revision_only':
            return '改訂監視専用のPDF'
        if check.get('status') != 'ok':
            return feeds.failure_type(check.get('error', ''))
        if check.get('sha256') != doc['sha256']:
            return '原文変更・再確認待ち'
    if strict:
        if not checks: return '当日PDF未照合（日次枠・登録時刻等）'
        if checks[0].get('robots_status') != 'ok': return 'robots許可未確認・拒否'
    return None


def notice_text(n):
    if n.get('x_text'):
        return n['x_text']
    issuer = n.get('source_issuer') or n['maker']
    names = list(dict.fromkeys(t['product_name'] for t in n['targets']))
    product = names[0] + (' ほか' if len(names) > 1 else '')
    if any(not v.strip() or re.search(r'[\r\n@]|https?://', v, re.I) for v in [issuer, product]):
        return None
    return (f"【メーカー公式案内】{issuer}\n{product}\n公式掲載日 {n['listed_at']}\n"
            f"原文▶ {feeds.normalized_url(n['url'])}")


def build(base, log, today, finalize):
    skip = lambda reason: {'action': 'skip', 'kind': 'manufacturer', 'reason': reason}
    try:
        policy = json.loads((base / 'manufacturer_posting_policy.json').read_text())
        notices = json.loads((base / 'manufacturer_notices.json').read_text())['notices']
        bulletins = json.loads((base / 'manufacturer_bulletins.json').read_text())
    except (OSError, ValueError, KeyError): return skip('メーカー速報の検証済みデータを取得できません')
    if policy.get('enabled') is not True: return skip('メーカー速報配信は無効です')
    if (type(policy.get('max_posts_per_day')) is not int or policy['max_posts_per_day'] != 1
            or type(policy.get('max_attempts_per_month')) is not int or policy['max_attempts_per_month'] != 31
            or policy.get('estimated_usd_per_post_with_url') != '0.20'
            or policy.get('estimated_monthly_cap_usd') != '6.20'): return skip('承認した配信上限と一致しません')
    history = [p for p in log['posted'] if p.get('kind') == 'manufacturer']
    month = today.strftime('%Y-%m')
    if any(p.get('post_day') == today.isoformat() for p in history): return skip('本日のメーカー速報は投稿済み、または結果確認待ちです')
    if sum(str(p.get('post_day', '')).startswith(month) for p in history) >= 31: return skip('月31件の追加費用上限に到達しています')
    if any(p.get('state') == 'pending' for p in history): return skip('前回の投稿結果が未確定のため自動再投稿しません')
    day = today.isoformat()
    checked = feeds.iso_day(bulletins.get('checked_at'))
    if not checked: return skip('速報の収集試行日が不正です')
    if checked != day: return skip(f'当日の原典確認を取得できません（収集日 {checked}、判定日 {day}）')
    try:
        sources = sources_by_maker(base)
    except (OSError, ValueError, TypeError, KeyError):
        sources = {}
    if companion_document_errors(notices):
        return skip('併記する原典の重複または登録内容を要確認')
    already = {str(p.get('document_key', '')).split(':')[-1] for p in history}
    already.update(p['companion_sha256'] for p in history if p.get('companion_sha256'))
    priority = {'recall': 0, 'stopped': 1, 'limited': 2, 'resumption_planned': 3, 'resumed': 4, 'discontinued': 5}
    reasons = Counter()
    recent = [n for n in notices if feeds.recent_listing(n.get('listed_at'), today)]
    latest = max((n['listed_at'] for n in notices if feeds.valid_date(n.get('listed_at'))
                  and n['listed_at'] <= day), default='不明')
    diagnostics = [f'原文確認済みの登録 {len(notices)}件、登録分の最新掲載日 {latest}、掲載から3日以内 {len(recent)}件']
    diagnostics.extend(feeds.source_diagnostics(bulletins, notices, sources, day))
    # The Sandoz index publishes counts only, never double count its archived items.
    other = sum(feeds.recent_listing(i.get('posted_at'), today) and i.get('source_id') != 'sandoz'
                and i.get('review_status') == 'needs_review' for i in bulletins['items'])
    diagnostics.append(f'サンド以外の保存候補で同期間に要確認 {other}件（未確認の見出しは投稿しません）')
    for n in sorted(recent, key=lambda n: (priority.get(n.get('event_type'), 9), str(n.get('id')))):
        if not n.get('targets') or any(t.get('archived_from_csv_at') for t in n['targets']):
            reasons['対象品目の再確認待ち'] += 1
            continue
        if not feeds.valid_date(n.get('verified_at')) or n['verified_at'] > day:
            reasons['原文確認日が不正'] += 1
            continue
        if n.get('observed_source_sha256', n['sha256']) != n['sha256']:
            reasons['原文変更・再確認待ち'] += 1
            continue
        companion = n.get('companion_document')
        if n['sha256'] in already or (companion and companion['sha256'] in already):
            reasons['同じ原文を配信済み'] += 1
            continue
        blocker = document_blocker(n, bulletins, sources, day)
        if blocker:
            reasons[blocker] += 1
            continue
        text = notice_text(n)
        if not text:
            reasons['掲載文面の再確認待ち'] += 1
            continue
        page_url = SITE + 'items/' + n['targets'][0]['yj_code'] + '.html'
        plan = finalize({'kind': 'manufacturer', 'key': 'manufacturer:' + day + ':' + n['id'],
                         'post_day': day, 'document_key': n['id'] + ':' + n['sha256'], 'notice_id': n['id'],
                         'source_url': n['url'], 'source_sha256': n['sha256'], 'maker': n['maker'],
                         'manual': n.get('collection_mode') == 'manual',
                         'url': page_url, 'text': text + '\nサイトの補足▶ ' + page_url})
        if plan['action'] == 'post':
            if companion:
                plan['companion_document'] = companion
            return {**plan, 'diagnostics': diagnostics}
        reasons[plan['reason']] += 1
    reason = '、'.join(f'{k} {v}件' for k, v in reasons.items()) or '掲載から3日以内の登録済み案内がありません'
    return {**skip(reason), 'diagnostics': diagnostics}


def verify_published(item, fetch=None):
    def download(url):
        request = urllib.request.Request(url, headers={'User-Agent': 'DrugSupplyNavi-source-verification/1.0'})
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read(10 * 1024 * 1024 + 1)
        if len(body) > 10 * 1024 * 1024: raise ValueError('source is too large')
        return body
    live = fetch is None
    fetch = fetch or download
    manifest_url = SITE + 'public-data-manifest.json'
    before = fetch(manifest_url)
    manifest = json.loads(before)
    for name in ['manufacturer_notices.json', 'manufacturer_bulletins.json']:
        body = Path(name).read_bytes()
        entry = manifest['files'][name]
        if hashlib.sha256(body).hexdigest() != entry['sha256'] or len(body) != entry['bytes']:
            raise ValueError('公開artifactと投稿計画のメーカー情報が一致しません')
    page = fetch(item['url'])
    documents = [(item['source_url'], item['source_sha256'])]
    paired = 'companion_document' in item
    if paired:
        companion = item['companion_document']
        documents.append((companion['url'], companion['sha256']))
    if any(sha.encode() not in page for _, sha in documents):
        raise ValueError('公開品目ページに今回の原典確認情報がありません')
    if live:
        definition = sources_by_maker(Path('.')).get(item['maker'])
        if definition is None: raise ValueError('原典の自動取得許可を確認できません')
        reader = feeds.Reader()
    for url, sha in documents:
        if live:
            source, _ = reader.get(url, definition, document=True, require_robots=paired or item['manual'])
        else:
            source = fetch(url)
        if hashlib.sha256(source).hexdigest() != sha:
            raise ValueError('原典が変更されたため再確認が必要です')
    if fetch(manifest_url) != before: raise ValueError('検査中に公開artifactが切り替わりました')

def reserve_remote(log_path):
    """No POST until a durable pending record exists on main."""
    if os.environ.get('GITHUB_ACTIONS') != 'true' or log_path.resolve() != Path('x_post_log.json').resolve():
        raise RuntimeError('実投稿の予約保存は承認済みGitHub Actions内だけで実行します')
    def git(*args):
        return subprocess.run(['git', *args], capture_output=True, check=True, text=True).stdout.strip()
    if git('branch', '--show-current') != 'main': raise RuntimeError('投稿予約はmain以外へ保存しません')
    git('config', 'user.name', 'github-actions[bot]')
    git('config', 'user.email', 'github-actions[bot]@users.noreply.github.com')
    git('add', '--', 'x_post_log.json')
    git('commit', '-m', 'メーカー速報の送信予約（結果未確認時の再送を防止）')
    git('pull', '--rebase', 'origin', 'main')
    git('push', 'origin', 'HEAD:main')
