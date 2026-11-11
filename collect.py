"""Collect HKEJ public metadata. No login, paywall circumvention or credentials."""
import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

BASE = "https://www.hkej.com"
SOURCES = [
    ("/dailynews/toc", "daily_toc"),
    ("/dailynews/finnews", "daily_finnews"),
    ("/instantnews/stock", "instant_stock"),
]
OUT = Path("output")
OUT.mkdir(exist_ok=True)
HKT = ZoneInfo("Asia/Hong_Kong")
now = datetime.now(timezone.utc)
rows, errors = [], []
seen = set()

def extract(page, source):
    # DOM extraction: headlines/links and visible surrounding text only.
    links = page.locator("a[href]")
    count = min(links.count(), 900)
    for i in range(count):
        try:
            a = links.nth(i)
            title = re.sub(r"\\s+", " ", a.inner_text(timeout=900)).strip()
            href = a.get_attribute("href", timeout=900)
            if not href or not (12 <= len(title) <= 180):
                continue
            url = urljoin(BASE, href)
            parsed = urlparse(url)
            if parsed.hostname not in ("www.hkej.com", "hkej.com"):
                continue
            if not any(x in parsed.path for x in ("/dailynews/", "/instantnews/")):
                continue
            if url in seen:
                continue
            seen.add(url)
            rows.append({
                "title": title,
                "url": url,
                "source_section": source,
                "publication_time": "", # Do not infer publication date from scrape time
                "publication_time_verified": False,
                "text_access": "headline_only",
                "summary": "",
                "fetched_at_utc": now.isoformat(),
            })
        except Exception:
            continue

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(locale="zh-HK", timezone_id="Asia/Hong_Kong")
    for path, section in SOURCES:
        url = BASE + path
        try:
            page = context.new_page()
            response = page.goto(url, wait_until="domcontentloaded", timeout=35000)
            page.wait_for_timeout(1500)
            status = response.status if response else None
            if status is None or status >= 400:
                errors.append({"url": url, "error": f"HTTP {status}"})
            else:
                extract(page, section)
            page.close()
        except Exception as exc:
            errors.append({"url": url, "error": str(exc)[:350]})
    browser.close()

stamp = now.astimezone(HKT).strftime("%Y-%m-%d")
payload = {
    "date_hkt": stamp,
    "fetched_at_utc": now.isoformat(),
    "method": "public_website_headlines_only",
    "full_text_verified": False,
    "count": len(rows),
    "errors": errors,
    "articles": rows,
}
(OUT / "latest.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
with (OUT / "latest.csv").open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else [
        "title","url","source_section","publication_time","publication_time_verified",
        "text_access","summary","fetched_at_utc"
    ])
    writer.writeheader()
    writer.writerows(rows)
print(f"{stamp}: {len(rows)} public headline links; {len(errors)} source errors")
for err in errors:
    print("ERROR", err)
if not rows:
    raise SystemExit("No public headlines extracted; inspect output/latest.json and source DOM")
