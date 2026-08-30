"""
Ligas privadas entre amigos (reglas_equipos.md §6) y tabla de posiciones
(§7).
"""
import secrets

from . import db
from .teams import ValidationError

# Sin caracteres ambiguos: 0/O, 1/I/L — ver reglas_equipos.md §6.
INVITE_CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
INVITE_CODE_LENGTH = 6


def _generate_invite_code(conn):
    for _ in range(20):
        code = "".join(secrets.choice(INVITE_CODE_ALPHABET) for _ in range(INVITE_CODE_LENGTH))
        if not db.invite_code_exists(conn, code):
            return code
    raise RuntimeError("No se pudo generar un código de invitación único tras 20 intentos.")


def create_league(conn, name, creator_team_id):
    if db.get_team(conn, creator_team_id) is None:
        raise ValidationError(f"El equipo {creator_team_id} no existe.")
    code = _generate_invite_code(conn)
    league_id = db.create_league(conn, name, code, creator_team_id)
    return league_id, code


def join_league(conn, invite_code, team_id):
    league = db.get_league_by_code(conn, invite_code)
    if league is None:
        raise ValidationError(f"No existe ninguna liga con el código {invite_code}.")
    if db.get_team(conn, team_id) is None:
        raise ValidationError(f"El equipo {team_id} no existe.")
    db.add_league_member(conn, league["league_id"], team_id)
    return league["league_id"]


def standings(conn, league_id, upto_jornada=None):
    """Tabla de posiciones de la liga (reglas_equipos.md §7): puntos
    totales de las jornadas cerradas hasta `upto_jornada` (o todas si se
    omite), desempatada por puntos de la última jornada jugada."""
    return db.get_league_standings(conn, league_id, upto_jornada)
