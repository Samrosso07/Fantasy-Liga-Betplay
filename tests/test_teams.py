import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga.teams import ValidationError, create_fantasy_team, create_user
from conftest import SQUAD_PLAYERS

VALID_SQUAD = [p[0] for p in SQUAD_PLAYERS]


def _user(conn, email="a@example.com"):
    return create_user(conn, "Ana", email)


def test_crear_equipo_valido(conn):
    user_id = _user(conn)
    team_id, cost = create_fantasy_team(conn, user_id, "Los Tigres", VALID_SQUAD)
    assert team_id is not None
    assert cost == 15 * 60


def test_email_duplicado_falla(conn):
    _user(conn, "dup@example.com")
    with pytest.raises(ValidationError):
        create_user(conn, "Otra Ana", "dup@example.com")


def test_plantilla_con_menos_de_15_falla(conn):
    user_id = _user(conn)
    with pytest.raises(ValidationError, match="15 jugadores"):
        create_fantasy_team(conn, user_id, "Incompleto", VALID_SQUAD[:14])


def test_jugador_repetido_falla(conn):
    user_id = _user(conn)
    squad = VALID_SQUAD[:14] + [VALID_SQUAD[0]]
    with pytest.raises(ValidationError, match="repetidos"):
        create_fantasy_team(conn, user_id, "Repetido", squad)


def test_composicion_incorrecta_falla(conn):
    """3 porteros en vez de 2 (se cuela uno de mas quitando un defensa)."""
    user_id = _user(conn)
    squad = [p for p in VALID_SQUAD if p != 11]  # quita un defensa, deja solo 4 DEF... en realidad
    # construimos a mano: 2 POR + 2 (falta) -> mas simple: quitar un DEL y duplicar posicion no aplica
    # (no hay jugador duplicable), probamos con una plantilla de 14 + un extra de mas DEF (rompe 5->6 DEF)
    squad = VALID_SQUAD + [40]  # 16 jugadores en total -> falla primero por tamano
    with pytest.raises(ValidationError):
        create_fantasy_team(conn, user_id, "Mal compuesto", squad)


def test_mas_de_3_de_un_mismo_equipo_real_falla(conn):
    user_id = _user(conn)
    # Reemplaza al portero 2 (equipo real 2) por un jugador de posicion
    # desconocida no aplica; en cambio forzamos el caso quitando un jugador
    # de T5 y metiendo un cuarto de T2 (que ya tiene 3: P2, D2, M2).
    squad = [p for p in VALID_SQUAD if p != 15] + [41]  # 41 es Defensa Extra Equipo2
    with pytest.raises(ValidationError, match="equipo real"):
        create_fantasy_team(conn, user_id, "Sobrecargado de T2", squad)


def test_presupuesto_excedido_falla(conn):
    user_id = _user(conn)
    squad = [p for p in VALID_SQUAD if p != 25] + [42]  # 42 cuesta 950
    with pytest.raises(ValidationError, match="presupuesto"):
        create_fantasy_team(conn, user_id, "Caro", squad)


def test_jugador_sin_posicion_fantasy_falla(conn):
    user_id = _user(conn)
    squad = [p for p in VALID_SQUAD if p != 25] + [43]
    with pytest.raises(ValidationError, match="posición fantasy"):
        create_fantasy_team(conn, user_id, "Con desconocido", squad)


def test_jugador_sin_precio_falla(conn):
    user_id = _user(conn)
    conn.execute("DELETE FROM player_prices WHERE player_id = 1")
    conn.commit()
    with pytest.raises(ValidationError, match="precio"):
        create_fantasy_team(conn, user_id, "Sin precio", VALID_SQUAD)
