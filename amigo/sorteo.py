# SPDX-License-Identifier: GPL-3.0-or-later
# Amigo Invidente · Code por Hombrelobo
"""El sorteo: a cada persona le toca otra, nunca ella misma y, si se puede, nadie de sus exclusiones.

1. Se busca un único círculo (A→B→C→…→A): nadie se regala «en pareja» y, si alguien falla
   el día de la entrega, se ve enseguida a quién afecta.
2. Si las exclusiones lo impiden, cualquier reparto que las respete (varios círculos).
3. Si tampoco hay, el reparto que incumple MENOS exclusiones, y el informe lo dice.
"""
import random
import time

_azar = random.SystemRandom()


def _incumple(da, recibe, prohibidos):
    return frozenset((da, recibe)) in prohibidos


def _circulo(ids, prohibidos, intentos=4000):
    for _ in range(intentos):
        orden = list(ids)
        _azar.shuffle(orden)
        pares = {orden[i]: orden[(i + 1) % len(orden)] for i in range(len(orden))}
        if not any(_incumple(a, b, prohibidos) for a, b in pares.items()):
            return pares
    return None


def _sin_conflictos(ids, prohibidos):
    """Reparto por vuelta atrás que respeta todas las exclusiones (o None)."""
    orden = list(ids)
    _azar.shuffle(orden)
    libres = set(ids)
    pares = {}
    pasos = [0]

    def colocar(i):
        if i == len(orden):
            return True
        pasos[0] += 1
        if pasos[0] > 200000:            # no colgar el servidor con casos enormes
            return False
        da = orden[i]
        candidatos = [r for r in libres if r != da and not _incumple(da, r, prohibidos)]
        _azar.shuffle(candidatos)
        for r in candidatos:
            pares[da] = r
            libres.discard(r)
            if colocar(i + 1):
                return True
            libres.add(r)
            del pares[da]
        return False

    return pares if colocar(0) else None


def _menos_conflictos(ids, prohibidos, intentos=3000):
    """Cuando no hay reparto perfecto: el que incumple MENOS exclusiones (y, a igualdad, con menos
    círculos). Búsqueda al azar con mejora local intercambiando a quién regala cada uno."""
    ids = list(ids)

    def coste(pares):
        malas = sum(1 for e in prohibidos if any(pares.get(a) == b for a in e for b in e if a != b))
        return (malas, analizar(pares, [])["circulos"])

    mejor, mejor_coste = None, None
    limite, sin_mejora = time.monotonic() + 3, 0       # máximo ~3 s: no colgar el panel
    for _ in range(intentos):
        if mejor is not None and (time.monotonic() > limite or sin_mejora > 150):
            break
        sin_mejora += 1
        orden = list(ids)
        _azar.shuffle(orden)
        pares = {orden[k]: orden[(k + 1) % len(orden)] for k in range(len(orden))}
        c = coste(pares)
        for _ in range(len(ids) * 4):            # mejora local: dos personas se cambian el amigo
            a, b = _azar.sample(ids, 2)
            if pares[b] == a or pares[a] == b:
                continue
            pares[a], pares[b] = pares[b], pares[a]
            nc = coste(pares)
            if nc <= c:
                c = nc
            else:
                pares[a], pares[b] = pares[b], pares[a]
        if mejor_coste is None or c < mejor_coste:
            mejor, mejor_coste, sin_mejora = dict(pares), c, 0
            if c[0] == 0:
                break
    return mejor


def analizar(pares, exclusiones):
    """Informe del reparto (sin decir quién regala a quién)."""
    prohibidos = {frozenset(e) for e in exclusiones}
    vistos, circulos = set(), 0
    for inicio in pares:
        if inicio in vistos:
            continue
        circulos += 1
        x = inicio
        while x not in vistos:
            vistos.add(x)
            x = pares[x]
    return {
        "personas": len(pares),
        "circulos": circulos,
        "mutuas": sum(1 for a, b in pares.items() if pares.get(b) == a) // 2,
        "exclusiones": len(prohibidos),
        "incumplidas": sum(1 for e in prohibidos
                           if any(pares.get(a) == b for a in e for b in e if a != b)),
        "consigo": sum(1 for a, b in pares.items() if a == b),
    }


def repartir(ids, exclusiones):
    """ids: personas. exclusiones: [(a, b), ...] que no deberían tocarse entre sí.
    Devuelve ({da: recibe}, informe, None) o (None, None, 'mensaje de error')."""
    ids = list(dict.fromkeys(ids))
    if len(ids) < 3:
        return None, None, "Hacen falta al menos 3 personas apuntadas para sortear."
    prohibidos = {frozenset(e) for e in exclusiones}
    pares = _circulo(ids, prohibidos) or _sin_conflictos(ids, prohibidos) or _menos_conflictos(ids, prohibidos)
    return pares, analizar(pares, exclusiones), None


def texto_informe(inf):
    """Frases para enseñar en el panel."""
    if not inf:
        return []
    n = inf["personas"]
    frases = [f"🎁 {n} amigos invidentes asignados."]
    frases.append("🔁 Un único círculo: nadie se regala «en pareja»." if inf["circulos"] == 1 else
                  f"🔁 {inf['circulos']} círculos" + (f", con {inf['mutuas']} pareja{'s' if inf['mutuas'] != 1 else ''} "
                                                      f"que se regala{'n' if inf['mutuas'] != 1 else ''} entre sí."
                                                      if inf["mutuas"] else "."))
    if not inf["exclusiones"]:
        frases.append("🚫 Sin exclusiones.")
    elif not inf["incumplidas"]:
        frases.append(f"✅ Se han evitado todos los conflictos ({inf['exclusiones']} exclusi"
                      f"{'ones' if inf['exclusiones'] != 1 else 'ón'} respetada{'s' if inf['exclusiones'] != 1 else ''}).")
    else:
        frases.append(f"⚠️ {inf['incumplidas']} de {inf['exclusiones']} exclusiones no se han podido evitar "
                      "(no había forma de cumplirlas todas). Puedes verlas en «Ver asignaciones».")
    if inf.get("consigo"):
        frases.append(f"❌ {inf['consigo']} persona(s) se regalan a sí mismas: repite el sorteo.")
    return frases
