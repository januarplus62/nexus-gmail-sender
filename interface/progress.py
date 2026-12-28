"""Animasi loading, tahapan login, dan panel pengiriman."""
import time
from contextlib import contextmanager

from rich.console import Group
from rich.live import Live
from rich.panel import Panel
from rich.progress import (BarColumn, DownloadColumn, Progress, TaskProgressColumn,
                           TimeRemainingColumn, TransferSpeedColumn)
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from config import settings
from interface.terminal import clean, console, error, remote_login_guide


def loading(text: str):
    return console.status(f"[cyan]{text}[/]", spinner="dots")


class LoginView:
    """Daftar tahap login; tahap aktif beranimasi, tahap selesai dicentang."""

    STAGES = (("browser", "Menunggu persetujuan Anda di browser"),
              ("identity", "Memverifikasi identitas akun"),
              ("save", "Menyimpan token dengan permission terbatas"))

    def __init__(self):
        self.current = 0
        self.state = "running"          # running, done, failed
        self.deadline = time.monotonic() + settings.LOGIN_TIMEOUT
        self.spinner = Spinner("dots", style="bold cyan")

    def __rich__(self):
        grid = Table.grid(padding=(0, 1))
        grid.add_column(width=2)
        grid.add_column()
        for i, (key, label) in enumerate(self.STAGES):
            if i < self.current or self.state == "done":
                grid.add_row(Text("✔", style="bold green"), label)
            elif i > self.current:
                grid.add_row(Text("○", style="dim"), Text(label, style="dim"))
            elif self.state == "failed":
                grid.add_row(Text("✘", style="bold red"), Text(label, style="red"))
            else:
                text = Text(label, style="bold cyan")
                if key == "browser":
                    left = max(0, int(self.deadline - time.monotonic()))
                    text.append(f"  sisa {left // 60}:{left % 60:02d}", style="dim")
                grid.add_row(self.spinner, text)
        color = {"running": "cyan", "done": "green", "failed": "red"}[self.state]
        return Panel(grid, title="[bold]PROSES LOGIN[/]", border_style=color, padding=(1, 2))


@contextmanager
def login_progress():
    """Menghasilkan on_stage(tahap, url) untuk security.oauth.login."""
    view = LoginView()
    live = Live(view, console=console, refresh_per_second=10)

    def on_stage(stage: str, url: str = ""):
        if stage == "paste":
            remote_login_guide(url)
            return
        if stage == "retry":
            error(url)
            return
        view.current = [key for key, _ in view.STAGES].index(stage)
        if stage == "browser":
            # Dicetak di luar panel dan tanpa pemotongan baris agar tetap bisa disalin.
            console.print("[dim]Browser tidak terbuka? Salin alamat ini:[/]")
            console.print(Text(url, style="blue"), soft_wrap=True)
            console.print()
        if not live.is_started:
            live.start()

    try:
        yield on_stage
        view.state = "done"
    except BaseException:
        view.state = "failed"
        raise
    finally:
        if live.is_started:
            live.stop()


class SendView:
    def __init__(self, draft, total: int):
        self.draft = draft
        self.state = "running"
        self.message = "Menghubungkan ke Gmail API"
        self.spinner = Spinner("dots", style="bold cyan")
        self.progress = Progress(BarColumn(bar_width=None, complete_style="cyan", finished_style="green"),
                                 TaskProgressColumn(), DownloadColumn(), TransferSpeedColumn(),
                                 TimeRemainingColumn(), expand=True, console=console)
        self.task = self.progress.add_task("", total=total)

    def on_progress(self, done: int, size: int) -> None:
        self.message = "Mengunggah email ke Gmail"
        self.progress.update(self.task, completed=done, total=size)

    def on_retry(self, attempt: int, wait: float, message: str) -> None:
        self.message = f"{message} Mencoba lagi (#{attempt}) dalam {wait:.0f} detik"

    def __rich__(self):
        d = self.draft
        info = Table.grid(padding=(0, 2))
        info.add_column(style="dim")
        info.add_column(overflow="ellipsis", no_wrap=True)
        others = len(d.recipients) - 1
        info.add_row("Dari", clean(d.sender))
        info.add_row("Kepada", clean(f"{d.to[0]}" + (f"  dan {others} penerima lain" if others else "")))
        info.add_row("Subject", clean(d.subject or "(tanpa subject)"))
        info.add_row("Lampiran", f"{len(d.attachments)} file")

        status = Table.grid(padding=(0, 1))
        status.add_column(width=2)
        status.add_column()
        icon, style = {"running": (self.spinner, "bold cyan"),
                       "done": (Text("✔", style="bold green"), "bold green"),
                       "failed": (Text("✘", style="bold red"), "bold red")}[self.state]
        status.add_row(icon, Text(self.message, style=style))
        color = {"running": "cyan", "done": "green", "failed": "red"}[self.state]
        return Panel(Group(info, Text(), self.progress, Text(), status),
                     title="[bold]MENGIRIM EMAIL[/]", border_style=color, padding=(1, 2))


@contextmanager
def upload_progress(draft, total: int):
    """Menghasilkan (on_progress, on_retry) untuk core.sender.send."""
    view = SendView(draft, total)
    with Live(view, console=console, refresh_per_second=10):
        try:
            yield view.on_progress, view.on_retry
            view.state, view.message = "done", "Email diterima oleh Gmail"
        except BaseException:
            view.state, view.message = "failed", "Pengiriman tidak selesai"
            raise
