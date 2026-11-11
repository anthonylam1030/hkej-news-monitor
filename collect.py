"""HKEJ public metadata collector. No credentials, paywall or bot bypass."""
import csv
import json
import logging
import os
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

BASE = 'https://www.hkej.com'
HKT = ZoneInfo('Asia/Hong_Kong')
SOURCES = [('/dailynews/toc', 'daily_toc'), ('/dailynews/finnews', 'daily_finnews'),
           ('/instantnews/stock', 'instant_stock')]
ARTICLE = re.compile(r'^/(dailynews|instantnews)/[^/]+/article/(\d+)(?:/|$)')
MAX_ARTICLES = 180
MAX_DETAIL = 40  # Total requests bounded; unvisited articles remain explicitly unverified.
LOG = logging.getLogger('hkej')


def clean(value):
    return re.sub(r'\s+', ' ', value or '').strip()


def canonical(href):
    p = urlsplit(urljoin(BASE, href))
    match = ARTICLE.match(p.path)
    if p.scheme not in ('http', 'https') or p.hostname not in ('www.hkej.com', 'hkej.com') or not match:
        return None
    return match.group(2), urlunsplit(('https', 'www.hkej.com', p.path.rstrip('/'), '', ''))


def parse_date(value):
    value = clean(value)
    # An explicit year, month and day are required. Never infer from collection time.
    m = re.search(r'(20\d{2})[-/年](\d{1,2})[-/月](\d{1,2})(?:日)?(?:[T\s]+(\d{1,2}):(\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:?\d{2})?)?', value)
    if not m:
        return '', ''
    try:
        year, month, day = map(int, m.group(1, 2, 3))
        if m.group(4) is None:
            return datetime(year, month, day).date().isoformat(), 'date'
        dt = datetime(year, month, day, int(m.group(4)), int(m.group(5)), int(m.group(6) or 0))
        offset = m.group(7)
        if offset:
            dt = datetime.fromisoformat(dt.isoformat() + offset.replace('Z', '+00:00'))
        else:
            dt = dt.replace(tzinfo=HKT)
        return dt.astimezone(HKT).isoformat(), 'minute'
    except ValueError:
        return '', ''


def article_day(row):
    return row.get('publication_time', '')[:10]


def bot_block(title, text):
    # Require site-served evidence, not a bare status code.
    head = (title + ' ' + text[:2000]).lower()
    return any(x in head for x in ('verify you are human', 'checking your browser',
               'attention required! | cloudflare', 'sorry, you have been blocked',
               'performing security verification', 'just a moment...'))


def parse_listing(html, source):
    soup = BeautifulSoup(html, 'html.parser')
    found, duplicates = {}, 0
    # Prefer actual headline headings so image/recap anchors cannot replace titles.
    anchors = list(soup.select('h2 a[href], h3 a[href]')) + list(soup.select('a[href]'))
    for a in anchors:
        key = canonical(a.get('href', ''))
        title = clean(a.get_text(' ', strip=True))
        if not key or not (2 <= len(title) <= 240) or title in ('全文', '閱讀全文'):
            continue
        aid, url = key
        if aid in found:
            duplicates += 1
            continue
        summary = ''
        card = (a.find_parent(class_='news') or a.find_parent(class_='hkej_toc_cat_top_detail')
                or a.find_parent(class_='hkej_toc_listingAll_news2_2014'))
        if card:
            recap = card.select_one('.recap, .hkej_toc_cat_top_content, .hkej_toc_listingAll_news2_recap_2014')
            if recap:
                summary = clean(recap.get_text(' ', strip=True))
                summary = re.sub(r'\s*全文\s*$', '', summary).strip()
        found[aid] = dict(article_id=aid, title=title, url=url, source_sections=[source],
            publication_time='', publication_time_verified=False, publication_precision='',
            publication_evidence='', text_access='public_summary' if summary else 'headline_only',
            summary=summary, full_text_verified=False, article_access='not_checked',
            link_verified=False, http_status=None, error='')
    return list(found.values()), duplicates


