#!/usr/bin/env bash
# Pasa una instalación de Amigo Invidente con systemd (install.sh) a Docker en la MISMA máquina,
# usando los mismos datos (/var/lib/amigo) y el mismo puerto (8001): el NPM no cambia.
# Vuelta atrás: docker compose down && systemctl enable --now amigo amigo-copia.timer
set -euo pipefail
cd "$(dirname "$0")/.."
ENV_VIEJO=/etc/amigo/amigo.env
[ "$(id -u)" -eq 0 ] || { echo "Ejecuta como root"; exit 1; }
command -v docker >/dev/null || { echo "Instala Docker primero: curl -fsSL https://get.docker.com | sh"; exit 1; }
[ -f "$ENV_VIEJO" ] || { echo "No encuentro $ENV_VIEJO: ¿está instalada con systemd?"; exit 1; }

# Mismo puerto que usaba systemd (lo lee del servicio instalado; 8001 si no lo encuentra)
PUERTO_VIEJO=$(command grep -oE '0\.0\.0\.0:[0-9]+' /etc/systemd/system/amigo.service 2>/dev/null | cut -d: -f2 || true)
PUERTO_VIEJO=${PUERTO_VIEJO:-8001}

if [ ! -f .env ]; then
  echo "==> Creando .env a partir de $ENV_VIEJO"
  {
    echo "PUERTO=$PUERTO_VIEJO"
    echo "DATOS=/var/lib/amigo"
    echo "PUID=$(id -u amigo)"
    echo "PGID=$(id -g amigo)"
    echo "TZ=Europe/Madrid"
    echo "AMIGO_COPIA_HORA=03:10"
    command grep -E '^AMIGO_(ADMIN_PASSWORD|SECRET_KEY|BASE_URL|COOKIE_SECURE)=' "$ENV_VIEJO"
  } > .env
  chmod 600 .env
fi

echo "==> Copia de seguridad antes de migrar"
bash deploy/copia.sh || true

echo "==> Parando el servicio de systemd"
systemctl disable --now amigo amigo-copia.timer 2>/dev/null || true

echo "==> Construyendo y arrancando en Docker"
export GIT_COMMIT="$(git rev-parse --short HEAD)"
docker compose up -d --build
sleep 5
if docker compose exec -T web python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=5)"; then
  echo
  echo "  ✅ Amigo Invidente ya funciona en Docker en el puerto $PUERTO_VIEJO con los mismos datos."
  echo "     Para actualizar a partir de ahora: bash deploy/docker-actualizar.sh"
else
  echo "  ⚠ No responde. Mira: docker compose logs web"
  echo "    Para volver a systemd: docker compose down && systemctl enable --now amigo amigo-copia.timer"
  exit 1
fi
