# Compliance Monitoring Agent

A lightweight Python agent that continuously monitors Indian regulatory websites (RBI, SEBI, CERT-In), scrapes the latest circulars and advisories, stores them in MongoDB, and sends real-time Discord alerts for newly published updates.

---

## Architecture

```
┌──────────────┐      ┌──────────────┐      ┌──────────────┐
│   main.py    │─────▶│  scraper.py  │─────▶│  Regulator   │
│  (scheduler) │      │  (parsers)   │      │  Websites    │
└──────┬───────┘      └──────────────┘      └──────────────┘
       │
       ├──▶ db.py ──────▶ MongoDB (dedup + store)
       │
       └──▶ alerts.py ──▶ Discord Webhook (notifications)
```

### Module Responsibilities

| File          | Purpose                                                    |
|---------------|------------------------------------------------------------|
| `config.py`   | Central settings loaded from `.env`                        |
| `scraper.py`  | HTTP fetching + BeautifulSoup parsers for each source      |
| `db.py`       | MongoDB connection, dedup via MD5 hash, CRUD helpers       |
| `alerts.py`   | Discord webhook integration with rich embeds               |
| `main.py`     | Scheduler loop, orchestration, logging, graceful shutdown   |
| `test_agent.py`| Quick smoke-test for all three subsystems                 |

---

## Prerequisites

- **Python 3.10+**
- **MongoDB** running locally (or a remote MongoDB Atlas URI)
- **Discord Webhook URL** (optional — alerts are skipped if not configured)

---

## Setup

### 1. Clone & create virtual environment

```bash
git clone <repo-url>

python -m venv venv
# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment

Copy the `.env` file and fill in your values:

```env
MONGO_URI=mongodb://localhost:27017
MONGO_DB_NAME=compliance_agent
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...
POLL_INTERVAL_SECONDS=3600
REQUEST_TIMEOUT=15
```

> **Discord Webhook:** Server Settings → Integrations → Webhooks → New Webhook → Copy URL.

### 4. Start MongoDB

```bash
# If using local MongoDB
mongod --dbpath ./data
```

---

## Usage

### Run the agent (continuous monitoring)

```bash
python main.py
```

The agent will:
1. Scrape all configured sources immediately on startup.
2. Store new records in MongoDB.
3. Send a Discord summary alert if new circulars are found.
4. Sleep for 1 hour (configurable), then repeat.

### Run smoke tests

```bash
python test_agent.py
```

This validates scraping, database writes, and Discord delivery independently.

---

## Monitored Sources

| Source  | What is scraped                     | URL                                              |
|---------|-------------------------------------|--------------------------------------------------|
| RBI     | Press releases & circulars          | `rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx`  |
| SEBI    | Circulars & notifications           | `sebi.gov.in/sebiweb/home/HomeAction.do?...`      |
| CERT-In | Security advisories & vulnerability alerts | `cert-in.org.in`                            |

---

## How Deduplication Works

Each scraped record's `link` is hashed (MD5) and stored as `link_hash` in MongoDB with a **unique index**. Before inserting, the agent checks if the hash already exists — only truly new records are saved and alerted.

---

## Project Structure

```
Zato assingment/
├── .env                 # Environment variables (DO NOT commit)
├── .gitignore
├── requirements.txt
├── config.py            # Settings & source definitions
├── scraper.py           # Web scraping logic
├── db.py                # MongoDB operations
├── alerts.py            # Discord webhook alerts
├── main.py              # Entry-point & scheduler
└── README.md
```

---
