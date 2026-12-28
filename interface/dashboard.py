"""Dashboard utama dan menu pemilihan file."""
import re

from rich import box
from rich.panel import Panel
from rich.table import Table

from config import settings
from config.oauth_config import SETUP_GUIDE
from core.errors import NexusError, ValidationError
from database import history
from interface import progress
from interface import terminal as ui
from scanner.file_filter import FileFilter, parse_extensions, parse_size
from scanner.file_scanner import pick_file
from scanner.folder_scanner import check_root, scan
from security import credential_manager as store

PAGE = 50


def parse_selection(text: str, count: int) -> list[int]:
    """'1,3-5' menjadi indeks [0, 2, 3, 4]; 'semua' memilih seluruhnya."""
    text = text.strip().lower()
    if text in ("semua", "all", "*"):
        return list(range(count))
    chosen: dict[int, None] = {}
    for part in re.split(r"[,\s]+", re.sub(r"\s*-\s*", "-", text)):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise ValidationError(f"Pilihan tidak dikenali: {part!r}. Contoh: 1,3-5 atau semua")
        a, b = int(m[1]), int(m[2] or m[1])
        if not 1 <= a <= b <= count:
            raise ValidationError(f"Nomor harus antara 1 dan {count}.")
        chosen.update(dict.fromkeys(range(a - 1, b)))
    return list(chosen)


def run_scan(folder: str, recursive: bool, flt: FileFilter):
    with progress.loading("Memindai folder...") as status:
        def on_folder(r):
            if r.folders % 20 == 0:
                status.update(f"[cyan]Memindai... {r.folders} folder, {len(r.files)} file[/]")
        result = scan(folder, recursive, flt, on_folder)
    ui.ok(f"{len(result.files)} file ditemukan di {result.folders} folder ({result.root})")
    if result.skipped:
        ui.warn(f"{result.skipped} item dilewati (symlink, tersembunyi/rahasia, atau tanpa izin).")
    if result.truncated:
        ui.warn(f"Hasil dibatasi {settings.MAX_SCAN_RESULTS} file. Persempit dengan filter.")
    return result.files


def select_files(files, single: bool = False):
    if not files:
        return []
    page = 0
    while True:
        start = page * PAGE
        ui.file_table(files[start:start + PAGE],
                      f"FILE DITEMUKAN {start + 1}-{min(start + PAGE, len(files))} dari {len(files)}",
                      start + 1)
        more = len(files) > PAGE
        hint = "satu nomor" if single else "misal 1,3-5 atau semua"
        text = ui.ask(f"Pilih file ({hint}; {'n = halaman berikut; ' if more else ''}0 = batal)", "0")
        if text == "0":
            return []
        if more and text.lower() == "n":
            page = (page + 1) % -(-len(files) // PAGE)
            continue
        try:
            picks = [files[i] for i in parse_selection(text, len(files))]
            if single and len(picks) != 1:
                raise ValidationError("Pilih tepat satu file.")
            return picks
        except ValidationError as exc:
            ui.error(exc)


def _ask_folder() -> str | None:
    folder = ui.ask_path("Folder yang boleh dipindai")
    if not folder:
        return None
    root = check_root(folder)
    ui.console.print(ui.clean(f"Folder: {root}"))
    return str(root) if ui.confirm("Izinkan aplikasi memindai folder ini?") else None


def file_menu(allow_other_owner: bool = False):
    """Tujuh cara memilih file; dapat digabung sampai pengguna selesai."""
    chosen = {}
    while True:
        ui.console.print(Panel(
            "1. Pilih satu file\n2. Pilih beberapa file\n3. Pilih satu folder\n"
            "4. Pindai folder beserta seluruh subfolder\n5. Pilih berdasarkan ekstensi\n"
            "6. Pilih berdasarkan nama file\n7. Pilih berdasarkan ukuran file\n"
            "8. Kosongkan pilihan\n0. Selesai",
            title="LAMPIRAN", border_style="cyan", expand=False,
            subtitle=f"{len(chosen)} file, {ui.human_size(sum(f.size for f in chosen.values()))}"))
        choice = ui.ask("Menu", "0")
        try:
            if choice == "0":
                return list(chosen.values())
            picks = []
            if choice == "1":
                path = ui.ask_path("Path file")
                picks = [pick_file(path, allow_other_owner)] if path else []
            elif choice == "2":
                while path := ui.ask_path("Path file berikutnya, kosongkan bila selesai"):
                    try:
                        picks.append(pick_file(path, allow_other_owner))
                        ui.ok(picks[-1].path.name)
                    except NexusError as exc:
                        ui.error(exc)
            elif choice in ("3", "4", "5", "6", "7"):
                folder = _ask_folder()
                if not folder:
                    continue
                flt = FileFilter()
                if choice == "5":
                    flt = FileFilter(extensions=parse_extensions(ui.ask("Ekstensi, misal pdf,docx", required=True)))
                elif choice == "6":
                    flt = FileFilter(name=ui.ask("Nama atau pola, misal laporan atau *2026*", required=True))
                elif choice == "7":
                    low = ui.ask("Ukuran minimum", "0")
                    high = ui.ask("Ukuran maksimum", "25MB")
                    flt = FileFilter(min_size=parse_size(low), max_size=parse_size(high))
                picks = select_files(run_scan(folder, choice != "3", flt))
            elif choice == "8":
                chosen.clear()
            else:
                ui.error("Menu tidak dikenal.")
            for f in picks:
                chosen[f.path] = f
            if picks:
                ui.ok(f"{len(picks)} file ditambahkan.")
        except ui.Cancelled:
            raise
        except NexusError as exc:
            ui.error(exc)


def show_status() -> None:
    account = store.active_account()
    s = history.stats()
    grid = Table.grid(padding=(0, 3))
    grid.add_column(style="bold")
    grid.add_column(overflow="fold")
    ready = "[green]Token tersimpan[/]" if account else (
        "[yellow]Belum login[/]" if settings.CLIENT_FILE.exists() else "[red]OAuth belum dikonfigurasi[/]")
    grid.add_row("Status Gmail", ready)
    grid.add_row("Akun pengirim", ui.clean(account or "-"))
    grid.add_row("Akun tersimpan", str(len(store.accounts())))
    grid.add_row("Statistik", f"[green]{s['success']} berhasil[/] · [red]{s['failed']} gagal[/] · "
                              f"[yellow]{s['uncertain']} tidak pasti[/]")
    ui.console.print(Panel(grid, title="STATUS", border_style="cyan", box=box.ROUNDED))


def show_guide() -> None:
    ui.console.print(Panel(ui.clean(SETUP_GUIDE), title="KONFIGURASI GOOGLE CLOUD", border_style="cyan"))


def main_menu(actions) -> None:
    """actions: daftar (label, fungsi)."""
    while True:
        ui.console.print()
        show_status()
        for i, (label, _) in enumerate(actions, 1):
            ui.console.print(f"  [cyan]{i}[/]. {label}")
        ui.console.print("  [cyan]0[/]. Keluar")
        choice = ui.ask("Menu", "0")
        if choice == "0":
            return
        if not choice.isdigit() or not 1 <= int(choice) <= len(actions):
            ui.error("Menu tidak dikenal.")
            continue
        try:
            actions[int(choice) - 1][1]()
        except NexusError as exc:
            ui.error(exc)
        except KeyboardInterrupt:
            ui.warn("Dibatalkan.")
