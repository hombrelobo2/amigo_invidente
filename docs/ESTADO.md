# Amigo Invidente · Estado del proyecto

Amigo invisible de la empresa desde el móvil: la gente se apunta con nombre, apellidos y móvil; al cerrar el plazo se sortea y cada uno recibe por WhatsApp un enlace secreto con la persona a la que regala.

- **Repo:** https://github.com/hombrelobo2/amigo_invidente (rama `main`, GPL-3.0, «Code por Hombrelobo»)
- **Origen:** fork de CestaOLA 1.3.1 (`659e1e6`): misma estética, CSRF, cookie de persona, cuenta atrás, cierre automático, Telegram y copias.
- **Versión actual:** 1.3.4

---

## Despliegue previsto (mismo LXC 114 que CestaOLA y Home Dojo)

| | |
|---|---|
| Puerto | **8001** (8000 = CestaOLA, 8080/8443 = Home Dojo). `install.sh` avisa si está ocupado; `PUERTO=8002` para cambiarlo |
| Servicio / usuario | `amigo` / `amigo` |
| Código / datos | `/opt/amigo` · `/var/lib/amigo` (`amigo.db`, `copias/`) |
| Configuración | `/etc/amigo/amigo.env`: `AMIGO_ADMIN_PASSWORD`, `AMIGO_SECRET_KEY`, `AMIGO_BASE_URL`, `AMIGO_COOKIE_SECURE`, `AMIGO_DATA` |
| Cookies | `amigo_persona` (persona del móvil) y `amigo_sesion` (sesión): no chocan con CestaOLA |
| Temporizador | `amigo-copia.timer` a las 03:10 (CestaOLA usa las 03:00) |
| Publicación | Pendiente: host nuevo en NPM (192.168.1.4) → `http://192.168.1.14:8001`, Let's Encrypt, Force SSL; CNAME en Cloudflare |

## Docker / Portainer (1.3.0)

Instalación prevista: **Portainer** en el host Docker **192.168.1.5**, *Stacks → Add stack → Web editor* con `docker-compose.portainer.yml`, y luego importar la copia desde *Ajustes → Copia de seguridad*. El repo es **público** desde el 08-12-2026 (necesario para que Portainer construya desde GitHub sin credenciales).

### Puertos en uso

| Máquina | Puerto | Qué |
|---|---|---|
| Host Docker 192.168.1.5 | 8000 | ocupado (otro servicio previo) |
| Host Docker 192.168.1.5 | 8500 | CestaOLA (Docker) |
| Host Docker 192.168.1.5 | **8510** | **Amigo Invidente (Docker)** → 8000 dentro del contenedor |
| Host Docker 192.168.1.5 | 8520 | Gestión Menú (Docker) |
| LXC 114 (192.168.1.14) | 8000 | CestaOLA (systemd) |
| LXC 114 (192.168.1.14) | 8001 | Amigo Invidente (systemd) |
| LXC 114 (192.168.1.14) | 8080 / 8443 | Home Dojo |

### Variables

| Variable | Por defecto | Para qué |
|---|---|---|
| `PUERTO` | 8510 | Puerto de la máquina (solo `docker-compose.yml` + `.env`) |
| `DATOS` | `./datos` | Carpeta de datos de la máquina (Portainer: volumen `amigo-invidente-datos`) |
| `PUID` / `PGID` | 1000 | Usuario de la app dentro del contenedor |
| `TZ` | Europe/Madrid | Zona horaria |
| `AMIGO_COPIA_HORA` | 03:10 | Copia nocturna (servicio `copia`, `amigo/programador.py`) |
| `AMIGO_ADMIN_PASSWORD` | se genera en `/data/.admin_password` | Contraseña de `/admin` |
| `AMIGO_SECRET_KEY` | se genera en `/data/.secret_key` | Firma de sesiones |
| `AMIGO_BASE_URL` | — | Dominio público (enlaces de WhatsApp) |
| `AMIGO_COOKIE_SECURE` | 1 | 0 solo para probar por IP |
| `AMIGO_DATA` | /data | Carpeta de datos dentro del contenedor |
| `AMIGO_COMMIT` | — | Commit del pie (`GIT_COMMIT` al construir) |

### Archivos
`Dockerfile` (python:3.12-slim + tzdata), `docker/entrypoint.sh` (crea `copias/`, clave y contraseña persistentes, `chown` si hace falta, `HOME=/tmp`, `setpriv` a PUID:PGID), `docker-compose.yml` (con `.env`), `docker-compose.portainer.yml` (construye desde GitHub, `pull_policy: build`), `amigo/programador.py` (sustituye al temporizador), `.env.example`, `.dockerignore`, `deploy/docker-actualizar.sh`, `deploy/docker-migrar.sh`. `deploy/actualizar.sh` delega en Docker si existe `/opt/amigo/.env` y el servicio systemd no está habilitado (sin tocar sus 5 primeras líneas).

