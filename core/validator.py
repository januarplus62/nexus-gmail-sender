"""Validasi alamat email dan lampiran."""
import json
import os
import re
import stat
import zipfile
from dataclasses import dataclass
from email.utils import formataddr, getaddresses
from io import BytesIO
from pathlib import Path

from config import settings
from core.errors import ValidationError
from scanner.file_scanner import FoundFile

_EMAIL = re.compile(
    r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z][A-Za-z0-9-]{0,61}[A-Za-z0-9]")

# Jenis yang diblokir Gmail, termasuk di dalam ZIP.
BLOCKED_EXT = set("""
.ade .adp .apk .appimage .appx .bat .bin .cab .chm .cmd .com .cpl .deb .desktop .diagcab .dll .dmg
.elf .exe .ex_ .hta .img .ins .iso .isp .jar .js .jse .lib .lnk .mde .msc .msi .msix .msp .mst .nsh
.pif .ps1 .rpm .run .scr .sct .sh .shb .sys .vb .vbe .vbs .vhd .vxd .wsc .wsf .wsh .xll""".split())

# Karakter kontrol dan pembalik arah teks yang dapat menyamarkan ekstensi.
_BAD_NAME = re.compile(r"[\x00-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")


@dataclass(frozen=True)
class Recipient:
    email: str
    name: str = ""

    def __str__(self):
        return formataddr((self.name, self.email)) if self.name else self.email


@dataclass(frozen=True)
class Attachment:
    name: str
    data: bytes
    mime: str
    path: Path
    warning: str = ""

    @property
    def size(self) -> int:
        return len(self.data)


def check_header(text: str, label: str, limit: int = 900) -> str:
    text = text.strip()
    if any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise ValidationError(f"{label} tidak boleh memuat baris baru atau karakter kontrol.")
    if len(text) > limit:
        raise ValidationError(f"{label} terlalu panjang (maksimal {limit} karakter).")
    return text


def parse_recipients(items) -> list[Recipient]:
    """Terima 'a@x.com, Budi <b@x.com>' atau daftar berisi teks seperti itu."""
    if isinstance(items, str):
        items = [items]
    items = [check_header(i.replace(";", ","), "Alamat", 10_000) for i in items or [] if i.strip()]
    result: dict[str, Recipient] = {}
    for item in items:
        pairs = getaddresses([item])
        for name, email in pairs:
            if len(email) > 254 or not _EMAIL.fullmatch(email) or len(email.split("@")[0]) > 64:
                raise ValidationError(f"Alamat email tidak valid: {email or item!r}")
            result.setdefault(email.lower(), Recipient(email, name.strip()))
    return list(result.values())


def dedupe_recipients(to, cc, bcc):
    """Satu alamat cukup menerima sekali; prioritas To, CC, lalu BCC."""
    seen, out = set(), []
    for group in (to, cc, bcc):
        kept = [r for r in group if r.email.lower() not in seen]
        seen.update(r.email.lower() for r in kept)
        out.append(kept)
    if not out[0]:
        raise ValidationError("Penerima (To) belum diisi.")
    if len(seen) > settings.MAX_RECIPIENTS_PER_MESSAGE:
        raise ValidationError(f"Maksimal {settings.MAX_RECIPIENTS_PER_MESSAGE} penerima per email "
                              "agar tidak melanggar kebijakan pengiriman massal Gmail.")
    return out


def _check_zip(data: bytes, ext: str) -> None:
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            names = z.namelist()
    except (zipfile.BadZipFile, ValueError, NotImplementedError, OSError):
        raise ValidationError("arsip rusak atau bukan format yang benar") from None
    if ext in (".docx", ".xlsx"):
        folder = "word/" if ext == ".docx" else "xl/"
        if "[Content_Types].xml" not in names or not any(n.startswith(folder) for n in names):
            raise ValidationError(f"isi file bukan {ext[1:].upper()} yang valid")
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            raise ValidationError("dokumen memuat makro")
        return
    for n in names:
        if Path(n.rstrip(". ")).suffix.lower() in BLOCKED_EXT:
            raise ValidationError(f"ZIP memuat file executable: {_BAD_NAME.sub('?', n)}")


def check_content(name: str, data: bytes) -> str:
    """Cocokkan isi dengan ekstensi. Mengembalikan peringatan bila ada."""
    ext = Path(name).suffix.lower()
    if _BAD_NAME.search(name):
        raise ValidationError("nama file memuat karakter tersembunyi")
    if ext not in settings.ALLOWED_TYPES:
        raise ValidationError(f"format {ext or 'tanpa ekstensi'} tidak didukung")
    if not data:
        raise ValidationError("file kosong")
    if data.startswith((b"\x7fELF", b"#!")) or (data.startswith(b"MZ") and b"\0" in data[:1024]):
        raise ValidationError("isi file adalah program/skrip executable")

    if ext in (".txt", ".csv", ".json"):
        utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
        if b"\0" in data and not utf16:
            raise ValidationError("isi file bukan teks")
        if ext == ".json":
            try:
                json.loads(data)
            except (ValueError, RecursionError):
                raise ValidationError("isi file bukan JSON yang valid") from None
        return ""
    if ext in (".docx", ".xlsx", ".zip"):
        _check_zip(data, ext)
        return ""

    ok = {
        ".pdf": b"%PDF-" in data[:1024],
        ".doc": data.startswith((b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", b"{\\rtf")),
        ".xls": data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"),
        ".rar": data.startswith(b"Rar!\x1a\x07"),
        ".png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": data.startswith(b"\xff\xd8\xff"),
        ".jpeg": data.startswith(b"\xff\xd8\xff"),
        ".mp4": data[4:8] == b"ftyp",
        ".mp3": data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0),
    }[ext]
    if not ok:
        raise ValidationError(f"isi file tidak cocok dengan ekstensi {ext}")
    if ext == ".rar":
        return "isi arsip RAR tidak dapat diperiksa"
    if ext in (".doc", ".xls") and re.search(rb"V\0B\0A\0|_VBA_PROJECT", data):
        return "dokumen kemungkinan memuat makro"
    return ""


def load_attachment(found: FoundFile) -> Attachment:
    """Baca file sekali; data inilah yang di-preview dan dikirim."""
    try:
        fd = os.open(found.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode):
                raise ValidationError("bukan file biasa")
            if st.st_size > settings.MAX_ATTACHMENT_TOTAL:
                raise ValidationError("ukuran melebihi 25 MB")
            data = f.read(settings.MAX_ATTACHMENT_TOTAL + 1)
    except OSError as exc:
        raise ValidationError(f"tidak dapat dibaca ({exc.strerror})") from None
    if len(data) > settings.MAX_ATTACHMENT_TOTAL:
        raise ValidationError("ukuran melebihi 25 MB")
    name = found.path.name
    warning = check_content(name, data)
    return Attachment(name, data, settings.ALLOWED_TYPES[found.path.suffix.lower()], found.path, warning)


def load_attachments(files) -> tuple[list[Attachment], list[tuple[Path, str]]]:
    """Kembalikan (lampiran valid, [(path, alasan ditolak)])."""
    good, bad, total = [], [], 0
    for f in {f.path: f for f in files}.values():
        try:
            if total + f.size > settings.MAX_ATTACHMENT_TOTAL:
                raise ValidationError("total lampiran melebihi 25 MB")
            a = load_attachment(f)
            if total + a.size > settings.MAX_ATTACHMENT_TOTAL:
                raise ValidationError("total lampiran melebihi 25 MB")
            total += a.size
            good.append(a)
        except ValidationError as exc:
            bad.append((f.path, str(exc)))
    return good, bad
