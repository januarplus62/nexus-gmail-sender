"""Log file dengan penyaring rahasia. Alamat dan isi email tidak dicatat."""
import logging
import os
import re
from logging.handlers import RotatingFileHandler

from config import settings

_SECRET = re.compile(
    r"ya29\.[\w.\-]+|1//[\w\-]+|GOCSPX-[\w\-]+|Bearer\s+\S+"
    r"|(?:access_token|refresh_token|client_secret|id_token|code)[\"']?\s*[=:]\s*[\"']?[^\s\"'&,}]+",
    re.I,
)


def redact(text: str) -> str:
    return _SECRET.sub("[DISENSOR]", text)


class _RedactFormatter(logging.Formatter):
    def format(self, record):
        return redact(super().format(record))


def get_logger() -> logging.Logger:
    logger = logging.getLogger("nexus")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        logger.propagate = False
        try:
            settings.ensure_dirs()
            os.close(os.open(settings.LOG_FILE, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600))
            handler = RotatingFileHandler(settings.LOG_FILE, maxBytes=settings.MB, backupCount=3,
                                          encoding="utf-8")
            handler.setFormatter(_RedactFormatter("%(asctime)s %(levelname)s %(message)s"))
        except OSError:
            handler = logging.NullHandler()
        logger.addHandler(handler)
    return logger
