# SPDX-License-Identifier: GPL-3.0-or-later
# Amigo Invidente · Code por Hombrelobo
"""El sorteo: a cada persona le toca otra, nunca ella misma ni alguien de sus exclusiones.

Se busca primero un único círculo (A→B→C→…→A): así nadie se regala «en pareja» y si una
persona falla el día de la entrega se ve enseguida a quién afecta. Si las exclusiones lo
impiden, se acepta cualquier reparto válido (varios círculos), y si tampoco hay, error.
"""
import random

_azar = random.SystemRandom()


def _valido(da, recibe, prohibidos):
    return da != recibe and frozenset((da, recibe)) not in prohibidos


def _circulo(ids, prohibidos, intentos=4000):
    for _ in range(intentos):
        orden = list(ids)
        _azar.shuffle(orden)
        pares = {orden[i]: orden[(i + 1) % len(orden)] for i in range(len(orden))}
        if all(_valido(a, b, prohibidos) for a, b in pares.items()):
            return pares
    return None


def _cualquiera(ids, prohibidos):
    """Reparto por vuelta atrás (para pocos participantes con muchas exclusiones)."""
    orden = list(ids)
    _azar.shuffle(orden)
    libres = set(ids)
    pares = {}

    def colocar(i):
        if i == len(orden):
            return True
        da = orden[i]
        candidatos = [r for r in libres if _valido(da, r, prohibidos)]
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


def repartir(ids, exclusiones):
    """ids: lista de personas. exclusiones: [(a, b), ...] que no pueden tocarse entre sí.
    Devuelve ({da: recibe}, None) o (None, 'mensaje de error')."""
    ids = list(dict.fromkeys(ids))
    if len(ids) < 3:
        return None, "Hacen falta al menos 3 personas apuntadas para sortear."
    prohibidos = {frozenset(e) for e in exclusiones}
    pares = _circulo(ids, prohibidos) or _cualquiera(ids, prohibidos)
    if not pares:
        return None, "Con esas exclusiones no hay forma de repartir. Quita alguna y vuelve a probar."
    return pares, None
