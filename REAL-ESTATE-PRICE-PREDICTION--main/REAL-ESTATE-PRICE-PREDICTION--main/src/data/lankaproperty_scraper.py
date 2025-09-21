# src/data/lankaproperty_scraper.py
import csv
import random
import re
import time
import sys
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

BASE = "https://www.lankapropertyweb.com"
LISTING_URL = BASE + "/land/index.php?page={page}&property-type=all"
OUT_CSV = Path(__file__).with_name("lankaproperty_data.csv")
print(OUT_CSV)
# -------- HTTP session (works with or without cloudscraper) --------
def make_session():
    try:
        import cloudscraper  # optional but helpful for anti-bot
        s = cloudscraper.create_scraper(
            browser={"browser": "chrome", "platform": "windows", "mobile": False}
        )
    except Exception:
        import requests
        s = requests.Session()
        s.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.7",
                "Connection": "keep-alive",
                "DNT": "1",
            }
        )
    return s

SESSION = make_session()

def fetch(url, retries=3, timeout=30):
    last_exc = None
    for attempt in range(1, retries + 1):
        try:
            r = SESSION.get(url, timeout=timeout)
            if r.status_code == 200 and r.text:
                return r.text
            else:
                last_exc = RuntimeError(f"HTTP {r.status_code}")
        except Exception as e:
            last_exc = e
        time.sleep(0.7 * attempt + random.random() * 0.4)
    raise RuntimeError(f"GET failed for {url}: {last_exc}")

# -------- Listing page parsing --------
def parse_listing_urls(html):
    soup = BeautifulSoup(html, "html.parser")
    urls = set()

    # Primary selector: the title link
    for a in soup.select("h4.listing-title a[href*='property_details-']"):
        href = a.get("href")
        if href:
            urls.add(urljoin(BASE, href))

    # Fallback: the header link that wraps the image area
    for a in soup.select("a.listing-header[href*='property_details-']"):
        href = a.get("href")
        if href:
            urls.add(urljoin(BASE, href))

    return sorted(urls)

# -------- Details page parsing --------
def _search_regex(pattern, text, flags=re.S):
    m = re.search(pattern, text, flags)
    return m.group(1) if m else None

# def parse_detail_page(html, url):
#     soup = BeautifulSoup(html, "html.parser")
#     txt = html  # for regex-based fields

#     # Title & basic bits (best-effort)
#     title_el = soup.select_one(".title-container h1") or soup.select_one("h1")
#     title = title_el.get_text(strip=True) if title_el else None

#     # --- dataLayer fields (robust) ---
#     # It's not strict JSON (single quotes), so pick fields with regex
#     ad_id = _search_regex(r"'ad_id'\s*:\s*'(\d+)'", txt)
#     price_per_perch = _search_regex(r"'price_per_perch'\s*:\s*([0-9.]+)", txt)
#     category = _search_regex(r"'category'\s*:\s*'([^']+)'", txt)
#     subcategory = _search_regex(r"'subcategory'\s*:\s*'([^']+)'", txt)
#     district = _search_regex(r"'district'\s*:\s*'([^']+)'", txt)
#     city = _search_regex(r"'city'\s*:\s*'([^']+)'", txt)
#     sale_type = _search_regex(r"'saleType'\s*:\s*'([^']+)'", txt)

#     # --- Overview key/value pairs ---
#     overview = {}
#     for row in soup.select(".overview .overview-item-container"):
#         key = (row.select_one(".title") or row.select_one(".key"))
#         val = (row.select_one(".value") or row.select_one(".val"))
#         k = key.get_text(strip=True) if key else None
#         v = val.get_text(" ", strip=True) if val else None
#         if k and v:
#             overview[k] = v

#     # --- Features list (best-effort) ---
#     features = [li.get_text(" ", strip=True) for li in soup.select(".features-container li") if li.get_text(strip=True)]

#     # --- Price history arrays from inline scripts ---
#     # Example: var buyLabels = ['2023 May', ...]; var buyData = [550000, ...];
#     labels_raw = _search_regex(r"var\s+buyLabels\s*=\s*(\[[^\]]*\])", txt)
#     data_raw = _search_regex(r"var\s+buyData\s*=\s*(\[[^\]]*\])", txt)
#     # Normalize single quotes to double so json.loads would work; but keep simple parse:
#     import ast, json
#     history_labels, history_values = None, None
#     try:
#         if labels_raw:
#             history_labels = ast.literal_eval(labels_raw)
#         if data_raw:
#             history_values = ast.literal_eval(data_raw)
#     except Exception:
#         # fallback: crude split
#         if labels_raw:
#             history_labels = [x.strip(" '\"\t\r\n") for x in labels_raw.strip("[]").split(",")]
#         if data_raw:
#             history_values = [float(x) for x in re.findall(r"[\d.]+", data_raw)]

#     # --- Visible price text on page (nice-to-have) ---
#     visible_price = None
#     price_box = soup.select_one(".title-container .price-container, .listing-price")
#     if price_box:
#         visible_price = price_box.get_text(" ", strip=True)

