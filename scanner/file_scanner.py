"""Pemeriksaan satu file yang ditunjuk langsung oleh pengguna."""
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from core.errors import ScanError
from scanner.file_filter import sensitive_reason


@dataclass(frozen=True)
class FoundFile:
    path: Path
    size: int
    mtime: float


def user_path(text: str) -> Path:
    """Path masukan pengguna; tanda kutip hasil drag-and-drop dibuang."""
    text = text.strip()
    if len(text) > 1 and text[0] == text[-1] and text[0] in "'\"":
        text = text[1:-1]
    return Path(text).expanduser()


def pick_file(text: str, allow_other_owner: bool = False) -> FoundFile:
    raw = user_path(text)
    try:
        path = raw.resolve(strict=True)     # symlink dinilai berdasarkan tujuan aslinya
        st = path.stat()
    except (OSError, RuntimeError):
        raise ScanError(f"File tidak ditemukan atau tidak dapat dibuka: {raw}") from None
    if not stat.S_ISREG(st.st_mode):
        raise ScanError(f"Bukan file biasa: {raw}")
    reason = sensitive_reason(path)
    if reason:
        raise ScanError(f"File ditolak, {reason}: {path}")
    if st.st_uid != os.getuid() and not allow_other_owner:
        raise ScanError(f"File milik pengguna lain: {path}. Jika Anda memang berhak, "
                        "tambahkan --allow-other-owner")
    if not os.access(path, os.R_OK):
        raise ScanError(f"Tidak ada izin membaca: {path}")
    return FoundFile(path, st.st_size, st.st_mtime)
