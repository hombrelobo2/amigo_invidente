#!/usr/bin/env bash
# Copia de seguridad de la base de datos en /root/amigo-AAAAMMDD-HHMM.tar.gz
set -euo pipefail
F=/root/amigo-$(date +%Y%m%d-%H%M).tar.gz
/opt/amigo/.venv/bin/python - <<'FIN'
import sqlite3
src = sqlite3.connect("/var/lib/amigo/amigo.db")
dst = sqlite3.connect("/var/lib/amigo/copia.db")
src.backup(dst); dst.close(); src.close()
FIN
tar -czf "$F" -C /var/lib/amigo copia.db
rm -f /var/lib/amigo/copia.db
chmod 600 "$F"
echo "✅ Copia guardada en $F (ojo: incluye quién regala a quién)"
