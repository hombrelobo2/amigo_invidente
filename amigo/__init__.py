# SPDX-License-Identifier: GPL-3.0-or-later
# Amigo Invidente · Code por Hombrelobo
"""Amigo Invidente: el amigo invisible de la empresa, desde el móvil."""
import csv
import hmac
import io
import json
import os
import re
import secrets
from datetime import datetime
from functools import wraps
from urllib.parse import quote

from flask import (Flask, Response, abort, flash, g, make_response, redirect,
                   render_template, request, session, url_for)

from . import copias
from . import db as D
from . import sorteo as S
from . import telegram

COOKIE = "amigo_persona"
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "https://github.com/hombrelobo2/amigo_invidente"


def version():
    """('1.0.0', '04241ac'). Lee VERSION y el commit desde .git sin ejecutar git
    (el servicio corre con otro usuario y git se negaría por 'dubious ownership')."""
    try:
        num = open(os.path.join(RAIZ, "VERSION")).read().strip()
    except OSError:
        num = "?"
    commit = ""
    try:
        git = os.path.join(RAIZ, ".git")
        head = open(os.path.join(git, "HEAD")).read().strip()
        if head.startswith("ref: "):
            ref = head[5:]
            ruta = os.path.join(git, ref)
            if os.path.exists(ruta):
                commit = open(ruta).read().strip()
            else:
                for linea in open(os.path.join(git, "packed-refs")):
                    if linea.strip().endswith(" " + ref):
                        commit = linea.split()[0]
        else:
            commit = head
    except OSError:
        commit = os.environ.get("AMIGO_COMMIT", "")   # en Docker no hay .git: lo pasa la imagen
    return num, commit[:7]


def telefono_wa(tel):
    """'600 11 22 33' / '+34 600...' / '0034...' -> '34600112233' (formato de wa.me). '' si no vale."""
    d = re.sub(r"\D", "", tel or "")
    if d.startswith("00"):
        d = d[2:]
    if len(d) == 9 and d[0] in "6789":      # número español sin prefijo
        d = "34" + d
    return d if 10 <= len(d) <= 15 else ""


def limpiar_telefono(tel):
    return " ".join((tel or "").split())[:20]


def limpiar_nombre(nombre):
    return " ".join((nombre or "").split())[:60]


