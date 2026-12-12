# SPDX-License-Identifier: GPL-3.0-or-later
# Amigo Invidente · Code por Hombrelobo
"""Acceso a SQLite: esquema, ajustes y consultas comunes."""
import os
import secrets
import sqlite3
from datetime import datetime

from flask import current_app, g

ARCHIVO_BD = "amigo.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS ajustes (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS personas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    token TEXT NOT NULL UNIQUE,          -- enlace personal /yo/<token>
    telefono TEXT NOT NULL DEFAULT '',
    deseos TEXT NOT NULL DEFAULT '',     -- pistas para quien le regala
    secreto TEXT UNIQUE,                 -- enlace oculto /s/<secreto> (se crea en cada sorteo)
    enviado TEXT,                        -- cuándo se le mandó el WhatsApp
    visto TEXT,                          -- cuándo tocó el sobre por primera vez (no basta con abrir la página)
    creado TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- Parejas que no pueden tocarse entre sí (en ningún sentido)
CREATE TABLE IF NOT EXISTS exclusiones (
    a_id INTEGER NOT NULL REFERENCES personas(id) ON DELETE CASCADE,
    b_id INTEGER NOT NULL REFERENCES personas(id) ON DELETE CASCADE,
    PRIMARY KEY (a_id, b_id),
    CHECK (a_id < b_id)
);

