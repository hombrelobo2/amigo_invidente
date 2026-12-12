# SPDX-License-Identifier: GPL-3.0-or-later
# Amigo Invidente · Code por Hombrelobo
"""Prueba de extremo a extremo:  python3 tests/test_app.py   (o  python -m pytest -q)"""
import io
import os
import re
import sys
import tempfile
from urllib.parse import unquote

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from amigo import create_app, telefono_wa  # noqa: E402
from amigo import sorteo as S  # noqa: E402


def _csrf(html):
    return re.search(r'name="_csrf" value="([^"]+)"', html).group(1)


def test_reparto():
    for n in range(3, 12):
        ids = list(range(1, n + 1))
        pares, inf, err = S.repartir(ids, [(1, 2), (3, 4)] if n >= 5 else [])
        assert not err and inf["personas"] == n and inf["incumplidas"] == 0 and inf["circulos"] == 1
        assert sorted(pares) == ids and sorted(pares.values()) == ids     # todos dan y todos reciben
        assert all(a != b for a, b in pares.items())
        assert all({a, b} not in ({1, 2}, {3, 4}) for a, b in pares.items()) or n < 5
    # 3 personas con una exclusión: imposible cumplirla; se reparte igual y el informe lo dice
    pares, inf, err = S.repartir([1, 2, 3], [(1, 2)])
    assert not err and sorted(pares.values()) == [1, 2, 3] and all(a != b for a, b in pares.items())
    assert inf["incumplidas"] == 1 and any("no se han podido evitar" in f for f in S.texto_informe(inf))
    # muchas exclusiones imposibles: se incumplen las menos posibles (aquí, 1 de 3: 2 no puede evitar a 1 y 3)
    pares, inf, _ = S.repartir([1, 2, 3, 4], [(1, 2), (2, 3), (2, 4)])
    assert inf["incumplidas"] == 1
    assert S.repartir([1, 2], [])[2]
    assert "Se han evitado todos los conflictos" in " ".join(S.texto_informe(
        S.repartir(list(range(1, 9)), [(1, 2)])[1]))
    assert telefono_wa("600 11 22 33") == "34600112233" and telefono_wa("123") == ""