def limpiar_deseos(texto):
    lineas = [" ".join(l.split()) for l in (texto or "").replace("\r", "").split("\n")]
    return "\n".join(l for l in lineas if l)[:800]


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        DATA_DIR=os.environ.get("AMIGO_DATA", os.path.join(os.getcwd(), "data")),
        SECRET_KEY=os.environ.get("AMIGO_SECRET_KEY") or secrets.token_hex(32),
        ADMIN_PASSWORD=os.environ.get("AMIGO_ADMIN_PASSWORD", ""),
        BASE_URL=os.environ.get("AMIGO_BASE_URL", "").rstrip("/"),
        MAX_CONTENT_LENGTH=25 * 1024 * 1024,
        SESSION_COOKIE_NAME="amigo_sesion",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("AMIGO_COOKIE_SECURE", "1") == "1",
    )
    if test_config:
        app.config.update(test_config)

    # Detrás de un proxy inverso (Nginx Proxy Manager, Cloudflare...)
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    D.init_db(app)
    app.teardown_appcontext(D.close_db)
    app.config["VERSION"], app.config["COMMIT"] = version()
    app.jinja_env.filters["fecha"] = lambda t: (f"{t[8:10]}/{t[5:7]}/{t[:4]} {t[11:16]}".strip()
                                                if t and len(t) >= 10 and t[4] == "-" else (t or ""))
    app.jinja_env.globals.update(version=app.config["VERSION"], commit=app.config["COMMIT"],
                                 repo=REPO, nombre_corto=D.nombre_corto)

    # ---------------------------------------------------------------- utilidades
    def csrf_token():
        if "_csrf" not in session:
            session["_csrf"] = secrets.token_urlsafe(24)
        return session["_csrf"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def comprobar_csrf():
        if request.method == "POST":
            enviado = request.form.get("_csrf", "")
            if not enviado or not hmac.compare_digest(enviado, session.get("_csrf", "")):
                abort(400, "La sesión ha caducado. Vuelve atrás, recarga la página e inténtalo de nuevo.")

    @app.after_request
    def sin_cache_en_secretos(resp):
        # Las páginas personales y la del secreto no deben quedarse en cachés ni proxies
        if request.endpoint in ("yo", "secreto") or (request.endpoint or "").startswith("admin"):
            resp.headers["Cache-Control"] = "no-store, max-age=0"
            resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

    @app.context_processor
    def comunes():
        if "aj" not in g:
            g.aj = D.ajustes()
        return {"aj": g.aj, "es_admin": session.get("admin", False)}

    def aj():
        if "aj" not in g:
            g.aj = D.ajustes()
        return g.aj

    def url_externa(endpoint, **kw):
        if app.config["BASE_URL"]:
            return app.config["BASE_URL"] + url_for(endpoint, **kw)
        return url_for(endpoint, _external=True, **kw)

    def pila(nombre):
        return (nombre or "").split()[0] if nombre else ""

    def wa_enlace_personal(p):
        """WhatsApp con el enlace personal (para quien lo ha perdido antes del sorteo)."""
        num = telefono_wa(p["telefono"])
        if not num:
            return ""
        texto = (f"Hola {pila(p['nombre'])} 👋\nEstás apuntado/a a *{aj()['titulo']}* 🎁\n"
                 f"Tu enlace personal (para añadir pistas de lo que te gustaría): {url_externa('yo', token=p['token'])}")
        return f"https://wa.me/{num}?text={quote(texto)}"

    def wa_secreto(p):
        """WhatsApp con el enlace oculto al amigo invidente. El texto NO lleva el nombre del amigo:
        quien lo manda (un organizador) no se entera de nada."""
        num = telefono_wa(p["telefono"])
        if not num or not p["secreto"]:
            return ""
        a = aj()
        lineas = [f"Hola {pila(p['nombre'])} 👋"]
        if con_mismo_movil(p["telefono"], salvo_id=p["id"]):
            lineas.append(f"(Este mensaje es solo para *{p['nombre']}*: si no eres tú, no abras el enlace 😉)")
        lineas += [f"🎁 Ya está hecho el sorteo de *{a['titulo']}*.",
                  f"🙈 Abre tú solo/a este enlace secreto para ver a quién le regalas:",
                  url_externa("secreto", secreto=p["secreto"])]
        if a["presupuesto"]:
            lineas.append(f"💶 Presupuesto: {a['presupuesto']}")
        if a["fecha_entrega"]:
            lineas.append(f"📅 Entrega: {a['fecha_entrega']}")
        lineas.append("🤫 ¡No se lo digas a nadie!")
        return f"https://wa.me/{num}?text={quote(chr(10).join(lineas))}"

    app.jinja_env.globals.update(wa_enlace_personal=wa_enlace_personal, url_externa=url_externa)

    def solo_admin(f):
        @wraps(f)
        def w(*a, **kw):
            if not session.get("admin"):
                return redirect(url_for("admin_login", siguiente=request.path))
            return f(*a, **kw)
        return w

    def recordar_persona(resp, token, sustituir):
        """El móvil recuerda a quién pertenece.
        - Nunca en el móvil de un organizador con sesión abierta: abre enlaces de otros a diario.
        - Al abrir un enlace no se pisa a quien ya estaba recordado (enlaces reenviados).
        - Al apuntarse (sustituir=True) sí: quien se apunta en ese móvil es esa persona."""
        if session.get("admin"):
            return
        if not sustituir and D.persona_por_token(request.cookies.get(COOKIE)):
            return
        resp.set_cookie(COOKIE, token, max_age=3600 * 24 * 400, httponly=True, samesite="Lax",
                        secure=app.config["SESSION_COOKIE_SECURE"])

    def con_mismo_movil(telefono, salvo_id=None):
        """Otras personas con ese móvil. Se permite (familias, quien no tiene WhatsApp y usa el de
        un compañero...): cada una recibe su propio mensaje con su nombre y su enlace secreto."""
        num = telefono_wa(telefono)
        return [p for p in D.personas() if num and p["id"] != salvo_id and telefono_wa(p["telefono"]) == num]

    def compartidos(personas):
        """{id: [nombres con los que comparte móvil]}"""
        por_num = {}
        for p in personas:
            if telefono_wa(p["telefono"]):
                por_num.setdefault(telefono_wa(p["telefono"]), []).append(p)
        return {p["id"]: [o["nombre"] for o in grupo if o["id"] != p["id"]]
                for grupo in por_num.values() if len(grupo) > 1 for p in grupo}

    def ya_apuntada(nombre, telefono):
        """Misma persona dos veces (mismo nombre y mismo móvil): seguramente ha pulsado dos veces."""
        return any(p["nombre"].casefold() == nombre.casefold() for p in con_mismo_movil(telefono))

    # ---------------------------------------------------------------- público
    @app.get("/")
    def inicio():
        persona = D.persona_por_token(request.cookies.get(COOKIE))
        return render_template("inicio.html", persona=persona, apuntados=D.personas())

    @app.post("/apuntarse")
    def apuntarse():
        a = aj()
        if not a["abierta"] or a["sorteado"]:
            flash("Las inscripciones están cerradas.", "error")
            return redirect(url_for("inicio"))
        if request.form.get("web"):          # trampa para bots
            return redirect(url_for("inicio"))
        nombre = limpiar_nombre(request.form.get("nombre"))
        telefono = limpiar_telefono(request.form.get("telefono"))
        deseos = limpiar_deseos(request.form.get("deseos"))
        if len(nombre.split()) < 2 or len(nombre) < 4:
            flash("Escribe tu nombre y apellidos (para que no haya dudas de quién eres).", "error")
            return redirect(url_for("inicio") + "#apuntarse")
        if not telefono_wa(telefono):
            flash("Escribe tu móvil: por WhatsApp te llegará a quién le regalas.", "error")
            return redirect(url_for("inicio") + "#apuntarse")
        if ya_apuntada(nombre, telefono):
            flash(f"{nombre} ya está apuntado/a con ese móvil. Si eres tú, abre el enlace que te dio la web "
                  "o pide a un organizador que te lo reenvíe.", "error")
            return redirect(url_for("inicio") + "#apuntarse")
        db = D.get_db()
        token = D.nuevo_token()
        db.execute("INSERT INTO personas (nombre, token, telefono, deseos) VALUES (?, ?, ?, ?)",
                   (nombre, token, telefono, deseos))
        db.commit()
        n = db.execute("SELECT COUNT(*) FROM personas").fetchone()[0]
        telegram.enviar_en_segundo_plano(a["telegram_token"], a["telegram_chats"],
                                         telegram.mensaje_alta(a, nombre, telefono, n, url_externa("admin")))
        resp = make_response(redirect(url_for("yo", token=token, nuevo=1)))
        recordar_persona(resp, token, sustituir=True)
        return resp

    @app.get("/yo/<token>")
    def yo(token):
        persona = D.persona_por_token(token)
        if not persona:
            abort(404, "Este enlace no corresponde a ningún participante.")
        resp = make_response(render_template(
            "yo.html", persona=persona, enlace=url_externa("yo", token=token),
            nuevo=request.args.get("nuevo") == "1"))
        recordar_persona(resp, token, sustituir=False)
        return resp

    @app.post("/yo/<token>/deseos")
    def yo_deseos(token):
        persona = D.persona_por_token(token)
        if not persona:
            abort(404)
        if aj()["sorteado"]:     # con el sorteo hecho las pistas quedan fijas
            flash("El sorteo ya está hecho: las pistas no se pueden cambiar.", "error")
            return redirect(url_for("yo", token=token))
        D.get_db().execute("UPDATE personas SET deseos=? WHERE id=?",
                           (limpiar_deseos(request.form.get("deseos")), persona["id"]))
        D.get_db().commit()
        flash("Pistas guardadas. Quien te regale las verá en su enlace secreto.", "ok")
        return redirect(url_for("yo", token=token))

    @app.post("/yo/<token>/baja")
    def yo_baja(token):
        persona = D.persona_por_token(token)
        if not persona:
            abort(404)
        if not aj()["abierta"] or aj()["sorteado"]:
            flash("Las inscripciones ya están cerradas: para borrarte habla con un organizador.", "error")
            return redirect(url_for("yo", token=token))
        D.get_db().execute("DELETE FROM personas WHERE id=?", (persona["id"],))
        D.get_db().commit()
        resp = make_response(redirect(url_for("inicio")))
        resp.delete_cookie(COOKIE)
        flash("Te has borrado del amigo invidente.", "ok")
        return resp

    @app.get("/s/<secreto>")
    def secreto(secreto):
        """El enlace oculto: muestra (tras tocar) a quién le regala esta persona."""
        persona = D.persona_por_secreto(secreto)
        if not persona or not aj()["sorteado"]:
            abort(404, "Este enlace secreto ya no vale. Puede que el sorteo se haya repetido: "
                       "pide a un organizador que te lo mande otra vez.")
        amigo = D.amigo_de(persona["id"])
        if not amigo:
            abort(404)
        # Un organizador con sesión no lo ve sin querer (abre enlaces de otros todo el rato)
        aviso_admin = session.get("admin") and request.args.get("soy") != "yo"
        # Abrir la página NO cuenta como «abierto»: WhatsApp (y otros) la descargan solos para hacer la
        # vista previa del enlace al enviarlo. Cuenta cuando la persona toca el sobre (secreto_visto).
        resp = make_response(render_template("secreto.html", persona=persona, amigo=amigo,
                                             aviso_admin=aviso_admin, secreto=secreto))
        recordar_persona(resp, persona["token"], sustituir=False)
        return resp

    @app.post("/s/<secreto>/visto")
    def secreto_visto(secreto):
        """Lo llama la página al tocar el sobre (los robots de vista previa no ejecutan JavaScript)."""
        persona = D.persona_por_secreto(secreto)
        if not persona or not aj()["sorteado"]:
            abort(404)
        if not persona["visto"] and not session.get("admin"):
            D.get_db().execute("UPDATE personas SET visto=? WHERE id=?",
                               (datetime.now().strftime("%Y-%m-%d %H:%M"), persona["id"]))
            D.get_db().commit()
        return "", 204

    @app.get("/olvidar")
    def olvidar():
        resp = make_response(redirect(url_for("inicio")))
        resp.delete_cookie(COOKIE)
        return resp

    # ---------------------------------------------------------------- admin
    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if request.method == "POST":
            clave = app.config["ADMIN_PASSWORD"]
            dada = request.form.get("clave", "")
            if clave and hmac.compare_digest(dada.encode(), clave.encode()):
                session.clear()
                session["admin"] = True
                session.permanent = True
                sig = request.args.get("siguiente", "")
                return redirect(sig if sig.startswith("/admin") else url_for("admin"))
            flash("Contraseña incorrecta." if clave else
                  "No hay contraseña de administración configurada (AMIGO_ADMIN_PASSWORD).", "error")
        return render_template("admin/login.html")

    @app.get("/admin/salir")
    def admin_salir():
        session.clear()
        resp = make_response(redirect(url_for("inicio")))
        resp.delete_cookie(COOKIE)          # olvida también a quién «era» este móvil
        return resp

    @app.get("/admin")
    @solo_admin
    def admin():
        personas = D.personas()
        vistos, repetidos = {}, set()
        for p in personas:
            k = p["nombre"].casefold()
            if k in vistos:
                repetidos.add(k)
            vistos[k] = True
        return render_template("admin/panel.html", personas=personas, repetidos=repetidos, telefono_wa=telefono_wa,
                               compartido=compartidos(personas),
                               con_pistas=sum(1 for p in personas if p["deseos"]),
                               sin_movil=sum(1 for p in personas if not telefono_wa(p["telefono"])))

    @app.post("/admin/estado")
    @solo_admin
    def admin_estado():
        valor = "cerrada" if request.form.get("valor") == "cerrada" else "abierta"
        if valor == "abierta" and aj()["sorteado"]:
            flash("El sorteo ya está hecho. Para reabrir las inscripciones, anula antes el sorteo.", "error")
        else:
            D.guardar_ajuste("estado", valor)
            if valor == "abierta" and aj()["cerrada_auto"]:
                D.guardar_ajuste("cierre_auto", "0")     # reabrir a mano gana al cierre automático
                flash("Se ha desactivado el cierre automático (la hora de cierre ya había pasado).", "info")
            D.get_db().commit()
            flash("Inscripciones " + ("cerradas." if valor == "cerrada" else "abiertas."), "ok")
        return redirect(request.form.get("volver") or url_for("admin"))

    @app.post("/admin/alta")
    @solo_admin
    def admin_alta():
        """Alta manual (alguien que no usa la web)."""
        if aj()["sorteado"]:
            flash("El sorteo ya está hecho: anúlalo antes de añadir a nadie.", "error")
            return redirect(url_for("admin"))
        nombre = limpiar_nombre(request.form.get("nombre"))
        telefono = limpiar_telefono(request.form.get("telefono"))
        if len(nombre) < 2:
            flash("Escribe al menos el nombre.", "error")
            return redirect(url_for("admin"))
        if ya_apuntada(nombre, telefono):
            flash(f"{nombre} ya está apuntado/a con ese móvil.", "error")
            return redirect(url_for("admin"))
        D.get_db().execute("INSERT INTO personas (nombre, token, telefono, deseos) VALUES (?, ?, ?, ?)",
                           (nombre, D.nuevo_token(), telefono, limpiar_deseos(request.form.get("deseos"))))
        D.get_db().commit()
        flash(f"{nombre} apuntado/a." + ("" if telefono_wa(telefono) else
              " Sin móvil válido: no se le podrá mandar el WhatsApp."), "ok")
        return redirect(url_for("admin") + "#personas")

    @app.post("/admin/persona/<int:pid>")
    @solo_admin
    def admin_persona(pid):
        db = D.get_db()
        if request.form.get("accion") == "borrar":
            if aj()["sorteado"]:
                flash("No se puede borrar a nadie con el sorteo hecho: anúlalo antes.", "error")
            else:
                db.execute("DELETE FROM personas WHERE id=?", (pid,))
                flash("Participante borrado.", "ok")
        else:
            nombre = limpiar_nombre(request.form.get("nombre"))
            if len(nombre) >= 2:
                db.execute("UPDATE personas SET nombre=? WHERE id=?", (nombre, pid))
            if "telefono" in request.form:
                db.execute("UPDATE personas SET telefono=? WHERE id=?",
                           (limpiar_telefono(request.form.get("telefono")), pid))
        db.commit()
        return redirect(request.form.get("volver") or (url_for("admin") + "#personas"))

    @app.route("/admin/sorteo", methods=["GET", "POST"])
    @solo_admin
    def admin_sorteo():
        db = D.get_db()
        if request.method == "POST":
            accion = request.form.get("accion")
            if accion == "excluir":
                a, b = request.form.get("a", type=int), request.form.get("b", type=int)
                if not a or not b or a == b:
                    flash("Elige dos personas distintas.", "error")
                elif aj()["sorteado"]:
                    flash("El sorteo ya está hecho: anúlalo para cambiar las exclusiones.", "error")
                else:
                    db.execute("INSERT OR IGNORE INTO exclusiones (a_id, b_id) VALUES (?, ?)", (min(a, b), max(a, b)))
                    flash("Exclusión añadida: esas dos personas no se tocarán entre sí.", "ok")
            elif accion == "quitar_exclusion":
                db.execute("DELETE FROM exclusiones WHERE a_id=? AND b_id=?",
                           (request.form.get("a", type=int), request.form.get("b", type=int)))
            elif accion == "sortear":
                if aj()["abierta"]:
                    flash("Primero cierra las inscripciones.", "error")
                elif aj()["sorteado"]:
                    flash("El sorteo ya está hecho.", "error")
                else:
                    personas = D.personas()
                    pares, informe, error = S.repartir([p["id"] for p in personas],
                                                       [(e["a_id"], e["b_id"]) for e in D.exclusiones()])
                    if error:
                        flash(error, "error")
                    else:
                        db.execute("DELETE FROM asignaciones")
                        db.executemany("INSERT INTO asignaciones (da_id, recibe_id) VALUES (?, ?)", pares.items())
                        for p in personas:     # enlace oculto nuevo en cada sorteo
                            db.execute("UPDATE personas SET secreto=?, enviado=NULL, visto=NULL WHERE id=?",
                                       (secrets.token_urlsafe(18), p["id"]))
                        D.guardar_ajuste("sorteo_hecho", datetime.now().strftime("%Y-%m-%d %H:%M"))
                        D.guardar_ajuste("sorteo_informe", json.dumps(informe))
                        D.guardar_ajuste("asignaciones_vistas", "")
                        flash("🎲 ¡Sorteo hecho! Mira el informe y manda a cada uno su WhatsApp.",
                              "error" if informe["incumplidas"] else "ok")
            elif accion == "anular":
                if request.form.get("confirmo") != "1":
                    flash("Marca la casilla para confirmar que quieres anular el sorteo.", "error")
                else:
                    db.execute("DELETE FROM asignaciones")
                    db.execute("UPDATE personas SET secreto=NULL, enviado=NULL, visto=NULL")
                    D.guardar_ajuste("sorteo_hecho", "")
                    D.guardar_ajuste("sorteo_informe", "")
                    D.guardar_ajuste("asignaciones_vistas", "")
                    flash("Sorteo anulado. Los enlaces secretos que se hubieran mandado ya no valen.", "ok")
            elif accion == "desmarcar":
                db.execute("UPDATE personas SET enviado=NULL WHERE id=?", (request.form.get("pid", type=int),))
            db.commit()
            return redirect(url_for("admin_sorteo") + ("#envios" if accion in ("desmarcar",) else ""))
        personas = D.personas()
        try:
            informe = json.loads(aj()["sorteo_informe"] or "null")
        except ValueError:
            informe = None
        return render_template("admin/sorteo.html", personas=personas, exclusiones=D.exclusiones(),
                               informe=S.texto_informe(informe),
                               telefono_wa=telefono_wa, compartido=compartidos(personas),
                               enviados=sum(1 for p in personas if p["enviado"]),
                               vistos=sum(1 for p in personas if p["visto"]))

    @app.post("/admin/asignaciones")
    @solo_admin
    def admin_asignaciones():
        """Quién regala a quién (por si alguien reclama un error). Según Ajustes: nunca, volviendo a
        escribir la contraseña en cada consulta (no se guarda en la sesión) o directamente.
        Siempre queda constancia: fecha en el panel y aviso por Telegram."""
        modo = aj()["ver_asignaciones"]
        if not aj()["sorteado"] or modo == "ocultas":
            return redirect(url_for("admin_sorteo"))
        if modo == "clave":
            clave = app.config["ADMIN_PASSWORD"]
            if not (clave and hmac.compare_digest(request.form.get("clave", "").encode(), clave.encode())):
                flash("Contraseña incorrecta: no se muestran las asignaciones.", "error")
                return redirect(url_for("admin_sorteo") + "#ver-asignaciones")
            if request.form.get("confirmo") != "1":
                flash("Marca la casilla para confirmar que quieres ver quién regala a quién.", "error")
                return redirect(url_for("admin_sorteo") + "#ver-asignaciones")
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M")
        D.guardar_ajuste("asignaciones_vistas", ahora)
        D.get_db().commit()
        a = aj()
        telegram.enviar_en_segundo_plano(a["telegram_token"], a["telegram_chats"],
                                         f"🔍 <b>{telegram.html.escape(a['titulo'])}</b>\n"
                                         f"Un organizador ha consultado las asignaciones ({ahora}).")
        db = D.get_db()
        filas = db.execute(
            "SELECT da.id AS da_id, da.nombre AS da_nombre, da.enviado, da.visto, re.id AS re_id, re.nombre AS re_nombre "
            "FROM asignaciones a JOIN personas da ON da.id = a.da_id JOIN personas re ON re.id = a.recibe_id "
            "ORDER BY da.nombre COLLATE NOCASE").fetchall()
        prohibidos = {frozenset((e["a_id"], e["b_id"])) for e in D.exclusiones()}
        conflictos = {(f["da_id"], f["re_id"]) for f in filas if frozenset((f["da_id"], f["re_id"])) in prohibidos}
        return render_template("admin/asignaciones.html", filas=filas, conflictos=conflictos)

    @app.post("/admin/enviar/<int:pid>")
    @solo_admin
    def admin_enviar(pid):
        """Marca como enviado y abre WhatsApp con el mensaje y el enlace oculto ya escritos."""
        db = D.get_db()
        p = db.execute("SELECT * FROM personas WHERE id=?", (pid,)).fetchone()
        if not p or not aj()["sorteado"]:
            abort(404)
        enlace = wa_secreto(p)
        if not enlace:
            flash(f"{p['nombre']} no tiene un móvil válido. Corrígelo en Participantes.", "error")
            return redirect(url_for("admin_sorteo") + "#envios")
        if not p["enviado"]:
            db.execute("UPDATE personas SET enviado=? WHERE id=?", (datetime.now().strftime("%Y-%m-%d %H:%M"), pid))
            db.commit()
        return redirect(enlace)

    @app.route("/admin/ajustes", methods=["GET", "POST"])
    @solo_admin
    def admin_ajustes():
        if request.method == "POST":
            accion = request.form.get("accion") or ""
            if accion.startswith("tg_"):
                session["tg_msgs"] = acciones_telegram(accion)
                return redirect(url_for("admin_ajustes") + "#telegram")
            for k, lim in (("titulo", 120), ("texto", 2000), ("presupuesto", 40), ("fecha_entrega", 80)):
                D.guardar_ajuste(k, (request.form.get(k) or "").strip()[:lim])
            for k in ("cierre_dt", "entrega_dt"):
                v = (request.form.get(k) or "").strip()[:16]
                D.guardar_ajuste(k, v if D.fecha_hora(v) else "")
            cuenta = request.form.get("cuenta_atras", "no")
            cuenta = cuenta if cuenta in ("no", "cierre", "entrega") else "no"
            if cuenta != "no" and not D.fecha_hora(request.form.get(f"{cuenta}_dt", "")):
                flash("Para la cuenta atrás falta la fecha y hora " +
                      ("del cierre." if cuenta == "cierre" else "de la entrega."), "error")
                cuenta = "no"
            D.guardar_ajuste("cuenta_atras", cuenta)
            for k in ("cierre_auto", "mostrar_apuntados", "pedir_deseos"):
                D.guardar_ajuste(k, "1" if request.form.get(k) else "0")
            modo = request.form.get("ver_asignaciones", "clave")
            D.guardar_ajuste("ver_asignaciones", modo if modo in ("ocultas", "clave", "visibles") else "clave")
            D.get_db().commit()
            flash("Ajustes guardados.", "ok")
            return redirect(url_for("admin_ajustes"))
        return render_template("admin/ajustes.html", tg_msgs=session.pop("tg_msgs", []))

    def acciones_telegram(accion):
        """Guarda los datos de Telegram del formulario y hace la acción pedida. [(tipo, texto)]"""
        f = request.form
        nuevo = (f.get("telegram_token") or "").strip().replace(" ", "")
        if f.get("telegram_quitar"):
            D.guardar_ajuste("telegram_token", "")
        elif nuevo:
            D.guardar_ajuste("telegram_token", nuevo[:100])
        D.guardar_ajuste("telegram_chats", ", ".join(telegram.chats_de(f.get("telegram_chats")))[:300])
        D.guardar_ajuste("telegram_copia", "1" if f.get("telegram_copia") else "0")
        D.get_db().commit()
        g.pop("aj", None)
        a = D.ajustes()
        msgs = []
        if accion == "tg_guardar":
            msgs.append(("ok", "Ajustes de Telegram guardados."))
        elif not a["telegram_token"]:
            msgs.append(("error", "Falta el token del bot. Pégalo arriba (te lo da @BotFather)."))
        elif accion == "tg_detectar":
            ok, res = telegram.detectar_chats(a["telegram_token"])
            if not ok:
                msgs.append(("error", res))
            elif not res["chats"]:
                msgs.append(("info", f"El bot {res['bot']} funciona, pero no le ha llegado ningún mensaje todavía. "
                                     f"En Telegram abre {res['bot']}, pulsa Iniciar (o escribe /start) y vuelve a pulsar "
                                     f"Detectar chats. En un grupo, escribe /start@{res['bot'][1:]}."))
            else:
                actuales = telegram.chats_de(a["telegram_chats"])
                nuevos = [c for c in res["chats"] if c not in actuales]
                if nuevos:
                    D.guardar_ajuste("telegram_chats", ", ".join(actuales + nuevos))
                    D.get_db().commit()
                for cid, nombre in res["chats"].items():
                    msgs.append(("ok", f"{nombre} → {cid}" + (" (añadido)" if cid in nuevos else " (ya estaba)")))
                msgs.append(("info", "Ahora pulsa «Enviar prueba». Quita de la lista los chats que no quieras."))
        elif not telegram.chats_de(a["telegram_chats"]):
            msgs.append(("error", "No hay ningún chat. Pulsa «Detectar chats» primero."))
        elif accion == "tg_prueba":
            for chat, ok, det in telegram.enviar(a["telegram_token"], a["telegram_chats"],
                                                 f"✅ <b>{a['titulo']}</b>\nLos avisos de nuevas inscripciones llegarán a este chat."):
                msgs.append(("ok" if ok else "error", f"Chat {chat}: " + ("mensaje enviado ✓" if ok else f"error: {det}")))
        elif accion == "tg_copia":
            from .nocturna import enviar_copia
            _, res = enviar_copia(app.config["DATA_DIR"], forzar=True)
            msgs += [("ok" if "✓" in m else "error", m) for m in res]
        return msgs

    @app.get("/admin/copia.zip")
    @solo_admin
    def admin_copia():
        nombre = f"amigo-copia-{datetime.now().strftime('%Y%m%d-%H%M')}.zip"
        return Response(copias.exportar(app.config["DATA_DIR"]), mimetype="application/zip",
                        headers={"Content-Disposition": f"attachment; filename={nombre}",
                                 "Cache-Control": "no-store"})

    FRASE_REINICIO = "EMPEZAR DE CERO"

    @app.post("/admin/reiniciar")
    @solo_admin
    def admin_reiniciar():
        """Deja la instalación lista para otra edición: borra participantes, pistas, exclusiones y el
        sorteo. Mantiene título, textos, presupuesto, Telegram y demás ajustes. Antes guarda una copia
        automática en copias/. Pide escribir la frase de confirmación."""
        escrito = " ".join((request.form.get("frase") or "").split()).upper()
        if escrito != FRASE_REINICIO:
            flash(f"Para empezar de cero escribe exactamente «{FRASE_REINICIO}». No se ha borrado nada.", "error")
            return redirect(url_for("admin_ajustes") + "#reinicio")
        previa = copias.guardar_previa(app.config["DATA_DIR"], "empezar-de-cero")
        db = D.get_db()
        n = db.execute("SELECT COUNT(*) FROM personas").fetchone()[0]
        db.execute("DELETE FROM asignaciones")
        db.execute("DELETE FROM exclusiones")
        db.execute("DELETE FROM personas")
        db.execute("DELETE FROM sqlite_sequence WHERE name='personas'")
        for k in ("sorteo_hecho", "sorteo_informe", "asignaciones_vistas"):
            D.guardar_ajuste(k, "")
        D.guardar_ajuste("estado", "abierta")
        if request.form.get("fechas"):           # las del año pasado ya no sirven (y cerrarían solas)
            for k in ("cierre_dt", "entrega_dt", "fecha_entrega"):
                D.guardar_ajuste(k, "")
            D.guardar_ajuste("cuenta_atras", "no")
        db.commit()
        g.pop("aj", None)
        a = aj()
        telegram.enviar_en_segundo_plano(a["telegram_token"], a["telegram_chats"],
                                         f"🧹 <b>{telegram.html.escape(a['titulo'])}</b>\nSe ha empezado de cero "
                                         f"({n} participantes borrados). Copia previa: copias/{previa}")
        flash(f"🧹 Todo a cero: {n} participantes borrados e inscripciones abiertas. "
              f"Lo de antes está guardado en el servidor en copias/{previa}."
              + (" Revisa las fechas y el título para la nueva edición." if request.form.get("fechas") else ""), "ok")
        return redirect(url_for("admin_ajustes"))

    @app.post("/admin/importar")
    @solo_admin
    def admin_importar():
        f = request.files.get("copia")
        if not f or not f.filename:
            flash("Elige el archivo .zip de la copia.", "error")
        elif request.form.get("confirmo") != "1":
            flash("Marca la casilla para confirmar que quieres sustituir todos los datos.", "error")
        else:
            ok, msg = copias.importar(app.config["DATA_DIR"], f.stream)
            if ok:
                D.init_db(app)          # adapta copias de versiones anteriores
                g.pop("aj", None)
            flash(msg, "ok" if ok else "error")
        return redirect(url_for("admin_ajustes") + "#copias")

    @app.get("/admin/participantes.csv")
    @solo_admin
    def admin_csv():
        """Lista de participantes. No incluye quién regala a quién."""
        out = io.StringIO()
        w = csv.writer(out, delimiter=";")
        w.writerow(["nombre", "movil", "pistas", "apuntado", "whatsapp enviado", "abierto"])
        for p in D.personas():
            w.writerow([p["nombre"], p["telefono"], p["deseos"].replace("\n", " · "), p["creado"],
                        p["enviado"] or "", p["visto"] or ""])
        return Response("﻿" + out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=participantes.csv"})

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def error(e):
        msg = getattr(e, "description", "") or "Algo ha ido mal."
        if e.code == 413:
            msg = "El archivo es demasiado grande (máximo 25 MB)."
        return render_template("error.html", codigo=e.code, mensaje=msg), e.code

    return app
