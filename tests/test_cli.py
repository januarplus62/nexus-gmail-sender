"""Uji menyeluruh melalui terminal semu (pty): perintah asli, proses asli."""
import os
import pty
import re
import select
import subprocess
import sys
import time
from pathlib import Path
from unittest import mock

from database import history
from config import settings
from tests.base import FakeCase
from tests.fake_google import EMAIL, approve

HERE = Path(__file__).resolve().parent


class CliTest(FakeCase):
    def cli(self, *args, answers=(), cwd="/"):
        """answers: [(teks yang ditunggu, jawaban)]"""
        env = {**os.environ, "FAKE_GOOGLE_URL": self.google.url, "TERM": "xterm", "COLUMNS": "160",
               "NEXUS_GMAIL_HOME": str(settings.CONFIG_DIR.parent)}
        master, slave = pty.openpty()
        proc = subprocess.Popen([sys.executable, str(HERE / "cli_fake.py"), "gmail", *args],
                                stdin=slave, stdout=slave, stderr=slave, env=env, cwd=cwd,
                                start_new_session=True)
        os.close(slave)
        out, pos, queue, end = "", 0, list(answers), time.time() + 40
        while time.time() < end:
            if select.select([master], [], [], 0.1)[0]:
                try:
                    data = os.read(master, 65536)
                except OSError:
                    break
                if not data:
                    break
                out += data.decode(errors="replace")
            if queue and (i := out.find(queue[0][0], pos)) >= 0 and out.find("› ", i) >= 0:
                pos = len(out)
                answer = queue.pop(0)[1]
                os.write(master, ((answer(out) if callable(answer) else answer) + "\n").encode())
        else:
            proc.kill()
            self.fail("CLI tidak selesai:\n" + out[-2000:])
        os.close(master)
        self.assertEqual(queue, [], out[-2000:])
        return proc.wait(10), out

    def setUp(self):
        super().setUp()
        self.dir = self.tmp()
        (self.dir / "sub").mkdir()
        (self.dir / "laporan.pdf").write_bytes(b"%PDF-1.7 isi")
        (self.dir / "sub" / "data.csv").write_text("a,b\n")

    def login(self):
        self.install_client()
        code, out = self.cli("--login")
        self.assertEqual(code, 0, out)
        return out

    def test_login_send_history_logout(self):
        out = self.login()
        self.assertIn(EMAIL, out)
        self.assertIn("LOGIN BERHASIL", out)
        self.assertRegex(out, r"/auth\?\S+select_account")      # alamat utuh, bisa disalin
        self.assertNotIn("segar-rahasia", out)
        code, out = self.cli("--to", "a@gmail.com", "--subject", "Tes", "--message", "Halo",
                             "--file", "laporan.pdf", "--scan-folder", ".", "--ext", "csv",
                             answers=[("Pilih file", "1"), ("sekarang?", "ya")], cwd=self.dir)
        self.assertEqual(code, 0, out)
        self.assertIn("EMAIL TERKIRIM", out)
        self.assertIn("msg-0", out)
        self.assertEqual(len(self.google.messages), 1)
        self.assertIn(b"laporan.pdf", self.google.messages[0])
        self.assertIn(b"data.csv", self.google.messages[0])
        code, out = self.cli("--history")
        self.assertIn("msg-0", out)
        code, out = self.cli("--logout")
        self.assertEqual((code, self.google.revoked), (0, ["segar-rahasia"]))
        self.assertNotIn("segar-rahasia", settings.LOG_FILE.read_text())

    def test_login_over_ssh(self):
        self.install_client()

        def paste(out):
            return approve(re.search(r"http://\S+/auth\?\S+select_account", out)[0])
        with mock.patch.dict(os.environ, {"NEXUS_TEST_DISPLAY": ""}):
            code, out = self.cli("--login", answers=[("Tempel alamat", paste)])
        self.assertEqual(code, 0, out)
        self.assertIn("LOGIN BERHASIL", out)

    def test_nothing_sent_without_yes(self):
        self.login()
        for answer in ("tidak", "", "1"):
            code, out = self.cli("--to", "a@gmail.com", "--subject", "T", "--message", "H", "--no-attachment",
                                 answers=[("sekarang?", answer)])
            self.assertEqual(code, 1, out)
        self.assertEqual((self.google.messages, self.google.sessions), ([], {}))
        self.assertEqual(history.recent(), [])

    def test_failure_is_recorded(self):
        self.login()
        self.google.faults = ["daily"]
        code, out = self.cli("--to", "a@gmail.com", "--subject", "T", "--message", "H", "--no-attachment",
                             answers=[("sekarang?", "ya")])
        self.assertEqual(code, 1)
        self.assertIn("Kuota harian", out)
        self.assertIn("EMAIL GAGAL TERKIRIM", out)
        self.assertEqual(history.recent()[0]["status"], "GAGAL")

    def test_dashboard_interactive_send(self):
        self.login()
        code, out = self.cli(answers=[
            ("Menu", "1"), ("Alamat penerima", "a@gmail.com"), ("Nama penerima", "Ayu"), ("CC", ""),
            ("BCC", ""), ("Menu", "4"), ("Folder yang boleh", str(self.dir)), ("Izinkan", "ya"),
            ("Pilih file", "semua"), ("Menu", "0"), ("Subject", "Halo\nbaris satu\n."),
            ("sekarang?", "ya"), ("Menu", "0")])
        self.assertEqual(code, 0, out)
        self.assertIn(b"Ayu <a@gmail.com>", self.google.messages[0])
        self.assertIn(b"data.csv", self.google.messages[0])

    def test_piped_input_cannot_send(self):
        self.login()
        env = {**os.environ, "FAKE_GOOGLE_URL": self.google.url,
               "NEXUS_GMAIL_HOME": str(settings.CONFIG_DIR.parent)}
        r = subprocess.run([sys.executable, str(HERE / "cli_fake.py"), "gmail", "--to", "a@gmail.com",
                            "--subject", "T", "--message", "H"], input="ya\nya\n", env=env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.google.messages, [])
