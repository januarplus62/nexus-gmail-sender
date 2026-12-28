import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.errors import NexusError, ScanError, ValidationError
from interface.dashboard import parse_selection
from scanner import folder_scanner
from scanner.file_filter import FileFilter, parse_extensions, parse_size
from scanner.file_scanner import pick_file
from scanner.folder_scanner import scan


class ScannerTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="nexus-scan-"))
        self.addCleanup(shutil.rmtree, self.root)
        for name, size in {"a.pdf": 10, "Laporan Mei.docx": 2000, "skrip.sh": 5, ".rahasia.txt": 5,
                           "credentials.json": 5, "sub/b.pdf": 3000, "sub/dalam/c.TXT": 50,
                           ".ssh/kunci.txt": 5}.items():
            f = self.root / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"x" * size)

    def names(self, recursive=True, **flt):
        return sorted(f.path.name for f in scan(str(self.root), recursive, FileFilter(**flt)).files)

    def test_single_folder(self):
        self.assertEqual(self.names(False), ["Laporan Mei.docx", "a.pdf"])

    def test_recursive_skips_hidden_and_secret(self):
        self.assertEqual(self.names(), ["Laporan Mei.docx", "a.pdf", "b.pdf", "c.TXT"])

    def test_filters(self):
        self.assertEqual(self.names(extensions=parse_extensions("pdf, .TXT")), ["a.pdf", "b.pdf", "c.TXT"])
        self.assertEqual(self.names(name="laporan"), ["Laporan Mei.docx"])
        self.assertEqual(self.names(name="?.pdf"), ["a.pdf", "b.pdf"])
        self.assertEqual(self.names(min_size=parse_size("1KB"), max_size=parse_size("2,5 KB")),
                         ["Laporan Mei.docx"])

    def test_symlinks_not_followed(self):
        out = Path(tempfile.mkdtemp(prefix="nexus-luar-"))
        self.addCleanup(shutil.rmtree, out)
        (out / "luar.pdf").write_bytes(b"x")
        (self.root / "tautan").symlink_to(out)
        (self.root / "tautan.pdf").symlink_to(out / "luar.pdf")
        (self.root / "putaran").symlink_to(self.root)
        self.assertEqual(len(self.names()), 4)

    def test_other_owner_skipped(self):
        with mock.patch.object(folder_scanner.os, "getuid", return_value=os.getuid() + 1):
            self.assertEqual(self.names(), [])

    def test_forbidden_roots(self):
        (self.root / "ke_etc").symlink_to("/etc")
        for p in ("/", "/etc", "/usr/share", str(self.root / ".ssh"), str(self.root / "ke_etc"),
                  str(self.root / "tidakada"), str(self.root / "a.pdf")):
            with self.assertRaises(ScanError, msg=p):
                scan(p, True)

    def test_result_limit(self):
        with mock.patch.object(folder_scanner.settings, "MAX_SCAN_RESULTS", 2):
            r = scan(str(self.root), True)
        self.assertTrue(r.truncated)
        self.assertEqual(len(r.files), 2)

    def test_pick_file(self):
        self.assertEqual(pick_file(f"'{self.root}/Laporan Mei.docx'").size, 2000)
        (self.root / "intip.txt").symlink_to("/etc/passwd")
        for p in ("intip.txt", ".ssh/kunci.txt", "credentials.json", "sub", "tidakada.pdf"):
            with self.assertRaises(ScanError, msg=p):
                pick_file(str(self.root / p))

    def test_pick_other_owner_needs_flag(self):
        with mock.patch("scanner.file_scanner.os.getuid", return_value=os.getuid() + 1):
            with self.assertRaises(ScanError):
                pick_file(str(self.root / "a.pdf"))
            self.assertTrue(pick_file(str(self.root / "a.pdf"), allow_other_owner=True))

    def test_selection(self):
        self.assertEqual(parse_selection("1, 3 - 5", 5), [0, 2, 3, 4])
        self.assertEqual(parse_selection("semua", 3), [0, 1, 2])
        for bad in ("0", "6", "3-1", "x", "", "1,"):
            with self.assertRaises(ValidationError, msg=bad):
                parse_selection(bad, 5)

    def test_bad_filters(self):
        with self.assertRaises(NexusError):
            parse_extensions("exe")
        with self.assertRaises(NexusError):
            parse_size("besar")
