#!/usr/bin/env bash
# Instala o actualiza el temporizador de la copia nocturna por Telegram (03:10).
# Solo envía algo si está activado en Ajustes → Avisos por Telegram.
set -euo pipefail
install -m 644 /opt/amigo/deploy/amigo-copia.service /etc/systemd/system/amigo-copia.service
install -m 644 /opt/amigo/deploy/amigo-copia.timer /etc/systemd/system/amigo-copia.timer
systemctl daemon-reload
systemctl enable --now amigo-copia.timer >/dev/null 2>&1
echo "   Copia nocturna: $(systemctl list-timers amigo-copia.timer --no-legend 2>/dev/null | awk '{print $1, $2, $3}' || true)"
