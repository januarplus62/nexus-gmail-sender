#!/usr/bin/env python3
"""NEXUS GMAIL SENDER - titik masuk perintah `kirim gmail`."""
import argparse
import os
import sys

from config import settings
from core.errors import NexusError
from core.log import get_logger

EXAMPLES = """contoh:
  kirim gmail                                        buka dashboard
  kirim gmail --setup ~/Downloads/client_secret.json pasang OAuth client
  kirim gmail --login
  kirim gmail --to user@gmail.com --file laporan.pdf
  kirim gmail --to "Budi <budi@gmail.com>" --subject Laporan --message "Terlampir" --file a.pdf b.xlsx
  kirim gmail --to user@gmail.com --scan-folder ~/Documents --ext pdf,docx --min-size 10KB
  kirim gmail --history

Email hanya dikirim setelah Anda menjawab "ya" pada konfirmasi."""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kirim gmail", description="Kirim email dan lampiran lewat Gmail API.",
                                epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter,
                                usage="kirim gmail [opsi]", allow_abbrev=False)
    p.add_argument("--version", action="version", version=f"{settings.APP_NAME} {settings.VERSION}")

    g = p.add_argument_group("akun")
    g.add_argument("--setup", metavar="JSON", help="pasang file OAuth client dari Google Cloud")
    g.add_argument("--setup-guide", action="store_true", help="tampilkan panduan Google Cloud")
    g.add_argument("--login", action="store_true", help="login atau tambah akun")
    g.add_argument("--no-browser", action="store_true", help="login dari perangkat lain (otomatis saat memakai SSH)")
    g.add_argument("--logout", action="store_true", help="cabut izin dan hapus token akun aktif")
    g.add_argument("--accounts", action="store_true", help="daftar akun tersimpan")
    g.add_argument("--switch", metavar="EMAIL", help="ganti akun aktif")
    g.add_argument("--account", metavar="EMAIL", help="akun pengirim untuk perintah ini saja")

    g = p.add_argument_group("email")
    g.add_argument("--to", nargs="+", action="extend", metavar="EMAIL", help="penerima")
    g.add_argument("--name", help="nama penerima (untuk satu penerima)")
    g.add_argument("--cc", nargs="+", action="extend", metavar="EMAIL")
    g.add_argument("--bcc", nargs="+", action="extend", metavar="EMAIL")
    g.add_argument("--subject")
    m = g.add_mutually_exclusive_group()
    m.add_argument("--message", help=r"isi pesan (\n = baris baru)")
    m.add_argument("--message-file", metavar="FILE", help="ambil isi pesan dari file teks/HTML")
    g.add_argument("--html", action="store_true", help="isi pesan berformat HTML")
    g.add_argument("--dry-run", action="store_true", help="susun dan tampilkan preview tanpa mengirim")

    g = p.add_argument_group("lampiran")
    g.add_argument("--file", nargs="+", action="extend", metavar="FILE", help="satu atau beberapa file")
    g.add_argument("--folder", nargs="+", action="extend", metavar="DIR", help="pilih dari satu folder")
    g.add_argument("--scan-folder", nargs="+", action="extend", metavar="DIR",
                   help="pilih dari folder beserta subfolder")
    g.add_argument("--all", action="store_true", help="pilih semua hasil pemindaian")
    g.add_argument("--ext", action="append", metavar="EXT", help="filter ekstensi, misal pdf,docx")
    g.add_argument("--filter-name", metavar="POLA", help="filter nama, misal laporan atau '*2026*'")
    g.add_argument("--min-size", metavar="UKURAN", help="misal 10KB")
    g.add_argument("--max-size", metavar="UKURAN", help="misal 5MB")
    g.add_argument("--no-attachment", action="store_true", help="kirim tanpa lampiran, lewati menu file")
    g.add_argument("--allow-other-owner", action="store_true",
                   help="izinkan file milik pengguna lain yang Anda sebut lewat --file")

    g = p.add_argument_group("lainnya")
    g.add_argument("--history", action="store_true", help="riwayat pengiriman")
    g.add_argument("--limit", type=int, default=20, help="jumlah baris riwayat (bawaan 20)")
    g.add_argument("--clear-history", action="store_true", help="hapus seluruh riwayat")
    g.add_argument("--check", action="store_true", help="periksa instalasi")
    return p


def logout(account=None) -> int:
    from interface import terminal as ui
    from security import credential_manager as store
    from security import oauth
    account = account or store.active_account()
    if not account:
        ui.warn("Tidak ada akun yang login.")
        return 0
    if oauth.logout(account.lower()):
        ui.ok(f"{account} sudah logout dan izinnya dicabut di Google.")
    else:
        ui.warn(f"Token {account} dihapus dari komputer, tetapi pencabutan di Google gagal. "
                "Cabut manual di https://myaccount.google.com/connections")
    return 0