def test_flujo_completo():
    tmp = tempfile.mkdtemp()
    app = create_app({"DATA_DIR": tmp, "ADMIN_PASSWORD": "secreta", "SECRET_KEY": "x",
                      "SESSION_COOKIE_SECURE": False, "TESTING": True, "BASE_URL": "https://amigo.test"})
    from amigo import telegram as tg
    avisos = []
    tg.enviar_en_segundo_plano = lambda token, chats, texto: avisos.append(texto)

    c = app.test_client()
    r = c.get("/")
    assert r.status_code == 200 and "Me apunto" in r.text
    assert "Versión " + open(os.path.join(RAIZ, "VERSION")).read().strip() in r.text
    tok = _csrf(r.text)

    assert c.post("/apuntarse", data={"nombre": "X"}).status_code == 400          # sin CSRF
    # nombre sin apellido / móvil malo
    r = c.post("/apuntarse", data={"_csrf": tok, "nombre": "Ana", "telefono": "600111222"}, follow_redirects=True)
    assert "apellidos" in r.text
    r = c.post("/apuntarse", data={"_csrf": tok, "nombre": "Ana García", "telefono": "12"}, follow_redirects=True)
    assert "móvil" in r.text

    # Se apuntan 5 personas, cada una desde «su» móvil
    gente = [("Ana García López", "600 111 222", "Café y novela negra"), ("Luis Pérez", "611222333", ""),
             ("Marta Ruiz", "+34 622 333 444", "Plantas"), ("Pedro Sanz", "633444555", ""),
             ("Eva Díaz", "644 555 666", "Nada de colonias")]
    tokens = {}
    for nombre, tel, deseos in gente:
        m = app.test_client()
        t = _csrf(m.get("/").text)
        r = m.post("/apuntarse", data={"_csrf": t, "nombre": nombre, "telefono": tel, "deseos": deseos})
        assert r.status_code == 302 and "/yo/" in r.headers["Location"]
        tokens[nombre] = r.headers["Location"].split("/yo/")[1].split("?")[0]
        assert "amigo_persona=" in r.headers.get("Set-Cookie", "")
        r = m.get("/")
        assert f"Hola, <b>{nombre}</b>" in r.text
    assert len(avisos) == 5 and "Ya sois 5" in avisos[-1]
    # misma persona dos veces (mismo nombre y móvil escrito distinto): no
    r = c.post("/apuntarse", data={"_csrf": tok, "nombre": "ana garcía lópez", "telefono": "0034600111222"}, follow_redirects=True)
    assert "ya está apuntado" in r.text
    # otra persona con el mismo móvil: sí (comparten móvil)
    m = app.test_client()
    t = _csrf(m.get("/").text)
    r = m.post("/apuntarse", data={"_csrf": t, "nombre": "Lucía García López", "telefono": "+34 600 111 222"})
    assert r.status_code == 302 and "/yo/" in r.headers["Location"]
    tokens["Lucía García López"] = r.headers["Location"].split("/yo/")[1].split("?")[0]
    # portada: nombres cortos
    assert "Ana G." in c.get("/").text and "Ya estamos 6" in c.get("/").text

    # pistas desde el enlace personal; baja de alguien
    yo = app.test_client()
    t = _csrf(yo.get(f"/yo/{tokens['Luis Pérez']}").text)
    yo.post(f"/yo/{tokens['Luis Pérez']}/deseos", data={"_csrf": t, "deseos": "Chocolate negro\nCalcetines divertidos"})
    assert "Chocolate negro" in yo.get(f"/yo/{tokens['Luis Pérez']}").text
    m = app.test_client()
    t = _csrf(m.get("/").text)
    r = m.post("/apuntarse", data={"_csrf": t, "nombre": "Se Va", "telefono": "655000111"})
    tk = r.headers["Location"].split("/yo/")[1].split("?")[0]
    m.post(f"/yo/{tk}/baja", data={"_csrf": t})
    assert m.get(f"/yo/{tk}").status_code == 404

    # admin
    assert c.post("/admin/login", data={"_csrf": tok, "clave": "mala"}).status_code == 200
    assert c.post("/admin/login", data={"_csrf": tok, "clave": "secreta"}).status_code == 302
    r = c.get("/admin")
    tok = _csrf(r.text)
    assert r.status_code == 200 and "Eva Díaz" in r.text and r.headers["Cache-Control"].startswith("no-store")
    assert "Comparte móvil con Lucía García López" in r.text
    c.post("/admin/alta", data={"_csrf": tok, "nombre": "Juan Moreno", "telefono": "666 777 888"})
    assert "Juan Moreno" in c.get("/admin").text

    # ajustes: presupuesto, entrega, cuenta atrás y cierre automático ya vencido
    r = c.post("/admin/ajustes", data={"_csrf": tok, "titulo": "Amigo Invidente OLA", "texto": "¡Vamos!",
                                        "presupuesto": "20 €", "fecha_entrega": "viernes 19, comida",
                                        "cierre_dt": "2020-12-01T12:00", "entrega_dt": "2099-12-19T14:00",
                                        "cuenta_atras": "entrega", "cierre_auto": "1", "mostrar_apuntados": "1",
                                        "pedir_deseos": "1"})
    assert r.status_code == 302
    r = c.get("/")
    assert "Inscripciones cerradas" in r.text and "para la entrega de regalos" in r.text and "20 €" in r.text
    r = c.post("/apuntarse", data={"_csrf": tok, "nombre": "Tarde Mucho", "telefono": "677000000"}, follow_redirects=True)
    assert "cerradas" in r.text

    # exclusión imposible de cumplir no rompe nada; una normal sí se respeta
    ids = {p["nombre"]: p["id"] for p in _personas(app)}
    c.post("/admin/sorteo", data={"_csrf": tok, "accion": "excluir", "a": ids["Ana García López"], "b": ids["Luis Pérez"]})
    assert "✕" in c.get("/admin/sorteo").text

    # sorteo
    r = c.post("/admin/sorteo", data={"_csrf": tok, "accion": "sortear"}, follow_redirects=True)
    assert "Sorteo hecho" in r.text and "WhatsApp enviados" in r.text
    assert "7 amigos invidentes asignados" in r.text and "Se han evitado todos los conflictos" in r.text

    # ver asignaciones: por defecto, con contraseña y casilla; queda constancia y aviso por Telegram
    nombres = {v: k for k, v in ids.items()}
    assert "Vuelve a escribir la contraseña" in r.text
    r = c.post("/admin/asignaciones", data={"_csrf": tok, "clave": "mala", "confirmo": "1"}, follow_redirects=True)
    assert "Contraseña incorrecta" in r.text and "→" not in r.text
    r = c.post("/admin/asignaciones", data={"_csrf": tok, "clave": "secreta"}, follow_redirects=True)
    assert "Marca la casilla" in r.text
    n_avisos = len(avisos)
    r = c.post("/admin/asignaciones", data={"_csrf": tok, "clave": "secreta", "confirmo": "1"})
    assert r.status_code == 200 and r.text.count("→") == 7 and "Exclusión no respetada" not in r.text
    assert len(avisos) == n_avisos + 1 and "consultado las asignaciones" in avisos[-1]
    assert "Última consulta" in c.get("/admin/sorteo").text
    # «visibles»: sin contraseña;  «ocultas»: ni el formulario ni la ruta
    ajustes = {"_csrf": tok, "titulo": "Amigo Invidente OLA", "presupuesto": "20 €", "cierre_dt": "2020-12-01T12:00",
               "cierre_auto": "1", "mostrar_apuntados": "1", "pedir_deseos": "1"}
    c.post("/admin/ajustes", data=dict(ajustes, ver_asignaciones="visibles"))
    assert "Vuelve a escribir" not in c.get("/admin/sorteo").text
    assert c.post("/admin/asignaciones", data={"_csrf": tok}).text.count("→") == 7
    c.post("/admin/ajustes", data=dict(ajustes, ver_asignaciones="ocultas"))
    assert "Ver asignaciones" not in c.get("/admin/sorteo").text.replace("«Ver asignaciones»", "")
    assert c.post("/admin/asignaciones", data={"_csrf": tok, "clave": "secreta", "confirmo": "1"}).status_code == 302
    c.post("/admin/ajustes", data=dict(ajustes, ver_asignaciones="clave"))
    asign = _asignaciones(app)
    n = len(ids)
    assert len(asign) == n and sorted(asign.values()) == sorted(ids.values())
    assert all(a != b for a, b in asign.items())
    assert asign[ids["Ana García López"]] != ids["Luis Pérez"] and asign[ids["Luis Pérez"]] != ids["Ana García López"]
    # el panel no enseña quién regala a quién
    panel = c.get("/admin/sorteo").text
    for da, recibe in asign.items():
        assert "te ha tocado" not in panel.lower()

    # reabrir con sorteo hecho: no
    r = c.post("/admin/estado", data={"_csrf": tok, "valor": "abierta"}, follow_redirects=True)
    assert "anula antes" in r.text

    # envío por WhatsApp: abre wa.me con el enlace oculto y NO con el nombre del amigo
    eva = ids["Eva Díaz"]
    r = c.post(f"/admin/enviar/{eva}", data={"_csrf": tok})
    assert r.status_code == 302 and r.headers["Location"].startswith("https://wa.me/34644555666?text=")
    texto = unquote(r.headers["Location"])
    assert "https://amigo.test/s/" in texto and "20 €" in texto
    assert nombres[asign[eva]] not in texto
    secreto = re.search(r"/s/([\w-]+)", texto).group(1)
    assert "1/7" in c.get("/admin/sorteo").text            # 1 de 7 enviados

    # el organizador con sesión no ve el secreto sin querer
    r = c.get(f"/s/{secreto}")
    assert "enséñamelo" in r.text and nombres[asign[eva]] not in r.text

    # La vista previa de WhatsApp descarga el enlace al enviarlo: eso NO cuenta como visto
    assert app.test_client().get(f"/s/{secreto}").status_code == 200
    assert "👀 visto" not in c.get("/admin/sorteo").text and "0/7" in c.get("/admin/sorteo").text
    # Eva lo abre desde su móvil
    m = app.test_client()
    r = m.get(f"/s/{secreto}")
    assert r.status_code == 200 and nombres[asign[eva]] in r.text and "Toca para descubrirlo" in r.text
    # privacidad: antes de tocar el sobre no se ve nada que delate al amigo (ni su nombre ni si tiene pistas);
    # el nombre está una sola vez, dentro del sobre, y las pistas en un bloque oculto
    amigo = nombres[asign[eva]]
    assert r.text.count(amigo.split()[0]) == 1
    i = r.text.index('id="revelado" hidden'); j = r.text.index("</button>", i)
    assert amigo in r.text[i:j]
    k = r.text.index('data-tras-revelar hidden')
    assert "Sus pistas" in r.text[k:] and "Sus pistas" not in r.text[:k]
    assert r.headers["Cache-Control"].startswith("no-store")
    # pistas del amigo (si tiene)
    pistas = {"Ana García López": "Café y novela negra", "Luis Pérez": "Chocolate negro", "Marta Ruiz": "Plantas",
              "Eva Díaz": "Nada de colonias"}.get(nombres[asign[eva]])
    if pistas:
        assert pistas in r.text
    assert "👀 visto" not in c.get("/admin/sorteo").text           # abrir la página tampoco
    r = m.post(f"/s/{secreto}/visto", data={"_csrf": "nada"})
    assert r.status_code == 400                                       # sin su CSRF, no
    tk = re.search(r'data-csrf="([^"]+)"', m.get(f"/s/{secreto}").text).group(1)
    assert m.post(f"/s/{secreto}/visto", data={"_csrf": tk}).status_code == 204   # al tocar el sobre
    assert "👀 visto" in c.get("/admin/sorteo").text and "1/7" in c.get("/admin/sorteo").text.split("WhatsApp enviados")[1][:200]
    # un organizador con sesión que lo toca no cuenta
    tka = re.search(r'data-csrf="([^"]+)"', c.get(f"/s/{secreto}?soy=yo").text).group(1)
    assert c.post(f"/s/{secreto}/visto", data={"_csrf": tka}).status_code == 204
    # su página personal enlaza al secreto, y las pistas ya no se cambian
    r = m.get(f"/yo/{tokens['Eva Díaz']}")
    assert f"/s/{secreto}" in r.text and "no se pueden cambiar" in r.text and "Guardar pistas" not in r.text
    with m.session_transaction() as ses:          # (en la página ya no hay formulario del que sacar el CSRF)
        ses["_csrf"] = "prueba"
    r = m.post(f"/yo/{tokens['Eva Díaz']}/deseos", data={"_csrf": "prueba", "deseos": "Ahora quiero un coche"},
               follow_redirects=True)
    assert "no se pueden cambiar" in r.text and "Ahora quiero un coche" not in r.text
    assert "qué te gustaría" not in m.get(f"/s/{secreto}").text
    assert m.get("/s/inventado").status_code == 404

    # copia de seguridad: exportar e importar
    r = c.get("/admin/copia.zip")
    assert r.status_code == 200 and r.data[:2] == b"PK"
    zip_ = r.data
    r = c.post("/admin/importar", data={"_csrf": tok, "confirmo": "1", "copia": (io.BytesIO(zip_), "copia.zip")},
               content_type="multipart/form-data", follow_redirects=True)
    assert "Copia importada: 7 participantes" in r.text
    assert len(_asignaciones(app)) == 7

    # CSV sin el resultado
    r = c.get("/admin/participantes.csv")
    assert "Eva Díaz" in r.text and "/s/" not in r.text

    # anular: los enlaces antiguos dejan de valer
    c.post("/admin/sorteo", data={"_csrf": tok, "accion": "anular", "confirmo": "1"})
    assert m.get(f"/s/{secreto}").status_code == 404
    assert not _asignaciones(app)
    # volver a sortear da enlaces nuevos
    c.post("/admin/sorteo", data={"_csrf": tok, "accion": "sortear"})
    r = c.post(f"/admin/enviar/{eva}", data={"_csrf": tok})
    assert re.search(r"/s/([\w-]+)", unquote(r.headers["Location"])).group(1) != secreto
    # móvil compartido: dos mensajes al mismo número, cada uno con su nombre y su enlace
    ana, lucia = ids["Ana García López"], ids["Lucía García López"]
    ta = unquote(c.post(f"/admin/enviar/{ana}", data={"_csrf": tok}).headers["Location"])
    tl = unquote(c.post(f"/admin/enviar/{lucia}", data={"_csrf": tok}).headers["Location"])
    assert ta.startswith("https://wa.me/34600111222?") and tl.startswith("https://wa.me/34600111222?")
    assert "solo para *Ana García López*" in ta and "solo para *Lucía García López*" in tl
    assert re.search(r"/s/([\w-]+)", ta).group(1) != re.search(r"/s/([\w-]+)", tl).group(1)
    assert "compartido con" in c.get("/admin/sorteo").text
    assert "solo para" not in unquote(c.post(f"/admin/enviar/{eva}", data={"_csrf": tok}).headers["Location"])
    # empezar de cero: sin la frase no borra nada; con ella, todo a cero menos los ajustes
    n_avisos = len(avisos)
    r = c.post("/admin/reiniciar", data={"_csrf": tok, "frase": "empezar"}, follow_redirects=True)
    assert "No se ha borrado nada" in r.text and len(_personas(app)) == 7
    r = c.post("/admin/reiniciar", data={"_csrf": tok, "frase": "  empezar   de cero ", "fechas": "1"}, follow_redirects=True)
    assert "Todo a cero: 7 participantes borrados" in r.text
    assert not _personas(app) and not _asignaciones(app)
    assert any(f.startswith("antes-de-empezar-de-cero-") for f in os.listdir(os.path.join(tmp, "copias")))
    assert len(avisos) == n_avisos + 1 and "empezado de cero" in avisos[-1]
    r = c.get("/")
    assert "Inscripciones abiertas" in r.text and "Amigo Invidente OLA" in r.text and "20 €" in r.text
    assert "Me apunto" in r.text and m.get(f"/s/{secreto}").status_code == 404
    t = _csrf(m.get("/").text)
    r = m.post("/apuntarse", data={"_csrf": t, "nombre": "Nueva Edición", "telefono": "699000111"})
    assert r.status_code == 302 and len(_personas(app)) == 1
    # Docker: hora de la copia nocturna
    from datetime import datetime as _d
    from amigo import programador
    assert programador.hora_programada("03:10") == (3, 10) and programador.hora_programada("25:99") == (3, 10)
    assert programador.hora_programada(None) == (3, 10)
    assert programador.siguiente(_d(2026, 12, 8, 2, 0), 3, 10) == _d(2026, 12, 8, 3, 10)
    assert programador.siguiente(_d(2026, 12, 8, 3, 10), 3, 10) == _d(2026, 12, 9, 3, 10)
    print("OK")


def _personas(app):
    from amigo import db as D
    with app.app_context():
        return [dict(p) for p in D.personas()]


def _asignaciones(app):
    from amigo import db as D
    with app.app_context():
        return {r["da_id"]: r["recibe_id"] for r in D.get_db().execute("SELECT * FROM asignaciones")}


if __name__ == "__main__":
    test_reparto()
    test_flujo_completo()
