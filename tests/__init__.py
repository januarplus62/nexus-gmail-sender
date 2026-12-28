"""Setiap proses pengujian memakai folder data sementara, bukan data asli pengguna."""
import atexit
import os
import shutil
import tempfile

_home = tempfile.mkdtemp(prefix="nexus-test-")
os.environ["NEXUS_GMAIL_HOME"] = _home
atexit.register(shutil.rmtree, _home, ignore_errors=True)
