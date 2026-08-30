"""
Genera el precio de cada jugador a partir de sus puntos de fantasy
acumulados en la temporada. Ver reglas_equipos.md, sección 2, para la
fórmula y su calibración contra datos reales.
"""
FLOOR = {"POR": 40, "DEF": 40, "MED": 45, "DEL": 50}
CEILING = {"POR": 90, "DEF": 110, "MED": 130, "DEL": 140}
# Un poco por encima del máximo de puntos observado hoy en cada posición —
# ver reglas_equipos.md §2.1 para el porqué.
REFERENCE = {"POR": 34, "DEF": 54, "MED": 48, "DEL": 27}


def price_for(position_group, points_season):
    """Precio de un jugador dado su grupo de posición y puntos acumulados
    en la temporada. Redondeado al múltiplo de 5 más cercano."""
    if position_group not in FLOOR:
        return None
    points = max(0, points_season)
    fraction = min(1.0, points / REFERENCE[position_group])
    raw = FLOOR[position_group] + fraction * (CEILING[position_group] - FLOOR[position_group])
    return round(raw / 5) * 5


def generate_prices(conn):
    """Recalcula y guarda el precio de todos los jugadores con posición
    conocida, a partir de la suma de puntos de las jornadas ya cerradas en
    la base. Devuelve cuántos jugadores se ajustaron."""
    cur = conn.execute(
        """SELECT p.player_id, p.position_group,
                  COALESCE(SUM(pt.points), 0) AS points_season
           FROM players p
           LEFT JOIN player_match_points pt
               ON pt.player_id = p.player_id AND pt.jornada IS NOT NULL
           WHERE p.position_group != 'DESCONOCIDA'
           GROUP BY p.player_id"""
    )
    rows = []
    for row in cur.fetchall():
        price = price_for(row["position_group"], row["points_season"])
        rows.append({
            "player_id": row["player_id"],
            "price": price,
            "points_used": row["points_season"],
        })

    from . import db
    db.upsert_player_prices(conn, rows)
    return len(rows)
