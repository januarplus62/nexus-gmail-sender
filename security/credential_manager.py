"""Penyimpanan token dan OAuth client dengan permission 0600."""
import os
import tempfile
from pathlib import Path
from urllib.parse import quote, unquote

from config import settings
from config.oauth_config import load_client_config
from core.errors import AuthError


def write_private(path: Path, content: str) -> None:
    """Tulis atomik; file sudah 0600 sejak dibuat."""
    settings.ensure_dirs()
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")   # mkstemp = 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def install_client(source: Path) -> None:
    load_client_config(source)
    write_private(settings.CLIENT_FILE, Path(source).read_text(encoding="utf-8"))


def _token_path(email: str) -> Path:
    return settings.TOKEN_DIR / (quote(email.lower(), safe="@") + ".json")


def save_token(email: str, token_json: str) -> None:
    write_private(_token_path(email), token_json)


def read_token(email: str) -> str:
    path = _token_path(email)
    try:
        if path.stat().st_mode & 0o077:
            os.chmod(path, 0o600)
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise AuthError(f"Akun {email} belum login. Jalankan: kirim gmail --login") from None


def delete_token(email: str) -> None:
    _token_path(email).unlink(missing_ok=True)
    if active_account() is None:
        rest = accounts()
        if rest:
            set_active(rest[0])
        else:
            settings.ACTIVE_FILE.unlink(missing_ok=True)


def accounts() -> list[str]:
    if not settings.TOKEN_DIR.is_dir():
        return []
    return sorted(unquote(p.stem) for p in settings.TOKEN_DIR.glob("*.json")
                  if not p.name.startswith("."))


def active_account() -> str | None:
    try:
        email = settings.ACTIVE_FILE.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    return email if email in accounts() else None


def set_active(email: str) -> None:
    email = email.strip().lower()
    if email not in accounts():
        raise AuthError(f"Akun {email} belum login. Jalankan: kirim gmail --login")
    write_private(settings.ACTIVE_FILE, email)