def show_accounts() -> int:
    from interface import terminal as ui
    from security import credential_manager as store
    active = store.active_account()
    for email in store.accounts():
        ui.console.print(ui.clean(("* " if email == active else "  ") + email))
    if not active:
        ui.warn("Belum ada akun yang login.")
    return 0


def show_history(limit=20) -> int:
    from database import history
    from interface import terminal as ui
    ui.history_table(history.recent(max(1, limit)), history.stats())
    return 0


def clear_history() -> int:
    from database import history
    from interface import terminal as ui
    if not ui.confirm("Hapus seluruh riwayat pengiriman?"):
        raise ui.Cancelled("Riwayat tidak dihapus.")
    ui.ok(f"{history.clear()} catatan dihapus.")
    return 0


def check() -> int:
    """Validasi instalasi. Kredensial yang belum ada bukan kesalahan instalasi."""
    from config.oauth_config import load_client_config
    from core.gmail_client import build_client
    from database import history
    from interface import terminal as ui
    from security import credential_manager as store
    ui.ok(f"Python {sys.version.split()[0]} dan seluruh dependensi")
    settings.ensure_dirs()
    history.stats()
    ui.ok("Database riwayat")
    build_client(None)
    ui.ok("Definisi Gmail API")
    loose = [p for p in [settings.CONFIG_DIR, settings.DB_FILE, settings.CLIENT_FILE,
                         *settings.TOKEN_DIR.glob("*.json")] if p.exists() and p.stat().st_mode & 0o077]
    for p in loose:
        ui.error(f"Permission terlalu longgar: {p}")
    if not loose:
        ui.ok("Permission file")
    try:
        load_client_config(settings.CLIENT_FILE)
        ui.ok("OAuth client")
    except NexusError as exc:
        ui.warn(exc)
    ui.ok(f"Akun aktif: {store.active_account()}") if store.active_account() else ui.warn("Belum login")
    return 1 if loose else 0


def menu(parser) -> int:
    from core import workflow
    from interface import dashboard
    from interface import terminal as ui
    from security import credential_manager as store
    if not ui.interactive():
        parser.print_help()
        return 0

    def setup():
        dashboard.show_guide()
        path = ui.ask_path("Path file JSON OAuth client, kosongkan untuk kembali")
        if path:
            from scanner.file_scanner import user_path
            store.install_client(user_path(path))
            ui.ok("OAuth client terpasang.")

    def switch():
        show_accounts()
        email = ui.ask("Alamat akun yang diaktifkan, kosongkan untuk kembali")
        if email:
            store.set_active(email)
            ui.ok("Akun aktif diganti.")

    ui.banner()
    dashboard.main_menu([
        ("Kirim email", lambda: workflow.run(parser.parse_args([]))),
        ("Riwayat pengiriman", show_history),
        ("Login / tambah akun", workflow.do_login),
        ("Ganti akun", switch),
        ("Logout", lambda: logout() if ui.confirm("Logout dari akun aktif?") else None),
        ("Konfigurasi OAuth Google Cloud", setup),
    ])
    return 0


def dispatch(argv) -> int:
    parser = build_parser()
    if argv and argv[0].lower() in ("gmail", "(gmail)"):
        argv = argv[1:]
    elif argv and not argv[0].startswith("-"):
        parser.error(f"layanan {argv[0]!r} tidak dikenal. Gunakan: kirim gmail")
    elif not argv:
        parser.print_help()
        return 0
    opts = parser.parse_args(argv)

    from core import workflow
    from interface import dashboard
    from interface import terminal as ui
    from security import credential_manager as store
    if not argv:
        return menu(parser)
    if opts.check:
        return check()
    if opts.setup_guide:
        dashboard.show_guide()
        return 0
    if opts.setup:
        from scanner.file_scanner import user_path
        store.install_client(user_path(opts.setup))
        ui.ok("OAuth client terpasang. Lanjutkan dengan: kirim gmail --login")
        return 0
    if opts.login:
        ui.banner()
        workflow.do_login(not opts.no_browser)
        return 0
    if opts.logout:
        return logout(opts.account)
    if opts.accounts:
        return show_accounts()
    if opts.switch:
        store.set_active(opts.switch)
        ui.ok(f"Akun aktif: {opts.switch}")
        return 0
    if opts.history:
        return show_history(opts.limit)
    if opts.clear_history:
        return clear_history()
    ui.banner()
    return workflow.run(opts)


def main() -> int:
    os.umask(0o077)
    try:
        return dispatch(sys.argv[1:])
    except KeyboardInterrupt:
        print("\nDibatalkan.", file=sys.stderr)
        return 130
    except NexusError as exc:
        from interface import terminal as ui
        ui.error(exc)
        return 1
    except Exception as exc:  # jangan tampilkan traceback yang bisa memuat data pribadi
        get_logger().exception("kesalahan tak terduga")
        print(f"Kesalahan tak terduga ({type(exc).__name__}). Detail: {settings.LOG_FILE}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
