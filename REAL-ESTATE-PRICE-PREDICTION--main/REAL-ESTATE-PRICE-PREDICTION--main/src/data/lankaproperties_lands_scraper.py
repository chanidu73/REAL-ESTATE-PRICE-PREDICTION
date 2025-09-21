# src/data/lankaproperty_scraper.py
import csv
import random
import re
import time
import sys
import json
import ast
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

BASE = "https://www.lankapropertyweb.com"
LISTING_URL = BASE + "/land/index.php?page={page}&property-type=all"
OUT_CSV = Path(__file__).with_name("lankaproperty_data_1.csv")
print("OUT CSV ->", OUT_CSV)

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

    # Standard title link
    for a in soup.select("h4.listing-title a[href*='property_details-']"):
        href = a.get("href")
        if href:
            urls.add(urljoin(BASE, href))

    # Cards where the image/header wraps the link
    for a in soup.select("a.listing-header[href*='property_details-'], article.listing-item a[href*='property_details-']"):
        href = a.get("href")
        if href:
            urls.add(urljoin(BASE, href))

    # Fallback: any anchor with property_details- in href
    for a in soup.select("a[href*='property_details-']"):
        href = a.get("href")
        if href and "/land/property_details-" in href:
            urls.add(urljoin(BASE, href))

    return sorted(urls)

# -------- Helpers for detail parsing --------
def _search_regex(pattern, text, flags=re.S):
    m = re.search(pattern, text, flags)
    return m.group(1) if m else None

def js_find_value(html, key):
    """
    Find values defined in inline JS like: key:'value'   OR   'key':'value'   OR   key: "value"  OR  key: 12345
    Returns string or None.
    """
    patterns = [
        rf"{re.escape(key)}\s*[:=]\s*'([^']+)'",
        rf"['\"]{re.escape(key)}['\"]\s*:\s*'([^']+)'",
        rf"{re.escape(key)}\s*[:=]\s*\"([^\"]+)\"",
        rf"['\"]{re.escape(key)}['\"]\s*:\s*\"([^\"]+)\"",
        rf"{re.escape(key)}\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)",
    ]
    for p in patterns:
        m = re.search(p, html, re.S)
        if m:
            return m.group(1).strip()
    return None

def parse_price_from_visible(text):
    if not text:
        return None
    # try to find a number near "Per Perch" or "perch"
    m = re.search(r"([\d,\.]+)\s*(?:Per Perch|Per Perch|perch|Perch)", text, re.I)
    if m:
        return m.group(1).replace(",", "")
    # else try general numeric
    m2 = re.search(r"([\d,\.]{3,})", text)
    if m2:
        return m2.group(1).replace(",", "")
    return None

