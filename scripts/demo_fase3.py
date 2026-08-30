#!/usr/bin/env python
"""
Prueba de extremo a extremo de la Fase 3 contra la base de datos real
(data/fantasy.db, ya poblada por la Fase 2): genera precios reales, arma
dos plantillas válidas con jugadores reales del Clausura 2026, crea una
liga privada, alinea equipos para una jornada ya jugada, cierra la jornada
y muestra la tabla de posiciones resultante — con puntajes reales, no
inventados.

No modifica los datos de partidos/puntajes de la Fase 2, solo agrega las
tablas nuevas de la Fase 3 (usuarios, equipos, ligas) sobre la misma base.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga import db, leagues, lineups, pricing, teams
from fantasy_liga.jornada_admin import lock_jornada, open_jornada
from fantasy_liga.teams import SQUAD_COMPOSITION


def pick_cheap_valid_squad(conn, exclude_player_ids=(), budget=teams.BUDGET):
    """Arma la plantilla de 15 más barata posible que cumple composición y
    el máximo de 3 por equipo real — siempre cabe en el presupuesto porque
    parte del piso de precio de cada posición (reglas_equipos.md §2)."""
    picked, by_real_team, spent = [], {}, 0
    for pos, needed in SQUAD_COMPOSITION.items():
        cur = conn.execute(
            """SELECT p.player_id, p.team_id AS real_team_id, pp.price
               FROM players p JOIN player_prices pp ON pp.player_id = p.player_id
               WHERE p.position_group = ? ORDER BY pp.price ASC""",
            (pos,),
        )
        count = 0
        for row in cur.fetchall():
            if row["player_id"] in exclude_player_ids or row["player_id"] in picked:
                continue
            if by_real_team.get(row["real_team_id"], 0) >= 3:
                continue
            picked.append(row["player_id"])
            by_real_team[row["real_team_id"]] = by_real_team.get(row["real_team_id"], 0) + 1
            spent += row["price"]
            count += 1
            if count == needed:
                break
    return picked, spent


def upgrade_squad(conn, picked, spent, exclude_player_ids=(), budget=teams.BUDGET):
    """A partir de una plantilla barata válida, gasta el presupuesto que
    sobra cambiando, de a un jugador por vez, al reemplazo de la misma
    posición con más puntos reales que quepa en lo que resta — sigue
    siendo una plantilla legal en todo momento porque cada cambio se
    valida antes de aplicarse. Solo para esta demo, no es parte de las
    reglas del juego (eso lo hace transfers.make_transfer de verdad)."""
    picked = list(picked)
    info = {}
    cur = conn.execute(
        """SELECT p.player_id, p.team_id AS real_team_id, p.position_group,
                  pp.price, pp.points_used
           FROM players p JOIN player_prices pp ON pp.player_id = p.player_id"""
    )
    for row in cur.fetchall():
        info[row["player_id"]] = dict(row)

    max_iterations = sum(SQUAD_COMPOSITION.values())  # como mucho, un upgrade por jugador
    for _ in range(max_iterations):
        by_real_team = {}
        for pid in picked:
            rt = info[pid]["real_team_id"]
            by_real_team[rt] = by_real_team.get(rt, 0) + 1

        best_swap, best_gain = None, 0
        for out_pid in picked:
            out_info = info[out_pid]
            headroom = budget - spent + out_info["price"]
            team_count_without_out = by_real_team[out_info["real_team_id"]] - 1
            for pid, cand in info.items():
                if pid in picked or pid in exclude_player_ids:
                    continue
                if cand["position_group"] != out_info["position_group"]:
                    continue
                if cand["price"] > headroom:
                    continue
                if cand["real_team_id"] == out_info["real_team_id"]:
                    same_team_count = team_count_without_out + 1
                else:
                    same_team_count = by_real_team.get(cand["real_team_id"], 0) + 1
                if same_team_count > 3:
                    continue
                gain = cand["points_used"] - out_info["points_used"]
                if gain > best_gain:
                    best_gain = gain
                    best_swap = (out_pid, pid, cand["price"] - out_info["price"])

        if best_swap is None:
            break
        out_pid, in_pid, delta = best_swap
        picked[picked.index(out_pid)] = in_pid
        spent += delta

    return picked, spent


def pick_starting_xi(conn, team_id):
    """1 POR + 4 DEF + 4 MED + 2 DEL de la plantilla, empezando por el de
    mayor precio de cada posición (proxy simple de calidad, ya que el
    precio sale de los puntos reales) — de nuevo, solo para la demo."""
    squad = sorted(db.get_team_squad(conn, team_id), key=lambda p: -p["price_paid"])
    by_pos = {"POR": [], "DEF": [], "MED": [], "DEL": []}
    for p in squad:
        by_pos[p["position_group"]].append(p["player_id"])
    return by_pos["POR"][:1] + by_pos["DEF"][:4] + by_pos["MED"][:4] + by_pos["DEL"][:2]


def main():
    conn = db.get_conn("data/fantasy.db")
    db.init_schema(conn)

    print("0. Limpiando datos de una corrida anterior de esta demo (si los hay)...")
    for table in ("league_members", "leagues", "transfers_log", "team_points",
                  "fantasy_team_lineup", "fantasy_team_squad", "fantasy_teams",
                  "jornada_status", "users"):
        conn.execute(f"DELETE FROM {table}")
    conn.commit()

    print("1. Generando precios reales a partir de los puntos acumulados...")
    n = pricing.generate_prices(conn)
    print(f"   {n} jugadores con precio.")

    print("2. Armando dos plantillas reales (auto-draft simple, solo para esta demo)...")
    base_a, base_cost_a = pick_cheap_valid_squad(conn)
    squad_a, cost_a = upgrade_squad(conn, base_a, base_cost_a)
    squad_b, cost_b = pick_cheap_valid_squad(conn, exclude_player_ids=set(squad_a))
    print(f"   Plantilla A: {len(squad_a)} jugadores, costo {cost_a}/{teams.BUDGET}")
    print(f"   Plantilla B: {len(squad_b)} jugadores, costo {cost_b}/{teams.BUDGET}")

    print("3. Creando usuarios y equipos...")
    user_a = teams.create_user(conn, "Demo Usuario A", "demo.a@fantasyliga.local")
    user_b = teams.create_user(conn, "Demo Usuario B", "demo.b@fantasyliga.local")

    team_a, _ = teams.create_fantasy_team(conn, user_a, "Los de la A", squad_a)
    team_b, _ = teams.create_fantasy_team(conn, user_b, "Los de la B", squad_b)
    print(f"   Equipo A id={team_a} | Equipo B id={team_b}")

    print("4. Creando liga privada y uniendo al equipo B...")
    league_id, code = leagues.create_league(conn, "Liga de la Demo", team_a)
    leagues.join_league(conn, code, team_b)
    print(f"   Liga id={league_id} | código de invitación: {code}")

    jornada = 1
    print(f"5. Alineando ambos equipos para la jornada {jornada} (ya jugada en la realidad)...")
    open_jornada(conn, jornada, force=True)
    for team_id, label in ((team_a, "A"), (team_b, "B")):
        once = pick_starting_xi(conn, team_id)
        picks = [
            {"player_id": pid, "is_captain": pid == once[0], "is_vice_captain": pid == once[1]}
            for pid in once
        ]
        lineups.set_lineup(conn, team_id, jornada, picks)
        print(f"   Equipo {label}: 11 titulares, capitán={once[0]}")

    print(f"6. Cerrando la jornada {jornada} y calculando puntajes reales...")
    resultados, avisos = lock_jornada(conn, jornada)
    for r in resultados:
        print(f"   Equipo {r['team_id']}: {r['puntos_totales']} puntos "
              f"(titulares {r['puntos_titulares']} + capitán {r['bono_capitan']} "
              f"- transferencias {r['costo_transferencias']})")
    for a in avisos:
        print("   Aviso:", a)

    print("7. Tabla de posiciones de la liga:")
    tabla = leagues.standings(conn, league_id)
    for row in tabla:
        print(f"   {row['posicion']}. {row['equipo']} ({row['usuario']}) "
              f"— {row['puntos_totales']} puntos")

    conn.close()


if __name__ == "__main__":
    main()
