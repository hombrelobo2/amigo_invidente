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

## 🧪 Desarrollo

```bash
pip install -r requirements.txt
python3 wsgi.py                 # http://127.0.0.1:8001  (AMIGO_ADMIN_PASSWORD=algo para entrar al panel)
python3 tests/test_app.py       # prueba de extremo a extremo
```

Python 3 + Flask + SQLite. Sin JS de terceros ni fuentes externas.

---

Code por Hombrelobo · Software libre bajo [GPL-3.0](LICENSE).
