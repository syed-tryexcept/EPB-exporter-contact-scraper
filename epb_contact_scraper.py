"""
EPB Exporter Database - profile + business contact collector
(semi-automatic: YOU type the captcha, the script does everything else)

Setup (once):
    pip install playwright pandas openpyxl
    playwright install chromium

Usage:
    python epb_contact_scraper.py                 # full run (asks for captcha when a contact exists)
    python epb_contact_scraper.py --no-contacts   # fast scan only: which profiles HAVE a contact button
    python epb_contact_scraper.py --limit 20      # try the first 20 profiles only

Progress is saved after every profile, so you can stop (Ctrl+C) and run again later;
finished profiles are skipped automatically.
"""
import argparse
import random
import re
import time
from pathlib import Path
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

import pandas as pd
from playwright.sync_api import sync_playwright

BASE = "https://edb.epb.gov.bd"
LIST_URL = BASE + "/sector-exporters/jute"
URLS_FILE = Path("exporter_urls.csv")
OUT_FILE = Path("exporter_contacts.xlsx")

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"\+?\d[\d\s\-]{7,}\d")
NOISE = ("business contact", "enter the code", "show contact", "captcha", "send message")


def polite_sleep(a=2.0, b=4.0):
    time.sleep(random.uniform(a, b))


# ---------------------------------------------------------------- step 1: URLs
def with_page_param(url, n):
    parts = urlparse(url)
    q = parse_qs(parts.query)
    q["page"] = [str(n)]
    return urlunparse(parts._replace(query=urlencode(q, doseq=True)))


def collect_urls(page):
    """Open the jute listing (HS codes are already applied on this URL), then walk the pages."""
    page.goto(LIST_URL)
    page.wait_for_timeout(4000)
    urls = {}
    n = 1
    while True:
        links = page.eval_on_selector_all(
            'a[href*="/exporter/"]', "els => els.map(e => e.href)")
        new = [u for u in links if u not in urls]
        if not new:
            break
        for u in new:
            urls[u] = True
        print(f"  page {n}: {len(new)} new profiles (total {len(urls)})")
        # go to the next page by clicking its number in the pagination bar
        nxt = page.get_by_text(str(n + 1), exact=True)
        if nxt.count() == 0:
            break
        nxt.last.scroll_into_view_if_needed()
        nxt.last.click()
        page.wait_for_timeout(2500)
        n += 1
        polite_sleep(1, 2)
    if len(urls) < 600:
        print("\n!! Found", len(urls), "profiles but expected ~664. "
              "It probably stopped at page", n, "- tell me which page it stopped on.")
    pd.DataFrame({"url": list(urls)}).to_csv(URLS_FILE, index=False)
    print(f"Saved {len(urls)} URLs to {URLS_FILE}")
    return list(urls)


# ------------------------------------------------------------ step 2: profiles
def grab(text, label):
    m = re.search(rf"{label}:\s*(.+)", text)
    return m.group(1).strip() if m else ""


def read_profile(page, url):
    page.goto(url)
    try:
        page.wait_for_selector("h1", timeout=15000)
    except Exception:
        pass
    page.wait_for_timeout(1200)
    body = page.inner_text("body")
    name = page.locator("h1").first.inner_text().strip() if page.locator("h1").count() else ""
    return {
        "url": url,
        "name": name,
        "address": grab(body, "Address"),
        "thana": grab(body, "Thana"),
        "district": grab(body, "District"),
        "has_contact_button": page.get_by_text("Show Business Contact").count() > 0,
    }


def capture_contact(page, timeout):
    """Click the button, wait while the human types the captcha, read what appears."""
    before_lines = {l.strip() for l in page.inner_text("body").splitlines() if l.strip()}
    page.get_by_text("Show Business Contact").first.click()
    print("   -> Type the captcha in the browser and click 'Show Contact' "
          f"(waiting up to {timeout}s)...")
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(1)
        lines = [l.strip() for l in page.inner_text("body").splitlines() if l.strip()]
        new = [l for l in lines if l not in before_lines]
        if any(EMAIL_RE.search(l) or PHONE_RE.search(l) for l in new):
            raw = " | ".join(new)
            emails = ", ".join(sorted(set(EMAIL_RE.findall(raw))))
            phones = ", ".join(sorted({p.strip() for p in PHONE_RE.findall(raw)}))
            person = next((l for l in new
                           if not EMAIL_RE.search(l) and not PHONE_RE.search(l)
                           and not any(n in l.lower() for n in NOISE)), "")
            return {"contact_person": person, "phone": phones, "email": emails,
                    "contact_raw": raw, "status": "done"}
    return {"contact_person": "", "phone": "", "email": "", "contact_raw": "",
            "status": "skipped"}


# ------------------------------------------------------------------------ main
def save(rows):
    pd.DataFrame(rows).to_excel(OUT_FILE, index=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-contacts", action="store_true",
                    help="only check which profiles have a contact button")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--timeout", type=int, default=90,
                    help="seconds to wait for you to solve each captcha")
    args = ap.parse_args()

    rows = pd.read_excel(OUT_FILE).fillna("").to_dict("records") if OUT_FILE.exists() else []
    done_statuses = ("done", "no_contact") + (("scanned",) if args.no_contacts else ())
    finished = {r["url"] for r in rows if r.get("status") in done_statuses}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_context().new_page()

        if URLS_FILE.exists():
            urls = pd.read_csv(URLS_FILE)["url"].tolist()
            print(f"Loaded {len(urls)} URLs from {URLS_FILE}")
        else:
            urls = collect_urls(page)

        todo = [u for u in urls if u not in finished]
        if args.limit:
            todo = todo[: args.limit]
        print(f"{len(todo)} profiles to process\n")

        try:
            for i, url in enumerate(todo, 1):
                info = read_profile(page, url)
                print(f"[{i}/{len(todo)}] {info['name']}  contact button: {info['has_contact_button']}")
                if not info["has_contact_button"]:
                    info.update(status="no_contact")
                elif args.no_contacts:
                    info.update(status="scanned")
                else:
                    info.update(capture_contact(page, args.timeout))
                rows = [r for r in rows if r["url"] != url] + [info]
                save(rows)
                polite_sleep()
        except KeyboardInterrupt:
            print("\nStopped. Progress is saved; run again to continue.")
        finally:
            browser.close()

    df = pd.DataFrame(rows)
    if not df.empty:
        print("\nSummary:\n", df["status"].value_counts().to_string())
    print(f"Results: {OUT_FILE}")


if __name__ == "__main__":
    main()
