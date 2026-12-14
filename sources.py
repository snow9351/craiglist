"""
Craigslist scraping module.

WARNING: Craigslist Terms of Use (Section 4.6) prohibit automated access.
This module uses polite rate-limiting but users are responsible for ToS compliance.

New URL structure (2024+):
  Search:  https://www.craigslist.org/search/area/{subdomain}?cat={code}&query={q}&s={offset}
  Detail:  https://www.craigslist.org/view/d/{city-slug}-{title}/{alphanumeric-id}
"""
import re
import time
import random
import logging
import urllib.robotparser
from datetime import datetime
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from config import RATE_LIMIT_DELAY, DETAIL_PAGE_DELAY, REQUEST_TIMEOUT, MAX_RETRIES, RESPECT_ROBOTS_TXT
from cleaner import extract_phone, extract_email, extract_website, extract_zip

logger = logging.getLogger(__name__)

CL_BASE = "https://www.craigslist.org"
PAGE_SIZE = 240  # Craigslist returns up to ~248; use 240 as threshold to detect more pages

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_session = requests.Session()
_session.headers.update(_HEADERS)

_robots_allowed: bool | None = None  # cached once for www.craigslist.org


def _check_robots() -> bool:
    global _robots_allowed
    if not RESPECT_ROBOTS_TXT:
        return True
    if _robots_allowed is not None:
        return _robots_allowed
    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(CL_BASE + "/robots.txt")
    try:
        rp.read()
        _robots_allowed = rp.can_fetch(_HEADERS["User-Agent"], CL_BASE + "/search/")
    except Exception:
        _robots_allowed = True
    if not _robots_allowed:
        logger.warning(
            "robots.txt disallows crawling craigslist.org. "
            "Set RESPECT_ROBOTS_TXT=false in .env to override."
        )
    return _robots_allowed


def _get(url: str, params: dict = None) -> requests.Response | None:
    for attempt in range(MAX_RETRIES):
        try:
            resp = _session.get(url, params=params, timeout=REQUEST_TIMEOUT, allow_redirects=True)
            if resp.status_code == 200:
                return resp
            if resp.status_code == 404:
                logger.debug("404: %s", url)
                return None
            if resp.status_code == 429:
                wait = 30 + attempt * 20
                logger.warning("Rate-limited (429) — waiting %ss", wait)
                time.sleep(wait)
                continue
            if resp.status_code in (403, 503):
                if attempt < MAX_RETRIES - 1:
                    time.sleep(10 + attempt * 10)
                continue
            return None
        except requests.ConnectionError as exc:
            logger.warning("Connection error: %s", exc)
            if attempt < MAX_RETRIES - 1:
                time.sleep(5)
        except requests.Timeout:
            logger.warning("Timeout: %s", url)
            if attempt < MAX_RETRIES - 1:
                time.sleep(5)
    return None


def _jitter(base: float = 1.0):
    time.sleep(base + random.uniform(0, 1.5))


def search_listings(subdomain: str, cl_code: str, query: str, start: int = 0) -> tuple[list[dict], bool]:
    """
    Fetch one page of Craigslist service search results.

    Returns (list_of_basic_lead_dicts, has_more_pages).
    Each dict has: url, title, phone_hint, location_text.
    """
    if not _check_robots():
        return [], False

    params: dict = {"cat": cl_code}
    if start > 0:
        params["s"] = start  # omit s=0 to avoid redirect
    if query:
        params["query"] = query

    url = f"{CL_BASE}/search/area/{subdomain}"
    resp = _get(url, params=params)
    if not resp:
        return [], False

    soup = BeautifulSoup(resp.text, "lxml")
    items = []

    for li in soup.select("li.cl-static-search-result"):
        a = li.select_one("a[href]")
        if not a:
            continue

        posting_url = a["href"]
        if not posting_url.startswith("http"):
            posting_url = CL_BASE + posting_url

        title = li.get("title", "").strip()
        if not title:
            title_el = li.select_one(".title")
            title = title_el.get_text(strip=True) if title_el else ""

        location_el = li.select_one(".location")
        location_text = location_el.get_text(strip=True) if location_el else ""

        # Many service providers put their phone in the title or location field
        phone_hint = extract_phone(title + " " + location_text)

        items.append({
            "url": posting_url,
            "title": title,
            "phone_hint": phone_hint,
            "location_text": location_text,
        })

    has_more = len(items) >= PAGE_SIZE
    logger.debug("  search_listings: %d items (start=%d, has_more=%s)", len(items), start, has_more)
    return items, has_more


