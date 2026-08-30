"""
Alineación titular por jornada (reglas_equipos.md §3) y cálculo del
puntaje de un equipo en una jornada (§4).
"""
from . import db
from .teams import ValidationError

FORMATION_LIMITS = {
    "POR": (1, 1),
    "DEF": (3, 5),
    "MED": (2, 5),
    "DEL": (1, 3),
}
STARTERS = 11


def set_lineup(conn, team_id, jornada, picks):
    """picks: lista de 11 dicts {"player_id", "is_captain", "is_vice_captain"}.
    Exactamente un capitán y un vice-capitán, distintos entre sí, ambos
    dentro de los 11. Valida formación y que la jornada esté abierta."""
    status = db.get_jornada_status(conn, jornada)
    if status != "abierta":
        raise ValidationError(
            f"La jornada {jornada} no está abierta para cambios "
            f"(estado: {status or 'no existe todavía'})."
        )

    if len(picks) != STARTERS:
        raise ValidationError(f"Se requieren exactamente {STARTERS} titulares (llegaron {len(picks)}).")

    player_ids = [p["player_id"] for p in picks]
    if len(set(player_ids)) != len(player_ids):
        raise ValidationError("Hay jugadores repetidos en la alineación.")

    squad = {r["player_id"]: r for r in db.get_team_squad(conn, team_id)}
    not_in_squad = set(player_ids) - set(squad)
    if not_in_squad:
        raise ValidationError(f"Estos jugadores no están en la plantilla: {sorted(not_in_squad)}")

    captains = [p for p in picks if p.get("is_captain")]
    vices = [p for p in picks if p.get("is_vice_captain")]
    if len(captains) != 1:
        raise ValidationError("Debe haber exactamente un capitán entre los titulares.")
    if len(vices) != 1:
        raise ValidationError("Debe haber exactamente un vice-capitán entre los titulares.")
    if captains[0]["player_id"] == vices[0]["player_id"]:
        raise ValidationError("El capitán y el vice-capitán deben ser jugadores distintos.")

    by_position = {"POR": 0, "DEF": 0, "MED": 0, "DEL": 0}
    for pid in player_ids:
        by_position[squad[pid]["position_group"]] += 1

    for pos, (lo, hi) in FORMATION_LIMITS.items():
        if not (lo <= by_position[pos] <= hi):
            raise ValidationError(
                f"Formación inválida: {pos} tiene {by_position[pos]} "
                f"(debe estar entre {lo} y {hi})."
            )

    db.set_lineup(conn, team_id, jornada, picks)


def get_lineup(conn, team_id, jornada):
    """Alineación de un equipo en una jornada. Si no marcó una explícita,
    hereda la última que sí marcó (reglas_equipos.md §3) — el llamador no
    necesita saber si vino heredada o no, salvo que lo pida explícitamente."""
    lineup = db.get_lineup(conn, team_id, jornada)
    if lineup:
        return lineup
    last_jornada = db.get_last_lineup_jornada(conn, team_id, jornada)
    if last_jornada is None:
        return []
    return db.get_lineup(conn, team_id, last_jornada)


def compute_team_points(conn, team_id, jornada):
    """Puntaje del equipo en una jornada, aplicando capitán/vice (§3.1) y
    el costo de transferencias (§5). Un jugador cuyo equipo real no jugó
    esa jornada (aplazado) simplemente aporta 0 — no hace falta un caso
    especial, sale solo de que no hay fila en player_match_points.

    Devuelve un dict con el desglose, no solo el total final, para que la
    Fase 4 pueda mostrar "por qué" salió ese puntaje.
    """
    lineup = get_lineup(conn, team_id, jornada)
    if not lineup:
        raise ValidationError(f"El equipo {team_id} no tiene alineación para la jornada {jornada}.")

    results = {}
    base_points = 0
    for row in lineup:
        res = db.get_player_jornada_result(conn, row["player_id"], jornada)
        points = res["points"] if res else 0
        minutes = res["minutes"] if res else 0
        results[row["player_id"]] = {"points": points, "minutes": minutes}
        base_points += points

    captain_id = next(r["player_id"] for r in lineup if r["is_captain"])
    vice_id = next(r["player_id"] for r in lineup if r["is_vice_captain"])

    captain_bonus = 0
    doubled_player_id = None
    if results[captain_id]["minutes"] > 0:
        captain_bonus = results[captain_id]["points"]
        doubled_player_id = captain_id
    elif results[vice_id]["minutes"] > 0:
        captain_bonus = results[vice_id]["points"]
        doubled_player_id = vice_id

    transfers_cost = db.get_transfers_cost(conn, team_id, jornada)
    total = base_points + captain_bonus - transfers_cost

    return {
        "team_id": team_id,
        "jornada": jornada,
        "puntos_titulares": base_points,
        "bono_capitan": captain_bonus,
        "capitan_duplicado": doubled_player_id,
        "costo_transferencias": transfers_cost,
        "puntos_totales": total,
        "detalle_jugadores": results,
    }
