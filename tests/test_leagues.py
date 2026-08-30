import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga.jornada_admin import lock_jornada, open_jornada
from fantasy_liga.leagues import ValidationError, create_league, join_league, standings
from fantasy_liga.lineups import set_lineup
from fantasy_liga.teams import create_fantasy_team, create_user
from conftest import SQUAD_PLAYERS

VALID_SQUAD = [p[0] for p in SQUAD_PLAYERS]
DEFAULT_ONCE = [1, 11, 12, 13, 14, 15, 21, 22, 31, 32, 33]


def _team(conn, email, name):
    user_id = create_user(conn, name, email)
    team_id, _ = create_fantasy_team(conn, user_id, name, VALID_SQUAD)
    return team_id


def _lineup(conn, team_id, jornada, captain):
    picks = [
        {"player_id": pid, "is_captain": pid == captain, "is_vice_captain": pid == DEFAULT_ONCE[0]}
        for pid in DEFAULT_ONCE
    ]
    set_lineup(conn, team_id, jornada, picks)


def test_crear_liga_agrega_al_creador_como_miembro(conn):
    team_id = _team(conn, "a@x.com", "Equipo A")
    league_id, code = create_league(conn, "Liga de Amigos", team_id)
    assert len(code) == 6
    tabla = standings(conn, league_id)
    assert len(tabla) == 1
    assert tabla[0]["team_id"] == team_id


def test_codigo_de_invitacion_invalido_falla(conn):
    with pytest.raises(ValidationError, match="No existe ninguna liga"):
        join_league(conn, "ZZZZZZ", 1)


def test_unirse_a_liga_con_codigo(conn):
    team_a = _team(conn, "a@x.com", "Equipo A")
    team_b = _team(conn, "b@x.com", "Equipo B")
    league_id, code = create_league(conn, "Liga de Amigos", team_a)
    join_league(conn, code, team_b)
    tabla = standings(conn, league_id)
    assert {r["team_id"] for r in tabla} == {team_a, team_b}


def test_tabla_de_posiciones_ordena_por_puntos(conn):
    team_a = _team(conn, "a@x.com", "Equipo A")
    team_b = _team(conn, "b@x.com", "Equipo B")
    league_id, code = create_league(conn, "Liga de Amigos", team_a)
    join_league(conn, code, team_b)

    open_jornada(conn, 1)
    _lineup(conn, team_a, 1, captain=11)  # capitan que SI jugo -> puntaje mas alto
    _lineup(conn, team_b, 1, captain=21)  # capitan que NO jugo -> se duplica el vice en su lugar
    lock_jornada(conn, 1)

    tabla = standings(conn, league_id)
    # Misma alineacion en ambos (base = 16 puntos, ver test_lineups.py),
    # pero team_a capitanea a alguien que si jugo (11: +7 de bono) y team_b
    # a alguien que no jugo, asi que el bono cae en el vice (1: +6 de
    # bono). team_a debe quedar primero por exactamente 1 punto.
    assert tabla[0]["posicion"] == 1
    assert tabla[0]["team_id"] == team_a
    assert tabla[0]["puntos_totales"] == 23
    assert tabla[1]["puntos_totales"] == 22
