import json
import shutil
import tempfile
import unittest
from pathlib import Path

from config import settings
from tests import fake_google


class FakeCase(unittest.TestCase):
    """Server tiruan dan folder data bersih untuk setiap tes."""

    def setUp(self):
        for d in (settings.CONFIG_DIR, settings.DATA_DIR):
            shutil.rmtree(d, ignore_errors=True)
        settings.ensure_dirs()
        self.google = fake_google.FakeGoogle()
        self.addCleanup(self.google.close)
        for p in fake_google.patches(self.google.url):
            p.start()
            self.addCleanup(p.stop)

    def install_client(self):
        from security import credential_manager
        src = self.tmp() / "client.json"
        src.write_text(json.dumps(self.google.client_json()))
        credential_manager.install_client(src)

    def tmp(self) -> Path:
        d = tempfile.mkdtemp(prefix="nexus-data-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        return Path(d)
