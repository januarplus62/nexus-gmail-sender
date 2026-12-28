"""Pengiriman dengan retry yang tidak menggandakan email."""
import http.client
import random
import time

import httplib2
from google.auth.exceptions import RefreshError, TransportError
from googleapiclient.errors import HttpError

from config import settings
from core import gmail_client
from core.errors import SendError
from core.log import get_logger

NETWORK_ERRORS = (OSError, httplib2.HttpLib2Error, http.client.HTTPException, TransportError)


def _wait_time(attempt: int, exc) -> float:
    if isinstance(exc, HttpError):
        try:
            return max(1.0, float(exc.resp.get("retry-after", "")))
        except ValueError:
            pass
    return min(2 ** attempt + random.random(), settings.MAX_RETRY_WAIT)


def send(client, raw: bytes, on_progress=None, on_retry=None, sleep=time.sleep) -> str:
    """Kirim pesan dan kembalikan Gmail message ID.

    Saat jaringan putus, sesi upload yang sama dilanjutkan: Google menjawab dengan hasil
    lama bila upload sebenarnya sudah selesai, sehingga email tidak terkirim dua kali.
    """
    log = get_logger()
    size = len(raw)
    request = gmail_client.send_request(client, raw)
    attempt = 0
    uncertain = False      # potongan terakhir sudah dikirim tetapi jawabannya tidak diterima
    while True:
        last_chunk = (request.resumable_uri is not None
                      and request.resumable_progress + settings.UPLOAD_CHUNK >= size)
        try:
            status, response = request.next_chunk()
        except KeyboardInterrupt:
            raise SendError("Pengiriman dibatalkan oleh pengguna.", uncertain or last_chunk) from None
        except RefreshError:
            raise SendError("Login kedaluwarsa. Jalankan: kirim gmail --login", uncertain) from None
        except HttpError as exc:
            code, reason = exc.resp.status, gmail_client.error_reason(exc)
            message = gmail_client.explain(exc)
            limited = reason in gmail_client.RATE_REASONS or (
                code == 429 and reason not in ("dailyLimitExceeded", "quotaExceeded"))
            if code >= 500:
                uncertain = uncertain or last_chunk
            elif not limited or uncertain:
                raise SendError(message, uncertain) from None
            else:
                # Penolakan pasti: pesan belum terkirim, aman memulai sesi baru.
                request = gmail_client.send_request(client, raw)
            error = exc
        except NETWORK_ERRORS as exc:
            uncertain = uncertain or last_chunk
            message, error = "Koneksi ke Gmail terputus.", exc
        else:
            if response is not None:
                message_id = response.get("id") if isinstance(response, dict) else None
                if not message_id:
                    raise SendError("Respons Gmail tidak memuat message ID.", uncertain=True)
                if on_progress:
                    on_progress(size, size)
                log.info("email diterima Gmail, id=%s", message_id)
                return message_id
            uncertain = False      # server memastikan upload belum selesai
            attempt = 0
            if on_progress and status:
                on_progress(status.resumable_progress, size)
            continue

        attempt += 1
        wait = _wait_time(attempt, error)
        log.warning("percobaan %d gagal: %s", attempt,
                    f"HTTP {error.resp.status}" if isinstance(error, HttpError) else type(error).__name__)
        if attempt >= settings.MAX_RETRIES or wait > settings.MAX_RETRY_WAIT:
            raise SendError(message, uncertain) from None
        if on_retry:
            on_retry(attempt, wait, message)
        try:
            sleep(wait)
        except KeyboardInterrupt:
            raise SendError("Pengiriman dibatalkan oleh pengguna.", uncertain) from None
