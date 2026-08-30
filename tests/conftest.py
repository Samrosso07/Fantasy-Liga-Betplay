import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga import db

# 6 equipos reales, 15 jugadores repartidos sin que ninguno pase de 3 por
# equipo real (T1/T2/T3 llegan exactamente al tope de 3; ver teams.py):
#   T1: P1(POR) D1(DEF) M1(MED)              -> 3
#   T2: P2(POR) D2(DEF) M2(MED)              -> 3
#   T3: D3(DEF) M3(MED) F1(DEL)              -> 3
#   T4: D4(DEF) F2(DEL)                      -> 2
#   T5: D5(DEF) M5(MED)                      -> 2
#   T6: M4(MED) F3(DEL)                      -> 2
SQUAD_PLAYERS = [
    (1, "Portero Uno", 1, "POR"), (2, "Portero Dos", 2, "POR"),
    (11, "Defensa Uno", 1, "DEF"), (12, "Defensa Dos", 2, "DEF"),
    (13, "Defensa Tres", 3, "DEF"), (14, "Defensa Cuatro", 4, "DEF"),
    (15, "Defensa Cinco", 5, "DEF"),
    (21, "Medio Uno", 1, "MED"), (22, "Medio Dos", 2, "MED"),
    (23, "Medio Tres", 3, "MED"), (24, "Medio Cuatro", 6, "MED"),
    (25, "Medio Cinco", 5, "MED"),
    (31, "Delantero Uno", 3, "DEL"), (32, "Delantero Dos", 4, "DEL"),
    (33, "Delantero Tres", 6, "DEL"),
]

# Jugadores extra fuera de la plantilla inicial, para probar transferencias.
EXTRA_PLAYERS = [
    (40, "Defensa Extra Equipo4", 4, "DEF"),     # swap valido (mismo tope, no rompe cap)
    (41, "Defensa Extra Equipo2", 2, "DEF"),     # swap que ROMPE el tope de 3 en T2
    (42, "Medio Caro", 6, "MED"),                 # swap que rompe presupuesto (precio alto; T6 no llega al tope con este)
    (43, "Jugador Sin Posicion", 7, None),        # posicion no mapeada -> DESCONOCIDA
    (44, "Medio Extra Equipo5", 5, "MED"),       # segundo swap valido, para probar 2 transferencias
]


@pytest.fixture()
def conn():
    connection = db.get_conn(":memory:")
    db.init_schema(connection)

    for team_id in range(1, 8):
        connection.execute(
            "INSERT INTO teams (team_id, name, slug) VALUES (?, ?, ?)",
            (team_id, f"Equipo Real {team_id}", f"eq{team_id}"),
        )

    all_players = SQUAD_PLAYERS + EXTRA_PLAYERS
    for pid, name, real_team_id, pos in all_players:
        connection.execute(
            """INSERT INTO players (player_id, name, team_id, position_raw, position_group, jersey)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (pid, name, real_team_id, pos, pos or "DESCONOCIDA", "1"),
        )

    # Precio fijo de 60 para toda la plantilla base (15 x 60 = 900, bajo el
    # presupuesto de 1000) y precios variados para los jugadores extra.
    prices = {pid: 60 for pid, *_ in SQUAD_PLAYERS}
    prices.update({40: 60, 41: 60, 42: 950, 44: 60})  # 42 es deliberadamente carísimo
    for pid, price in prices.items():
        connection.execute(
            "INSERT INTO player_prices (player_id, price, points_used) VALUES (?, ?, 0)",
            (pid, price),
        )
    connection.commit()

    # Un partido real de la jornada 1 entre T1 y T2, con stats para algunos
    # jugadores de la plantilla base -- suficiente para probar
    # compute_team_points, capitan/vice, y el caso "el equipo real no jugo
    # esta jornada" (los jugadores de T3-T6 no tienen fila aqui).
    connection.execute(
        """INSERT INTO matches (match_id, date_utc, status, home_team_id, away_team_id,
                                 home_score, away_score, jornada)
           VALUES (9001, '2026-08-01T20:00Z', 'STATUS_FULL_TIME', 1, 2, 1, 0, 1)"""
    )

    def add_result(player_id, team_id, minutes, points):
        connection.execute(
            """INSERT INTO player_match_stats
                   (player_id, match_id, team_id, position_raw, position_group, started, minutes)
               VALUES (?, 9001, ?, '', '', 1, ?)""",
            (player_id, team_id, minutes),
        )
        connection.execute(
            """INSERT INTO player_match_points (player_id, match_id, jornada, points, breakdown)
               VALUES (?, 9001, 1, ?, '{}')""",
            (player_id, points),
        )

    add_result(1, 1, 90, 6)    # Portero Uno: porteria en cero, 90'
    add_result(11, 1, 90, 7)   # Defensa Uno: gol + amarilla
    add_result(21, 1, 0, 0)    # Medio Uno: convocado pero no jugo (0 minutos) -> para probar vice-capitan
    add_result(31, 1, 45, 2)   # Delantero Uno: entro de cambio
    add_result(2, 2, 90, 2)    # Portero Dos: recibio goles
    add_result(12, 2, 90, 1)
    connection.commit()

    yield connection
    connection.close()
