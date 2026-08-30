import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga.jornadas import assign_jornadas


def _match(match_id, date, home, away, status="STATUS_FULL_TIME"):
    return {
        "match_id": match_id, "date_utc": date, "status": status,
        "home_team_id": home, "away_team_id": away,
    }


def test_dos_tandas_separadas_por_mas_de_96h():
    matches = [
        _match(1, "2026-08-14T23:00Z", 1, 2),
        _match(2, "2026-08-15T23:00Z", 3, 4),
        _match(3, "2026-08-22T23:00Z", 1, 3),  # otra semana -> jornada nueva
        _match(4, "2026-08-23T23:00Z", 2, 4),
    ]
    assignment, warnings = assign_jornadas(matches, gap_hours=96, max_per_jornada=2)
    assert assignment[1] == assignment[2] == 1
    assert assignment[3] == assignment[4] == 2


def test_mismo_equipo_dos_veces_fuerza_jornada_nueva():
    """Simula un partido aplazado que se juega entre semana: el equipo 1
    aparece de nuevo dentro de la ventana de 96h de su jornada anterior."""
    matches = [
        _match(1, "2026-08-14T23:00Z", 1, 2),
        _match(2, "2026-08-16T23:00Z", 1, 3),  # equipo 1 repetido, <96h después
    ]
    assignment, warnings = assign_jornadas(matches, gap_hours=96, max_per_jornada=10)
    assert assignment[1] != assignment[2]


def test_partidos_aplazados_se_ignoran():
    matches = [
        _match(1, "2026-08-14T23:00Z", 1, 2),
        _match(2, "2026-08-15T23:00Z", 3, 4, status="STATUS_POSTPONED"),
    ]
    assignment, warnings = assign_jornadas(matches)
    assert 1 in assignment
    assert 2 not in assignment


def test_partidos_programados_se_numeran_de_una_vez():
    """La jornada que sigue debe quedar numerada aunque todavía no se haya
    jugado — para poder abrirla con anticipación (reglas_equipos.md §5)."""
    matches = [
        _match(1, "2026-08-14T23:00Z", 1, 2),
        _match(2, "2026-08-15T23:00Z", 3, 4),
        _match(3, "2026-08-25T23:00Z", 1, 3, status="STATUS_SCHEDULED"),
        _match(4, "2026-08-26T23:00Z", 2, 4, status="STATUS_SCHEDULED"),
    ]
    assignment, warnings = assign_jornadas(matches, gap_hours=96, max_per_jornada=2)
    assert assignment[1] == assignment[2] == 1
    assert assignment[3] == assignment[4] == 2


def test_overrides_tienen_prioridad_sobre_el_heuristico():
    matches = [
        _match(1, "2026-08-14T23:00Z", 1, 2),
        _match(2, "2026-08-15T23:00Z", 3, 4),
    ]
    assignment, warnings = assign_jornadas(matches, overrides={2: 99})
    assert assignment[1] == 1
    assert assignment[2] == 99


def test_aplazado_reprogramado_antes_de_la_siguiente_jornada_necesita_override():
    """Caso real (ver reglas_puntaje.md §7.4): un partido de la jornada 3 se
    aplaza y se reprograma para jugarse pocos días antes de que arranque la
    jornada 4, sin chocar todavía con ningún equipo de esa jornada. El
    heurístico lo confunde con el arranque de la jornada 4 y fusiona todo en
    una sola tanda — el override es indispensable para separarlo."""
    matches = [
        _match(301, "2026-08-04T23:00Z", 1, 2),
        _match(302, "2026-08-05T23:00Z", 3, 4),
        _match(303, "2026-08-09T20:00Z", 5, 6),  # aplazado de jornada 3, jugado tarde
        _match(401, "2026-08-11T23:00Z", 1, 3),
        _match(402, "2026-08-12T23:00Z", 2, 4),
    ]
    sin_override, _ = assign_jornadas(matches, gap_hours=96, max_per_jornada=10)
    assert sin_override[303] == sin_override[401]  # se fusionan mal, sin el override

    con_override, _ = assign_jornadas(matches, overrides={303: 3}, gap_hours=96, max_per_jornada=10)
    assert con_override[303] == 3
    assert con_override[301] == con_override[302] == 1
    assert con_override[401] == con_override[402]
    assert con_override[401] != con_override[303]


def test_tanda_de_tamano_atipico_genera_aviso():
    # Una sola jornada con 1 partido cuando max_per_jornada=10 -> aviso
    matches = [_match(1, "2026-08-14T23:00Z", 1, 2)]
    _, warnings_first = assign_jornadas(matches, max_per_jornada=10)
    # El aviso se emite al CERRAR la tanda (cuando arranca la siguiente),
    # así que agregamos una segunda jornada para forzar el cierre de la primera.
    matches.append(_match(2, "2026-08-25T23:00Z", 3, 4))
    _, warnings = assign_jornadas(matches, max_per_jornada=10)
    assert len(warnings) == 1
    assert "Jornada 1" in warnings[0]