### Decisiones
- **Clave y contraseña generadas de forma atómica** (`leer_o_crear` en el entrypoint: se escribe aparte y se enlaza con `os.link`). Los dos contenedores arrancan a la vez; en CestaOLA cada uno podía generar una contraseña distinta y enseñar en su registro una que luego no valía. **Pendiente de llevar a CestaOLA.**
- Sin `fotos/` ni `tickets/`: Amigo solo tiene la BD y `copias/`.
- (1.3.1) El temporal de `leer_o_crear` lleva un nombre al azar: con el PID chocaba, porque en los dos contenedores el proceso suele tener el mismo número. Y SQLite espera hasta 15 s (`timeout=15`) para que los dos contenedores puedan preparar la base de datos a la vez («database is locked»). Encontrado al probar Gestión Menú.

---

## Estructura

```
amigo/__init__.py   create_app(): rutas públicas y de admin, CSRF, WhatsApp, Telegram, versión
amigo/db.py         esquema, migraciones, ajustes(), fechas en español
amigo/sorteo.py     reparto: un solo círculo; si no, cualquier reparto válido; si no, el que incumple menos exclusiones. Informe
amigo/telegram.py   avisos de inscripción, detectar chats, envío de la copia
amigo/copias.py     exportar/importar .zip (solo la BD), huella de cambios
amigo/nocturna.py   copia nocturna por Telegram (python -m amigo.nocturna [--forzar])
amigo/templates/    base, inicio, _formulario, _cabecera, yo, secreto, error, admin/{login,panel,sorteo,ajustes}
amigo/static/       estilo.css (crema/oro con verde abeto de protagonista), app.js
deploy/             install.sh, actualizar.sh, instalar-servicios.sh, copia.sh, *.service, *.timer
tests/test_app.py   prueba de extremo a extremo
```

### Modelo de datos
- `ajustes`: título, texto, `presupuesto` (texto), `fecha_entrega` (texto), `cuenta_atras` (no|cierre|entrega), `cierre_dt`, `entrega_dt`, `cierre_auto`, `estado` (abierta|cerrada), `mostrar_apuntados`, `pedir_deseos`, `sorteo_hecho` (fecha o ''), `sorteo_informe` (JSON), `ver_asignaciones` (ocultas|clave|visibles), `asignaciones_vistas` (última consulta), `telegram_*`.
- `personas(id, nombre, token, telefono, deseos, secreto, enviado, visto, creado)`: `token` = enlace personal `/yo/<token>`; `secreto` = enlace oculto `/s/<secreto>`, nuevo en cada sorteo.
- `exclusiones(a_id, b_id)` con `a_id < b_id`: no se tocan en ningún sentido.
- `asignaciones(da_id, recibe_id)`.

## Funcionalidades (1.0.0)

**Público:** cabecera con estado, presupuesto, entrega y cuenta atrás; «Cómo funciona» en 3 pasos; quién se ha apuntado (nombre + inicial) o solo el número; formulario (nombre y apellidos obligatorios, móvil obligatorio, pistas opcionales). Varias personas pueden compartir móvil; solo se rechaza la misma persona dos veces (mismo nombre y móvil). `/yo/<token>`: pistas editables hasta el sorteo (después, solo lectura), guardar enlace, borrarse mientras esté abierto, botón al secreto tras el sorteo. `/s/<secreto>`: sobre que se toca para descubrir el nombre y, tras tocarlo, las pistas del amigo, presupuesto y entrega. Marca `visto` la primera vez que se **toca el sobre** (POST `/s/<secreto>/visto` desde el JS), no al abrir la página.

**Panel:** Participantes (cifras, cerrar/reabrir, alta manual, editar nombre/móvil, ver pistas, 💬 mandar el enlace personal, CSV sin resultado) · Sorteo (exclusiones, sortear con inscripciones cerradas y ≥3 personas, 💬 Enviar por persona → marca enviado y abre wa.me, progreso enviados/abiertos, anular con confirmación) · Ajustes (textos, plazo, cuenta atrás, portada, resultado visible o no, Telegram, copia, **empezar de cero**).

## Decisiones

- **Móvil compartido** (1.0.1): se permite. El panel lo marca («📱 Comparte móvil con…») y a ese número le llega un WhatsApp por persona, con su nombre y «este mensaje es solo para…»; cada uno con su enlace secreto.

