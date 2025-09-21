import re, time, hashlib
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup
import pandas as pd

BASE = "https://www.primelands.lk"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
}

session = requests.Session()
session.headers.update(HEADERS)

def extract_slugs(html: str):
    pat = re.compile(r"/land/([A-Z0-9\-]+)/en")
    return sorted(set(pat.findall(html)))

def get_textblob(soup: BeautifulSoup) -> str:
    return " ".join(soup.stripped_strings)

def parse_property(url: str, html: str | None = None) -> dict:
    if html is None:
        r = session.get(url, timeout=30)
        r.raise_for_status()
        html = r.text

    soup = BeautifulSoup(html, "html.parser")
    text = get_textblob(soup)

    title_tag = soup.find(["h1", "h2"])
    project_name = title_tag.get_text(strip=True) if title_tag else None

    city_area = None
    loc_label = soup.find(string=re.compile(r"\bLocation\b", re.I))
    if loc_label:
        nxt = loc_label.find_next(string=True)
        while nxt and (not nxt.strip() or "Location" in nxt):
            nxt = nxt.find_next(string=True)
        if nxt:
            city_area = nxt.strip()

    status = "LIVE" if re.search(r"\bLIVE\b", text) else ("SOLD OUT" if re.search(r"SOLD", text, re.I) else None)

    perch_price_lkr = None
    m = re.search(r"([\d,]+)\s*LKR\s*(?:PER\s+PERCH(?:\s+UPWARDS)?|PER\s*PERCH)", text, re.I)
    if m:
        perch_price_lkr = int(m.group(1).replace(",", ""))

    hotline = None
    m = re.search(r"Hotline Numbers?\s+([0-9\-\+\s]{8,})", text, re.I)
    if m:
        hotline = re.sub(r"\s+", " ", m.group(1)).strip()

    facilities = []
    fac_hdr = soup.find(string=re.compile(r"\bFacilities\b", re.I))
    if fac_hdr:
        sec = fac_hdr.find_parent()
        if sec:
            ptr = sec.find_next()
            limit = 400
            seen = 0
            while ptr and seen < limit:
                for s in getattr(ptr, "stripped_strings", []):
                    lab = s.strip()
                    if (lab.isupper() and len(lab) >= 3) or re.search(r"(road|water|electric|city)", lab, re.I):
                        facilities.append(lab)
                ptr = ptr.find_next_sibling()
                seen += 1
    facilities = list(dict.fromkeys(facilities)) or None

    about = None
    about_hdr = soup.find(string=re.compile(r"About This Property", re.I))
    if about_hdr:
        paras = []
        for tag in about_hdr.find_all_next(["p", "li"], limit=50):
            t = tag.get_text(" ", strip=True)
            if not t:
                continue
            if re.search(r"(Payment Plan|Facilities|Loan Calculator|INQUIRE|WE ALSO RECOMMEND)", t, re.I):
                break
            paras.append(t)
        about = " ".join(paras)[:1200] if paras else None

    slug = url.rstrip("/").split("/")[-2]
    listing_id = hashlib.md5(url.encode()).hexdigest()

    return {
        "listing_id": listing_id,
        "url": url,
        "source_site": urlparse(url).hostname,
        "slug": slug,
        "project_name": project_name,
        "city_area": city_area,
        "status": status,
        "perch_price_lkr": perch_price_lkr,
        "hotline": hotline,
        "facilities": ", ".join(facilities) if facilities else None,
        "about": about,
    }

def main():
    rows = []
    for page in range(1, 36):  
        LIST_URL = f"{BASE}/land/en?page={page}"
        resp = session.get(LIST_URL, timeout=30)
        resp.raise_for_status()
        slugs = extract_slugs(resp.text)
        print(f"Page {page}: Found {len(slugs)} project IDs")

        for i, slug in enumerate(slugs, 1):
            prop_url = f"{BASE}/land/{slug}/en"
            try:
                r = session.get(prop_url, timeout=30)
                r.raise_for_status()
                rows.append(parse_property(prop_url, r.text))
                print(f"[{i}/{len(slugs)}] OK -> {slug}")
            except Exception as e:
                print(f"[{i}/{len(slugs)}] FAIL -> {slug} | {e}")
            time.sleep(0.6)  # polite delay

    df = pd.DataFrame(rows).drop_duplicates(subset=["slug"])
    df.to_csv("primelands_1to30.csv", index=False)
    print("Saved primelands_1to30.csv with", len(df), "rows")

if __name__ == "__main__":
    main()


"""
yet to scrape
{
9
https://www.primelands.lk/land/STARBASE-KADAWATHA/en
https://www.lankapropertyweb.com/land/property_details-5780562.html
https://73avenuerealtors.com/properties/apartment-for-sale-in-colombo-4
https://www.homelands.lk/land/land-for-sale-in-wadduwa-kings-garden
https://www.khane.lk/properties/2br-apt-for-sale-in-cinnamon-life/
}
"""