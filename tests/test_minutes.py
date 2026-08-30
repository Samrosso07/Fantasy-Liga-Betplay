import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga.transform import derive_minutes, parse_clock


def _player(pid, starter=False, subbed_out=False, subbed_out_for=None,
            plays=None, appearances=1):
    return {
        "athlete": {"id": str(pid)},
        "starter": starter,
        "subbedOut": subbed_out,
        "subbedOutFor": subbed_out_for,
        "plays": plays or [],
        "stats": [{"name": "appearances", "value": appearances}],
    }


def _clock(v):
    return {"displayValue": v}


def test_parse_clock():
    assert parse_clock("82'") == 82
    assert parse_clock("45+2'") == 47
    assert parse_clock("90+5'") == 95
    assert parse_clock("0'") == 0
    assert parse_clock(None) is None
    assert parse_clock("") is None


def test_titular_juega_los_90():
    roster = [_player(1, starter=True)]
    result = derive_minutes(roster)
    assert result[1] == {"minutes": 90, "estimated": False}


def test_titular_sale_de_cambio_al_82():
    saliente = _player(
        2, starter=True, subbed_out=True,
        subbed_out_for={"athlete": {"id": "9"}},
        plays=[{"substitution": True, "clock": _clock("82'")}],
    )
    entrante = _player(9, starter=False, appearances=1)
    roster = [saliente, entrante]
    result = derive_minutes(roster)
    assert result[2] == {"minutes": 82, "estimated": False}
    assert result[9] == {"minutes": 8, "estimated": False}  # 90 - 82


def test_suplente_no_utilizado_no_suma_minutos():
    roster = [
        _player(1, starter=True),
        _player(5, starter=False, appearances=0),
    ]
    result = derive_minutes(roster)
    assert result[5] == {"minutes": 0, "estimated": False}


def test_expulsion_corta_los_minutos_aunque_no_lo_hayan_cambiado():
    roster = [
        _player(
            3, starter=True,
            plays=[{"redCard": True, "clock": _clock("70'")}],
        ),
    ]
    result = derive_minutes(roster)
    assert result[3]["minutes"] == 70


def test_red_de_seguridad_appearances_sin_datos_de_entrada():
    """Si no se pudo emparejar la entrada de un suplente (p. ej. el jugador
    que salió no trae subbedOutFor) pero ESPN sí marca appearances=1, se
    acredita 1 minuto en vez de dejarlo en 0 silenciosamente."""
    roster = [
        _player(1, starter=True, subbed_out=True,
                plays=[{"substitution": True, "clock": _clock("60'")}]),
        _player(7, starter=False, appearances=1),  # sin subbedOutFor que lo referencie
    ]
    result = derive_minutes(roster)
    assert result[7] == {"minutes": 1, "estimated": True}


def test_tiempo_de_adicion_en_el_cambio():
    saliente = _player(
        4, starter=True, subbed_out=True,
        subbed_out_for={"athlete": {"id": "11"}},
        plays=[{"substitution": True, "clock": _clock("45+2'")}],
    )
    entrante = _player(11, starter=False, appearances=1)
    roster = [saliente, entrante]
    result = derive_minutes(roster)
    assert result[4]["minutes"] == 47
    assert result[11]["minutes"] == 90 - 47
