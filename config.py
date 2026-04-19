"""
Central configuration for the Compliance Monitoring Agent.
Load all settings from environment variables (or .env file via python-dotenv).
"""

import os
from dotenv import load_dotenv

load_dotenv()
MONGO_URI: str = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB_NAME: str = os.getenv("MONGO_DB_NAME", "compliance_agent")

DISCORD_WEBHOOK_URL: str = os.getenv("DISCORD_WEBHOOK_URL", "")
POLL_INTERVAL_SECONDS: int = int(os.getenv("POLL_INTERVAL_SECONDS", 3600))  # 1 hour
REQUEST_TIMEOUT: int = int(os.getenv("REQUEST_TIMEOUT", 15))
REQUEST_HEADERS: dict = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}

SOURCES: list[dict] = [
    {
        "name": "RBI",
        "url": "https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx",
        "parser_key": "rbi",
    },
    {
        "name": "SEBI",
        "url": "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=1&ssid=7&smid=0",
        "parser_key": "sebi",
    },
    {
        "name": "CERT-In",
        "url": "https://www.cert-in.org.in/",
        "parser_key": "certin",
    },
]
