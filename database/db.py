"""Koneksi dan skema SQLite."""
import os
import sqlite3
from contextlib import contextmanager

from config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sent_at REAL NOT NULL,
    sender TEXT NOT NULL,
    recipients TEXT NOT NULL,
    recipient_count INTEGER NOT NULL,
    subject TEXT NOT NULL,
    status TEXT NOT NULL,
    message_id TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS attachments (
    history_id INTEGER NOT NULL REFERENCES history(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    size INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_history_sender ON history(sender, sent_at);
"""


@contextmanager
def connect():
    settings.ensure_dirs()
    os.close(os.open(settings.DB_FILE, os.O_CREAT | os.O_RDWR, 0o600))
    conn = sqlite3.connect(settings.DB_FILE, timeout=10)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA)
        with conn:
            yield conn
    finally:
        conn.close()
