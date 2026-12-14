"""
US Service Business Lead Generator — Craigslist edition.

WARNING: Review Craigslist's Terms of Service (Section 4.6) before running.
Automated access to Craigslist may violate their ToS. This tool uses
polite rate-limiting but compliance is the user's responsibility.

Usage:
  python main.py                          # run all states + categories
  python main.py --states "Texas,Florida" # specific states
  python main.py --categories "Plumbing,Roofing"
  python main.py --export-only            # re-export from existing DB
  python main.py --email-discovery        # fill missing emails from websites
"""
import argparse
import logging
import sys
import time

from config import US_CITIES, CATEGORIES, LOG_DIR, LOG_LEVEL
from database import init_db, job_exists, upsert_job, mark_job_done, insert_lead, \
    get_all_leads, get_leads_needing_email, update_email, get_stats
from sources import iter_city_category
from cleaner import clean_lead
from email_finder import find_email_on_website
from exporter import export_all
from deduplicator import deduplicate_leads


def setup_logging():
    log_file = LOG_DIR / "run.log"
    handlers = [
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(log_file, encoding="utf-8"),
    ]
    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
    )


def collect(states_filter: list[str] | None, categories_filter: list[str] | None):
    logger = logging.getLogger("main.collect")
    target_states = states_filter or list(US_CITIES.keys())
    target_categories = {
        name: val for name, val in CATEGORIES.items()
        if categories_filter is None or name in categories_filter
    }

    total_new = 0

    for state in target_states:
        cities = US_CITIES.get(state)
        if not cities:
            logger.warning("Unknown state: %s", state)
            continue

        for city_name, subdomain in cities:
            for cat_name, (cl_code, query) in target_categories.items():
                if job_exists(subdomain, cat_name):
                    logger.info("SKIP (done): %s / %s / %s", state, city_name, cat_name)
                    continue

                upsert_job(state, city_name, subdomain, cat_name, cl_code, query)
                logger.info("START: %s / %s / %s", state, city_name, cat_name)

                found = 0
                try:
                    for raw_lead in iter_city_category(subdomain, state, city_name, cat_name, cl_code, query):
                        lead = clean_lead(raw_lead)
                        if insert_lead(lead):
                            found += 1
                            total_new += 1
                except KeyboardInterrupt:
                    logger.info("Interrupted — progress saved to DB.")
                    raise
                except Exception as exc:
                    logger.error("Error on %s/%s/%s: %s", state, city_name, cat_name, exc)

                mark_job_done(subdomain, cat_name, pages=0, found=found)
                logger.info("DONE: %s / %s / %s — %d new leads", state, city_name, cat_name, found)

                # Pause between city+category combos
                time.sleep(3)

    logger.info("Collection finished. Total new leads this run: %d", total_new)
    return total_new


def run_email_discovery():
    logger = logging.getLogger("main.email_discovery")
    pending = get_leads_needing_email()
    logger.info("Email discovery: %d leads have websites but no email", len(pending))
    filled = 0
    for row in pending:
        email = find_email_on_website(row["website"])
        if email:
            update_email(row["post_id"], email)
            filled += 1
            logger.info("Found email for %s: %s", row["website"], email)
    logger.info("Email discovery complete: %d emails found", filled)


def main():
    parser = argparse.ArgumentParser(description="Craigslist US Service Lead Generator")
    parser.add_argument("--states", help="Comma-separated state names to scrape")
    parser.add_argument("--categories", help="Comma-separated category names to scrape")
    parser.add_argument("--export-only", action="store_true", help="Skip scraping, just export DB")
    parser.add_argument("--email-discovery", action="store_true", help="Run email discovery on collected leads")
    parser.add_argument("--no-dedup", action="store_true", help="Skip deduplication before export")
    args = parser.parse_args()

    setup_logging()
    logger = logging.getLogger("main")
    init_db()

    states_filter = [s.strip() for s in args.states.split(",")] if args.states else None
    cats_filter = [c.strip() for c in args.categories.split(",")] if args.categories else None

    if not args.export_only:
        try:
            collect(states_filter, cats_filter)
        except KeyboardInterrupt:
            logger.info("Stopped early. Use same command to resume.")

    if args.email_discovery:
        run_email_discovery()

    leads = get_all_leads()
    logger.info("Total leads in DB: %d", len(leads))

    if not args.no_dedup:
        leads = deduplicate_leads(leads)

    export_all(leads)

    stats = get_stats()
    print(f"DB stats: {stats['total']} total | {stats['with_phone']} with phone | {stats['with_email']} with email")


if __name__ == "__main__":
    main()
