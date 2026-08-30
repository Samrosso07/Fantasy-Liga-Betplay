import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga import db
from fantasy_liga.jornada_admin import lock_jornada, open_jornada
from fantasy_liga.lineups import set_lineup
from fantasy_liga.teams import ValidationError, create_fantasy_team, create_user
from conftest import SQUAD_PLAYERS

VALID_SQUAD = [p[0] for p in SQUAD_PLAYERS]
DEFAULT_ONCE = [1, 11, 12, 13, 14, 15, 21, 22, 31, 32, 33]


def _team_with_lineup(conn, email, jornada=1):
    user_id = create_user(conn, "Ana", email)
    team_id, _ = create_fantasy_team(conn, user_id, "Los Tigres", VALID_SQUAD)
    picks = [
        {"player_id": pid, "is_captain": pid == 11, "is_vice_captain": pid == 1}
        for pid in DEFAULT_ONCE
    ]
    set_lineup(conn, team_id, jornada, picks)
    return team_id


def test_lock_jornada_calcula_y_guarda_puntos(conn):
    open_jornada(conn, 1)
    team_id = _team_with_lineup(conn, "a@x.com")
    resultados, avisos = lock_jornada(conn, 1)
    assert avisos == []
    assert len(resultados) == 1
    row = conn.execute(
        "SELECT points FROM team_points WHERE team_id = ? AND jornada = 1", (team_id,)
    ).fetchone()
    assert row["points"] == resultados[0]["puntos_totales"]


def test_lock_jornada_abre_la_siguiente(conn):
    open_jornada(conn, 1)
    _team_with_lineup(conn, "a@x.com")
    lock_jornada(conn, 1)
    assert db.get_jornada_status(conn, 1) == "cerrada"
    assert db.get_jornada_status(conn, 2) == "abierta"


def test_lock_jornada_sin_estar_abierta_falla(conn):
    with pytest.raises(ValidationError, match="no está abierta"):
        lock_jornada(conn, 1)


def test_equipo_sin_alineacion_no_revienta_el_cierre(conn):
    open_jornada(conn, 1)
    user_id = create_user(conn, "Sin Equipo", "sin@x.com")
    create_fantasy_team(conn, user_id, "Nunca Alineo", VALID_SQUAD)  # nunca llama set_lineup
    resultados, avisos = lock_jornada(conn, 1)
    assert len(avisos) == 1
    assert "no tiene alineación" in avisos[0]


def test_reabrir_jornada_cerrada_sin_force_falla(conn):
    open_jornada(conn, 1)
    _team_with_lineup(conn, "a@x.com")
    lock_jornada(conn, 1)
    with pytest.raises(ValidationError, match="force=True"):
        open_jornada(conn, 1)
    open_jornada(conn, 1, force=True)  # con force si funciona
    assert db.get_jornada_status(conn, 1) == "abierta"