def parse_article(html, visible_text, visible_body):
    soup = BeautifulSoup(html, 'html.parser')
    result = dict(publication_time='', publication_precision='', publication_evidence='',
                  article_access='headline_only', full_text_verified=False, public_excerpt='')
    for selector in ('meta[property="article:published_time"]', 'meta[name="datePublished"]',
                     'time[datetime]'):
        node = soup.select_one(selector)
        if node:
            value = node.get('content') or node.get('datetime') or ''
            date, precision = parse_date(value)
            if date:
                result.update(publication_time=date, publication_precision=precision,
                              publication_evidence=f'{selector}: {value}')
                break
    if not result['publication_time']:
        # Narrow article date elements; never use unrelated page/footer dates.
        for node in soup.select('#article-detail-wrapper #date, .article_date, .article-date, #article_date, #articleDate, .dateTime, .article_time'):
            raw = node.get_text(' ', strip=True)
            date, precision = parse_date(raw)
            if date:
                result.update(publication_time=date, publication_precision=precision,
                              publication_evidence=raw)
                break
    # Only the rendered public excerpt is retained; the subscriber gate is never opened.
    heading = soup.select_one('#article-title')
    if heading and '（節錄）' in visible_body:
        title = clean(heading.get_text(' ', strip=True))
        body = clean(visible_body)
        if title in body:
            excerpt = body.split(title, 1)[1].split('（節錄）', 1)[0]
            excerpt = excerpt.replace('放大圖片 / 顯示原圖', '').strip()
            result['public_excerpt'] = excerpt[:350]
    paywall = ('（節錄）' in visible_body or bool(re.search(r'訂戶\s*登入', visible_text))
               or any(x in visible_text for x in ('訂閱閱讀全文', '登入閱讀全文', '訂戶專享',
                  '訂戶專用', '訂戶全文', '請先登入', '請登入或訂閱', '訂閱後閱讀')))
    if paywall:
        result['article_access'] = 'login_or_paywall'
    elif (soup.select_one('meta[itemprop="isAccessibleForFree"][content="true"]')
          and len(clean(visible_body)) >= 100
          and not re.search(r'(\.\.\.|…|請登入|請訂閱)\s*$', clean(visible_body))):
        # Only rendered article body, never hidden scripts/JSON or listing descriptions.
        result.update(article_access='public_full_text', full_text_verified=True)
    elif clean(visible_body):
        result['article_access'] = 'public_summary'
    return result


def fetch(page, url):
    last = None
    status = None
    for attempt in range(2):
        try:
            response = page.goto(url, wait_until='domcontentloaded', timeout=20000)
            status = response.status if response else None
            text = page.locator('body').inner_text(timeout=5000)
            if bot_block(page.title(), text):
                return status, '', text, 'bot_restriction'
            if status == 429:
                return status, '', text, 'rate_limited'  # No immediate retry.
            if status and status < 400:
                return status, page.content(), text, ''
            last = f'HTTP {status}'
            if status is None or status < 500:
                break
        except Exception as exc:
            # Do not log cookies or request headers.
            last = type(exc).__name__ + ': ' + str(exc).splitlines()[0][:180]
        if attempt == 0:
            time.sleep(2)
    return status, '', '', last or 'no_response'


