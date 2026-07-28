import argparse
import csv
import json
import os
import random
import subprocess
import time
import urllib.request
from html.parser import HTMLParser
from typing import List, Dict, Optional
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager

from captcha_solver_backend import solve_recaptcha_task


DEFAULT_OUTPUT = "zauba_open_charges.csv"
BASE_PATH = "/Users/ronakshah07/Desktop/captcha bypass"


def is_challenge_page(html: str) -> bool:
    lowered = html.lower()
    return any(marker in lowered for marker in [
        "just a moment",
        "attention required",
        "one more step",
        "captcha",
        "verify you are human",
        "cf-challenge",
        "cloudflare",
    ])


class TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.current_table: Optional[Dict[str, object]] = None
        self.tables: List[List[List[str]]] = []
        self._current_row: List[str] = []
        self._in_cell = False
        self._current_tag = ""
        self._cell_text: List[str] = []

    def handle_starttag(self, tag: str, attrs):
        if tag == "table":
            self.current_table = {"rows": []}
        elif tag in {"tr", "th", "td"}:
            self._current_tag = tag
            self._in_cell = True
            self._cell_text = []
        elif tag == "tbody":
            return

    def handle_endtag(self, tag: str):
        if tag == "table":
            if self.current_table is not None:
                self.tables.append(self.current_table["rows"])
                self.current_table = None
            self._current_row = []
            self._in_cell = False
        elif tag in {"tr"}:
            if self.current_table is not None:
                self.current_table["rows"].append(self._current_row)
            self._current_row = []
            self._in_cell = False
        elif tag in {"th", "td"}:
            self._current_row.append(" ".join(self._cell_text).strip())
            self._in_cell = False
            self._cell_text = []

    def handle_data(self, data: str):
        if self._in_cell:
            self._cell_text.append(data)


def extract_open_charges_from_html(html: str, company_name: str = "Unknown Company", cin: str = "Not Found") -> List[Dict[str, str]]:
    parser = TableParser()
    parser.feed(html)

    if not company_name or company_name == "Unknown Company":
        for line in html.splitlines():
            if "<h1" in line.lower():
                start = line.find(">") + 1
                end = line.find("</h1>")
                if start > 0 and end > start:
                    company_name = line[start:end].replace("Company Details", "").strip() or company_name
                    break

    if cin == "Not Found":
        for rows in parser.tables:
            for row in rows:
                combined = " ".join(row).split()
                combined_text = " ".join(combined)
                if "CIN" in combined_text:
                    for cell in row:
                        if "CIN" not in cell and cell:
                            cin = cell
                            break
                    if cin != "Not Found":
                        break
                if cin != "Not Found":
                    break
            if cin != "Not Found":
                break

    charges = []
    for rows in parser.tables:
        headers = [cell.strip() for cell in rows[0]] if rows else []
        if any("Charge ID" in h for h in headers) and any("Closure Date" in h for h in headers):
            for row in rows[1:]:
                if len(row) < 7:
                    continue
                closure_date = row[3].strip() if len(row) > 3 else ""
                if closure_date in {"-", "", None}:
                    charges.append({
                        "Company Name": company_name,
                        "CIN": cin,
                        "Charge ID": row[0],
                        "Charge Creation Date": row[1],
                        "Charge Modification Date": row[2],
                        "Charge Closure Date": closure_date,
                        "Assets Under Charge": row[4],
                        "Amount": row[5],
                        "Charge Holder": row[6],
                    })
    return charges


