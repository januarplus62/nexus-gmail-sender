#!/usr/bin/env bash
# Installer NEXUS GMAIL SENDER untuk Ubuntu. Tidak memerlukan sudo.
# Pemakaian: ./install.sh [--credentials file_oauth_client.json]
set -euo pipefail
umask 077

APP="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
BIN="$HOME/.local/bin"
CMD="$BIN/kirim"
MARK="# nexus-gmail-sender"
CRED=""

if [[ "${1:-}" == "--credentials" ]]; then
    CRED="$(readlink -f "${2:?Sebutkan path file JSON OAuth client}")"
elif [[ $# -gt 0 ]]; then
    echo "Pemakaian: $0 [--credentials file.json]" >&2; exit 2
fi
[[ $EUID -ne 0 ]] || { echo "Jalankan tanpa sudo." >&2; exit 1; }

echo "[1/6] Memeriksa Python"
command -v python3 >/dev/null || { echo "Python 3 belum ada: sudo apt install python3 python3-venv" >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Butuh Python 3.10 atau lebih baru." >&2; exit 1; }
python3 -c 'import venv, ensurepip' 2>/dev/null || { echo "Jalankan dulu: sudo apt install python3-venv" >&2; exit 1; }
if [[ -e "$CMD" || -L "$CMD" ]] && ! grep -qF "$MARK" "$CMD" 2>/dev/null; then
    echo "$CMD sudah ada dan bukan milik aplikasi ini. Instalasi dihentikan." >&2; exit 1
fi

echo "[2/6] Menyiapkan virtual environment"
[[ -x "$APP/.venv/bin/python" ]] || python3 -m venv "$APP/.venv"

echo "[3/6] Menginstal dependensi"
"$APP/.venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$APP/requirements.txt"

echo "[4/6] Mengatur permission"
mkdir -p "$APP/logs" "$BIN"
chmod 700 "$APP/logs" "$APP/main.py" "$APP/install.sh" "$APP/uninstall.sh"

echo "[5/6] Membuat perintah global kirim"
{
    echo '#!/usr/bin/env bash'
    echo "$MARK"
    printf 'exec %q %q "$@"\n' "$APP/.venv/bin/python" "$APP/main.py"
} > "$CMD"
chmod 755 "$CMD"
[[ -z "$CRED" ]] || "$CMD" gmail --setup "$CRED"

echo "[6/6] Memvalidasi instalasi"
(cd / && "$CMD" gmail --check)

case ":$PATH:" in
    *":$BIN:"*) ;;
    *) echo; echo "PENTING: $BIN belum ada di PATH. Buka terminal baru, atau jalankan:"
       echo "  echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.bashrc && source ~/.bashrc" ;;
esac
echo
"$CMD" gmail --setup-guide
echo "Instalasi selesai. Jalankan: kirim gmail"
