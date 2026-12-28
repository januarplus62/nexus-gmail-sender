"""Komponen tampilan dan input terminal."""
import glob
import os
import re
import sys
from datetime import datetime

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from config import settings
from core.errors import NexusError

try:
    import readline
except ImportError:
    readline = None

console = Console(highlight=False)
STATUS_STYLE = {"BERHASIL": "bold green", "GAGAL": "bold red",
                "TIDAK PASTI": "bold yellow", "MENGIRIM": "yellow"}


class Cancelled(NexusError):
    def __init__(self, message="Dibatalkan. Tidak ada email yang dikirim."):
        super().__init__(message)


def clean(text) -> Text:
    """Teks dari luar: markup tidak ditafsirkan, karakter kontrol diganti."""
    return Text(re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "?", str(text)))


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def banner() -> None:
    title = Text(settings.APP_NAME, style="bold cyan", justify="center")
    title.append(f"\nGmail API resmi · OAuth 2.0 · v{settings.VERSION}", style="dim")
    console.print(Panel(title, box=box.DOUBLE, border_style="cyan"))


def step(number: int, text: str) -> None:
    console.print(f"\n[cyan]{'━' * number}[/][bright_black]{'━' * (12 - number)}[/] "
                  f"[bold cyan]{number:>2}/12[/]  [bold]{text}[/]")


def ok(text) -> None:
    console.print(Text("  ✔ ", style="green") + clean(text))


def warn(text) -> None:
    console.print(Text("  ! ", style="bold yellow") + clean(text))


def error(text) -> None:
    console.print(Text("  ✘ ", style="bold red") + clean(text))


def interactive() -> bool:
    return sys.stdin.isatty()


def ask(label: str, default: str = "", required: bool = False) -> str:
    if not interactive():
        if required and not default:
            raise Cancelled(f"Butuh input '{label}', tetapi terminal tidak interaktif.")
        return default
    while True:
        console.print(f"[bold]{label}[/]" + (f" [dim](Enter = {default})[/]" if default else ""))
        try:
            value = input("› ").strip() or default
        except EOFError:
            raise Cancelled() from None
        if value or not required:
            return value
        error("Tidak boleh kosong.")


def ask_path(label: str) -> str:
    """Input path dengan pelengkapan Tab."""
    if readline is None:
        return ask(label)

    def complete(text, state):
        hits = glob.glob(glob.escape(os.path.expanduser(text)) + "*")
        hits = [h + "/" if os.path.isdir(h) else h for h in sorted(hits)]
        return hits[state] if state < len(hits) else None

    old, delims = readline.get_completer(), readline.get_completer_delims()
    readline.set_completer(complete)
    readline.set_completer_delims("\n")
    readline.parse_and_bind("tab: complete")
    try:
        return ask(label + " [dim](Tab untuk melengkapi)[/]")
    finally:
        readline.set_completer(old)
        readline.set_completer_delims(delims)


def ask_body() -> str:
    if not interactive():
        raise Cancelled("Isi pesan belum diberikan. Pakai --message atau --message-file.")
    console.print("[bold]Isi pesan[/] [dim](akhiri dengan satu baris berisi titik saja)[/]")
    lines = []
    while True:
        try:
            line = input("│ ")
        except EOFError:
            break
        if line.strip() == ".":
            break
        lines.append(line)
    return "\n".join(lines)


def confirm(question: str) -> bool:
    """Hanya 'ya' atau 'y' yang dianggap setuju; tidak ada jawaban otomatis."""
    if not interactive():
        return False
    console.print(f"[bold yellow]{question}[/] [dim](ya/tidak)[/]")
    try:
        return input("› ").strip().lower() in ("ya", "y")
    except EOFError:
        return False


def file_table(files, title: str, start: int = 1) -> None:
    table = Table(title=title, box=box.ROUNDED, border_style="cyan", title_style="bold")
    table.add_column("No", justify="right", style="cyan")
    table.add_column("Nama", overflow="fold")
    table.add_column("Tipe")
    table.add_column("Ukuran", justify="right")
    table.add_column("Diubah")
    table.add_column("Folder", overflow="fold", style="dim")
    for i, f in enumerate(files, start):
        too_big = f.size > settings.MAX_ATTACHMENT_TOTAL
        table.add_row(str(i), clean(f.path.name), clean(f.path.suffix[1:].upper()),
                      Text(human_size(f.size), style="red" if too_big else ""),
                      datetime.fromtimestamp(f.mtime).strftime("%d-%m-%Y %H:%M"),
                      clean(f.path.parent))
    console.print(table)


def preview(draft) -> None:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold")
    grid.add_column(overflow="fold")
    grid.add_row("Dari", clean(draft.sender))
    grid.add_row("Kepada", clean(", ".join(map(str, draft.to))))
    if draft.cc:
        grid.add_row("CC", clean(", ".join(map(str, draft.cc))))
    if draft.bcc:
        grid.add_row("BCC", clean(", ".join(map(str, draft.bcc))))
    grid.add_row("Subject", clean(draft.subject or "(tanpa subject)"))
    grid.add_row("Format", "HTML" if draft.html else "Teks biasa")
    grid.add_row("Lampiran", f"{len(draft.attachments)} file, {human_size(draft.attachment_size)}")
    console.print(Panel(grid, title="PREVIEW EMAIL", border_style="cyan"))
    body = draft.body if len(draft.body) <= 1500 else draft.body[:1500] + "\n… (dipotong di preview)"
    console.print(Panel(clean(body or "(pesan kosong)"), title="Isi pesan", border_style="dim"))
    if draft.attachments:
        table = Table(box=box.SIMPLE_HEAD, title="Lampiran", title_style="bold")
        table.add_column("Nama", overflow="fold")
        table.add_column("MIME", style="dim", overflow="fold")
        table.add_column("Ukuran", justify="right")
        table.add_column("Lokasi", overflow="fold", style="dim")
        for a in draft.attachments:
            table.add_row(clean(a.name), a.mime, human_size(a.size), clean(a.path.parent))
        console.print(table)


