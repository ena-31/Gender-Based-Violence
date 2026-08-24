 
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urljoin
 
import pdfplumber
import requests
from bs4 import BeautifulSoup


url = "https://hrcp-web.org/hrcpweb/annual-reports/"

Headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
}

TARGET_YEAR = int(os.environ.get("HRCP_TARGET_YEAR", 2026))
 
DATA_FILE = Path(__file__).parent.parent / "data.json"  
SEEN_FILE = Path(__file__).parent / "seen_sources.json"

GBV_KEYWORDS = [
    "gender-based violence", "gender based violence", "violence against women",
    "rape", "honour killing", "honor killing", "domestic violence",
    "sexual assault", "harassment of women", "femicide", "acid attack",
]

NUMBER_PATTERNS = {
    "Honour killings": r"(\d[\d,]{2,})\s*(?:women\s+)?(?:were\s+)?(?:killed|murdered)?\s*(?:in\s+)?honour[\s-]?killing",
    "Rape cases": r"(\d[\d,]{2,})\s*(?:cases?\s+of\s+)?rape",
    "Domestic violence cases": r"(\d[\d,]{2,})\s*(?:cases?\s+of\s+)?domestic\s+violence",
}

def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text())
    return default

def save_json(path, data):
    path.write_text(json.dumps(data, indent=2))

def matches_gbv(title: str) -> bool:
    t = title.lower()
    for keyword in GBV_KEYWORDS:
        if keyword in t:
            return True
    return False



def extract_numbers(text: str) -> dict:
    found = {}
    for category, pattern in NUMBER_PATTERNS.items():
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            try:
                found[category] = int(m.group(1).replace(",", ""))
            except ValueError:
                pass
    return found
 
 
def extract_pdf_text(pdf_path: Path) -> str:
    chunks = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    chunks.append(page_text)
    except Exception as e:
        print(f"[PDF] extraction failed for {pdf_path.name}: {e}")
    return "\n".join(chunks)
 

def find_report_for_year(year: int, seen: set):
    url = "https://hrcp-web.org/hrcpweb/annual-reports/"
    try:
        resp = requests.get(url, headers=Headers, timeout=20)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"[HRCP Annual Report] fetch failed: {e}")
        return None
 
    soup = BeautifulSoup(resp.text, "html.parser")
    for a in soup.select("a[href]"):
        href = a.get("href", "")
        title = a.get_text(strip=True)
        if str(year) not in title and str(year) not in href:
            continue
 
        link = urljoin(url, href)
        if link in seen:
            print(f"[HRCP Annual Report] {year} report already processed.")
            return None
        return year, link, title
 
    print(f"[HRCP Annual Report] no link found for {year} — check the page manually, "
          f"the report may not be published yet or the title format differs.")
    return None
 
 
def scrape_hrcp_annual_report(seen: set) -> list:
    new_rows = []
    result = find_report_for_year(TARGET_YEAR, seen)
    if not result:
        return new_rows
 
    year, link, title = result
    print(f"[HRCP Annual Report] found: {title} ({year}) -> {link}")
 
    try:
        pdf_resp = requests.get(link, headers=Headers, timeout=60)
        pdf_resp.raise_for_status()
    except requests.RequestException as e:
        print(f"[HRCP Annual Report] failed to download PDF: {e}")
        return new_rows
 
    tmp_pdf = Path(__file__).parent / f"_tmp_hrcp_annual_{year}.pdf"
    tmp_pdf.write_bytes(pdf_resp.content)
 
    text = extract_pdf_text(tmp_pdf)
    tmp_pdf.unlink(missing_ok=True)
 
    if not text:
        new_rows.append({
            "year": year,
            "category": f"[REVIEW NEEDED] HRCP Annual Report {year}",
            "metric_type": "count",
            "value": None,
            "region": "National",
            "source": "HRCP Annual Report",
            "source_url": link,
            "confidence": "needs-manual-entry",
        })
        seen.add(link)
        return new_rows
 
    numbers = extract_numbers(text)
    for category, value in numbers.items():
        new_rows.append({
            "year": year,
            "category": category,
            "metric_type": "count",
            "value": value,
            "region": "National",
            "source": "HRCP Annual Report",
            "source_url": link,
            "confidence": "auto-verify",
        })
 
    if not numbers:
        new_rows.append({
            "year": year,
            "category": f"[REVIEW NEEDED] HRCP Annual Report {year} (figures likely in a table)",
            "metric_type": "count",
            "value": None,
            "region": "National",
            "source": "HRCP Annual Report",
            "source_url": link,
            "confidence": "needs-manual-entry",
        })
 
    seen.add(link)
    return new_rows
 
 
def main():
    data = load_json(DATA_FILE, [])
    seen = set(load_json(SEEN_FILE, []))
 
    new_rows = []
    new_rows += scrape_hrcp_annual_report(seen)
 
    if new_rows:
        data.extend(new_rows)
        save_json(DATA_FILE, data)
        save_json(SEEN_FILE, sorted(seen))
        print(f"\nAdded {len(new_rows)} new row(s) to data.json.")
        print("Rows marked 'needs-manual-entry' or 'auto-verify' should be")
        print("checked against their source_url before you trust the numbers.")
    else:
        print("\nNo new items found.")
 
 
if __name__ == "__main__":
    main()
 
