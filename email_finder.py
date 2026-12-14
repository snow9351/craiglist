"""
Discover publicly published contact emails from business websites.
Only accesses pages where robots.txt permits and common contact paths exist.
"""
import re
import time
import logging
import urllib.robotparser
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from config import REQUEST_TIMEOUT, RESPECT_ROBOTS_TXT
from cleaner import _EMAIL_RE

logger = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
}
_SESSION = requests.Session()
_SESSION.headers.update(_HEADERS)

_CONTACT_PATHS = ["/contact", "/contact-us", "/contactus", "/about", "/about-us", "/reach-us"]
_ROBOTS_CACHE: dict[str, bool] = {}


def _can_fetch(url: str) -> bool:
    if not RESPECT_ROBOTS_TXT:
        return True
    parsed = urlparse(url)
    origin = parsed.scheme + "://" + parsed.netloc
    if origin in _ROBOTS_CACHE:
        return _ROBOTS_CACHE[origin]
    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(origin + "/robots.txt")
    try:
        rp.read()
        allowed = rp.can_fetch(_HEADERS["User-Agent"], url)
    except Exception:
        allowed = True
    _ROBOTS_CACHE[origin] = allowed
    return allowed


def _fetch(url: str) -> str | None:
    try:
        resp = _SESSION.get(url, timeout=REQUEST_TIMEOUT, allow_redirects=True)
        if resp.status_code == 200:
            return resp.text
    except Exception as exc:
        logger.debug("email_finder fetch error for %s: %s", url, exc)
    return None


def _extract_emails_from_html(html: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    # Look in mailto: links first (highest confidence)
    emails = []
    for a in soup.select("a[href^='mailto:']"):
        href = a["href"].replace("mailto:", "").split("?")[0].strip().lower()
        if href and re.match(r"[^@]+@[^@]+\.[^@]+", href):
            emails.append(href)

    # Also scan visible text
    text = soup.get_text(separator=" ")
    for m in _EMAIL_RE.finditer(text):
        email = m.group().lower()
        if "example.com" in email or "domain.com" in email:
            continue
        if email not in emails:
            emails.append(email)

    return emails


def find_email_on_website(website_url: str) -> str:
    """
    Try to find a contact email on the given website.
    Checks homepage and common contact paths.
    Returns first valid email found, or empty string.
    """
    if not website_url:
        return ""

    parsed = urlparse(website_url)
    if not parsed.scheme:
        website_url = "https://" + website_url
        parsed = urlparse(website_url)

    base = parsed.scheme + "://" + parsed.netloc

    # Check homepage first
    if not _can_fetch(website_url):
        logger.debug("robots.txt blocks %s", website_url)
        return ""

    pages_to_try = [website_url] + [base + p for p in _CONTACT_PATHS]
    # Also try to find contact link on homepage
    try:
        html = _fetch(website_url)
        if html:
            emails = _extract_emails_from_html(html)
            if emails:
                return emails[0]

            # Look for contact page link on homepage
            soup = BeautifulSoup(html, "lxml")
            for a in soup.select("a[href]"):
                href = a["href"].lower()
                link_text = a.get_text(strip=True).lower()
                if any(kw in href or kw in link_text for kw in ("contact", "email", "reach")):
                    full = urljoin(website_url, a["href"])
                    if _can_fetch(full):
                        pages_to_try.insert(1, full)

        time.sleep(1)

        # Try known contact paths
        for page_url in pages_to_try[1:]:
            if not _can_fetch(page_url):
                continue
            page_html = _fetch(page_url)
            if page_html:
                emails = _extract_emails_from_html(page_html)
                if emails:
                    return emails[0]
            time.sleep(1)

    except Exception as exc:
        logger.debug("email_finder error for %s: %s", website_url, exc)

    return ""
