import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
import collect


class PublicMetadataTests(unittest.TestCase):
    def test_hkej_rendered_article_date_and_subscriber_excerpt(self):
        html = '<div id="article-detail-wrapper"><p id="date">2026年11月11日</p><h1 id="article-title">測試文章</h1></div><footer>2025年1月1日</footer>'
        body = '2026年11月11日\n測試文章\n放大圖片 / 顯示原圖\n可公開讀取的新聞節錄 ...\n（節錄）'
        result = collect.parse_article(html, body + '\n訂戶\n登入', body)
        self.assertEqual(result['publication_time'], '2026-11-11')
        self.assertEqual(result['article_access'], 'login_or_paywall')
        self.assertEqual(result['public_excerpt'], '可公開讀取的新聞節錄 ...')
        self.assertFalse(result['full_text_verified'])

    def test_stock_listing_preserves_public_summary(self):
        html = '<div class="hkej_toc_listingAll_news2_2014"><h3><a href="/instantnews/stock/article/54321/x">港股新聞</a></h3><p class="hkej_toc_listingAll_news2_recap_2014">公開股票新聞摘要 ... <a>全文</a></p><span class="hkej_toc_top2_timeStamp_2014">18:40</span></div>'
        rows, _ = collect.parse_listing(html, 'instant_stock')
        self.assertEqual(rows[0]['summary'], '公開股票新聞摘要 ...')
        self.assertEqual(rows[0]['publication_time'], '')

    def test_short_titles_and_same_article_query_variants(self):
        html = '''<div class="news"><h2><a href="/dailynews/finnews/article/12345/a?x=1">短 標題</a></h2><p class="recap">公開摘要 ... <a>全文</a></p></div>
        <a href="/dailynews/finnews/article/12345/b">短 標題</a>
        <a href="/dailynews/finnews">財經新聞分類不是文章</a>
        <a href="https://evil.invalid/dailynews/finnews/article/23456/x">不可接納外站</a>'''
        rows, _ = collect.parse_listing(html, 'daily_finnews')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['article_id'], '12345')
        self.assertEqual(rows[0]['title'], '短 標題')
        self.assertEqual(rows[0]['summary'], '公開摘要 ...')
        self.assertEqual(rows[0]['publication_time'], '')

    def test_do_not_promote_crawl_time_or_ambiguous_dates(self):
        self.assertEqual(collect.parse_date('今日 06:15'), ('', ''))
        self.assertEqual(collect.parse_date('2026年11月10日'), ('2026-11-10', 'date'))
        self.assertEqual(collect.parse_date('2026-11-10 23:59'), ('2026-11-10T23:59:00+08:00', 'minute'))
        self.assertEqual(collect.parse_date('2026年2月31日'), ('', ''))

    def test_listing_summary_is_never_full_text(self):
        rows, _ = collect.parse_listing('<div class="news"><h2><a href="/dailynews/finnews/article/12345/x">測試標題</a></h2><p class="recap">公開摘要 ...</p></div>', 'daily_finnews')
        self.assertEqual(rows[0]['text_access'], 'public_summary')
        self.assertFalse(rows[0]['full_text_verified'])

    def test_metadata_dates_and_paywall_are_separate(self):
        html = '<meta property="article:published_time" content="2026-11-10T23:59:00+08:00"><div>請登入或訂閱閱讀全文</div>'
        result = collect.parse_article(html, '請登入或訂閱閱讀全文', '')
        self.assertEqual(result['publication_time'], '2026-11-10T23:59:00+08:00')
        self.assertEqual(result['article_access'], 'login_or_paywall')
        self.assertFalse(result['full_text_verified'])

    def test_explicit_bot_block_not_plain_forbidden(self):
        self.assertTrue(collect.bot_block('Attention Required! | Cloudflare', 'Sorry, you have been blocked'))
        self.assertFalse(collect.bot_block('Forbidden', '403 Forbidden'))

    def test_midnight_freshness_does_not_relabel_yesterdays_news(self):
        row = {'publication_time': '2026-11-10T23:59:00+08:00'}
        self.assertEqual(collect.article_day(row), '2026-11-10')


if __name__ == '__main__':
    unittest.main()
