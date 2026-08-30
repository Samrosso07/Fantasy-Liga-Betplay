import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga import db
from fantasy_liga.jornada_admin import open_jornada
from fantasy_liga.lineups import ValidationError, compute_team_points, get_lineup, set_lineup
from fantasy_liga.teams import create_fantasy_team, create_user
from conftest import SQUAD_PLAYERS

VALID_SQUAD = [p[0] for p in SQUAD_PLAYERS]
# 1 POR + 5 DEF + 2 MED + 3 DEL = 11
DEFAULT_ONCE = [1, 11, 12, 13, 14, 15, 21, 22, 31, 32, 33]


def _team(conn):
    user_id = create_user(conn, "Ana", "ana@example.com")
    team_id, _ = create_fantasy_team(conn, user_id, "Los Tigres", VALID_SQUAD)
    return team_id


def _picks(starters, captain, vice):
    return [
        {"player_id": pid, "is_captain": pid == captain, "is_vice_captain": pid == vice}
        for pid in starters
    ]


def test_alineacion_valida(conn):
    team_id = _team(conn)
    open_jornada(conn, 1)
    set_lineup(conn, team_id, 1, _picks(DEFAULT_ONCE, captain=11, vice=21))
    lineup = get_lineup(conn, team_id, 1)
    assert len(lineup) == 11
    assert sum(r["is_captain"] for r in lineup) == 1


def test_jornada_no_abierta_falla(conn):
    team_id = _team(conn)
    with pytest.raises(ValidationError, match="no está abierta"):
        set_lineup(conn, team_id, 1, _picks(DEFAULT_ONCE, captain=11, vice=21))


def test_formacion_invalida_sin_delanteros_falla(conn):
    team_id = _team(conn)
    open_jornada(conn, 1)
    # 1 POR + 5 DEF + 5 MED + 0 DEL = 11, pero DEL minimo es 1
    once = [1, 11, 12, 13, 14, 15, 21, 22, 23, 24, 25]
    with pytest.raises(ValidationError, match="DEL"):
        set_lineup(conn, team_id, 1, _picks(once, captain=11, vice=21))


def test_jugador_fuera_de_plantilla_falla(conn):
    team_id = _team(conn)
    open_jornada(conn, 1)
    once = DEFAULT_ONCE[:-1] + [40]  # 40 no esta en la plantilla
    with pytest.raises(ValidationError, match="no están en la plantilla"):
        set_lineup(conn, team_id, 1, _picks(once, captain=11, vice=21))


def test_capitan_y_vice_no_pueden_ser_el_mismo(conn):
    team_id = _team(conn)
    open_jornada(conn, 1)
    with pytest.raises(ValidationError, match="distintos"):
        set_lineup(conn, team_id, 1, _picks(DEFAULT_ONCE, captain=11, vice=11))


def test_alineacion_se_hereda_si_no_se_marca_una_nueva(conn):
    team_id = _team(conn)
    open_jornada(conn, 1)
    set_lineup(conn, team_id, 1, _picks(DEFAULT_ONCE, captain=11, vice=21))
    open_jornada(conn, 2)
    heredada = get_lineup(conn, team_id, 2)
    assert {r["player_id"] for r in heredada} == set(DEFAULT_ONCE)


def test_puntaje_duplica_al_capitan_si_jugo(conn):
    team_id = _team(conn)
    open_jornada(conn, 1)
    # Defensa Uno (id 11) jugo 90' y anoto 7 puntos en la base de prueba.
    set_lineup(conn, team_id, 1, _picks(DEFAULT_ONCE, captain=11, vice=21))
    resultado = compute_team_points(conn, team_id, 1)
    assert resultado["capitan_duplicado"] == 11
    assert resultado["bono_capitan"] == 7
    # 6 (portero 1) + 7 (defensa 1) + 1 (defensa 2, tambien tiene resultado
    # en la base) + 0 (defensas 3-5, medios, sin partido esa jornada) +
    # 2 (delantero 1) + 0 (delanteros 2 y 3) = 16, mas 7 de bono de capitan
    assert resultado["puntos_titulares"] == 6 + 7 + 1 + 2
    assert resultado["puntos_totales"] == resultado["puntos_titulares"] + 7


def test_vice_capitan_puntua_si_el_capitan_no_jugo(conn):
    team_id = _team(conn)
    open_jornada(conn, 1)
    # Medio Uno (id 21) esta convocado pero jugo 0 minutos en la base de prueba.
    set_lineup(conn, team_id, 1, _picks(DEFAULT_ONCE, captain=21, vice=11))
    resultado = compute_team_points(conn, team_id, 1)
    assert resultado["capitan_duplicado"] == 11  # el vice, no el capitan
    assert resultado["bono_capitan"] == 7


def test_jugador_sin_partido_esa_jornada_suma_cero(conn):
    """Defensa Tres (id 13, equipo real 3) no tiene fila en la jornada 1
    de la base de prueba -- como si su partido se hubiera aplazado."""
    team_id = _team(conn)
    open_jornada(conn, 1)
    set_lineup(conn, team_id, 1, _picks(DEFAULT_ONCE, captain=11, vice=21))
    resultado = compute_team_points(conn, team_id, 1)
    assert resultado["detalle_jugadores"][13] == {"points": 0, "minutes": 0}
