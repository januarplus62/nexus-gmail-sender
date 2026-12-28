"""Filter hasil pemindaian dan aturan lokasi sensitif."""
import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path

from config import settings
from core.errors import ScanError, ValidationError

SYSTEM_DIRS = tuple(Path(p) for p in (
    "/etc", "/proc", "/sys", "/dev", "/boot", "/root", "/run", "/var", "/usr", "/bin", "/sbin",
    "/lib", "/lib64", "/snap", "/lost+found"))
# Media yang di-mount pengguna di /run/media tetap boleh.
SYSTEM_EXCEPTIONS = (Path("/run/media"),)
SECRET_DIRS = {"keyrings", "node_modules", "__pycache__"}
SECRET_FILES = ("credentials*.json", "client_secret*.json", "token*.json", "*service*account*.json",
                "id_rsa*", "id_ed25519*", "*password*.txt", "*recovery*code*.txt", "secrets.json")


def is_system_path(path: Path) -> bool:
    if path == Path("/"):
        return True
    if any(path.is_relative_to(e) for e in SYSTEM_EXCEPTIONS):
        return False
    return any(path.is_relative_to(d) for d in SYSTEM_DIRS)


def is_secret_dir(name: str) -> bool:
    """Folder tersembunyi mencakup .ssh, .gnupg, .config, .mozilla, .git, dan sejenisnya."""
    return name.startswith(".") or name.lower() in SECRET_DIRS


def is_secret_file(name: str) -> bool:
    low = name.lower()
    return low.startswith(".") or any(fnmatch.fnmatch(low, p) for p in SECRET_FILES)


def sensitive_reason(path: Path) -> str | None:
    """Alasan penolakan untuk path yang sudah di-resolve, atau None."""
    if is_system_path(path):
        return "berada di direktori sistem"
    if any(is_secret_dir(part) for part in path.parts[1:-1]):
        return "berada di direktori rahasia/tersembunyi"
    if is_secret_file(path.name):
        return "nama file mengindikasikan data rahasia"
    return None


def parse_size(text: str) -> int:
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*([kmg]?)i?b?\s*", text, re.I)
    if not m:
        raise ValidationError(f"Ukuran tidak valid: {text!r}. Contoh: 500KB, 10MB")
    return int(float(m[1].replace(",", ".")) * 1024 ** " kmg".index(m[2].lower() or " "))


def parse_extensions(items) -> frozenset[str]:
    if isinstance(items, str):
        items = [items]
    exts = {"." + e.strip().lstrip("*.").lower()
            for item in items or [] for e in item.replace(" ", ",").split(",") if e.strip()}
    unknown = exts - settings.ALLOWED_TYPES.keys()
    if unknown:
        raise ScanError("Ekstensi tidak didukung: " + ", ".join(sorted(unknown)))
    return frozenset(exts)


@dataclass(frozen=True)
class FileFilter:
    extensions: frozenset[str] = frozenset()
    name: str = ""            # potongan nama atau pola glob (*, ?)
    min_size: int = 0
    max_size: int | None = None

    def matches(self, name: str, size: int) -> bool:
        ext = Path(name).suffix.lower()
        if ext not in (self.extensions or settings.ALLOWED_TYPES):
            return False
        if self.name:
            pattern = self.name.lower()
            if not any(c in pattern for c in "*?["):
                pattern = f"*{pattern}*"
            if not fnmatch.fnmatchcase(name.lower(), pattern):
                return False
        return size >= self.min_size and (self.max_size is None or size <= self.max_size)
