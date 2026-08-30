"""
Orquesta el flujo completo: equipos/plantillas -> partidos -> stats por
jugador -> puntajes -> jornada. Esta es la única función que scripts/
update_data.py necesita llamar.
"""
import json
import os

from . import config, db, jornadas, scoring, transform


def _default_logo(logos):
    """El escudo estándar (no la variante 'dark') de la lista `logos` de un
    equipo de ESPN, o None si no trae ninguno."""
    for logo in logos or []:
        if "default" in (logo.get("rel") or []):
            return logo.get("href")
    return (logos or [{}])[0].get("href")


def refresh_teams_and_players(client, conn):
    """Trae los 20 equipos y sus plantillas completas. Barato (21 requests)
    y se puede correr en cada actualización sin preocuparse por el límite."""
    teams = client.get_teams()
    team_rows = [
        {
            "team_id": int(t["team"]["id"]),
            "name": t["team"]["displayName"],
            "slug": t["team"].get("slug"),
            "logo_url": _default_logo(t["team"].get("logos")),
        }
        for t in teams
    ]
    db.upsert_teams(conn, team_rows)
    db.set_team_colors(conn, config.TEAM_COLORS, config.DEFAULT_TEAM_COLORS)

    all_players = []
    for t in team_rows:
        roster_json = client.get_roster(t["team_id"])
        all_players.extend(transform.parse_roster(t["team_id"], roster_json))
    db.upsert_players(conn, all_players)

    unknown = sorted(
        {p["position_raw"] or "(sin posicion)" for p in all_players
         if p["position_group"] == config.UNKNOWN_POSITION_GROUP}
    )
    return team_rows, all_players, unknown


def _save_raw(cache_dir, match_id, payload):
    if not cache_dir:
        return
    os.makedirs(cache_dir, exist_ok=True)
    with open(os.path.join(cache_dir, f"{match_id}.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)


def ingest_date_range(client, conn, date_from, date_to, force=False, cache_dir=None):
    """Descarga los partidos finalizados en [date_from, date_to] (YYYYMMDD),
    calcula stats + puntos, y reasigna jornadas sobre toda la base.

    Sin `force`, un partido ya presente en la tabla `matches` no se vuelve a
    descargar — así una corrida diaria no repite trabajo ya hecho.
    """
    scoreboard = client.get_scoreboard(date_from, date_to)
    events = scoreboard.get("events", [])

    processed, skipped_not_final, skipped_cached = 0, 0, 0

    for event in events:
        match_id = int(event["id"])
        status = event["status"]["type"]["name"]

        if status != "STATUS_FULL_TIME":
            # Se guarda igual una fila mínima (sin stats) para que el
            # partido aparezca en el calendario — p. ej. un aplazado sigue
            # siendo visible como pendiente en vez de desaparecer.
            db.upsert_match(conn, transform.parse_scoreboard_event(event))
            skipped_not_final += 1
            continue
        if not force and db.match_already_processed(conn, match_id):
            skipped_cached += 1
            continue

        summary = client.get_summary(match_id)
        _save_raw(cache_dir, match_id, summary)

        match_row, player_rows = transform.parse_match(summary)
        db.upsert_match(conn, match_row)

        players_master = db.get_players_map(conn)
        stat_rows, point_rows = [], []
        for row in player_rows:
            master = players_master.get(row["player_id"])
            position_group = (
                master["position_group"] if master
                else config.map_position(row["position_raw"])
            )
            row["position_group"] = position_group
            stat_rows.append(row)

            pts, breakdown = scoring.score_player_match(position_group, row["minutes"], row)
            point_rows.append({
                "player_id": row["player_id"],
                "match_id": match_id,
                "jornada": None,  # se completa abajo, tras reasignar jornadas
                "points": pts,
                "breakdown": json.dumps(breakdown, ensure_ascii=False),
            })

        db.upsert_player_match_stats(conn, stat_rows)
        db.upsert_player_match_points(conn, point_rows)
        processed += 1

    jornada_warnings = _recompute_jornadas(conn)

    return {
        "processed": processed,
        "skipped_not_final": skipped_not_final,
        "skipped_cached": skipped_cached,
        "jornada_warnings": jornada_warnings,
    }


def _recompute_jornadas(conn, overrides_path="data/jornada_overrides.csv"):
    all_matches = db.get_all_matches(conn)
    overrides = jornadas.load_overrides(overrides_path)
    assignment, warnings = jornadas.assign_jornadas(all_matches, overrides)
    for match_id, jornada in assignment.items():
        db.update_match_jornada(conn, match_id, jornada)
        db.update_points_jornada(conn, match_id, jornada)
    conn.commit()
    return warnings
