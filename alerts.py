"""
Discord webhook notifications for new compliance updates.
Sends ALL records to Discord by batching in groups of 10
(Discord's per-message embed limit).
"""

import logging
import time

import requests

from config import DISCORD_WEBHOOK_URL, REQUEST_TIMEOUT

logger = logging.getLogger(__name__)

SOURCE_COLOURS: dict[str, int] = {
    "RBI":     0x0052CC,   # blue
    "SEBI":    0x00875A,   # green
    "CERT-In": 0xDE350B,   # red
}
DEFAULT_COLOUR = 0x7B61FF  

BATCH_DELAY: float = 1.0

def _build_embed(record: dict) -> dict:
    source = record.get("source", "Unknown")
    colour = SOURCE_COLOURS.get(source, DEFAULT_COLOUR)

    fields = [
        {"name": "Date",   "value": record.get("date",   "N/A"), "inline": True},
        {"name": "Source", "value": source,                       "inline": True},
        {
            "name": "Link",
            "value": f"[View Full Circular]({record.get('link', '#')})",
            "inline": False,
        },
    ]

    return {
        "title": f"New Compliance Update - {source}",
        "description": record.get("title", "No title available"),
        "color": colour,
        "fields": fields,
        "footer": {"text": "Compliance Monitoring Agent"},
    }


def _post_to_discord(payload: dict) -> bool:
    """
    POST *payload* to the configured Discord webhook.
    Returns True on success, False on error.
    """
    if not DISCORD_WEBHOOK_URL:
        logger.warning("DISCORD_WEBHOOK_URL is not set - skipping alert.")
        return False

    try:
        response = requests.post(
            DISCORD_WEBHOOK_URL,
            json=payload,
            timeout=REQUEST_TIMEOUT,
        )
        # Handle Discord rate limiting
        if response.status_code == 429:
            retry_after = response.json().get("retry_after", 2)
            logger.warning("Discord rate limited. Retrying after %.1f seconds...", retry_after)
            time.sleep(retry_after)
            response = requests.post(
                DISCORD_WEBHOOK_URL,
                json=payload,
                timeout=REQUEST_TIMEOUT,
            )

        response.raise_for_status()
        return True
    except requests.RequestException as exc:
        logger.error("Discord alert failed: %s", exc)
        return False


def send_alert(record: dict) -> bool:
    embed = _build_embed(record)
    payload = {"embeds": [embed]}

    success = _post_to_discord(payload)
    if success:
        logger.info("Discord alert sent: %s", record.get("title", ""))
    return success


def send_summary_alert(new_records: list[dict]) -> bool:
    if not new_records:
        return True

    batch_size = 10
    total = len(new_records)
    batches = [new_records[i:i + batch_size] for i in range(0, total, batch_size)]
    all_success = True

    logger.info(
        "Sending %d records to Discord in %d batch(es)...",
        total,
        len(batches),
    )

    for batch_num, batch in enumerate(batches, start=1):
        embeds = [_build_embed(r) for r in batch]
        payload = {"embeds": embeds}

        success = _post_to_discord(payload)
        if success:
            logger.info(
                "Discord batch %d/%d sent (%d embeds).",
                batch_num,
                len(batches),
                len(embeds),
            )
        else:
            logger.error("Discord batch %d/%d FAILED.", batch_num, len(batches))
            all_success = False

        if batch_num < len(batches):
            time.sleep(BATCH_DELAY)

    return all_success
