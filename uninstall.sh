#!/usr/bin/env bash
# Hapus perintah global dan virtual environment. Source code tidak dihapus.
set -euo pipefail

APP="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
CMD="$HOME/.local/bin/kirim"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/nexus-gmail-sender"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/nexus-gmail-sender"

read -rp "Hapus instalasi NEXUS GMAIL SENDER? (ya/tidak) " a
[[ "$a" == "ya" ]] || { echo "Dibatalkan."; exit 0; }

read -rp "Hapus juga token login, OAuth client, dan riwayat? (ya/tidak) " b
if [[ "$b" == "ya" ]]; then
    if [[ -x "$CMD" ]]; then
        # Cabut izin tiap akun di Google sebelum tokennya dihapus.
        while [[ -n "$(ls -A "$CONF/tokens" 2>/dev/null)" ]]; do
            "$CMD" gmail --logout || break
        done
    fi
    rm -rf -- "$CONF" "$DATA"
    echo "Data dihapus."
else
    echo "Data tetap ada di $CONF dan $DATA"
fi

if grep -qF "# nexus-gmail-sender" "$CMD" 2>/dev/null; then rm -f -- "$CMD"; fi
rm -rf -- "$APP/.venv"
echo "Selesai. Source code tetap ada di $APP"
