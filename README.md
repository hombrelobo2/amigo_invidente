# 🎁 Amigo Invidente

El **amigo invisible** de la empresa, desde el móvil. Fork de [CestaOLA](https://github.com/hombrelobo2/CestaOLA) (mismo estilo, mismo despliegue).

Se manda el enlace al grupo de WhatsApp y cada persona:

1. Se **apunta** con nombre y apellidos y su **móvil** (y, si quiere, **pistas** de lo que le gustaría).
2. Recibe su **enlace personal** para cambiar sus pistas o borrarse mientras el plazo esté abierto. El móvil la recuerda.
3. Cuando se **cierra el plazo** (a mano o solo, a la hora fijada) los organizadores hacen el **sorteo**.
4. Le llega un **WhatsApp con un enlace secreto**: lo abre, toca el sobre 🙈 y ve **a quién le regala**, con sus pistas, el presupuesto y el día de la entrega.

Los organizadores, desde `/admin`:

- **Participantes:** lista con nombre y móvil editables, avisos de nombres o móviles repetidos, alta a mano, cerrar/reabrir inscripciones, CSV.
- **Sorteo:** **exclusiones** (parejas que no pueden tocarse), sorteo con un único círculo siempre que se pueda, y un botón **💬 Enviar** por persona que abre WhatsApp con el mensaje y el enlace secreto ya escritos. Se ve quién lo tiene **enviado** y quién lo ha **abierto 👀**. Tras sortear sale un **informe** (asignados, círculos, conflictos evitados o no). Quién regala a quién puede ser **invisible**, visible **volviendo a escribir la contraseña** (por defecto) o visible directamente, según Ajustes.
- **Ajustes:** título, texto, presupuesto, día de entrega, **cierre automático**, **cuenta atrás** (al cierre o a la entrega), mostrar u ocultar quién se ha apuntado, **Telegram** (aviso de cada inscripción y copia nocturna), **copia de seguridad** (.zip) y **empezar de cero** para reutilizar la instalación cada año (con confirmación escrita y copia previa automática).

<p align="center">
  <img src="docs/movil-portada.png" width="240" alt="Portada en el móvil">
  <img src="docs/movil-secreto.png" width="240" alt="El enlace secreto">
  <img src="docs/panel-envios.png" width="240" alt="Envíos por WhatsApp">
</p>

> **Sobre WhatsApp:** una web no puede mandar mensajes sola (eso requiere la API de WhatsApp Business, de pago). El botón 💬 abre el chat de esa persona con el texto escrito y solo hay que pulsar enviar. El mensaje **no** lleva el nombre del amigo, solo el enlace secreto.

---

## 🚀 Instalación

En un LXC Debian 12/13 (puede ser el mismo que CestaOLA: usa el puerto **8001** y su propio usuario, servicio y carpetas). Como root:

```bash
apt update && apt install -y git
git clone https://github.com/hombrelobo2/amigo_invidente /opt/amigo
bash /opt/amigo/deploy/install.sh          # otro puerto:  PUERTO=8002 bash /opt/amigo/deploy/install.sh
```

Al terminar muestra la dirección (`http://IP:8001`) y la **contraseña de admin**.

Para publicarla con HTTPS en Nginx Proxy Manager: nuevo *Proxy Host* (p. ej. `amigo.midominio.es`) → `http://IP:8001`, certificado Let's Encrypt y *Force SSL*. Luego, en `/etc/amigo/amigo.env`:

```
AMIGO_BASE_URL=https://amigo.midominio.es
AMIGO_COOKIE_SECURE=1
```

y `systemctl restart amigo`. Con `COOKIE_SECURE=1` hay que entrar por el dominio HTTPS, no por la IP.

| | |
|---|---|
| Servicio | `amigo` (gunicorn, puerto 8001), usuario `amigo` |
| Código / datos | `/opt/amigo` · `/var/lib/amigo/amigo.db` |
| Configuración | `/etc/amigo/amigo.env` (`AMIGO_*`) |
| Copia nocturna | `amigo-copia.timer` (03:10, solo si está activada y hay cambios) |

```bash
bash /opt/amigo/deploy/actualizar.sh   # git pull + pip + temporizador + restart
bash /opt/amigo/deploy/copia.sh        # copia en /root
journalctl -u amigo -f
```

## 🐳 Con Docker (alternativa a systemd)

Dos contenedores con la misma imagen: **`web`** (la app, gunicorn) y **`copia`** (la copia nocturna por Telegram). Los datos viven en `/data` dentro del contenedor.

**Con Portainer** (lo más sencillo): *Stacks → Add stack → Web editor*, pega [`docker-compose.portainer.yml`](docker-compose.portainer.yml), cambia lo marcado con `<-- CAMBIA` (dominio y, si hace falta, el puerto) y *Deploy the stack*. La imagen se construye directamente desde GitHub (`pull_policy: build`), los datos van al volumen `amigo-invidente-datos` y la web queda en el puerto **8510**. La contraseña de admin va en *Environment variables* (`AMIGO_ADMIN_PASSWORD`); si no la pones, se genera y sale en el registro del contenedor `amigo-invidente`. Después: proxy en el NPM a `IP:8510`, entrar **por el dominio** (con `AMIGO_COOKIE_SECURE=1` el login por `http://IP:puerto` falla) y, si vienes de otra instalación, *Ajustes → Copia de seguridad → Importar* (el NPM necesita `client_max_body_size 25m;`). Para actualizar, si Portainer no coge lo nuevo: borra la imagen `amigo-invidente:local` y vuelve a desplegar el stack.

**Con `git clone` + `.env`:**
```bash
curl -fsSL https://get.docker.com | sh          # si no tienes Docker
git clone https://github.com/hombrelobo2/amigo_invidente amigo && cd amigo
cp .env.example .env && nano .env               # dominio, puerto, contraseña…
bash deploy/docker-actualizar.sh                # construye y arranca
docker compose logs web | grep contraseña      # si no pusiste contraseña de admin
```

**Pasar una instalación con systemd a Docker** (misma máquina, mismos datos y mismo puerto; el proxy no cambia):
```bash
cd /opt/amigo && git pull
bash deploy/docker-migrar.sh
```
Vuelta atrás: `docker compose down && systemctl enable --now amigo amigo-copia.timer`.

**Actualizar:** `bash deploy/docker-actualizar.sh` (también vale `deploy/actualizar.sh`, que detecta Docker). **Registro:** `docker compose logs -f`. Si Docker va dentro de un LXC de Proxmox: `pct set <id> --features nesting=1,keyctl=1` y reinicia el LXC.

### Puertos y variables

| Variable | Dónde | Por defecto | Para qué |
|---|---|---|---|
| `PUERTO` | `.env` | `8510` | Puerto de la máquina → 8000 del contenedor (en Portainer, el `8510:8000` del compose) |
| `DATOS` | `.env` | `./datos` | Carpeta de la máquina montada en `/data` (en Portainer, volumen `amigo-invidente-datos`) |
| `PUID` / `PGID` | `.env` / compose | `1000` | Usuario y grupo con los que corre la app (no corre como root) |
| `TZ` | `.env` / compose | `Europe/Madrid` | Zona horaria (cierre automático, cuenta atrás, copia) |
| `AMIGO_COPIA_HORA` | `.env` / compose | `03:10` | Hora de la copia nocturna por Telegram (si está activada en Ajustes) |
| `AMIGO_ADMIN_PASSWORD` | `.env` / variables de Portainer | se genera | Contraseña de `/admin`; la generada se guarda en `/data/.admin_password` y sale en el registro |
| `AMIGO_SECRET_KEY` | `.env` | se genera | Firma de sesiones; la generada se guarda en `/data/.secret_key` |
| `AMIGO_BASE_URL` | `.env` / compose | — | Dominio público: va en los enlaces personales y en los secretos de WhatsApp |
| `AMIGO_COOKIE_SECURE` | `.env` / compose | `1` | `1` con HTTPS; `0` solo para probar por `http://IP:puerto` |
| `AMIGO_DATA` | imagen | `/data` | Carpeta de datos dentro del contenedor (no hace falta tocarla) |
| `AMIGO_COMMIT` | imagen (`GIT_COMMIT` al construir) | — | Commit que sale en el pie (sin él, solo la versión) |

Con systemd (`install.sh`) el puerto es **8001** y las variables `AMIGO_*` están en `/etc/amigo/amigo.env`.

## 🧪 Desarrollo

```bash
pip install -r requirements.txt
python3 wsgi.py                 # http://127.0.0.1:8001  (AMIGO_ADMIN_PASSWORD=algo para entrar al panel)
python3 tests/test_app.py       # prueba de extremo a extremo
```

Python 3 + Flask + SQLite. Sin JS de terceros ni fuentes externas.

---

Code por Hombrelobo · Software libre bajo [GPL-3.0](LICENSE).
