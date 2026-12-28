"""Alur pengiriman 12 tahap."""
import time
from pathlib import Path

from config import settings
from core import gmail_client, sender, validator
from core.errors import AuthError, NexusError, SendError, ValidationError
from core.mail_builder import Draft, build
from database import history
from interface import dashboard, progress
from interface import terminal as ui
from scanner.file_filter import FileFilter, parse_extensions, parse_size
from scanner.file_scanner import pick_file
from security import credential_manager as store
from security import oauth


def do_login(open_browser: bool = True) -> str:
    ui.login_intro()
    with progress.login_progress() as on_stage:
        email = oauth.login(
            open_browser, on_stage,
            (lambda: ui.ask("Tempel alamat hasil login", required=True)) if ui.interactive() else None)
    ui.login_success(email)
    return email


def _account(opts):
    account = opts.account.strip().lower() if opts.account else store.active_account()
    if account is None:
        ui.warn("Belum ada akun Gmail yang login.")
        if not ui.confirm("Login sekarang?"):
            raise AuthError("Belum login. Jalankan: kirim gmail --login")
        account = do_login()
    with progress.loading("Memeriksa akun Gmail..."):
        creds = oauth.load(account)
        actual = oauth.fetch_email(creds)
    if actual != account:
        raise AuthError("Token tidak cocok dengan akun tersimpan. Jalankan: kirim gmail --login")
    ui.ok(f"Gmail terhubung: {account}")
    return account, creds


def _recipients(opts):
    if opts.to:
        to = validator.parse_recipients(opts.to)
        cc, bcc = validator.parse_recipients(opts.cc), validator.parse_recipients(opts.bcc)
    else:
        while True:
            try:
                to = validator.parse_recipients(ui.ask("Alamat penerima (pisahkan dengan koma)", required=True))
                break
            except ValidationError as exc:
                ui.error(exc)
        if len(to) == 1 and not to[0].name and not opts.name:
            opts.name = ui.ask("Nama penerima (opsional)")
        while True:
            try:
                cc = validator.parse_recipients(opts.cc or ui.ask("CC (opsional)"))
                bcc = validator.parse_recipients(opts.bcc or ui.ask("BCC (opsional)"))
                break
            except ValidationError as exc:
                if opts.cc or opts.bcc:
                    raise
                ui.error(exc)
    if opts.name:
        if len(to) != 1:
            raise ValidationError("--name hanya untuk satu penerima. Gunakan format: 'Nama <email>'.")
        to = [validator.Recipient(to[0].email, validator.check_header(opts.name, "Nama penerima", 200))]
    to, cc, bcc = validator.dedupe_recipients(to, cc, bcc)
    ui.ok(f"{len(to)} penerima, {len(cc)} CC, {len(bcc)} BCC")
    return to, cc, bcc


def _files(opts):
    """Tahap 4 dan 5: file yang disebut di perintah, atau menu interaktif."""
    chosen = [pick_file(f, opts.allow_other_owner) for f in opts.file or []]
    flt = FileFilter(parse_extensions(opts.ext), opts.filter_name or "",
                     parse_size(opts.min_size) if opts.min_size else 0,
                     parse_size(opts.max_size) if opts.max_size else None)
    found = []
    for folders, recursive in ((opts.folder, False), (opts.scan_folder, True)):
        for folder in folders or []:
            found += dashboard.run_scan(folder, recursive, flt)
    explicit = bool(opts.file or opts.folder or opts.scan_folder)
    if not explicit and not opts.no_attachment and ui.interactive():
        ui.step(5, "Pemilihan file")
        return dashboard.file_menu(opts.allow_other_owner)
    ui.step(5, "Pemilihan file")
    if found and not opts.all:
        if not ui.interactive():
            raise ValidationError("Terminal tidak interaktif: tambahkan --all untuk memilih semua hasil.")
        picked = dashboard.select_files(found)
        if not picked and not ui.confirm("Tidak ada file dipilih dari folder. Tetap lanjutkan?"):
            raise ui.Cancelled()
        found = picked
    elif (opts.folder or opts.scan_folder) and not found:
        if not ui.confirm("Tidak ada file yang cocok di folder. Tetap lanjutkan?"):
            raise ui.Cancelled()
    return chosen + found


