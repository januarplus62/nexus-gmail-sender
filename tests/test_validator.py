import shutil
import tempfile
import unittest
import zipfile
from email import message_from_bytes
from email.policy import default
from io import BytesIO
from pathlib import Path
from unittest import mock

from config import settings
from core import validator as v
from core.errors import ValidationError
from core.mail_builder import Draft, build
from scanner.file_scanner import pick_file


def make_zip(*names):
    b = BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n in names:
            z.writestr(n, "x")
    return b.getvalue()


OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 50
VALID = {
    "a.pdf": b"%PDF-1.7\n", "a.doc": OLE, "a.xls": OLE,
    "a.docx": make_zip("[Content_Types].xml", "word/document.xml"),
    "a.xlsx": make_zip("[Content_Types].xml", "xl/workbook.xml"),
    "a.csv": b"a,b\n1,2\n", "a.txt": "héllo".encode(), "a.zip": make_zip("foto.png"),
    "a.rar": b"Rar!\x1a\x07\x01\x00", "a.png": b"\x89PNG\r\n\x1a\n", "a.jpg": b"\xff\xd8\xff\xe0",
    "a.jpeg": b"\xff\xd8\xff\xe1", "a.mp4": b"\0\0\0\x20ftypisom", "a.mp3": b"ID3\x04", "a.json": b'{"a": 1}',
}


class ContentTest(unittest.TestCase):
    def test_all_supported_formats(self):
        self.assertEqual({Path(n).suffix for n in VALID}, set(settings.ALLOWED_TYPES))
        for name, data in VALID.items():
            v.check_content(name, data)
        self.assertTrue(v.check_content("a.rar", VALID["a.rar"]))

    def test_rejected(self):
        exe = b"MZ\x90\0" + b"\0" * 100
        cases = {"x.exe": exe, "x.pdf": exe, "x.txt": b"\x7fELF\0", "s.txt": b"#!/bin/sh\n", "k.pdf": b"",
                 "p.png": b"%PDF-1", "j.json": b"{rusak", "z.zip": b"PKrusak", "d.docx": make_zip("a.txt"),
                 "v.zip": make_zip("folder/virus.EXE"), "biner.csv": b"a\0b", "tanpa": b"x",
                 "m.docx": make_zip("[Content_Types].xml", "word/document.xml", "word/vbaProject.bin"),
                 "gambar\u202efdp.txt": b"halo"}
        for name, data in cases.items():
            with self.assertRaises(ValidationError, msg=name):
                v.check_content(name, data)

    def test_size_limits(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        for i in range(3):
            (d / f"{i}.txt").write_bytes(b"x" * 400)
        files = [pick_file(str(d / f"{i}.txt")) for i in range(3)]
        with mock.patch.object(settings, "MAX_ATTACHMENT_TOTAL", 1000):
            good, bad = v.load_attachments(files + files[:1])
        self.assertEqual((len(good), len(bad)), (2, 1))

    def test_full_25mb_fits_api_limit(self):
        a = v.Attachment("a.pdf", b"x" * settings.MAX_ATTACHMENT_TOTAL, "application/pdf", Path("/a.pdf"))
        raw = build(Draft("me@x.com", [v.Recipient("a@x.com")], "s", "b", attachments=[a]))
        self.assertLessEqual(len(raw), settings.MAX_ENCODED_MESSAGE)


class RecipientTest(unittest.TestCase):
    def test_parse(self):
        r = v.parse_recipients(['"Budi, S.Kom" <budi@gmail.com>, a.b+tes@x.co.id; A.B+tes@x.co.id', "c@x.com"])
        self.assertEqual([x.email for x in r], ["budi@gmail.com", "a.b+tes@x.co.id", "c@x.com"])
        self.assertEqual(r[0].name, "Budi, S.Kom")

    def test_invalid(self):
        for bad in ("budi", "a@", "@x.com", "a@x", "a b@x.com", "a..b@x.com", "a@-x.com",
                    "a@x.com\nBcc: korban@x.com"):
            with self.assertRaises(ValidationError, msg=bad):
                v.parse_recipients(bad)

    def test_dedupe_and_limit(self):
        a, b = v.Recipient("a@x.com"), v.Recipient("b@x.com")
        self.assertEqual(v.dedupe_recipients([a], [a, b], [b]), [[a], [b], []])
        with self.assertRaises(ValidationError):
            v.dedupe_recipients([], [a], [])
        with self.assertRaises(ValidationError):
            v.dedupe_recipients([v.Recipient(f"u{i}@x.com") for i in range(51)], [], [])


class BuildTest(unittest.TestCase):
    def draft(self, **kw):
        return Draft("me@x.com", [v.Recipient("a@x.com", "Ayu Ñ")], "Laporan é", "isi", **kw)

    def test_html_with_attachment(self):
        d = self.draft(html=True, cc=[v.Recipient("c@x.com")], bcc=[v.Recipient("d@x.com")],
                       attachments=[v.Attachment("résumé.pdf", b"%PDF-1", "application/pdf", Path("/x"))])
        d.body = "<style>p{}</style><p>Halo <b>dunia</b></p><p>dua</p>"
        m = message_from_bytes(build(d), policy=default)
        self.assertEqual(m["Subject"], "Laporan é")
        self.assertEqual(m["To"].addresses[0].display_name, "Ayu Ñ")
        self.assertEqual((m["Cc"], m["Bcc"]), ("c@x.com", "d@x.com"))
        self.assertEqual(m.get_body(("plain",)).get_content().splitlines()[:2], ["Halo dunia", "dua"])
        self.assertIn("<b>dunia</b>", m.get_body(("html",)).get_content())
        att = next(m.iter_attachments())
        self.assertEqual((att.get_filename(), att.get_content(), att.get_content_type()),
                         ("résumé.pdf", b"%PDF-1", "application/pdf"))

    def test_subject_injection(self):
        d = self.draft()
        d.subject = "x\r\nBcc: korban@x.com"
        with self.assertRaises(ValidationError):
            build(d)