def get_cloudflare_cookies(company_url: str) -> List[str]:
    bridge_path = os.path.join(BASE_PATH, "cloudflare_bridge.js")
    try:
        completed = subprocess.run(
            ["node", bridge_path, company_url],
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
        if completed.returncode != 0:
            stderr = (completed.stderr or completed.stdout).strip()
            if stderr:
                print(f"[CLOUDFARE] Bridge error: {stderr}")
            return []
        payload = json.loads(completed.stdout)
        return payload.get("cookies", []) if isinstance(payload, dict) else []
    except Exception as exc:
        print(f"[CLOUDFARE] Could not use bridge: {exc}")
        return []


def get_driver() -> Optional[webdriver.Chrome]:
    try:
        options = Options()
        options.add_argument("--disable-gpu")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--window-size=1440,1200")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)
        driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
        return driver
    except Exception as exc:
        print(f"[WARN] Browser automation unavailable: {exc}")
        return None


def fetch_company_page(url: str, timeout: int = 20) -> Optional[str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    }
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.read().decode("utf-8", errors="ignore")
    except Exception as exc:
        print(f"[WARN] Could not fetch {url}: {exc}")
        return None


def fetch_company_page_with_browser(url: str) -> Optional[str]:
    driver = get_driver()
    if not driver:
        return None
    try:
        cookies = get_cloudflare_cookies(url)
        parsed = urlparse(url)
        driver.delete_all_cookies()
        for cookie in cookies:
            if "=" not in cookie:
                continue
            name, value = cookie.split("=", 1)
            driver.add_cookie({"name": name.strip(), "value": value.split(";", 1)[0].strip(), "domain": parsed.netloc})
        driver.get(url)
        time.sleep(3)
        html = driver.page_source
        if is_challenge_page(html):
            screenshot_path = "/tmp/recaptcha.png"
            driver.save_screenshot(screenshot_path)
            print(f"[INFO] Attempting backend solve for challenge page: {url}")
            solver_result = solve_recaptcha_task({"provider": "openai", "image_paths": [screenshot_path]}, env=os.environ)
            if solver_result.get("status") == "solved":
                print(f"[INFO] Solver backend returned: {solver_result.get('solution')}")
            else:
                print(f"[WARN] Solver backend unavailable: {solver_result.get('message')}")
        return html
    except Exception as exc:
        print(f"[WARN] Browser fetch failed for {url}: {exc}")
        return None
    finally:
        try:
            driver.quit()
        except Exception:
            pass


def scrape_zauba_company(url: str) -> List[Dict[str, str]]:
    print(f"[INFO] Scraping {url}")
    html = fetch_company_page(url)
    if not html:
        html = fetch_company_page_with_browser(url)
    if not html:
        return []
    if is_challenge_page(html):
        print(f"[BLOCKED] Zauba challenge page detected for {url}; the captcha bypass helper did not solve it.")
        return []
    return extract_open_charges_from_html(html, company_name=urlparse(url).path.split("/")[2] if "/" in urlparse(url).path else "Unknown Company")


def save_records(records: List[Dict[str, str]], output_path: str) -> None:
    if not records:
        return
    with open(output_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "Company Name", "CIN", "Charge ID", "Charge Creation Date",
            "Charge Modification Date", "Charge Closure Date",
            "Assets Under Charge", "Amount", "Charge Holder"
        ])
        writer.writeheader()
        writer.writerows(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape ZaubaCorp company charge pages")
    parser.add_argument("urls", nargs="*", help="Zauba company URLs to scrape")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="CSV output file")
    args = parser.parse_args()

    urls = args.urls or [
        "https://www.zaubacorp.com/company/SAFARI-BIKES-PRIVATE-LIMITED/U35921PB1995PTC017379",
        "https://www.zaubacorp.com/company/NCORE-TECHNOLOGY-PVT-LTD/U72200TG1990PTC011250",
        "https://www.zaubacorp.com/company/AKHEALTH-BUSINESS-SOLUTION-PRIVATE-LIMITED/U74999PN2017PTC172044",
        "https://www.zaubacorp.com/company/SUPREME-HEATREATERS-PVT-LTD/U99999MH1987PTC043205",
        "https://www.zaubacorp.com/company/PWC-STRATEGY-INDIA-PRIVATE-LIMITED/U74990MH2009PTC194075",
        "https://www.zaubacorp.com/company/PROLOGY-IT-SOLUTIONS-PRIVATE-LIMITED/U74120MH2014PTC258481",
        "https://www.zaubacorp.com/company/AFFAIRS-EVENT-MANAGEMENT-LLP/AAF-1027",
        "https://www.zaubacorp.com/company/VIPANI-ONLINE-SHOPPING-PORTAL-LLP/AAF-8155",
        "https://www.zaubacorp.com/company/ARMADILLO-REALTY-LLP/AAF-9145",
        "https://www.zaubacorp.com/company/AJAY-AGGARWAL-PROPERTIES-LLP/AAG-0314",
    ]

    all_records: List[Dict[str, str]] = []
    for url in urls:
        time.sleep(random.uniform(1.0, 2.0))
        all_records.extend(scrape_zauba_company(url))

    output_path = args.output
    save_records(all_records, output_path)
    print(f"[SUCCESS] Wrote {len(all_records)} record(s) to {output_path}")


if __name__ == "__main__":
    main()
