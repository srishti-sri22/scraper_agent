"""
scraper.py
----------
Scraping logic for each regulatory source.
Each parser returns a list of dicts with keys:
    title  : str
    date   : str
    source : str
    link   : str
"""

import logging
import re
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

from config import REQUEST_HEADERS, REQUEST_TIMEOUT

logger = logging.getLogger(__name__)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_soup(url: str) -> BeautifulSoup | None:
    """Fetch *url* and return a BeautifulSoup object, or None on error."""
    try:
        response = requests.get(url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        return BeautifulSoup(response.text, "html.parser")
    except requests.RequestException as exc:
        logger.error("HTTP error fetching %s: %s", url, exc)
        return None


def _normalize_link(href: str, base_domain: str) -> str:
    """Ensure *href* is an absolute URL."""
    if not href or href.startswith(("javascript:", "#")):
        return ""
    if href.startswith("http"):
        return href
    return base_domain.rstrip("/") + "/" + href.lstrip("/")


def _today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


# ── RBI Parser ────────────────────────────────────────────────────────────────

def parse_rbi(url: str) -> list[dict]:
    """
    Scrape the RBI press-release page.

    The page lists press releases as <a> tags inside <td> cells.
    Each link has href like 'BS_PressReleaseDisplay.aspx?prid=62581'.
    The links live inside a <table class="tablebg"> and each <td>
    contains exactly one anchor tag with the title as text.
    """
    soup = _get_soup(url)
    if soup is None:
        return []

    records: list[dict] = []
    base = "https://www.rbi.org.in/Scripts"
    seen_links: set[str] = set()

    # Strategy: find all anchors whose href contains 'prid='
    # These are the actual press release links
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        if "prid=" not in href:
            continue

        title = anchor.get_text(strip=True)
        if not title:
            continue

        link = _normalize_link(href, base)
        if not link or link in seen_links:
            continue
        seen_links.add(link)

        # Try to extract date from a sibling/parent <td>
        date_text = _today_str()
        parent_row = anchor.find_parent("tr")
        if parent_row:
            cells = parent_row.find_all("td")
            for cell in cells:
                cell_text = cell.get_text(strip=True)
                # RBI dates look like 'Apr 19, 2026' or '19-04-2026'
                if re.search(r"\d{1,2}[\s\-/]\w{3}[\s\-/]\d{4}|\w{3}\s+\d{1,2},?\s+\d{4}|\d{1,2}[-/]\d{1,2}[-/]\d{4}", cell_text):
                    date_text = cell_text
                    break

        records.append({
            "title": title,
            "date": date_text,
            "source": "RBI",
            "link": link,
        })

    logger.info("RBI: scraped %d records", len(records))
    return records


# ── SEBI Parser ───────────────────────────────────────────────────────────────

def parse_sebi(url: str) -> list[dict]:
    """
    Scrape SEBI's circular / regulation listing page.

    The page lists items as <a> tags with full absolute URLs to
    sebi.gov.in/legal/... pages. Each link's text is the circular title.
    """
    soup = _get_soup(url)
    if soup is None:
        return []

    records: list[dict] = []
    seen_links: set[str] = set()

    # Strategy: find all anchors linking to /legal/ paths
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        if "/legal/" not in href:
            continue

        title = anchor.get_text(strip=True)
        if not title or len(title) < 10:  # skip tiny/nav links
            continue

        link = href if href.startswith("http") else "https://www.sebi.gov.in" + href
        if link in seen_links:
            continue
        seen_links.add(link)

        # Try to extract a date from the URL path (e.g., /apr-2026/)
        date_text = _today_str()
        date_match = re.search(r"/(\w{3})-(\d{4})/", href)
        if date_match:
            month_str, year = date_match.groups()
            date_text = f"{month_str.capitalize()} {year}"

        records.append({
            "title": title,
            "date": date_text,
            "source": "SEBI",
            "link": link,
        })

    logger.info("SEBI: scraped %d records", len(records))
    return records


# ── CERT-In Parser ────────────────────────────────────────────────────────────

def parse_certin(url: str) -> list[dict]:
    """
    Scrape CERT-In's advisory pages.

    The main homepage at cert-in.org.in is a frameset that loads
    content from s2cMainServlet?pageid=PUBWEL01 inside an iframe.
    That inner page uses javascript:callSearch(...) links, which are
    not directly scrapable.

    Instead we scrape the public advisories pages directly:
      - https://www.cert-in.org.in/s2cMainServlet?pageid=PUBVLNOTES01&section=VLN
      - https://www.cert-in.org.in/s2cMainServlet?pageid=PUBADVHOME
    """
    records: list[dict] = []
    base = "https://www.cert-in.org.in"

    # Direct URLs that carry actual advisory/vulnerability data
    certin_pages = [
        ("https://www.cert-in.org.in/s2cMainServlet?pageid=PUBVLNOTES01&section=VLN", "Vulnerability Notes"),
        ("https://www.cert-in.org.in/s2cMainServlet?pageid=PUBADVHOME", "Advisories"),
    ]

    seen_links: set[str] = set()

    for page_url, section_name in certin_pages:
        soup = _get_soup(page_url)
        if soup is None:
            logger.warning("CERT-In: failed to fetch %s page", section_name)
            continue

        # Look for table rows with advisory links
        for row in soup.find_all("tr"):
            cells = row.find_all("td")
            if len(cells) < 2:
                continue

            # Find anchor in any cell
            anchor = None
            for cell in cells:
                anchor = cell.find("a", href=True)
                if anchor:
                    break

            if not anchor:
                continue

            href = anchor.get("href", "")
            title = anchor.get_text(strip=True)
            if not title or not href:
                continue

            link = _normalize_link(href, base)
            if not link or link in seen_links:
                continue
            seen_links.add(link)

            # Date from adjacent cells
            date_text = _today_str()
            for cell in cells:
                cell_text = cell.get_text(strip=True)
                if re.search(r"\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{4}[-/]\d{1,2}[-/]\d{1,2}|\w+\s+\d{1,2},?\s+\d{4}", cell_text):
                    date_text = cell_text
                    break

            records.append({
                "title": f"[{section_name}] {title}",
                "date": date_text,
                "source": "CERT-In",
                "link": link,
            })

        # Fallback: if no table rows, grab any content links
        if not records:
            for anchor in soup.find_all("a", href=True):
                href = anchor["href"]
                title = anchor.get_text(strip=True)
                if not title or len(title) < 10:
                    continue
                if href.startswith(("javascript:", "#", "mailto:")):
                    continue

                link = _normalize_link(href, base)
                if not link or link in seen_links:
                    continue
                seen_links.add(link)

                records.append({
                    "title": f"[{section_name}] {title}",
                    "date": _today_str(),
                    "source": "CERT-In",
                    "link": link,
                })

    logger.info("CERT-In: scraped %d records", len(records))
    return records


# ── Dispatcher ────────────────────────────────────────────────────────────────

PARSER_MAP = {
    "rbi": parse_rbi,
    "sebi": parse_sebi,
    "certin": parse_certin,
}


def scrape_source(source: dict) -> list[dict]:
    """
    Entry point called by main.py.
    *source* is one item from config.SOURCES.
    Returns a (possibly empty) list of record dicts.
    """
    parser_key = source.get("parser_key", "")
    parser_fn = PARSER_MAP.get(parser_key)
    if parser_fn is None:
        logger.error("No parser registered for key '%s'", parser_key)
        return []

    logger.info("Scraping source: %s (%s)", source["name"], source["url"])
    return parser_fn(source["url"])
