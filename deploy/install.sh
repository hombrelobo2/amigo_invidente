#!/usr/bin/env bash
# Instalación de Amigo Invidente en un LXC Debian 12/13 (como root).
# Puede convivir en el mismo LXC con CestaOLA (puerto 8000) y Home Dojo (8080/8443):
# usa su propio puerto (8001), usuario, servicio y carpetas.
#
#   apt update && apt install -y git
#   git clone https://github.com/hombrelobo2/amigo_invidente /opt/amigo
#   bash /opt/amigo/deploy/install.sh
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 LANGUAGE=

APP=/opt/amigo
DATA=/var/lib/amigo
ENVF=/etc/amigo/amigo.env
PUERTO="${PUERTO:-8001}"

[ "$(id -u)" -eq 0 ] || { echo "Ejecuta como root"; exit 1; }
[ -f "$APP/wsgi.py" ] || { echo "No encuentro $APP/wsgi.py. Clona el repo en $APP primero."; exit 1; }

if ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE ":$PUERTO\$" && ! systemctl is-active --quiet amigo; then
  echo "⚠ El puerto $PUERTO ya lo usa otro programa. Elige otro:  PUERTO=8002 bash $0"; exit 1
fi

echo "==> Paquetes del sistema"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip ca-certificates tzdata >/dev/null
ln -sf /usr/share/zoneinfo/Europe/Madrid /etc/localtime

echo "==> Usuario y carpetas"
id amigo >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin amigo
mkdir -p "$DATA" /etc/amigo
chown -R amigo:amigo "$DATA"
chmod 750 "$DATA"

echo "==> Entorno Python"
python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q --upgrade pip
"$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"

if [ ! -f "$ENVF" ]; then
  echo "==> Configuración ($ENVF)"
  CLAVE=$(python3 -c "import secrets;print(secrets.token_urlsafe(9))")
  cat > "$ENVF" <<FIN
# Contraseña del panel de organizadores (/admin)
AMIGO_ADMIN_PASSWORD=$CLAVE
# Clave interna para firmar sesiones (no la compartas)
AMIGO_SECRET_KEY=$(python3 -c "import secrets;print(secrets.token_hex(32))")
# Dirección pública, para los enlaces de WhatsApp. Ej: https://amigo.midominio.es
AMIGO_BASE_URL=
# 1 = solo cookies por HTTPS (déjalo en 1 cuando esté detrás del proxy con HTTPS).
# Pon 0 SOLO para probar por http://IP:$PUERTO en la red local.
AMIGO_COOKIE_SECURE=0
AMIGO_DATA=$DATA
FIN
  chmod 640 "$ENVF"; chown root:amigo "$ENVF"
  NUEVA=1
fi

echo "==> Servicio systemd"
sed "s/__PUERTO__/$PUERTO/" "$APP/deploy/amigo.service" > /etc/systemd/system/amigo.service
systemctl daemon-reload
systemctl enable --now amigo >/dev/null
systemctl restart amigo
bash "$APP/deploy/instalar-servicios.sh"
sleep 2

IP=$(hostname -I | awk '{print $1}')
if python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:$PUERTO/')" 2>/dev/null; then
  echo
  echo "  ✅ Amigo Invidente funcionando en  http://$IP:$PUERTO"
  echo "     Panel:                          http://$IP:$PUERTO/admin"
  [ "${NUEVA:-0}" = 1 ] && echo "     Contraseña de admin:            $CLAVE   (cámbiala en $ENVF)"
  echo
  echo "  Siguiente paso: publícala con HTTPS (Nginx Proxy Manager) y pon AMIGO_BASE_URL y AMIGO_COOKIE_SECURE=1"
else
  echo "  ⚠ El servicio no responde. Mira:  journalctl -u amigo -n 50"
  exit 1
fi
