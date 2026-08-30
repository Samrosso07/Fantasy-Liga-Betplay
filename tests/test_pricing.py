import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga.pricing import CEILING, FLOOR, generate_prices, price_for


def test_cero_puntos_da_el_piso_de_la_posicion():
    for pos in FLOOR:
        assert price_for(pos, 0) == FLOOR[pos]


def test_puntos_negativos_se_tratan_como_cero():
    assert price_for("DEF", -3) == FLOOR["DEF"]


def test_puntos_en_la_referencia_o_mas_toca_el_techo():
    assert price_for("DEL", 999) == CEILING["DEL"]


def test_precio_redondea_a_multiplos_de_5():
    for pos in FLOOR:
        assert price_for(pos, 7) % 5 == 0


def test_posicion_desconocida_no_tiene_precio():
    assert price_for("DESCONOCIDA", 10) is None


def test_generate_prices_usa_la_base_real(conn):
    n = generate_prices(conn)
    assert n == 15 + 4  # SQUAD_PLAYERS + EXTRA_PLAYERS con posicion conocida (43 queda fuera)

    cur = conn.execute("SELECT price FROM player_prices WHERE player_id = 1")
    # Portero Uno anoto 6 puntos en la unica jornada de la base de prueba
    assert cur.fetchone()["price"] == price_for("POR", 6)

    cur = conn.execute("SELECT 1 FROM player_prices WHERE player_id = 43")
    assert cur.fetchone() is None  # posicion desconocida, sin precio
