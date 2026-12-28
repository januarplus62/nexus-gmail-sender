from unittest import mock

from google.oauth2.credentials import Credentials

from core import sender
from core.errors import SendError, ValidationError
from core.gmail_client import build_client
from core.mail_builder import Draft
from core.validator import Attachment, Recipient
from database import history
from config import settings
from tests.base import FakeCase

RAW = b"Subject: x\r\n\r\n" + b"y" * (settings.UPLOAD_CHUNK * 2 + 100)     # tiga potongan


class SenderTest(FakeCase):
    def send(self, *faults, raw=RAW):
        self.google.faults = list(faults)
        self.waits, self.steps = [], []
        return sender.send(build_client(Credentials("akses")), raw,
                           on_progress=lambda d, t: self.steps.append(d), sleep=self.waits.append)

    def fails(self, *faults):
        with self.assertRaises(SendError) as c:
            self.send(*faults)
        return c.exception

    def test_success_with_progress(self):
        self.assertEqual(self.send(), "msg-0")
        self.assertEqual(self.google.messages, [RAW])
        self.assertEqual(self.steps, [settings.UPLOAD_CHUNK, settings.UPLOAD_CHUNK * 2, len(RAW)])

    def test_small_message(self):
        self.assertEqual(self.send(raw=b"Subject: a\r\n\r\nb"), "msg-0")

    def test_retries_recover(self):
        for faults in (["rate"], ["start500", "start500"], ["drop_before"], ["chunk500"],
                       ["drop_before", "query_drop", "chunk500"]):
            with self.subTest(faults):
                self.google.messages.clear()
                self.send(*faults)
                self.assertEqual(self.google.messages, [RAW])
                self.assertEqual(self.google.faults, [])

    def test_lost_reply_does_not_duplicate(self):
        self.send("drop_after")
        self.assertEqual(self.google.messages, [RAW])

    def test_lost_reply_then_offline_is_uncertain(self):
        e = self.fails("drop_after", *["query_drop"] * 20)
        self.assertTrue(e.uncertain)
        self.assertEqual(len(self.google.messages), 1)

    def test_quota_not_retried(self):
        e = self.fails("daily")
        self.assertIn("Kuota harian", str(e))
        self.assertFalse(e.uncertain)
        self.assertEqual(self.waits, [])

    def test_rate_limit_gives_up(self):
        e = self.fails(*["rate"] * 10)
        self.assertIn("rate limit", str(e))
        self.assertFalse(e.uncertain)
        self.assertEqual(len(self.waits), settings.MAX_RETRIES - 1)
        self.assertEqual(self.waits, sorted(self.waits))

    def test_api_disabled(self):
        self.assertIn("belum diaktifkan", str(self.fails("disabled")))

    def test_offline(self):
        client = build_client(Credentials("akses"))
        self.google.server.server_close()
        with self.assertRaises(SendError) as c:
            sender.send(client, RAW, sleep=lambda s: None)
        self.assertFalse(c.exception.uncertain)


class HistoryTest(FakeCase):
    def draft(self, n=1):
        return Draft("me@x.com", [Recipient(f"u{i}@x.com") for i in range(n)], "Judul", "ISI RAHASIA",
                     attachments=[Attachment("a.pdf", b"12345", "application/pdf", None)])

    def test_record(self):
        i = history.begin(self.draft())
        self.assertEqual(history.recent()[0]["status"], history.SENDING)
        history.finish(i, history.SUCCESS, "msg-9")
        history.finish(history.begin(self.draft()), history.FAILED, error="putus")
        rows = history.recent()
        self.assertEqual([r["status"] for r in rows], ["GAGAL", "BERHASIL"])
        self.assertEqual((rows[1]["message_id"], rows[1]["attachments"], rows[0]["error"]),
                         ("msg-9", [("a.pdf", 5)], "putus"))
        self.assertEqual(history.stats(), {"total": 2, "success": 1, "failed": 1, "uncertain": 0, "bytes": 5})
        self.assertNotIn(b"ISI RAHASIA", settings.DB_FILE.read_bytes())
        self.assertEqual(settings.DB_FILE.stat().st_mode & 0o777, 0o600)
        self.assertEqual(history.clear(), 2)
        self.assertEqual(history.stats()["bytes"], 0)

    def test_daily_limit_ignores_failures(self):
        with mock.patch.object(settings, "DAILY_RECIPIENT_LIMIT", 5):
            history.finish(history.begin(self.draft(3)), history.FAILED)
            history.begin(self.draft(3))
            with self.assertRaises(ValidationError):
                history.begin(self.draft(3))
        self.assertEqual(len(history.recent()), 2)

    def test_interval(self):
        self.assertEqual(history.seconds_until_allowed("me@x.com"), 0)
        history.begin(self.draft())
        self.assertGreater(history.seconds_until_allowed("me@x.com"), 0)
