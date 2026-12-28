"""Riwayat pengiriman. Isi email tidak pernah disimpan."""
import time

from config import settings
from core.errors import ValidationError
from database.db import connect

SENDING, SUCCESS, FAILED, UNCERTAIN = "MENGIRIM", "BERHASIL", "GAGAL", "TIDAK PASTI"


def begin(draft) -> int:
    """Catat sebelum mengirim agar proses yang mati mendadak tetap meninggalkan jejak."""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")     # cek batas dan pencatatan jadi satu langkah
        now = time.time()
        used = c.execute(
            "SELECT COALESCE(SUM(recipient_count), 0) FROM history "
            "WHERE sender = ? AND sent_at > ? AND status != ?",
            (draft.sender, now - 86400, FAILED)).fetchone()[0]
        if used + len(draft.recipients) > settings.DAILY_RECIPIENT_LIMIT:
            raise ValidationError(
                f"Batas aman {settings.DAILY_RECIPIENT_LIMIT} penerima per 24 jam tercapai "
                f"(terpakai {used}). Coba lagi nanti.")
        cur = c.execute(
            "INSERT INTO history (sent_at, sender, recipients, recipient_count, subject, status) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (now, draft.sender, ", ".join(r.email for r in draft.recipients),
             len(draft.recipients), draft.subject, SENDING))
        c.executemany("INSERT INTO attachments VALUES (?, ?, ?)",
                      [(cur.lastrowid, a.name, a.size) for a in draft.attachments])
        return cur.lastrowid


def finish(row_id: int, status: str, message_id: str | None = None, error: str | None = None) -> None:
    with connect() as c:
        c.execute("UPDATE history SET status = ?, message_id = ?, error = ? WHERE id = ?",
                  (status, message_id, error, row_id))


def seconds_until_allowed(sender: str) -> float:
    with connect() as c:
        last = c.execute("SELECT MAX(sent_at) FROM history WHERE sender = ?", (sender,)).fetchone()[0]
    if last is None:
        return 0
    return min(settings.MIN_SEND_INTERVAL, max(0, last + settings.MIN_SEND_INTERVAL - time.time()))


def recent(limit: int = 20) -> list[dict]:
    with connect() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM history ORDER BY id DESC LIMIT ?", (limit,))]
        for r in rows:
            r["attachments"] = [tuple(a) for a in c.execute(
                "SELECT name, size FROM attachments WHERE history_id = ?", (r["id"],))]
    return rows


def stats() -> dict:
    with connect() as c:
        counts = dict(c.execute("SELECT status, COUNT(*) FROM history GROUP BY status").fetchall())
        size = c.execute("SELECT COALESCE(SUM(a.size), 0) FROM attachments a JOIN history h "
                         "ON h.id = a.history_id WHERE h.status = ?", (SUCCESS,)).fetchone()[0]
    return {"total": sum(counts.values()), "success": counts.get(SUCCESS, 0),
            "failed": counts.get(FAILED, 0),
            "uncertain": counts.get(UNCERTAIN, 0) + counts.get(SENDING, 0), "bytes": size}


def clear() -> int:
    with connect() as c:
        return c.execute("DELETE FROM history").rowcount
