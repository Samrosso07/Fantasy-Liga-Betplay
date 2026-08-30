import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga.jornada_admin import open_jornada
from fantasy_liga.teams import ValidationError, create_fantasy_team, create_user
from fantasy_liga.transfers import make_transfer
from conftest import SQUAD_PLAYERS

VALID_SQUAD = [p[0] for p in SQUAD_PLAYERS]


def _team(conn):
    user_id = create_user(conn, "Ana", "ana@example.com")
    team_id, _ = create_fantasy_team(conn, user_id, "Los Tigres", VALID_SQUAD)
    open_jornada(conn, 1)
    return team_id


def test_transferencia_valida_es_gratis_la_primera(conn):
    team_id = _team(conn)
    cost = make_transfer(conn, team_id, 1, player_out_id=15, player_in_id=40)
    assert cost == 0
    squad_ids = {r["player_id"] for r in _squad(conn, team_id)}
    assert 15 not in squad_ids and 40 in squad_ids


def test_segunda_transferencia_en_la_misma_jornada_cuesta_4(conn):
    team_id = _team(conn)
    make_transfer(conn, team_id, 1, 15, 40)
    cost = make_transfer(conn, team_id, 1, 25, 44)
    assert cost == 4


def test_jornada_no_abierta_falla(conn):
    # jornada 2 nunca se abrio
    team_id = _team(conn)
    with pytest.raises(ValidationError, match="no está abierta"):
        make_transfer(conn, team_id, 2, 15, 40)


def test_vender_jugador_que_no_es_propio_falla(conn):
    team_id = _team(conn)
    with pytest.raises(ValidationError, match="no está en la plantilla"):
        make_transfer(conn, team_id, 1, 999, 40)


def test_comprar_jugador_ya_propio_falla(conn):
    team_id = _team(conn)
    with pytest.raises(ValidationError, match="ya está en la plantilla"):
        make_transfer(conn, team_id, 1, 15, 14)


def test_posicion_distinta_falla(conn):
    team_id = _team(conn)
    with pytest.raises(ValidationError, match="misma posición"):
        make_transfer(conn, team_id, 1, 15, 44)  # 15 es DEF, 44 es MED


def test_presupuesto_excedido_falla(conn):
    team_id = _team(conn)
    with pytest.raises(ValidationError, match="presupuesto"):
        make_transfer(conn, team_id, 1, 25, 42)  # 42 cuesta 950


def test_maximo_por_equipo_real_falla(conn):
    team_id = _team(conn)
    with pytest.raises(ValidationError, match="equipo real"):
        make_transfer(conn, team_id, 1, 15, 41)  # 41 es del equipo 2, que ya tiene 3


def _squad(conn, team_id):
    from fantasy_liga import db
    return db.get_team_squad(conn, team_id)
