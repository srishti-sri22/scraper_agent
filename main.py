"""

Workflow (runs every POLL_INTERVAL_SECONDS):
    1. Iterate over configured sources (RBI, SEBI, CERT-In).
    2. Scrape latest circulars/notifications via scraper.py.
    3. For each scraped record:
         a. Check if it already exists in MongoDB (db.is_new_record).
         b. If new → save to MongoDB (db.save_record).
         c. Accumulate new records for batch Discord alert.
    4. Send a single Discord summary alert for all new records found.
    5. Sleep for POLL_INTERVAL_SECONDS and repeat.
"""

import logging
import signal
import sys
import time
from datetime import datetime, timezone

from config import POLL_INTERVAL_SECONDS, SOURCES
from scraper import scrape_source
from db import is_new_record, save_record, close_connection
from alerts import send_summary_alert


# ── Logging setup ─────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(open(sys.stdout.fileno(), mode='w', encoding='utf-8', closefd=False)),
        logging.FileHandler("compliance_agent.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)


# ── Graceful shutdown ─────────────────────────────────────────────────────────
def _handle_shutdown(signum, frame):  # noqa: ANN001
    logger.info("Shutdown signal received (%s). Cleaning up...", signum)
    close_connection()
    sys.exit(0)


signal.signal(signal.SIGINT, _handle_shutdown)
signal.signal(signal.SIGTERM, _handle_shutdown)


# ── Core polling logic ────────────────────────────────────────────────────────
def run_once() -> int:
    """
    Execute one full scrape-and-alert cycle across all sources.
    Returns the total number of new records found.
    """
    cycle_start = datetime.now(timezone.utc)
    logger.info("=" * 60)
    logger.info("Cycle started at %s UTC", cycle_start.strftime("%Y-%m-%d %H:%M:%S"))

    all_new_records: list[dict] = []

    for source in SOURCES:
        source_name = source.get("name", "Unknown")
        try:
            records = scrape_source(source)
        except Exception as exc:  # broad catch – keep agent alive
            logger.error("Unexpected error scraping %s: %s", source_name, exc, exc_info=True)
            continue

        new_for_source: list[dict] = []
        for record in records:
            link = record.get("link", "")
            if not link:
                continue
            if is_new_record(link, source_name):
                if save_record(record):
                    new_for_source.append(record)
                    logger.info("NEW  [%s] %s", source_name, record.get("title", "")[:80])
            else:
                logger.debug("SEEN   [%s] %s", source_name, record.get("title", "")[:80])

        logger.info(
            "Source %-8s -> %d scraped, %d new",
            source_name,
            len(records),
            len(new_for_source),
        )
        all_new_records.extend(new_for_source)

    # ── Send batched Discord alert ─────────────────────────────────────────
    if all_new_records:
        logger.info("Sending Discord alert for %d new records...", len(all_new_records))
        send_summary_alert(all_new_records)
    else:
        logger.info("No new records found this cycle – no alert sent.")

    elapsed = (datetime.now(timezone.utc) - cycle_start).total_seconds()
    logger.info("Cycle completed in %.1f s | %d new records total.", elapsed, len(all_new_records))
    return len(all_new_records)


def main() -> None:
    """Main loop: run scrape cycles indefinitely, sleeping between them."""
    logger.info("        Compliance Monitoring Agent -- Starting up          ")
    logger.info("Sources   : %s", [s["name"] for s in SOURCES])
    logger.info("Interval  : %d seconds (%d min)", POLL_INTERVAL_SECONDS, POLL_INTERVAL_SECONDS // 60)

    cycle_number = 0
    while True:
        cycle_number += 1
        logger.info("Starting cycle #%d", cycle_number)

        try:
            run_once()
        except Exception as exc:
            logger.critical("Unhandled exception in run_once: %s", exc, exc_info=True)

        logger.info("Sleeping for %d seconds until next cycle...", POLL_INTERVAL_SECONDS)
        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
