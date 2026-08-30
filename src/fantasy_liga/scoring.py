"""
Aplica la tabla de puntos de reglas_puntaje.md (sección 4) a una fila de
estadísticas de un jugador en un partido.
"""
from . import config


def score_player_match(position_group, minutes, stats):
    """
    position_group: "POR" | "DEF" | "MED" | "DEL" | config.UNKNOWN_POSITION_GROUP
    minutes: minutos jugados (derivados en transform.derive_minutes)
    stats: dict con al menos totalGoals, goalAssists, yellowCards, redCards,
           ownGoals, saves, goalsConceded (las claves crudas de ESPN).

    Devuelve (puntos_totales: int, desglose: dict) para trazabilidad —
    el desglose es lo que se guarda en player_match_points.breakdown.
    """
    cfg = config.POSITION_POINTS.get(position_group)
    breakdown = {}

    if cfg is None or minutes <= 0:
        # Posición no reconocida o el jugador no jugó: sin puntos, pero
        # nunca se pierde silenciosamente — el llamador decide si loguear.
        return 0, breakdown

    points = 0

    def add(label, value):
        nonlocal points
        if value:
            breakdown[label] = value
            points += value

    if minutes >= 60:
        add("minutos_60+", cfg["appearance_60"])
    else:
        add("minutos_1-59", cfg["appearance_1_59"])

    goals = int(stats.get("totalGoals", 0) or 0)
    add("goles", goals * cfg["goal"])

    assists = int(stats.get("goalAssists", 0) or 0)
    add("asistencias", assists * cfg["assist"])

    yellow = int(stats.get("yellowCards", 0) or 0)
    add("tarjetas_amarillas", yellow * cfg["yellow"])

    red = int(stats.get("redCards", 0) or 0)
    add("tarjetas_rojas", red * cfg["red"])

    own_goals = int(stats.get("ownGoals", 0) or 0)
    add("autogoles", own_goals * cfg["own_goal"])

    conceded = int(stats.get("goalsConceded", 0) or 0)

    if position_group in ("POR", "DEF", "MED"):
        if minutes >= 60 and conceded == 0:
            add("porteria_en_cero", cfg["clean_sheet"])

    if position_group in ("POR", "DEF"):
        deduction_units = conceded // 2
        if deduction_units:
            # cfg no trae un valor "por cada 2 recibidos" explícito: son
            # siempre -1 por unidad, ver reglas_puntaje.md sección 4.2.
            add("goles_recibidos", -deduction_units)

    if position_group == "POR":
        saves = int(stats.get("saves", 0) or 0)
        save_units = saves // 3
        if save_units:
            add("atajadas", save_units)

    return points, breakdown
