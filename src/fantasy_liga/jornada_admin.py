"""
Apertura y cierre de jornadas (reglas_equipos.md §5). Esto es lo que el
operador del juego corre a mano entre jornadas para el MVP — no hay
deadline automático atado a la hora del primer partido (ver §8).
"""
from . import db, lineups
from .teams import ValidationError


def open_jornada(conn, jornada, force=False):
    status = db.get_jornada_status(conn, jornada)
    if status == "cerrada" and not force:
        raise ValidationError(
            f"La jornada {jornada} ya está cerrada; usar force=True para reabrirla "
            "a propósito (esto permite editar historia, úsese con cuidado)."
        )
    db.set_jornada_status(conn, jornada, "abierta")


def lock_jornada(conn, jornada, open_next=True):
    """Congela la alineación de todos los equipos para `jornada`, calcula
    y guarda el puntaje de cada uno (lineups.compute_team_points), y abre
    la jornada siguiente. Devuelve (resultados, avisos) — un equipo que
    nunca marcó ninguna alineación (ni para esta jornada ni antes, así que
    no hay nada que heredar) queda con 0 puntos y genera un aviso en vez de
    reventar el cierre de todos los demás."""
    status = db.get_jornada_status(conn, jornada)
    if status != "abierta":
        raise ValidationError(
            f"La jornada {jornada} no está abierta (estado: {status or 'no existe'})."
        )

    resultados = []
    avisos = []
    for team_id in db.get_all_team_ids(conn):
        try:
            resultado = lineups.compute_team_points(conn, team_id, jornada)
        except ValidationError as e:
            avisos.append(f"Equipo {team_id}: {e}")
            db.upsert_team_points(conn, team_id, jornada, 0, 0)
            continue
        db.upsert_team_points(
            conn, team_id, jornada,
            resultado["puntos_totales"], resultado["costo_transferencias"],
        )
        resultados.append(resultado)

    db.set_jornada_status(conn, jornada, "cerrada")
    if open_next:
        db.set_jornada_status(conn, jornada + 1, "abierta")

    return resultados, avisos
