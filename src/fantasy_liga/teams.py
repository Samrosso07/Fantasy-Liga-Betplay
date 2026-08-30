"""
Usuarios y plantillas. Toda la validación de reglas_equipos.md §1-2
(composición 2/5/5/3, presupuesto, máximo 3 por equipo real) vive aquí,
antes de tocar la base de datos — db.create_fantasy_team asume que ya se
validó.
"""
from . import db

SQUAD_COMPOSITION = {"POR": 2, "DEF": 5, "MED": 5, "DEL": 3}
SQUAD_SIZE = sum(SQUAD_COMPOSITION.values())  # 15
BUDGET = 1000
MAX_PLAYERS_PER_REAL_TEAM = 3


class ValidationError(ValueError):
    """Una regla de reglas_equipos.md no se cumplió. El mensaje está
    pensado para mostrarse tal cual al usuario en la Fase 4."""


def create_user(conn, name, email):
    if db.get_user_by_email(conn, email):
        raise ValidationError(f"Ya existe un usuario con el correo {email}.")
    return db.create_user(conn, name, email)


def _validate_squad(conn, player_ids):
    if len(player_ids) != SQUAD_SIZE:
        raise ValidationError(
            f"La plantilla debe tener exactamente {SQUAD_SIZE} jugadores "
            f"(llegaron {len(player_ids)})."
        )
    if len(set(player_ids)) != len(player_ids):
        raise ValidationError("Hay jugadores repetidos en la plantilla.")

    prices = db.get_player_prices_map(conn)
    placeholders = ",".join("?" * len(player_ids))
    cur = conn.execute(
        f"""SELECT player_id, name, team_id AS real_team_id, position_group
            FROM players WHERE player_id IN ({placeholders})""",
        player_ids,
    )
    found = {r["player_id"]: dict(r) for r in cur.fetchall()}

    missing = set(player_ids) - set(found)
    if missing:
        raise ValidationError(f"Jugador(es) inexistente(s): {sorted(missing)}")

    by_position = {"POR": 0, "DEF": 0, "MED": 0, "DEL": 0}
    by_real_team = {}
    total_cost = 0
    squad_rows = []

    for pid in player_ids:
        info = found[pid]
        pos = info["position_group"]
        if pos not in SQUAD_COMPOSITION:
            raise ValidationError(
                f"{info['name']} no tiene una posición fantasy asignada todavía "
                "(ver reglas_puntaje.md §2) y no se puede fichar."
            )
        by_position[pos] += 1
        by_real_team[info["real_team_id"]] = by_real_team.get(info["real_team_id"], 0) + 1

        price = prices.get(pid)
        if price is None:
            raise ValidationError(
                f"{info['name']} no tiene precio generado todavía "
                "(correr pricing.generate_prices antes de armar equipos)."
            )
        total_cost += price
        squad_rows.append({"player_id": pid, "price_paid": price})

    for pos, required in SQUAD_COMPOSITION.items():
        if by_position[pos] != required:
            raise ValidationError(
                f"Se requieren {required} jugadores de posición {pos} "
                f"(llegaron {by_position[pos]})."
            )

    over_limit = {tid: n for tid, n in by_real_team.items() if n > MAX_PLAYERS_PER_REAL_TEAM}
    if over_limit:
        raise ValidationError(
            f"Máximo {MAX_PLAYERS_PER_REAL_TEAM} jugadores por equipo real "
            f"(hay equipos con más: {over_limit})."
        )

    if total_cost > BUDGET:
        raise ValidationError(
            f"La plantilla cuesta {total_cost}, el presupuesto es {BUDGET} "
            f"(sobran {total_cost - BUDGET})."
        )

    return squad_rows, total_cost


def create_fantasy_team(conn, user_id, name, player_ids):
    """player_ids: lista de exactamente 15 ids de jugador. Valida
    composición, presupuesto y máximo por equipo real (reglas_equipos.md
    §1-2) antes de crear el equipo."""
    squad_rows, total_cost = _validate_squad(conn, player_ids)
    team_id = db.create_fantasy_team(conn, user_id, name, squad_rows)
    return team_id, total_cost
