"""Konfigurasi OAuth 2.0 Google."""
import json
from pathlib import Path
from urllib.parse import urlsplit

from core.errors import ConfigError

# gmail.send hanya bisa mengirim; aplikasi tidak dapat membaca kotak masuk.
SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
SCOPES = ["openid", "https://www.googleapis.com/auth/userinfo.email", SEND_SCOPE]

USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
TRUSTED_HOSTS = {"accounts.google.com", "oauth2.googleapis.com", "www.googleapis.com"}

SETUP_GUIDE = """\
1. Buka https://console.cloud.google.com/ lalu buat atau pilih sebuah project.
2. APIs & Services > Library > cari "Gmail API" > Enable.
3. Google Auth Platform (OAuth consent screen): isi nama aplikasi dan email,
   pilih Audience "External", lalu tambahkan Gmail Anda di "Test users".
4. Clients > Create client > Application type: "Desktop app" > Create.
5. Unduh file JSON client tersebut.
6. Jalankan:  kirim gmail --setup ~/Downloads/client_secret_xxx.json
7. Jalankan:  kirim gmail --login

Catatan: selama status aplikasi "Testing", login kedaluwarsa setelah 7 hari."""


def load_client_config(path: Path) -> dict:
    """Baca dan periksa file OAuth client. Isinya tidak pernah ditampilkan."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError("File OAuth client belum ada. Lihat: kirim gmail --setup-guide") from None
    except (OSError, ValueError):
        raise ConfigError("File OAuth client tidak dapat dibaca atau bukan JSON yang valid.") from None
    if not isinstance(data, dict) or not isinstance(data.get("installed"), dict):
        raise ConfigError('OAuth client harus bertipe "Desktop app" (bukan Web atau service account).')
    client = data["installed"]
    for key in ("client_id", "client_secret", "auth_uri", "token_uri"):
        if not isinstance(client.get(key), str) or not client[key]:
            raise ConfigError(f"File OAuth client tidak lengkap: '{key}' tidak ada.")
    for key in ("auth_uri", "token_uri"):
        if urlsplit(client[key]).hostname not in TRUSTED_HOSTS:
            raise ConfigError(f"'{key}' pada file OAuth client bukan alamat resmi Google.")
    return data
