"""Pemindaian folder. Symlink tidak pernah diikuti."""
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

from config import settings
from core.errors import ScanError
from scanner.file_filter import FileFilter, is_secret_dir, is_secret_file, is_system_path
from scanner.file_scanner import FoundFile, user_path


@dataclass
class ScanResult:
    root: Path
    files: list[FoundFile] = field(default_factory=list)
    folders: int = 0
    skipped: int = 0          # symlink, rahasia, milik pengguna lain, tidak terbaca
    truncated: bool = False


def check_root(text: str) -> Path:
    raw = user_path(text)
    try:
        root = raw.resolve(strict=True)
    except (OSError, RuntimeError):
        raise ScanError(f"Folder tidak ditemukan: {raw}") from None
    if not root.is_dir():
        raise ScanError(f"Bukan folder: {raw}")
    if is_system_path(root) or any(is_secret_dir(p) for p in root.parts[1:]):
        raise ScanError(f"Folder sistem atau rahasia tidak boleh dipindai: {root}")
    if not os.access(root, os.R_OK | os.X_OK):
        raise ScanError(f"Tidak ada izin membuka folder: {root}")
    return root


def scan(folder: str, recursive: bool, flt: FileFilter = FileFilter(), on_folder=None) -> ScanResult:
    result = ScanResult(check_root(folder))
    uid = os.getuid()
    stack = [result.root]
    while stack:
        current = stack.pop()
        result.folders += 1
        if on_folder:
            on_folder(result)
        try:
            with os.scandir(current) as it:
                entries = sorted(it, key=lambda e: e.name.lower())
        except OSError:
            result.skipped += 1
            continue
        for entry in entries:
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                result.skipped += 1
                continue
            if stat.S_ISDIR(st.st_mode):
                if not recursive:
                    continue
                if st.st_uid != uid or is_secret_dir(entry.name) or is_system_path(Path(entry.path)):
                    result.skipped += 1
                else:
                    stack.append(Path(entry.path))
            elif stat.S_ISLNK(st.st_mode):
                result.skipped += 1
            elif stat.S_ISREG(st.st_mode) and flt.matches(entry.name, st.st_size):
                if st.st_uid != uid or is_secret_file(entry.name) or not os.access(entry.path, os.R_OK):
                    result.skipped += 1
                    continue
                if len(result.files) >= settings.MAX_SCAN_RESULTS:
                    result.truncated = True
                    stack.clear()
                    break
                result.files.append(FoundFile(Path(entry.path), st.st_size, st.st_mtime))
    result.files.sort(key=lambda f: str(f.path).lower())
    return result
