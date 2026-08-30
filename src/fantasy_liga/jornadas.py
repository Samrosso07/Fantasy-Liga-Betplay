"""
Asignación de jornada (fecha) a cada partido.

Hallazgo de la Fase 2: ni la API de ESPN (`calendarType: "day"`, sin campo
`week`/`round`) ni la API pública de DIMAYOR exponen un número de jornada
limpio para esta liga. Este módulo lo deriva agrupando partidos por fecha,
con un archivo de overrides manual para los casos que el heurístico no
pueda resolver bien (típicamente partidos aplazados que se juegan entre
semana, fuera de su tanda original).

Se numeran tanto los partidos ya jugados (`STATUS_FULL_TIME`) como los
todavía programados (`STATUS_SCHEDULED`) — así la jornada que sigue queda
numerada *antes* de jugarse, y se puede abrir para que la gente arme su
alineación con anticipación (ver reglas_equipos.md §5). Los aplazados
(`STATUS_POSTPONED`) se excluyen del heurístico automático porque su fecha
dejó de ser confiable; solo entran vía el archivo de overrides.

Algoritmo (heurístico, documentado explícitamente como tal):
  - Se ordenan los partidos jugados o programados por fecha.
  - Se van agrupando en "tandas": un partido abre una tanda nueva si (a) han
    pasado más de `gap_hours` desde que arrancó la tanda actual, (b) alguno
    de sus dos equipos ya jugó en la tanda actual (un equipo no juega dos
    veces la misma jornada), o (c) la tanda ya alcanzó `max_per_jornada`
    partidos (20 equipos / 2 = 10 partidos por jornada como máximo).
  - Cada tanda resultante es una jornada, numerada en orden cronológico.

Esto es una aproximación razonable pero no infalible frente a calendarios
muy irregulares. El archivo de overrides siempre gana sobre el heurístico.
"""
import csv
import os
from datetime import datetime

from . import config

GAP_HOURS_DEFAULT = 96  # una jornada típica de Liga BetPlay cabe en ~4 días
MAX_PARTIDOS_POR_JORNADA = 10  # 20 equipos / 2


def _parse_date(date_str):
    # Formato ESPN: "2026-08-27T01:30Z"
    return datetime.strptime(date_str.replace("Z", "+0000"), "%Y-%m-%dT%H:%M%z")


def assign_jornadas(matches, overrides=None, gap_hours=GAP_HOURS_DEFAULT,
                     max_per_jornada=MAX_PARTIDOS_POR_JORNADA):
    """
    matches: lista de dicts con al menos match_id, date_utc, status,
             home_team_id, away_team_id.
    overrides: {match_id: jornada} — tiene prioridad absoluta sobre el
               heurístico.

    Devuelve (asignacion: {match_id: jornada}, avisos: [str]).
    Los avisos señalan tandas de tamaño inusual (posible calendario
    irregular) para revisión manual.
    """
    overrides = overrides or {}
    season_floor = config.CLAUSURA_2026_START
    ELIGIBLE_STATUSES = {"STATUS_FULL_TIME", "STATUS_SCHEDULED"}
    candidatos = [
        m for m in matches
        if m.get("status") in ELIGIBLE_STATUSES and m["date_utc"][:10] >= season_floor
    ]
    candidatos.sort(key=lambda m: m["date_utc"])

    assignment = {}
    warnings = []

    jornada = 0
    cluster_start = None
    cluster_teams = set()
    cluster_count = 0

    for m in candidatos:
        match_id = m["match_id"]
        if match_id in overrides:
            assignment[match_id] = overrides[match_id]
            continue

        d = _parse_date(m["date_utc"])
        home, away = m["home_team_id"], m["away_team_id"]

        starts_new = (
            cluster_start is None
            or (d - cluster_start).total_seconds() / 3600 > gap_hours
            or home in cluster_teams
            or away in cluster_teams
            or cluster_count >= max_per_jornada
        )

        if starts_new:
            if cluster_start is not None and cluster_count not in (
                    max_per_jornada, max_per_jornada - 1):
                # Tanda anterior con un número de partidos poco típico
                # (aplazamientos, fase de grupos con menos equipos, etc.)
                warnings.append(
                    f"Jornada {jornada}: {cluster_count} partidos "
                    f"(se esperaban ~{max_per_jornada}). Revisar overrides."
                )
            jornada += 1
            cluster_start = d
            cluster_teams = set()
            cluster_count = 0

        cluster_teams.add(home)
        cluster_teams.add(away)
        cluster_count += 1
        assignment[match_id] = jornada

    return assignment, warnings


def load_overrides(path):
    """Lee un CSV de columnas match_id,jornada. Si el archivo no existe,
    devuelve un diccionario vacío (no es un error: overrides es opcional)."""
    if not path or not os.path.exists(path):
        return {}
    overrides = {}
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            overrides[int(row["match_id"])] = int(row["jornada"])
    return overrides
