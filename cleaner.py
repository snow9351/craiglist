import re
import phonenumbers
import logging

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
)
_PHONE_RE = re.compile(
    r"(\+?1[\s.\-]?)?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}"
)
_URL_RE = re.compile(
    r"https?://[^\s<>\"'()]+|www\.[a-zA-Z0-9\-]+\.[a-zA-Z]{2,}[^\s<>\"'()]*"
)
_ZIP_RE = re.compile(r"\b(\d{5})(?:-\d{4})?\b")


def extract_phone(text: str) -> str:
    """Return first valid US phone number found in text, E.164-normalized."""
    for match in _PHONE_RE.finditer(text):
        raw = match.group()
        try:
            parsed = phonenumbers.parse(raw, "US")
            if phonenumbers.is_valid_number(parsed):
                return phonenumbers.format_number(
                    parsed, phonenumbers.PhoneNumberFormat.NATIONAL
                )
        except phonenumbers.NumberParseException:
            pass
    return ""


def extract_email(text: str) -> str:
    """Return first valid-looking email found in text."""
    for match in _EMAIL_RE.finditer(text):
        email = match.group().lower()
        # Skip craigslist anonymized emails and common noreply patterns
        if any(skip in email for skip in ("craigslist", "reply.craigslist", "noreply", "no-reply")):
            continue
        return email
    return ""


def extract_website(text: str, soup=None) -> str:
    """Extract the first non-craigslist URL from body text or href links."""
    # From raw text first
    for match in _URL_RE.finditer(text):
        url = match.group()
        if "craigslist" not in url:
            if not url.startswith("http"):
                url = "https://" + url
            return url.rstrip(".,;")

    # From anchor hrefs in BeautifulSoup object
    if soup:
        for a in soup.select("#postingbody a[href]"):
            href = a["href"]
            if href.startswith("http") and "craigslist" not in href:
                return href

    return ""


def extract_zip(text: str) -> str:
    m = _ZIP_RE.search(text)
    return m.group(1) if m else ""


def normalize_phone(phone: str) -> str:
    if not phone:
        return ""
    try:
        parsed = phonenumbers.parse(phone, "US")
        if phonenumbers.is_valid_number(parsed):
            return phonenumbers.format_number(
                parsed, phonenumbers.PhoneNumberFormat.NATIONAL
            )
    except phonenumbers.NumberParseException:
        pass
    return phone


def clean_lead(lead: dict) -> dict:
    lead = dict(lead)
    lead["business_name"] = lead.get("business_name", "").strip()
    lead["phone"] = normalize_phone(lead.get("phone", ""))
    lead["email"] = lead.get("email", "").lower().strip()
    lead["website"] = lead.get("website", "").strip().rstrip(".,;")
    lead["address"] = lead.get("address", "").strip()
    lead["city"] = lead.get("city", "").strip()
    lead["state"] = lead.get("state", "").strip()

    # Normalize zip
    zip_raw = lead.get("zip_code", "")
    if not zip_raw:
        # Try to find ZIP in address or business name
        zip_raw = extract_zip(lead.get("address", ""))
    lead["zip_code"] = zip_raw

    # Truncate overly long fields
    lead["business_name"] = lead["business_name"][:200]
    lead["address"] = lead["address"][:300]

    return lead