- **Resultado en el panel** (1.1.0), según Ajustes: *invisible* (nadie), *con contraseña* (por defecto: hay que reescribirla y marcar una casilla en cada consulta, no queda en la sesión) o *visible directamente*. Cada consulta queda registrada («Última consulta») y se avisa por Telegram. Las exclusiones incumplidas se marcan ⚠.
- **Informe del sorteo** (1.1.0): nº de asignados, círculos (y parejas que se regalan entre sí), exclusiones respetadas o cuántas no se han podido evitar. Si no hay reparto perfecto ya no da error: incumple las menos posibles (búsqueda limitada a ~3 s).
- El mensaje de WhatsApp no lleva el nombre del amigo.
- **«Visto» = tocar el sobre** (1.3.4): antes contaba como visto con solo abrir la página, y WhatsApp la descarga sola al enviar el mensaje (para la vista previa del enlace), así que todos salían «abiertos» a la hora del envío. Ahora lo marca la página con un POST (con CSRF) al tocar el sobre; los robots de vista previa no ejecutan JavaScript. Un organizador con sesión no cuenta. Migración única: al arrancar 1.3.4 se borran las marcas anteriores (no fiables), controlado por el ajuste `visto_por_toque`.
- **Pistas fijas tras el sorteo** (1.3.3): con el sorteo hecho ya no se pueden cambiar (formulario sustituido por la lectura, y el servidor rechaza el cambio); el enlace secreto ya no ofrece «Y a ti, ¿qué te gustaría?». Si se anula el sorteo, vuelven a ser editables.
- **Nada del amigo antes de tocar el sobre** (1.3.2): la tarjeta de pistas, presupuesto y entrega está oculta hasta tocarlo. Antes se veía debajo y, sin pistas, decía «*Nombre* no ha dejado pistas», con lo que se descubría el nombre sin tocar (y las pistas podían delatarlo). El nombre del amigo solo aparece una vez en la página, dentro del sobre; la prueba lo comprueba.
- **Empezar de cero** (1.2.0, Ajustes, al final): escribir «EMPEZAR DE CERO» (sin distinguir mayúsculas ni espacios; el botón se activa solo con la frase y el servidor la vuelve a comprobar). Borra participantes, pistas, exclusiones y sorteo; reinicia la numeración; abre inscripciones. Mantiene título, textos, presupuesto, Telegram y demás ajustes. Casilla (marcada) para borrar también fechas y cuenta atrás. Antes guarda `copias/antes-de-empezar-de-cero-….zip` y avisa por Telegram. Si un admin con sesión abre un `/s/…`, se le pide confirmar («Soy X, enséñamelo») y no cuenta como visto. La copia `.zip` y la BD sí contienen el resultado (se avisa en Ajustes).
- Con el sorteo hecho no se puede reabrir, dar de alta ni borrar: hay que **anular** (los enlaces secretos antiguos dejan de valer y hay que reenviar).
- Reabrir a mano con el cierre automático vencido desactiva el cierre automático.
- Páginas `/yo`, `/s` y admin con `Cache-Control: no-store` y `Referrer-Policy: no-referrer`.

## Convenciones (las de CestaOLA)

Todo en español; móvil primero; versión en `VERSION` y en cada commit («1.0.1: …»); migraciones con `ALTER TABLE` si falta columna; CSRF en todos los POST; **no cambiar las 5 primeras líneas de `deploy/actualizar.sh`**; antes de subir `python3 tests/test_app.py` y capturas a 390 px si cambia algo visual; commits como `hombrelobo2 <hombrelobo2@users.noreply.github.com>` con co-autoría de Claude.

## Historial

| Versión | Cambio |
|---|---|
| 1.0.0 | Fork de CestaOLA: inscripción, cierre/cuenta atrás, sorteo con exclusiones, WhatsApp con enlace secreto |
| 1.0.1 | Varias personas pueden tener el mismo móvil |
| 1.1.0 | Informe del sorteo; ver asignaciones (invisible / con contraseña / visible); exclusiones imposibles: se incumplen las mínimas |
| 1.2.0 | Empezar de cero con confirmación escrita y copia previa |
| 1.3.0 | Docker y Portainer (puerto 8510), copia nocturna con `amigo.programador`, contraseña generada sin carreras |
| 1.3.1 | Docker: arranque simultáneo de web y copia sin errores (temporal al azar, espera en SQLite) |
| 1.3.2 | Privacidad: las pistas del amigo (o que no tiene) solo se ven después de tocar el sobre |
| 1.3.3 | Las pistas no se pueden cambiar con el sorteo hecho |
| 1.3.4 | «Visto» solo al tocar el sobre (la vista previa de WhatsApp lo marcaba al enviar) |

## Pendiente / ideas

- **Enlace del WhatsApp no se puede pulsar entero** (visto en 1.0.1 probando por IP): WhatsApp solo enlazó `192.168.1.14:8001` y dejó fuera `/s/_l52iz…`. Causas: (1) sin `AMIGO_BASE_URL` el enlace sale con `http://IP:puerto`, que WhatsApp enlaza mal; con el dominio `https://…` debería ir bien; (2) los tokens pueden empezar por `_` o llevar `-`, que algunos detectores de enlaces cortan. Arreglo previsto: tokens y secretos solo con letras y números (sin `_` ni `-`), sin cambiar los ya creados, el enlace en su propia línea y comprobarlo en WhatsApp Android e iOS con el dominio.

- Publicar en NPM + Cloudflare y poner `AMIGO_BASE_URL`.
- Aviso por Telegram cuando todos hayan abierto su secreto.
- Envío masivo sin ir uno a uno (imposible sin la API de WhatsApp Business).
