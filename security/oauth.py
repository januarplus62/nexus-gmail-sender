"""Login, refresh, dan logout memakai OAuth 2.0 resmi Google."""
import json
import os
import webbrowser
from urllib.parse import parse_qs, urlsplit

import requests
from google.auth.exceptions import GoogleAuthError, RefreshError, TransportError
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow, WSGITimeoutError

from config import oauth_config, settings
from core.errors import AuthError, NexusError, ValidationError
from core.log import get_logger
from security import credential_manager as store

EXPIRED = "Login sudah kedaluwarsa atau dicabut. Jalankan lagi: kirim gmail --login"
REMOTE_REDIRECT = "http://127.0.0.1:53682/"
OFFLINE = "Tidak dapat terhubung ke Google. Periksa koneksi internet."


def fetch_email(creds: Credentials) -> str:
    """Alamat akun menurut Google; sekaligus membuktikan token masih berlaku."""
    try:
        with AuthorizedSession(creds) as session:
            r = session.get(oauth_config.USERINFO_URL, timeout=settings.HTTP_TIMEOUT)
    except RefreshError:
        raise AuthError(EXPIRED) from None
    except (requests.RequestException, TransportError):
        raise AuthError(OFFLINE) from None
    if r.status_code in (401, 403):
        raise AuthError(EXPIRED)
    try:
        r.raise_for_status()
        return r.json()["email"].lower()
    except (requests.RequestException, ValueError, KeyError):
        raise AuthError(f"Google tidak mengembalikan identitas akun (HTTP {r.status_code}).") from None


class _Prompt:
    """Meneruskan alamat login ke tampilan. Library memanggil format() lebih dari sekali."""

    def __init__(self, on_stage):
        self.on_stage, self.shown = on_stage, False

    def format(self, url: str) -> str:
        if not self.shown:
            self.shown = True
            self.on_stage("browser", url)
        return ""


def browser_available() -> bool:
    """False misalnya saat memakai SSH: tidak ada layar untuk membuka browser."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    try:
        webbrowser.get()
        return True
    except webbrowser.Error:
        return False


def parse_redirect(text: str, state: str) -> str:
    """Ambil kode login dari alamat http://127.0.0.1/... yang ditempel pengguna."""
    query = parse_qs(urlsplit("".join(text.split())).query)
    if "error" in query:
        raise AuthError(_explain(query["error"][0]))
    if "code" not in query or "state" not in query:
        raise ValidationError("Alamat belum lengkap. Salin seluruh alamat yang diawali http://127.0.0.1")
    if query["state"][0] != state:
        raise ValidationError("Alamat berasal dari percobaan login lain. Pakai alamat login yang terbaru.")
    return query["code"][0]


def _explain(error: str) -> str:
    return {
        "access_denied": "Login ditolak. Pastikan Anda menekan Continue dan akun terdaftar di Test users.",
        "invalid_grant": "Kode login sudah kedaluwarsa atau pernah dipakai. Ulangi login.",
        "invalid_client": "OAuth client tidak dikenali Google. Unduh ulang JSON lalu jalankan --setup.",
    }.get(error, f"Login gagal ({error}).")


def _login_remote(flow, on_stage, ask_redirect):
    """Login di perangkat lain. Alamat 127.0.0.1 di sana gagal dibuka, tetapi memuat kodenya."""
    flow.redirect_uri = REMOTE_REDIRECT
    url, state = flow.authorization_url(access_type="offline", prompt="consent select_account")
    on_stage("paste", url)
    for attempt in range(3):
        try:
            code = parse_redirect(ask_redirect(), state)
            break
        except ValidationError as exc:
            if attempt == 2:
                raise AuthError(str(exc)) from None
            on_stage("retry", str(exc))
    flow.fetch_token(code=code)
    return flow.credentials


def login(open_browser: bool = True, on_stage=lambda stage, info="": None, ask_redirect=None) -> str:
    """Jalankan login, simpan token, kembalikan alamat akun.

    Tanpa browser di komputer ini, ask_redirect dipakai untuk meminta alamat hasil login.
    Tahap: "browser" atau "paste" (beserta alamat login), "identity", lalu "save".
    """
    config = oauth_config.load_client_config(settings.CLIENT_FILE)
    # Google boleh mengembalikan scope berbeda; kita periksa sendiri di bawah.
    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
    flow = InstalledAppFlow.from_client_config(config, oauth_config.SCOPES,
                                               autogenerate_code_verifier=True)
    try:
        if ask_redirect and not (open_browser and browser_available()):
            creds = _login_remote(flow, on_stage, ask_redirect)
        else:
            creds = flow.run_local_server(
                host="127.0.0.1", port=0, open_browser=open_browser,
                timeout_seconds=settings.LOGIN_TIMEOUT,
                authorization_prompt_message=_Prompt(on_stage),
                success_message="NEXUS GMAIL SENDER\n\nPersetujuan diterima. Silakan tutup tab ini dan "
                                "lihat hasil login di terminal.",
                access_type="offline", prompt="consent select_account",
            )
    except (KeyboardInterrupt, NexusError):
        raise
    except (requests.ConnectionError, requests.Timeout):
        raise AuthError(OFFLINE) from None
    except Exception as exc:  # oauthlib memakai banyak jenis exception
        kind, error = type(exc), getattr(exc, "error", None)
        get_logger().warning("login gagal: %s.%s %s", kind.__module__, kind.__name__, error or "")
        if isinstance(exc, WSGITimeoutError):
            raise AuthError("Waktu login habis. Ulangi login.") from None
        raise AuthError(_explain(error or kind.__name__)) from None

    granted = creds.granted_scopes if creds.granted_scopes is not None else creds.scopes
    if oauth_config.SEND_SCOPE not in (granted or []):
        raise AuthError("Izin mengirim email tidak dicentang saat login. Ulangi dan setujui izin itu.")
    if not creds.refresh_token:
        raise AuthError("Google tidak memberikan refresh token. Ulangi login.")
    on_stage("identity")
    email = fetch_email(creds)
    on_stage("save")
    store.save_token(email, creds.to_json())
    store.set_active(email)
    get_logger().info("login berhasil")
    return email


def load(email: str, force_refresh: bool = False) -> Credentials:
    """Muat token akun dan perbarui bila kedaluwarsa."""
    try:
        creds = Credentials.from_authorized_user_info(json.loads(store.read_token(email)))
    except ValueError:
        raise AuthError("File token rusak. Jalankan lagi: kirim gmail --login") from None
    if force_refresh or not creds.valid:
        try:
            creds.refresh(Request())
        except TransportError:
            raise AuthError(OFFLINE) from None
        except RefreshError as exc:
            if getattr(exc, "retryable", False):
                raise AuthError("Server login Google sedang bermasalah. Coba lagi nanti.") from None
            raise AuthError(EXPIRED) from None
        except GoogleAuthError:
            raise AuthError(EXPIRED) from None
        store.save_token(email, creds.to_json())
        get_logger().info("token diperbarui")
    return creds


def logout(email: str) -> bool:
    """Cabut izin di Google lalu hapus token lokal. False bila pencabutan gagal."""
    revoked = False
    try:
        data = json.loads(store.read_token(email))
        r = requests.post(oauth_config.REVOKE_URL,
                          data={"token": data.get("refresh_token") or data.get("token")},
                          timeout=15)
        revoked = r.status_code == 200
    except (requests.RequestException, ValueError):
        pass
    finally:
        store.delete_token(email)
    get_logger().info("logout (dicabut di Google: %s)", revoked)
    return revoked