def _attachments(files):
    with progress.loading("Memeriksa isi dan ukuran file..."):
        good, bad = validator.load_attachments(files)
    for path, reason in bad:
        ui.error(f"{path.name}: {reason}")
    for a in good:
        if a.warning:
            ui.warn(f"{a.name}: {a.warning}")
    if bad and not ui.confirm(f"{len(bad)} file ditolak. Lanjut tanpa file tersebut?"):
        raise ui.Cancelled()
    total = sum(a.size for a in good)
    if total > settings.WARN_ATTACHMENT_TOTAL:
        ui.warn(f"Total {ui.human_size(total)}: server penerima selain Gmail mungkin menolak email ini.")
    ui.ok(f"{len(good)} file valid, total {ui.human_size(total)}")
    return good


def _body(opts) -> str:
    if opts.message is not None:
        return opts.message.replace("\\n", "\n")
    if opts.message_file:
        try:
            return Path(opts.message_file).expanduser().read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            raise ValidationError(f"File pesan tidak dapat dibaca (harus UTF-8): {opts.message_file}") from None
    return ui.ask_body()


def _wait_turn(account: str) -> None:
    wait = history.seconds_until_allowed(account)
    if wait > 0:
        with progress.loading(f"Jeda antar pengiriman {wait:.0f} detik..."):
            time.sleep(wait)


def deliver(draft: Draft, raw: bytes, creds) -> int:
    """Tahap 10-12. Hanya dipanggil setelah konfirmasi."""
    ui.step(10, "Pengiriman melalui Gmail API")
    _wait_turn(draft.sender)
    client = gmail_client.build_client(creds)
    row = history.begin(draft)
    started = time.monotonic()
    status, message_id, message = history.UNCERTAIN, None, "Proses berhenti sebelum selesai."
    try:
        with progress.upload_progress(draft, len(raw)) as (on_progress, on_retry):
            message_id = sender.send(client, raw, on_progress, on_retry)
        status, message = history.SUCCESS, None
    except SendError as exc:
        status = history.UNCERTAIN if exc.uncertain else history.FAILED
        message = str(exc)
        if exc.uncertain:
            message += " Email mungkin sudah terkirim; periksa folder Terkirim sebelum mengulang."
    finally:
        seconds = time.monotonic() - started
        history.finish(row, status, message_id, message)
    ui.step(11, "Verifikasi respons API")
    if message_id:
        ui.ok("Gmail menerima email dan memberikan message ID.")
    else:
        ui.error("Gmail tidak mengonfirmasi pengiriman.")
    ui.step(12, "Pencatatan riwayat pengiriman")
    ui.ok("Tersimpan. Lihat dengan: kirim gmail --history")
    ui.result_panel(draft, status, message_id or "", message or "", seconds)
    return 0 if status == history.SUCCESS else 1


def run(opts) -> int:
    ui.step(1, "Inisialisasi aplikasi")
    settings.ensure_dirs()
    if not opts.dry_run and not ui.interactive():
        raise NexusError("Pengiriman membutuhkan konfirmasi di terminal interaktif. "
                         "Untuk pratinjau saja, pakai --dry-run.")
    ui.ok("Siap")

    ui.step(2, "Validasi akun Gmail")
    if opts.dry_run:
        account, creds = opts.account or store.active_account() or "me@example.com", None
        ui.warn("Mode --dry-run: akun tidak diperiksa dan email tidak akan dikirim.")
    else:
        account, creds = _account(opts)

    ui.step(3, "Validasi alamat penerima")
    to, cc, bcc = _recipients(opts)
    ui.step(4, "Pemindaian file")
    files = _files(opts)
    ui.step(6, "Validasi format dan ukuran")
    attachments = _attachments(files)

    ui.step(7, "Penyusunan email")
    subject = opts.subject if opts.subject is not None else ui.ask("Subject")
    draft = Draft(account, to, validator.check_header(subject, "Subject"), _body(opts), opts.html,
                  cc, bcc, attachments)
    raw = build(draft)
    ui.ok(f"Email tersusun ({ui.human_size(len(raw))} setelah encoding)")

    ui.step(8, "Preview email dan lampiran")
    ui.preview(draft)
    if opts.dry_run:
        ui.ok("Dry-run selesai. Tidak ada email yang dikirim.")
        return 0

    ui.step(9, "Konfirmasi pengguna")
    if not ui.confirm(f"Kirim email ini ke {len(draft.recipients)} penerima sekarang?"):
        raise ui.Cancelled()
    return deliver(draft, raw, creds)
