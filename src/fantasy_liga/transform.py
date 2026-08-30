"""
Convierte las respuestas crudas de ESPN en filas planas listas para guardar:
plantillas (players), partidos (matches) y estadísticas por jugador/partido
(player_match_stats) — incluyendo la derivación de minutos jugados descrita
en reglas_puntaje.md, sección 3.
"""
import re

from . import config

STAT_FIELDS = [
    "totalGoals", "goalAssists", "yellowCards", "redCards",
    "ownGoals", "saves", "goalsConceded",
]

_CLOCK_RE = re.compile(r"^(\d+)(?:\+(\d+))?$")


def parse_clock(clock_str):
    """'82' -> 82 ; '45+2' -> 47 ; '90+5' -> 95 ; None/inválido -> None."""
    if not clock_str:
        return None
    s = clock_str.strip().rstrip("'")
    m = _CLOCK_RE.match(s)
    if not m:
        return None
    base = int(m.group(1))
    extra = int(m.group(2)) if m.group(2) else 0
    return base + extra


def _stat(player, name, default=0):
    for s in player.get("stats", []) or []:
        if s.get("name") == name:
            return s.get("value", default)
    return default


def _safe_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def derive_minutes(team_roster, match_length=90):
    """Deriva minutos jugados para cada jugador de un equipo en un partido.

    Algoritmo (ver reglas_puntaje.md sección 3):
    1. Titulares arrancan en el minuto 0.
    2. El minuto de entrada de un suplente se toma del evento de sustitución
       del jugador que salió (`subbedOutFor` + su propio `plays[].clock`) —
       no depende de que el suplente traiga su propio registro de entrada.
    3. El fin es el minuto de salida (si fue sustituido), el minuto de una
       expulsión (si la hubo, aunque no haya sido sustituido), o el final
       del partido.
    4. Red de seguridad: si el jugador tiene `appearances == 1` en las stats
       de ESPN pero el cálculo anterior da 0 minutos (p. ej. porque no se
       pudo emparejar su entrada), se le acredita 1 minuto y se marca
       `estimated=True` para que quede visible en los datos.

    Devuelve: {player_id: {"minutes": int, "estimated": bool}}
    """
    starts = {}
    for p in team_roster:
        if p.get("starter"):
            starts[int(p["athlete"]["id"])] = 0

    # Propagar el minuto de entrada de cada suplente desde el jugador que salió.
    for p in team_roster:
        if not p.get("subbedOut") or not p.get("subbedOutFor"):
            continue
        out_minute = None
        for play in p.get("plays", []) or []:
            if play.get("substitution"):
                out_minute = parse_clock((play.get("clock") or {}).get("displayValue"))
        incoming = (p.get("subbedOutFor") or {}).get("athlete") or {}
        incoming_id = incoming.get("id")
        if incoming_id is not None and out_minute is not None:
            starts.setdefault(int(incoming_id), out_minute)

    results = {}
    for p in team_roster:
        pid = int(p["athlete"]["id"])
        appearances = bool(_stat(p, "appearances", 0))

        if pid not in starts:
            # Nunca se identificó su entrada: o no jugó, o el emparejamiento
            # falló. La red de seguridad decide cuál de los dos casos es.
            results[pid] = {"minutes": 1, "estimated": True} if appearances \
                else {"minutes": 0, "estimated": False}
            continue

        start = starts[pid]
        end = match_length
        for play in p.get("plays", []) or []:
            clock = parse_clock((play.get("clock") or {}).get("displayValue"))
            if clock is None:
                continue
            if play.get("substitution") and p.get("subbedOut"):
                end = clock
            if play.get("redCard") and clock < end:
                end = clock

        minutes = max(0, end - start)
        if minutes == 0 and appearances:
            results[pid] = {"minutes": 1, "estimated": True}
        else:
            results[pid] = {"minutes": minutes, "estimated": False}

    return results


def parse_roster(team_id, roster_json):
    """Plantilla de un equipo -> filas para la tabla `players`."""
    rows = []
    for a in roster_json.get("athletes", []) or []:
        position_raw = (a.get("position") or {}).get("abbreviation")
        flag = a.get("flag") or {}
        rows.append({
            "player_id": int(a["id"]),
            "name": a.get("displayName") or a.get("fullName"),
            "team_id": team_id,
            "position_raw": position_raw,
            "position_group": config.map_position(position_raw),
            "jersey": a.get("jersey"),
            "nationality": flag.get("alt") or a.get("citizenship"),
            "flag_url": flag.get("href"),
        })
    return rows


def parse_scoreboard_event(event):
    """Fila mínima de `matches` a partir de un evento del scoreboard (sin
    necesidad de pedir el resumen completo). Se usa para partidos que
    todavía no se jugaron o fueron aplazados: así el calendario completo
    queda visible en la base de datos aunque no haya estadísticas ni
    puntaje que calcular todavía."""
    comp = event["competitions"][0]
    competitors = {c["homeAway"]: c for c in comp["competitors"]}
    return {
        "match_id": int(event["id"]),
        "date_utc": comp["date"],
        "status": comp["status"]["type"]["name"],
        "home_team_id": int(competitors["home"]["team"]["id"]),
        "away_team_id": int(competitors["away"]["team"]["id"]),
        "home_score": _safe_int(competitors["home"].get("score")),
        "away_score": _safe_int(competitors["away"].get("score")),
    }


def parse_match(summary_json, match_length=90):
    """Resumen de un partido -> (fila de `matches`, filas de
    `player_match_stats`, incluyendo minutos ya derivados)."""
    header = summary_json["header"]
    comp = header["competitions"][0]
    match_id = int(header["id"])
    date_utc = comp["date"]
    status = comp["status"]["type"]["name"]

    competitors = {c["homeAway"]: c for c in comp["competitors"]}
    home_team_id = int(competitors["home"]["team"]["id"])
    away_team_id = int(competitors["away"]["team"]["id"])
    home_score = _safe_int(competitors["home"].get("score"))
    away_score = _safe_int(competitors["away"].get("score"))

    player_rows = []
    for team_roster in summary_json.get("rosters", []) or []:
        team_id = int(team_roster["team"]["id"])
        roster = team_roster.get("roster", []) or []
        minutes_map = derive_minutes(roster, match_length=match_length)

        for p in roster:
            pid = int(p["athlete"]["id"])
            mm = minutes_map.get(pid, {"minutes": 0, "estimated": False})
            position_raw = (p.get("position") or {}).get("abbreviation")
            row = {
                "player_id": pid,
                "player_name": p["athlete"].get("displayName"),
                "match_id": match_id,
                "team_id": team_id,
                "position_raw": position_raw,
                "started": bool(p.get("starter")),
                "minutes": mm["minutes"],
                "minutes_estimated": mm["estimated"],
            }
            for field in STAT_FIELDS:
                row[field] = _safe_int(_stat(p, field, 0)) or 0
            player_rows.append(row)

    match_row = {
        "match_id": match_id,
        "date_utc": date_utc,
        "status": status,
        "home_team_id": home_team_id,
        "away_team_id": away_team_id,
        "home_score": home_score,
        "away_score": away_score,
    }
    return match_row, player_rows
