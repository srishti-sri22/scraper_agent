"""
db.py
-----
MongoDB helpers for storing and querying compliance records.

Each source (RBI, SEBI, CERT-In) has its OWN collection so that
records are cleanly separated in the database.

Schema (per document in each collection):
    _id        : ObjectId (auto)
    title      : str
    date       : str
    source     : str  ('RBI' | 'SEBI' | 'CERT-In')
    link       : str
    link_hash  : str  (MD5 of link - used as dedup key)
    inserted_at: datetime (UTC)
"""

import hashlib
import logging
from datetime import datetime, timezone

from pymongo import MongoClient, ASCENDING
from pymongo.collection import Collection
from pymongo.errors import PyMongoError

from config import MONGO_URI, MONGO_DB_NAME

logger = logging.getLogger(__name__)

# ── Source -> Collection name mapping ──────────────────────────────────────────
COLLECTION_MAP: dict[str, str] = {
    "RBI": "rbi_circulars",
    "SEBI": "sebi_circulars",
    "CERT-In": "certin_advisories",
}

# ── Module-level singleton ─────────────────────────────────────────────────────
_client: MongoClient | None = None
_collections: dict[str, Collection] = {}


def _get_client() -> MongoClient:
    """Return (and lazily initialise) the MongoDB client singleton."""
    global _client
    if _client is None:
        _client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5_000)
        logger.info("MongoDB: connected to %s / %s", MONGO_URI, MONGO_DB_NAME)
    return _client


def _get_collection(source: str) -> Collection:
    """
    Return the MongoDB collection for a given *source*.
    Creates a unique index on link_hash on first access.
    """
    if source not in _collections:
        client = _get_client()
        db = client[MONGO_DB_NAME]
        col_name = COLLECTION_MAP.get(source, source.lower().replace("-", "_"))
        col = db[col_name]

        # Unique index on link_hash to prevent duplicates
        col.create_index(
            [("link_hash", ASCENDING)],
            unique=True,
            name="unique_link_hash",
        )
        _collections[source] = col
        logger.info("MongoDB: initialised collection '%s' for source '%s'", col_name, source)
    return _collections[source]


def _make_hash(link: str) -> str:
    """Return a stable MD5 hex-digest for *link*."""
    return hashlib.md5(link.encode("utf-8")).hexdigest()


# ── Public API ────────────────────────────────────────────────────────────────

def is_new_record(link: str, source: str) -> bool:
    """
    Return True if *link* has NOT been stored before in the
    collection for *source*.
    """
    col = _get_collection(source)
    try:
        return col.count_documents({"link_hash": _make_hash(link)}, limit=1) == 0
    except PyMongoError as exc:
        logger.error("MongoDB error in is_new_record: %s", exc)
        return False


def save_record(record: dict) -> bool:
    """
    Persist *record* to its source-specific MongoDB collection.
    Returns True on success, False if the record already exists or on error.
    """
    source = record.get("source", "UNKNOWN")
    col = _get_collection(source)
    doc = {
        "title": record.get("title", "N/A"),
        "date": record.get("date", "N/A"),
        "source": source,
        "link": record.get("link", ""),
        "link_hash": _make_hash(record.get("link", "")),
        "inserted_at": datetime.now(timezone.utc),
    }
    try:
        col.insert_one(doc)
        logger.debug("Saved record to '%s': %s", COLLECTION_MAP.get(source, source), doc["title"])
        return True
    except PyMongoError as exc:
        # DuplicateKeyError (code 11000) is expected for already-seen links
        if getattr(exc, "code", None) == 11000:
            logger.debug("Duplicate record skipped: %s", doc["link"])
        else:
            logger.error("MongoDB error in save_record: %s", exc)
        return False


def get_recent_records(source: str | None = None, limit: int = 20) -> list[dict]:
    """
    Return the most recently inserted *limit* records (newest first).
    If *source* is given, query only that source's collection.
    If None, query all collections and merge.
    """
    try:
        if source:
            col = _get_collection(source)
            return list(
                col.find({}, {"_id": 0, "link_hash": 0})
                   .sort("inserted_at", -1)
                   .limit(limit)
            )
        else:
            # Merge from all collections
            all_docs = []
            for src in COLLECTION_MAP:
                col = _get_collection(src)
                docs = list(
                    col.find({}, {"_id": 0, "link_hash": 0})
                       .sort("inserted_at", -1)
                       .limit(limit)
                )
                all_docs.extend(docs)
            # Sort merged list by inserted_at descending
            all_docs.sort(key=lambda d: d.get("inserted_at", datetime.min), reverse=True)
            return all_docs[:limit]
    except PyMongoError as exc:
        logger.error("MongoDB error in get_recent_records: %s", exc)
        return []


def close_connection() -> None:
    """Gracefully close the MongoDB client."""
    global _client, _collections
    if _client is not None:
        _client.close()
        _client = None
        _collections = {}
        logger.info("MongoDB connection closed.")
