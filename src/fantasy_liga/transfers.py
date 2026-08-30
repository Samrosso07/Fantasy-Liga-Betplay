"""
Transferencias entre jornadas (reglas_equipos.md §5): 1 gratis por
jornada, -4 puntos cada una adicional, sin acumular de una jornada a otra.
"""
from . import db
from .teams import BUDGET, MAX_PLAYERS_PER_REAL_TEAM, SQUAD_COMPOSITION, ValidationError

FREE_TRANSFERS_PER_JORNADA = 1
EXTRA_TRANSFER_COST = 4


def make_transfer(conn, team_id, jornada, player_out_id, player_in_id):
    """Cambia player_out_id por player_in_id en la plantilla de team_id
    para en adelante, a partir de la jornada dada. Devuelve el costo en
    puntos de esta transferencia (0 o 4)."""
    status = db.get_jornada_status(conn, jornada)
    if status != "abierta":
        raise ValidationError(
            f"La jornada {jornada} no está abierta para transferencias "
            f"(estado: {status or 'no existe todavía'})."
        )

    squad = {r["player_id"]: r for r in db.get_team_squad(conn, team_id)}
    if player_out_id not in squad:
        raise ValidationError(f"El jugador {player_out_id} no está en la plantilla.")
    if player_in_id in squad:
        raise ValidationError(f"El jugador {player_in_id} ya está en la plantilla.")

    cur = conn.execute(
        "SELECT player_id, name, team_id AS real_team_id, position_group "
        "FROM players WHERE player_id = ?",
        (player_in_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise ValidationError(f"El jugador {player_in_id} no existe.")
    incoming = dict(row)

    outgoing_position = squad[player_out_id]["position_group"]
    if incoming["position_group"] != outgoing_position:
        raise ValidationError(
            f"El reemplazo debe ser de la misma posición ({outgoing_position}), "
            f"{incoming['name']} es {incoming['position_group']}."
        )

    price_in = db.get_player_price(conn, player_in_id)
    if price_in is None:
        raise ValidationError(f"{incoming['name']} no tiene precio generado todavía.")

    # Presupuesto: mismo invariante que al crear la plantilla — la suma de
    # price_paid de los 15 jugadores resultantes no puede pasar de BUDGET.
    new_total = sum(r["price_paid"] for pid, r in squad.items() if pid != player_out_id)
    new_total += price_in
    if new_total > BUDGET:
        raise ValidationError(
            f"La plantilla quedaría en {new_total}, el presupuesto es {BUDGET} "
            f"(sobran {new_total - BUDGET})."
        )

    # Máximo por equipo real, contando la plantilla resultante.
    by_real_team = {}
    for pid, r in squad.items():
        if pid == player_out_id:
            continue
        by_real_team[r["real_team_id"]] = by_real_team.get(r["real_team_id"], 0) + 1
    by_real_team[incoming["real_team_id"]] = by_real_team.get(incoming["real_team_id"], 0) + 1
    if by_real_team[incoming["real_team_id"]] > MAX_PLAYERS_PER_REAL_TEAM:
        raise ValidationError(
            f"Máximo {MAX_PLAYERS_PER_REAL_TEAM} jugadores de "
            f"{incoming['name']}'s equipo real en la plantilla."
        )

    transfers_used = db.count_transfers_this_jornada(conn, team_id, jornada)
    cost = 0 if transfers_used < FREE_TRANSFERS_PER_JORNADA else EXTRA_TRANSFER_COST

    db.replace_squad_player(conn, team_id, player_out_id, player_in_id, price_in)
    db.log_transfer(conn, team_id, jornada, player_out_id, player_in_id, cost)
    return cost
