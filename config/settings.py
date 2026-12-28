"""Konstanta dan lokasi file aplikasi."""
import os
from pathlib import Path

APP_NAME = "NEXUS GMAIL SENDER"
APP_SLUG = "nexus-gmail-sender"
VERSION = "1.0.0"

PROJECT_DIR = Path(__file__).resolve().parent.parent

# NEXUS_GMAIL_HOME memindahkan semua data ke satu folder (dipakai pengujian).
_home = os.environ.get("NEXUS_GMAIL_HOME")
if _home:
    CONFIG_DIR = Path(_home) / "config"
    DATA_DIR = Path(_home) / "data"
    LOG_DIR = Path(_home) / "logs"
else:
    CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / APP_SLUG
    DATA_DIR = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / APP_SLUG
    LOG_DIR = PROJECT_DIR / "logs"

CLIENT_FILE = CONFIG_DIR / "credentials.json"
TOKEN_DIR = CONFIG_DIR / "tokens"
ACTIVE_FILE = CONFIG_DIR / "active_account"
DB_FILE = DATA_DIR / "history.db"
LOG_FILE = LOG_DIR / "nexus.log"

MB = 1024 * 1024
# Gmail: total lampiran 25 MB; pesan yang sudah di-encode maksimal 35 MB lewat API.
MAX_ATTACHMENT_TOTAL = 25 * MB
MAX_ENCODED_MESSAGE = 35 * MB
# Di atas ini, pesan ter-encode melewati 25 MB dan server non-Gmail sering menolak.
WARN_ATTACHMENT_TOTAL = 18 * MB

MAX_RECIPIENTS_PER_MESSAGE = 50
DAILY_RECIPIENT_LIMIT = 400      # di bawah batas akun Gmail pribadi (500/hari)
MIN_SEND_INTERVAL = 5            # detik antar pengiriman

UPLOAD_CHUNK = 512 * 1024        # wajib kelipatan 256 KB
HTTP_TIMEOUT = 60
MAX_RETRIES = 5
MAX_RETRY_WAIT = 60
LOGIN_TIMEOUT = 300

MAX_SCAN_RESULTS = 5000

ALLOWED_TYPES = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".zip": "application/zip",
    ".rar": "application/vnd.rar",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".mp4": "video/mp4",
    ".mp3": "audio/mpeg",
    ".json": "application/json",
}


def ensure_dirs() -> None:
    for d in (CONFIG_DIR, TOKEN_DIR, DATA_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(d, 0o700)
