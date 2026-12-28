"""Akses ke Gmail API resmi."""
import json
from io import BytesIO

import google_auth_httplib2
import httplib2
from googleapiclient.discovery import build as build_service
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseUpload

from config import settings


class UploadHttp(httplib2.Http):
    """httplib2 tanpa pengiriman ulang otomatis untuk potongan upload.

    Bawaan httplib2 mengulang PUT dengan body yang sudah habis terbaca saat koneksi putus,
    lalu menggantung sampai timeout. Pengulangan yang benar ditangani core.sender.
    """

    def request(self, uri, method="GET", body=None, headers=None, **kwargs):
        if method == "PUT":
            headers = {**(headers or {}), "accept-encoding": "identity"}
        return super().request(uri, method, body=body, headers=headers, **kwargs)

    def _conn_request(self, conn, request_uri, method, body, headers):
        if method != "PUT":
            return super()._conn_request(conn, request_uri, method, body, headers)
        try:
            if conn.sock is None:
                conn.connect()
            conn.request(method, request_uri, body, headers)
            response = conn.getresponse()
            content = response.read()
        except BaseException:
            conn.close()
            raise
        return httplib2.Response(response), content


def make_http(cls=UploadHttp):
    http = cls(timeout=settings.HTTP_TIMEOUT)
    # 308 pada upload resumable berarti "lanjutkan", bukan pengalihan.
    http.redirect_codes = http.redirect_codes - {308}
    return http


def build_client(creds):
    http = make_http()
    return build_service("gmail", "v1", http=google_auth_httplib2.AuthorizedHttp(creds, http=http),
                         cache_discovery=False)


def send_request(client, raw: bytes):
    """Request upload resumable; belum mengirim apa pun sampai next_chunk dipanggil."""
    media = MediaIoBaseUpload(BytesIO(raw), mimetype="message/rfc822",
                              chunksize=settings.UPLOAD_CHUNK, resumable=True)
    return client.users().messages().send(userId="me", body={}, media_body=media)


def error_reason(exc: HttpError) -> str:
    try:
        err = json.loads(exc.content)["error"]
        for item in err.get("errors") or []:
            if item.get("reason"):
                return item["reason"]
        for item in err.get("details") or []:
            if item.get("reason"):
                return item["reason"]
        return err.get("status", "")
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""


RATE_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "RATE_LIMIT_EXCEEDED"}


def explain(exc: HttpError) -> str:
    code, reason = exc.resp.status, error_reason(exc)
    if reason in ("accessNotConfigured", "SERVICE_DISABLED"):
        return "Gmail API belum diaktifkan di project Google Cloud Anda. Lihat: kirim gmail --setup-guide"
    if reason in ("dailyLimitExceeded", "quotaExceeded"):
        return "Kuota harian Gmail habis. Coba lagi besok."
    if code == 429 or reason in RATE_REASONS:
        return "Gmail membatasi pengiriman (rate limit/kuota). Tunggu beberapa saat atau coba besok."
    if code == 401:
        return "Login ditolak Google. Jalankan: kirim gmail --login"
    if code == 403:
        return f"Gmail menolak akses ({reason or 'forbidden'})."
    if code == 400:
        return f"Gmail menolak email karena tidak valid ({reason or 'bad request'})."
    if code == 413:
        return "Email terlalu besar menurut Gmail."
    if code >= 500:
        return f"Server Gmail sedang bermasalah (HTTP {code})."
    return f"Gmail API mengembalikan kesalahan HTTP {code} {reason}".strip()