# -------- Details page parsing --------
def parse_detail_page(html, url):
    soup = BeautifulSoup(html, "html.parser")
    txt = html  # full text for regex searches

    # Title
    title_el = soup.select_one(".title-container h1, h1")
    title = title_el.get_text(" ", strip=True) if title_el else None

    # ad_id: prefer to parse from the URL; fallback to data-ad-id attributes or JS
    ad_id = None
    m = re.search(r"property_details-(\d+)\.html", url)
    if m:
        ad_id = m.group(1)
    else:
        # any data-ad-id attribute on the page
        el = soup.select_one("[data-ad-id]")
        if el:
            ad_id = el.get("data-ad-id")

    # city / district / category / subcategory / price_per_perch from inline JS patterns
    city = js_find_value(txt, "city")
    district = js_find_value(txt, "district")
    category = js_find_value(txt, "category")
    subcategory = js_find_value(txt, "subcategory")
    price_per_perch = js_find_value(txt, "price_per_perch") or js_find_value(txt, "price*perch") or None

    # Visible price
    visible_price = None
    # common price containers
    price_candidates = [
        soup.select_one(".listing-price"),
        soup.select_one(".title-container .price-container"),
        soup.select_one("li.price"),
        soup.find(class_=re.compile(r"\bprice\b", re.I)),
    ]
    for cand in price_candidates:
        if cand and cand.get_text(strip=True):
            visible_price = cand.get_text(" ", strip=True)
            break
    # fallback: search anywhere for "Per Perch" string line
    if not visible_price:
        mvp = re.search(r"([^\n]{0,80}Per Perch[^\n]{0,80})", txt, re.I)
        if mvp:
            visible_price = mvp.group(1).strip()

    # If price_per_perch not found from JS, try to parse from visible_price
    if not price_per_perch and visible_price:
        price_per_perch = parse_price_from_visible(visible_price)

    # Location (human readable): .location or .listing-address fallback
    location = None
    loc_el = soup.select_one(".location, .listing-address, .location.title-light-1")
    if loc_el:
        location = loc_el.get_text(" ", strip=True)
    else:
        # breadcrumb last location
        bc = [li.get_text(strip=True) for li in soup.select(".breadcrumb-item") if li.get_text(strip=True)]
        if bc:
            location = bc[-1]

    # --- Overview: label / value boxes ---
    overview = {}
    # markup uses overview-item inside overview-item-container, label & value classes
    for item in soup.select(".overview .overview-item-container .overview-item, .overview-item"):
        # label is often .label or .label.mb-2, value is .value
        label_el = item.select_one(".label, .label.mb-2, .title, .key")
        value_el = item.select_one(".value, .val")
        k = label_el.get_text(strip=True) if label_el else None
        v = value_el.get_text(" ", strip=True) if value_el else None
        # if no explicit value element but the structure uses item-box > overview-item with inner text,
        # attempt a different approach:
        if not v:
            # if item has multiple children, assume last child is value
            children = [c for c in item.find_all(recursive=False) if getattr(c, "get_text", None)]
            if len(children) >= 2:
                v = children[-1].get_text(" ", strip=True)
            else:
                # fallback full text (will include label; skip if duplicates)
                v = item.get_text(" ", strip=True)
                if k and v and v.startswith(k):
                    v = v[len(k):].strip()
        if k and v:
            overview[k] = v

    # --- Property Features ---
    features = []
    # property features are in "items-container .item" (each item often contains an <img> then text)
    for it in soup.select(".items-container .item, .amenities-container .item, .features-container li, .features-container .item"):
        text = it.get_text(" ", strip=True)
        if text:
            features.append(text)

    # --- Description / Property Details text ---
    description = None
    # The description often lives in .about-container .hide-text p OR .hide-text position-relative
    # 'Property Details' section ID may be Property_Details
    desc_el = soup.select_one("#Property_Details .hide-text, .about-container .hide-text, .description, .description-container")
    if desc_el:
        description = desc_el.get_text(" ", strip=True)
    else:
        # fallback: any .about-container p text
        about_p = soup.select_one(".about-container p")
        if about_p:
            description = about_p.get_text(" ", strip=True)

    # Also include full property details (raw text block) if present
    property_details_text = None
    prop_det_el = soup.select_one("#Property_Details, .about-container")
    if prop_det_el:
        property_details_text = prop_det_el.get_text(" ", strip=True)

    # --- Contact Advertiser ---
    contact_name = None
    contact_phone = None
    # First try visible contact block
    contact_el = soup.select_one(".row.phone-info .col-auto.contact, .phone-info .contact, .agent-name")
    if contact_el:
        contact_text = contact_el.get_text(" ", strip=True)
        # Often "Name : phone" or "Name : 94-7xxxx"
        if ":" in contact_text:
            name_part, phone_part = contact_text.split(":", 1)
            contact_name = name_part.strip()
            # extract phone digits from phone_part
            ph = re.search(r"(\+?\d[\d\-\s]{6,}\d)", phone_part)
            if ph:
                contact_phone = ph.group(1).strip()
        else:
            # try to pull phone number from the whole page
            ph = re.search(r"(\+?\d[\d\-\s]{6,}\d)", contact_text)
            if ph:
                contact_phone = ph.group(1).strip()
                # name maybe before parentheses/phone
                name_guess = contact_text.replace(contact_phone, "").strip(" :,-")
                contact_name = name_guess or None

    # fallback: try JSON-LD (seller name) or inline JS seller
    if not contact_name:
        # look for JSON-LD script that contains "seller"
        for s in soup.find_all("script", type="application/ld+json"):
            try:
                jd = json.loads(s.string)
                # jd might be dict or list
                if isinstance(jd, dict):
                    # offers -> seller -> name pattern
                    seller = jd.get("offers", {}).get("seller") if jd.get("offers") else None
                    if seller and isinstance(seller, dict) and seller.get("name"):
                        contact_name = seller.get("name").strip()
                        break
                # else skip
            except Exception:
                continue

    # attempt to find phone anywhere in page if still missing
    if not contact_phone:
        ph = re.search(r"(\+?94[\d\-\s]{6,}\d)|(\+?\d{2,3}[\s\-]?\d{6,})|(\b\d{9,10}\b)", txt)
        if ph:
            contact_phone = ph.group(0).strip()

    # --- Price history (from inline JS buyLabels / buyData) ---
    labels_raw = _search_regex(r"var\s+buyLabels\s*=\s*(\[[^\]]*\])", txt)
    data_raw = _search_regex(r"var\s+buyData\s*=\s*(\[[^\]]*\])", txt)
    history_labels = None
    history_values = None
    try:
        if labels_raw:
            history_labels = ast.literal_eval(labels_raw)
        if data_raw:
            history_values = ast.literal_eval(data_raw)
    except Exception:
        # best-effort crude parse
        if labels_raw:
            history_labels = [x.strip(" '\"\t\r\n") for x in labels_raw.strip("[]").split(",") if x.strip()]
        if data_raw:
            history_values = [float(x) for x in re.findall(r"[\d.]+", data_raw)]

    # final assembled row
    row = {
        "url": url,
        "ad_id": ad_id,
        "title": title,
        "location": location,
        "visible_price": visible_price,
        "price_per_perch": price_per_perch,
        "category": category,
        "subcategory": subcategory,
        "district": district,
        "city": city,
        "description": description,
        "property_details_text": property_details_text,
        "overview_json": json.dumps(overview, ensure_ascii=False),
        "features_json": json.dumps(features, ensure_ascii=False),
        "contact_name": contact_name,
        "contact_phone": contact_phone,
        "history_labels_json": json.dumps(history_labels, ensure_ascii=False) if history_labels else None,
        "history_values_json": json.dumps(history_values, ensure_ascii=False) if history_values else None,
    }

    return row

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
            # ensure JSON strings are safe for CSV
            out = {k: (v if v is not None else "") for k, v in r.items()}
            w.writerow(out)

if __name__ == "__main__":
    # Usage: python lankaproperty_scraper.py [num_pages]
    pages = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    crawl(pages=pages)


# 010164838
# 680622868V             
                                       