def scrape_posting(item: dict, category: str, city: str, state: str) -> dict | None:
    """
    Fetch a Craigslist service posting detail page and extract business info.
    Falls back to search-result data (title, phone_hint) when detail page fails.
    """
    url = item["url"]
    _jitter(DETAIL_PAGE_DELAY)
    resp = _get(url)

    # --- Fallback: build lead from search result data only ---
    if not resp:
        if not item.get("title"):
            return None
        # Extract alphanumeric ID from URL as post_id
        uid_m = re.search(r"/([a-zA-Z0-9]{10,})$", url)
        return {
            "post_id": uid_m.group(1) if uid_m else url,
            "business_name": item["title"],
            "category": category,
            "phone": item.get("phone_hint", ""),
            "email": "",
            "website": "",
            "address": item.get("location_text", ""),
            "city": city,
            "state": state,
            "zip_code": extract_zip(item.get("location_text", "")),
            "source": url,
            "date_collected": datetime.now().isoformat(),
        }

    soup = BeautifulSoup(resp.text, "lxml")

    # --- Title ---
    title_el = (
        soup.select_one("#titletextonly")
        or soup.select_one("h1.postingtitle")
        or soup.select_one(".postingtitletext")
    )
    business_name = title_el.get_text(strip=True) if title_el else item["title"]
    # Strip location suffix like "(Birmingham)" appended to title in new layout
    business_name = re.sub(r"\s*\([^)]{0,40}\)\s*$", "", business_name).strip()
    # Strip trailing price
    business_name = re.sub(r"\s*\$[\d,]+(?:[/\w]+)?\s*$", "", business_name).strip()

    # --- Body ---
    body_el = soup.select_one("#postingbody") or soup.select_one("section.body")
    body_text = body_el.get_text(separator=" ", strip=True) if body_el else ""

    # --- Phone: body text first, fall back to search-result hint ---
    phone = extract_phone(body_text) or item.get("phone_hint", "")
    # Also try full page text if still nothing
    if not phone:
        phone = extract_phone(soup.get_text(separator=" "))

    # --- Email ---
    email = extract_email(body_text)

    # --- Website ---
    website = extract_website(body_text, soup)

    # --- Location / address ---
    loc_el = (
        soup.select_one(".postingtitletext small")
        or soup.select_one(".mapaddress")
    )
    address = loc_el.get_text(strip=True).strip("() ") if loc_el else item.get("location_text", "")

    # --- City / State from meta geo tags ---
    meta_city = soup.find("meta", {"name": "geo.placename"})
    meta_region = soup.find("meta", {"name": "geo.region"})
    if meta_city and meta_city.get("content"):
        city = meta_city["content"].strip()
    if meta_region and meta_region.get("content"):
        # Format: "US-AL" -> "AL"
        region = meta_region["content"].strip()
        if "-" in region:
            state = region.split("-", 1)[1]

    # --- ZIP ---
    zip_code = extract_zip(address) or extract_zip(body_text)

    # --- Post ID: prefer numeric from .postinginfo, fall back to URL alphanumeric ---
    post_id = ""
    for pi in soup.select(".postinginfo"):
        pid_m = re.search(r"post\s+id:\s*(\d+)", pi.get_text(), re.I)
        if pid_m:
            post_id = pid_m.group(1)
            break
    if not post_id:
        uid_m = re.search(r"/([a-zA-Z0-9]{10,})$", url)
        post_id = uid_m.group(1) if uid_m else url

    return {
        "post_id": post_id,
        "business_name": business_name,
        "category": category,
        "phone": phone,
        "email": email,
        "website": website,
        "address": address,
        "city": city,
        "state": state,
        "zip_code": zip_code,
        "source": url,
        "date_collected": datetime.now().isoformat(),
    }


def iter_city_category(
    subdomain: str,
    state: str,
    city: str,
    category: str,
    cl_code: str,
    query: str,
    max_pages: int = 50,
):
    """
    Generator that yields raw lead dicts for every listing in a city+category.
    Handles pagination automatically.
    """
    start = 0
    page = 0

    while page < max_pages:
        logger.info("  [%s / %s / %s] page %d (s=%d)", state, city, category, page + 1, start)
        items, has_more = search_listings(subdomain, cl_code, query, start)

        if not items:
            break

        for item in items:
            lead = scrape_posting(item, category, city, state)
            if lead:
                yield lead

        start += PAGE_SIZE
        page += 1

        if not has_more:
            break

        # Pause between pages
        time.sleep(RATE_LIMIT_DELAY + random.uniform(0, 2))