#     return {
#         "url": url,
#         "ad_id": ad_id,
#         "title": title,
#         "price_per_perch": price_per_perch,
#         "visible_price": visible_price,
#         "category": category,
#         "subcategory": subcategory,
#         "district": district,
#         "city": city,
#         "sale_type": sale_type,
#         "overview_json": json.dumps(overview, ensure_ascii=False),
#         "features_json": json.dumps(features, ensure_ascii=False),
#         "history_labels_json": json.dumps(history_labels, ensure_ascii=False) if history_labels else None,
#         "history_values_json": json.dumps(history_values, ensure_ascii=False) if history_values else None,
#     }


def parse_detail_page(html, url):
    soup = BeautifulSoup(html, "html.parser")

    # --- Title ---
    title_el = soup.select_one(".title-container h1, h1")
    title = title_el.get_text(strip=True) if title_el else None

    # --- Parse dataLayer JSON ---
    ad_id = category = subcategory = district = city = price_per_perch = None
    for script in soup.find_all("script"):
        if "dataLayer.push" in script.text:
            m = re.search(r"dataLayer\.push\((\{.*?\})\);", script.text, re.S)
            if m:
                js_obj = m.group(1)
                try:
                    import json
                    data = json.loads(js_obj)   # works because double quotes
                    ad_id = data.get("ad_id")
                    category = data.get("category")
                    subcategory = data.get("subcategory")
                    district = data.get("district")
                    city = data.get("city")
                    price_per_perch = data.get("price_per_perch")
                except Exception as e:
                    print(f"⚠️ JSON parse fail on {url}: {e}")
            break

    # --- Overview ---
    overview = {}
    for row in soup.select(".overview .overview-item-container, .overview .overview-item"):
        key = row.select_one(".title, .key")
        val = row.select_one(".value, .val")
        if key and val:
            overview[key.get_text(strip=True)] = val.get_text(" ", strip=True)

    # --- Features ---
    features = [
        li.get_text(" ", strip=True)
        for li in soup.select(".features-container li, .amenities-container li")
        if li.get_text(strip=True)
    ]

    # --- Description ---
    description = None
    desc_el = soup.select_one(".description, .description-container")
    if desc_el:
        description = desc_el.get_text(" ", strip=True)

    # --- Price history ---
    labels_raw = _search_regex(r"var\s+buyLabels\s*=\s*(\[[^\]]*\])", html)
    data_raw = _search_regex(r"var\s+buyData\s*=\s*(\[[^\]]*\])", html)
    import ast, json
    history_labels, history_values = None, None
    try:
        if labels_raw:
            history_labels = ast.literal_eval(labels_raw)
        if data_raw:
            history_values = ast.literal_eval(data_raw)
    except Exception:
        pass

    # --- Visible price ---
    visible_price = None
    price_box = soup.select_one(".title-container .price-container, .listing-price")
    if price_box:
        visible_price = price_box.get_text(" ", strip=True)

    return {
        "url": url,
        "ad_id": ad_id,
        "title": title,
        "price_per_perch": price_per_perch,
        "visible_price": visible_price,
        "category": category,
        "subcategory": subcategory,
        "district": district,
        "city": city,
        "description": description,
        "overview_json": json.dumps(overview, ensure_ascii=False),
        "features_json": json.dumps(features, ensure_ascii=False),
        "history_labels_json": json.dumps(history_labels, ensure_ascii=False) if history_labels else None,
        "history_values_json": json.dumps(history_values, ensure_ascii=False) if history_values else None,
    }


# -------- Main crawl --------
def crawl(pages=5, delay=(0.6, 1.2)):
    all_rows = []
    for page in range(1, pages + 1):
        print(f"🔎 Scraping listing page {page}")
        list_url = LISTING_URL.format(page=page)
        try:
            html = fetch(list_url)
            detail_urls = parse_listing_urls(html)
            print(f"  Found {len(detail_urls)} properties")
            if not detail_urls:
                print(f"❌ No cards found on page {page} at {list_url}")
        except Exception as e:
            print(f"❌ Failed page {page}: {e}")
            continue

        for i, durl in enumerate(detail_urls, 1):
            try:
                dhtml = fetch(durl)
                row = parse_detail_page(dhtml, durl)
                all_rows.append(row)
                print(f"    ✓ {i}/{len(detail_urls)} {row.get('title') or ''}".strip())
            except Exception as e:
                print(f"    ✗ Detail failed: {durl} -> {e}")

            time.sleep(random.uniform(*delay))

    if all_rows:
        write_csv(all_rows)
        print(f"💾 Saved {len(all_rows)} rows -> {OUT_CSV}")
    else:
        print("⚠️ No rows collected; check selectors or network.")

def write_csv(rows):
    # Union of keys so we don't lose columns if some fields are missing
    fieldnames = []
    for r in rows:
        for k in r.keys():
            if k not in fieldnames:
                fieldnames.append(k)

    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)

if __name__ == "__main__":
    # Usage: python lankaproperty_scraper.py [num_pages]
    pages = int(sys.argv[1]) if len(sys.argv) > 1 else 1 
    crawl(pages=pages)