-- Resultado del sorteo: quién regala a quién
CREATE TABLE IF NOT EXISTS asignaciones (
    da_id INTEGER PRIMARY KEY REFERENCES personas(id) ON DELETE CASCADE,
    recibe_id INTEGER NOT NULL REFERENCES personas(id) ON DELETE CASCADE
);
"""

DEFAULTS = {
    "titulo": "Amigo Invidente",
    "texto": "Apúntate al amigo invisible de este año. Cuando se cierre el plazo te llegará por WhatsApp "
             "un enlace secreto con la persona a la que te toca regalar. ¡Que no te pillen!",
    "presupuesto": "20 €",
    "fecha_entrega": "",
    "cuenta_atras": "no",          # no | cierre | entrega
    "cierre_dt": "",               # AAAA-MM-DDTHH:MM (hora del servidor)
    "entrega_dt": "",
    "cierre_auto": "1",            # 1 = las inscripciones se cierran solas al llegar a cierre_dt
    "estado": "abierta",           # abierta | cerrada
    "mostrar_apuntados": "1",      # 1 = la portada enseña los nombres de quien ya se ha apuntado
    "pedir_deseos": "1",           # 1 = el formulario ofrece escribir pistas para el regalo
    "sorteo_hecho": "",            # fecha y hora del sorteo ('' = sin sortear)
    "sorteo_informe": "",          # JSON con el informe del sorteo (cuántos, círculos, exclusiones...)
    "ver_asignaciones": "clave",   # ocultas | clave (con contraseña) | visibles: si el panel enseña quién regala a quién
    "asignaciones_vistas": "",     # última vez que un organizador consultó quién regala a quién
    "visto_por_toque": "1",        # marca de la migración de 1.3.4 (ver init_db)
    "telegram_token": "",
    "telegram_chats": "",
    "telegram_copia": "0",
    "telegram_copia_hash": "",
}


def ruta_bd(data_dir):
    return os.path.join(data_dir, ARCHIVO_BD)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(ruta_bd(current_app.config["DATA_DIR"]), timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app):
    os.makedirs(app.config["DATA_DIR"], exist_ok=True)
    # timeout: en Docker «web» y «copia» arrancan a la vez y los dos preparan la base de datos
    con = sqlite3.connect(ruta_bd(app.config["DATA_DIR"]), timeout=15)
    con.execute("PRAGMA journal_mode = WAL")
    con.executescript(SCHEMA)
    # Migraciones de versiones anteriores (ALTER TABLE si falta la columna)
    cols = {r[1] for r in con.execute("PRAGMA table_info(personas)")}
    for col, tipo in (("deseos", "TEXT NOT NULL DEFAULT ''"), ("secreto", "TEXT"),
                      ("enviado", "TEXT"), ("visto", "TEXT")):
        if col not in cols:
            con.execute(f"ALTER TABLE personas ADD COLUMN {col} {tipo}")
    # 1.3.4: «visto» antes se marcaba al abrir la página, y la vista previa de WhatsApp la abre sola al enviar.
    # Esas marcas no son fiables: se borran una sola vez (cuando aún no existe el ajuste «visto_por_toque»).
    if not con.execute("SELECT 1 FROM ajustes WHERE clave = 'visto_por_toque'").fetchone():
        con.execute("UPDATE personas SET visto = NULL")
    for k, v in DEFAULTS.items():
        con.execute("INSERT OR IGNORE INTO ajustes (clave, valor) VALUES (?, ?)", (k, v))
    con.commit()
    con.close()


DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]


def fecha_hora(texto):
    try:
        return datetime.strptime(texto or "", "%Y-%m-%dT%H:%M")
    except ValueError:
        return None


def fecha_bonita(d):
    """datetime -> 'miércoles 23 de diciembre, 14:30'"""
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}, {d:%H:%M}"


def ajustes():
    rows = get_db().execute("SELECT clave, valor FROM ajustes").fetchall()
    a = dict(DEFAULTS)
    a.update({r["clave"]: r["valor"] for r in rows})
    ahora = datetime.now()
    cierre, entrega = fecha_hora(a["cierre_dt"]), fecha_hora(a["entrega_dt"])
    a["cerrada_auto"] = bool(a["estado"] == "abierta" and a["cierre_auto"] == "1" and cierre and ahora >= cierre)
    a["abierta"] = a["estado"] == "abierta" and not a["cerrada_auto"]
    a["sorteado"] = bool(a["sorteo_hecho"])
    a["cierre_txt"] = fecha_bonita(cierre) if cierre else ""
    a["mostrar_apuntados"] = a["mostrar_apuntados"] == "1"
    a["pedir_deseos"] = a["pedir_deseos"] == "1"
    if a["ver_asignaciones"] not in ("ocultas", "clave", "visibles"):
        a["ver_asignaciones"] = "clave"
    a["cuenta"] = None
    objetivo = {"cierre": cierre, "entrega": entrega}.get(a["cuenta_atras"])
    if objetivo:
        a["cuenta"] = {
            "tipo": a["cuenta_atras"],
            "restante": max(0, int((objetivo - ahora).total_seconds())),
            "texto": "para cerrar las inscripciones" if a["cuenta_atras"] == "cierre" else "para la entrega de regalos",
            "fin": "¡Inscripciones cerradas!" if a["cuenta_atras"] == "cierre" else "¡Es el día de los regalos! 🎁",
            "cuando": fecha_bonita(objetivo),
        }
    return a


def guardar_ajuste(clave, valor):
    get_db().execute(
        "INSERT INTO ajustes (clave, valor) VALUES (?, ?) "
        "ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
        (clave, str(valor)),
    )


def nuevo_token():
    return secrets.token_urlsafe(16)


def persona_por_token(token):
    if not token:
        return None
    return get_db().execute("SELECT * FROM personas WHERE token = ?", (token,)).fetchone()


def persona_por_secreto(secreto):
    if not secreto:
        return None
    return get_db().execute("SELECT * FROM personas WHERE secreto = ?", (secreto,)).fetchone()


def personas():
    return get_db().execute("SELECT * FROM personas ORDER BY nombre COLLATE NOCASE").fetchall()


def exclusiones():
    return get_db().execute(
        "SELECT e.a_id, e.b_id, a.nombre AS a_nombre, b.nombre AS b_nombre FROM exclusiones e "
        "JOIN personas a ON a.id = e.a_id JOIN personas b ON b.id = e.b_id "
        "ORDER BY a.nombre COLLATE NOCASE, b.nombre COLLATE NOCASE").fetchall()


def amigo_de(persona_id):
    """La persona a la que regala `persona_id` (o None si no hay sorteo)."""
    return get_db().execute(
        "SELECT p.* FROM asignaciones a JOIN personas p ON p.id = a.recibe_id WHERE a.da_id = ?",
        (persona_id,)).fetchone()


def nombre_corto(nombre):
    """'Ana García López' -> 'Ana G.' (para la lista pública de apuntados)."""
    partes = (nombre or "").split()
    if not partes:
        return ""
    return partes[0] + (f" {partes[1][0]}." if len(partes) > 1 else "")
