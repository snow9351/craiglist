"""
Deduplication helpers — the primary deduplication is by Craigslist post ID
in the database. This module handles post-collection cleanup.
"""
import re
import logging

logger = logging.getLogger(__name__)


def _normalize_name(name: str) -> str:
    name = name.lower().strip()
    # Remove common suffixes that don't change identity
    name = re.sub(r"\b(llc|inc|corp|co|ltd|services?|service)\b\.?", "", name)
    name = re.sub(r"[^a-z0-9 ]", " ", name)
    return re.sub(r"\s+", " ", name).strip()


def _normalize_phone(phone: str) -> str:
    return re.sub(r"\D", "", phone)


def deduplicate_leads(leads: list[dict]) -> list[dict]:
    """
    Remove duplicates from an in-memory list of leads.
    Priority: same phone > same normalized name + city.
    """
    seen_phones: set[str] = set()
    seen_name_city: set[tuple] = set()
    unique: list[dict] = []

    for lead in leads:
        phone = _normalize_phone(lead.get("phone", ""))
        name_key = (_normalize_name(lead.get("business_name", "")), lead.get("city", "").lower())

        if phone and phone in seen_phones:
            logger.debug("Duplicate phone: %s", phone)
            continue
        if name_key[0] and name_key in seen_name_city:
            logger.debug("Duplicate name+city: %s", name_key)
            continue

        if phone:
            seen_phones.add(phone)
        if name_key[0]:
            seen_name_city.add(name_key)

        unique.append(lead)

    removed = len(leads) - len(unique)
    if removed:
        logger.info("Deduplication removed %d records (%d → %d)", removed, len(leads), len(unique))
    return unique
