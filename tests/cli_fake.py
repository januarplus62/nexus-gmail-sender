"""Jalankan main.py asli dengan alamat Google diarahkan ke server tiruan."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
_url = os.environ["FAKE_GOOGLE_URL"]
import main  # noqa: E402  (settings harus dimuat sebelum paket tests mengganti NEXUS_GMAIL_HOME)
from tests import fake_google  # noqa: E402

for p in fake_google.patches(_url):
    p.start()
sys.exit(main.main())