def write_output(out, payload):
    (out / 'latest.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    fields = ['article_id', 'title', 'url', 'source_sections', 'publication_time',
              'publication_time_verified', 'publication_precision', 'publication_evidence',
              'text_access', 'summary', 'full_text_verified', 'article_access', 'link_verified',
              'http_status', 'error', 'fetched_at_utc']
    with (out / 'latest.csv').open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        for row in payload['articles']:
            writer.writerow({**row, 'source_sections': '|'.join(row['source_sections'])})
    lines = ['# HKEJ public news collection', '',
             f"Collected: {payload['fetched_at_utc']} / HKT {payload['date_hkt']}",
             f"Result: **{payload['status']}**; unique articles: **{payload['count']}**", '',
             '| Source | Status | Articles |', '|---|---|---:|']
    for source in payload['sources']:
        lines.append(f"| {source['source']} | {source['status']} | {source['count']} |")
    lines += ['', f"Verified publication dates: {payload['publication_dates_verified']}",
              f"Dates (HKT): `{json.dumps(payload['article_dates'], ensure_ascii=False)}`",
              f"Article links visited successfully: {payload['links_verified']}",
              f"Access: `{json.dumps(payload['access_counts'])}`",
              f"Errors: {len(payload['errors'])}. See latest.json and collection.log.", '',
              'Collection date is not article publication date. Unchecked links are not verified.',
              'Only public rendered content is inspected. No credentials or paywall bypass.',
              'Public summaries are excerpts, not full-text reporting.']
    (out / 'summary.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main():
    out = Path(os.getenv('OUTPUT_DIR', 'output'))
    out.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s',
                        handlers=[logging.FileHandler(out / 'collection.log', encoding='utf-8'), logging.StreamHandler()])
    now = datetime.now(timezone.utc)
    payload = dict(schema_version=2, date_hkt=now.astimezone(HKT).date().isoformat(),
        fetched_at_utc=now.isoformat(), method='public_rendered_pages_no_login',
        run_id=os.getenv('GITHUB_RUN_ID', ''), commit_sha=os.getenv('GITHUB_SHA', ''),
        status='failed', sources=[], errors=[], articles=[], duplicates_removed=0,
        detail_limit=MAX_DETAIL, article_limit=MAX_ARTICLES, truncated=False)
    rows = {}
    deadline = time.monotonic() + 360
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, **({'channel': os.environ['PLAYWRIGHT_CHANNEL']} if os.getenv('PLAYWRIGHT_CHANNEL') else {}))
            context = browser.new_context(locale='zh-HK', timezone_id='Asia/Hong_Kong')
            # Reduce bandwidth; scripts remain enabled and identity is unmodified.
            context.route('**/*', lambda route: route.abort() if route.request.resource_type in
                          ('image', 'media', 'font') else route.continue_())
            page = context.new_page()
            blocked = False
            for path, section in SOURCES:
                info = dict(source=section, url=BASE + path, status='skipped', count=0)
                payload['sources'].append(info)
                if blocked:
                    info['error'] = 'Skipped after site security/rate-limit response'
                    continue
                status, html, text, error = fetch(page, BASE + path)
                info['http_status'] = status
                if error:
                    info.update(status='failed', error=error)
                    payload['errors'].append(dict(url=BASE + path, error=error))
                    blocked = error in ('bot_restriction', 'rate_limited')
                    LOG.error('%s: %s', section, error)
                    continue
                articles, duplicates = parse_listing(html, section)
                info.update(status='success' if articles else 'empty', count=len(articles))
                if not articles:
                    payload['errors'].append(dict(url=BASE + path, error='No article links found'))
                payload['duplicates_removed'] += duplicates
                for row in articles:
                    aid = row['article_id']
                    if aid in rows:
                        payload['duplicates_removed'] += 1
                        rows[aid]['source_sections'].append(section)
                        if len(row['summary']) > len(rows[aid]['summary']):
                            rows[aid].update(summary=row['summary'], text_access=row['text_access'])
                    elif len(rows) < MAX_ARTICLES:
                        rows[aid] = row
                    else:
                        payload['truncated'] = True
                LOG.info('%s HTTP=%s articles=%s', section, status, len(articles))
            # Alternate daily and instant samples so a large toc cannot starve stock news.
            daily = [r for r in rows.values() if '/dailynews/' in r['url']]
            instant = [r for r in rows.values() if '/instantnews/' in r['url']]
            ordered = []
            for i in range(max(len(daily), len(instant))):
                for group in (daily, instant):
                    if i < len(group):
                        ordered.append(group[i])
            for row in ordered[:MAX_DETAIL]:
                if blocked or time.monotonic() >= deadline:
                    if not blocked:
                        payload['errors'].append(dict(stage='detail', error='Six-minute collection budget reached'))
                    break
                time.sleep(0.5)
                status, html, text, error = fetch(page, row['url'])
                row['http_status'] = status
                if error:
                    row.update(error=error, article_access='restricted' if error in
                               ('bot_restriction', 'rate_limited') or status in (401, 403) else 'error')
                    payload['errors'].append(dict(url=row['url'], error=error))
                    LOG.warning('Article %s: %s', row['article_id'], error)
                    blocked = error in ('bot_restriction', 'rate_limited')
                    continue
                body = ''
                for selector in ('#article-detail-wrapper', '.article-content', '#article-content', '.article_content',
                                 '#article_content', '.articleText', '#articleText'):
                    node = page.locator(selector)
                    if node.count() == 1 and node.is_visible():
                        body = node.inner_text(timeout=3000)
                        break
                result = parse_article(html, text, body)
                excerpt = result.pop('public_excerpt')
                if excerpt and len(excerpt) > len(row['summary']):
                    row.update(summary=excerpt, text_access='public_summary')
                row.update(result, link_verified=True,
                           publication_time_verified=bool(result['publication_time']))
                if result['full_text_verified']:
                    row['text_access'] = 'public_full_text'
                # Do not persist article full text; listing summaries suffice for private handoff.
            browser.close()
    except Exception as exc:
        payload['errors'].append(dict(stage='collector', error=type(exc).__name__ + ': ' + str(exc).splitlines()[0][:180]))
        LOG.exception('Collector failed')
    finally:
        payload['articles'] = list(rows.values())
        for row in payload['articles']:
            row['fetched_at_utc'] = now.isoformat()
        payload['count'] = len(rows)
        payload['links_verified'] = sum(r['link_verified'] for r in rows.values())
        payload['publication_dates_verified'] = sum(r['publication_time_verified'] for r in rows.values())
        payload['article_dates'] = dict(Counter(article_day(r) or 'unknown' for r in rows.values()))
        payload['access_counts'] = dict(Counter(r['text_access'] for r in rows.values()))
        successful = sum(s['status'] == 'success' for s in payload['sources'])
        payload['source_success_rate'] = successful / len(SOURCES)
        if rows and successful:
            payload['status'] = 'partial' if payload['errors'] or payload['truncated'] or payload['links_verified'] < len(rows) else 'success'
        write_output(out, payload)
        LOG.info('Result=%s count=%s sources=%s/%s dates_verified=%s links_verified=%s errors=%s',
                 payload['status'], len(rows), successful, len(SOURCES),
                 payload['publication_dates_verified'], payload['links_verified'], len(payload['errors']))
    return 0 if rows and successful else 1


if __name__ == '__main__':
    raise SystemExit(main())