def login_intro() -> None:
    text = Text("Login dilakukan di halaman resmi Google melalui browser.\n\n")
    for mark, style, line in (("✔", "green", "Aplikasi hanya dapat mengirim email dan melihat alamat akun"),
                              ("✔", "green", "Password tidak pernah diminta oleh aplikasi ini"),
                              ("!", "yellow", "Pastikan izin mengirim email dicentang di halaman Google")):
        text.append(f"{mark} ", style=f"bold {style}").append(line + "\n")
    text.rstrip()
    console.print(Panel(text, title="[bold]LOGIN GMAIL[/]", border_style="cyan", padding=(1, 2)))


def remote_login_guide(url: str) -> None:
    console.print(Panel(
        "Tidak ada browser di komputer ini (misalnya karena memakai SSH).\n"
        "Login dari laptop atau HP Anda:\n\n"
        "[bold cyan]1.[/] Buka alamat di bawah ini di browser perangkat Anda.\n"
        "[bold cyan]2.[/] Pilih akun, centang izin mengirim email, lalu Continue.\n"
        "[bold cyan]3.[/] Browser akan menampilkan halaman [bold]gagal dibuka[/]. Itu normal.\n"
        "[bold cyan]4.[/] Salin seluruh alamat di address bar ([cyan]http://127.0.0.1:53682/?...[/])\n"
        "   lalu tempel di terminal ini.\n\n"
        "[yellow]Alamat hasil itu bersifat rahasia. Tempel hanya di terminal ini.[/]",
        title="[bold]LOGIN DARI PERANGKAT LAIN[/]", border_style="cyan", padding=(1, 2)))
    console.print(Text(url, style="blue"), soft_wrap=True)
    console.print()


def login_success(email: str) -> None:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="dim")
    grid.add_column(overflow="fold")
    grid.add_row("Akun aktif", Text(email, style="bold green"))
    grid.add_row("Izin", "Mengirim email")
    grid.add_row("Token", "Tersimpan di komputer ini, hanya dapat dibaca oleh Anda")
    grid.add_row("Berikutnya", Text("kirim gmail --to alamat@gmail.com", style="cyan"))
    console.print(Panel(grid, title="[bold green]✔ LOGIN BERHASIL[/]", border_style="green", padding=(1, 2)))


RESULT_TITLE = {"BERHASIL": "✔ EMAIL TERKIRIM", "GAGAL": "✘ EMAIL GAGAL TERKIRIM",
                "TIDAK PASTI": "! STATUS PENGIRIMAN TIDAK PASTI"}


def result_panel(draft, status: str, message_id: str = "", message: str = "", seconds: float = 0) -> None:
    style = STATUS_STYLE[status]
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="dim")
    grid.add_column(overflow="fold")
    grid.add_row("Status", Text(status, style=style))
    grid.add_row("Kepada", clean(", ".join(r.email for r in draft.recipients)))
    grid.add_row("Subject", clean(draft.subject or "(tanpa subject)"))
    grid.add_row("Lampiran", f"{len(draft.attachments)} file, {human_size(draft.attachment_size)}")
    grid.add_row("Waktu", f"{datetime.now():%d-%m-%Y %H:%M:%S} ({seconds:.1f} detik)")
    if message_id:
        grid.add_row("Message ID", clean(message_id))
    if message:
        grid.add_row("Keterangan", clean(message))
    console.print(Panel(grid, title=Text(RESULT_TITLE[status], style=style),
                        border_style=style.split()[-1], padding=(1, 2)))


def history_table(rows, stats) -> None:
    if not rows:
        console.print("Belum ada riwayat pengiriman.")
        return
    table = Table(title="RIWAYAT PENGIRIMAN", box=box.ROUNDED, border_style="cyan", title_style="bold")
    for name in ("Waktu", "Dari", "Kepada", "Subject", "Lampiran", "Status", "Message ID / Kesalahan"):
        table.add_column(name, overflow="fold")
    for r in rows:
        files = "\n".join(f"{n} ({human_size(s)})" for n, s in r["attachments"]) or "-"
        table.add_row(datetime.fromtimestamp(r["sent_at"]).strftime("%d-%m-%Y %H:%M:%S"),
                      clean(r["sender"]), clean(r["recipients"]), clean(r["subject"]), clean(files),
                      Text(r["status"], style=STATUS_STYLE.get(r["status"], "")),
                      clean(r["error"] or r["message_id"] or "-"))
    console.print(table)
    console.print(f"Total [bold]{stats['total']}[/] · [green]berhasil {stats['success']}[/] · "
                  f"[red]gagal {stats['failed']}[/] · [yellow]tidak pasti {stats['uncertain']}[/] · "
                  f"lampiran terkirim {human_size(stats['bytes'])}")
