import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga.scoring import score_player_match


def test_defensa_ejemplo_del_documento():
    """Reproduce el ejemplo de la sección 8 de reglas_puntaje.md:
    defensor, 90', 1 gol, 1 amarilla, goalsConceded=1 -> +7."""
    stats = {"totalGoals": 1, "goalAssists": 0, "yellowCards": 1, "redCards": 0,
              "ownGoals": 0, "saves": 0, "goalsConceded": 1}
    points, breakdown = score_player_match("DEF", 90, stats)
    assert points == 7
    assert breakdown == {"minutos_60+": 2, "goles": 6, "tarjetas_amarillas": -1}


def test_portero_ejemplo_del_documento():
    """Portero, 90', 4 atajadas, portería en cero -> +7."""
    stats = {"totalGoals": 0, "goalAssists": 0, "yellowCards": 0, "redCards": 0,
              "ownGoals": 0, "saves": 4, "goalsConceded": 0}
    points, breakdown = score_player_match("POR", 90, stats)
    assert points == 7
    assert breakdown == {"minutos_60+": 2, "porteria_en_cero": 4, "atajadas": 1}


def test_delantero_gol_y_asistencia():
    stats = {"totalGoals": 1, "goalAssists": 1, "yellowCards": 0, "redCards": 0,
              "ownGoals": 0, "saves": 0, "goalsConceded": 0}
    points, breakdown = score_player_match("DEL", 75, stats)
    # +2 (60+) +4 (gol delantero) +3 (asistencia); sin porteria en cero (DEL nunca la recibe)
    assert points == 9
    assert "porteria_en_cero" not in breakdown


def test_mediocampista_porteria_en_cero_vale_1():
    stats = {"totalGoals": 0, "goalAssists": 0, "yellowCards": 0, "redCards": 0,
              "ownGoals": 0, "saves": 0, "goalsConceded": 0}
    points, breakdown = score_player_match("MED", 90, stats)
    assert points == 2 + 1  # minutos + porteria en cero (vale 1 para MED)


def test_medio_no_recibe_descuento_por_goles_recibidos():
    """La regla de -1 cada 2 goles recibidos solo aplica a POR/DEF."""
    stats = {"totalGoals": 0, "goalAssists": 0, "yellowCards": 0, "redCards": 0,
              "ownGoals": 0, "saves": 0, "goalsConceded": 4}
    points, breakdown = score_player_match("MED", 90, stats)
    assert "goles_recibidos" not in breakdown
    assert points == 2  # solo el punto por jugar 60+, sin porteria en cero ni descuento


def test_defensa_dos_goles_recibidos_descuenta_uno():
    stats = {"totalGoals": 0, "goalAssists": 0, "yellowCards": 0, "redCards": 0,
              "ownGoals": 0, "saves": 0, "goalsConceded": 2}
    points, breakdown = score_player_match("DEF", 90, stats)
    assert breakdown["goles_recibidos"] == -1
    assert points == 2 - 1


def test_roja_y_autogol_se_acumulan():
    stats = {"totalGoals": 0, "goalAssists": 0, "yellowCards": 0, "redCards": 1,
              "ownGoals": 1, "saves": 0, "goalsConceded": 3}
    points, breakdown = score_player_match("DEF", 45, stats)
    # +1 (1-59') -3 (roja) -2 (autogol); goalsConceded no cuenta porque no llegó a 60'... en
    # realidad la regla de descuento por goles recibidos NO exige 60' (sección 4.2), solo minutes>=1
    assert breakdown["minutos_1-59"] == 1
    assert breakdown["tarjetas_rojas"] == -3
    assert breakdown["autogoles"] == -2
    assert breakdown["goles_recibidos"] == -1  # floor(3/2) = 1
    assert points == 1 - 3 - 2 - 1


def test_jugador_que_no_jugo_no_puntua():
    stats = {"totalGoals": 0, "goalAssists": 0, "yellowCards": 0, "redCards": 0,
              "ownGoals": 0, "saves": 0, "goalsConceded": 0}
    points, breakdown = score_player_match("DEF", 0, stats)
    assert points == 0
    assert breakdown == {}


def test_posicion_desconocida_no_puntua_pero_no_revienta():
    stats = {"totalGoals": 2, "goalAssists": 0, "yellowCards": 0, "redCards": 0,
              "ownGoals": 0, "saves": 0, "goalsConceded": 0}
    points, breakdown = score_player_match("DESCONOCIDA", 90, stats)
    assert points == 0
    assert breakdown == {}
