#!/usr/bin/env python
"""
Interfaz web de la Fase 4 — servidor local que envuelve la lógica de
negocio de la Fase 3 (src/fantasy_liga) con rutas HTML + una API JSON
mínima para las partes interactivas (armar equipo, alineación,
transferencias, ligas).

No hay contraseñas: entrar es dar un correo y un nombre (si es la primera
vez). Es una decisión deliberada de alcance para un MVP entre amigos — ver
README.md — no para algo expuesto públicamente sin revisar seguridad.

Correr con: python web/app.py [--db data/fantasy.db] [--port 5000]
"""
import argparse
import datetime as dt
import functools
import os
import sys

from flask import Flask, g, jsonify, redirect, render_template, request, session, url_for

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga import config, db, leagues, lineups, pipeline, pricing, teams
from fantasy_liga.espn_client import EspnClient
from fantasy_liga.jornada_admin import lock_jornada, open_jornada
from fantasy_liga.teams import ValidationError

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get(
    "FANTASY_SECRET_KEY",
    "clave-de-desarrollo-cambiar-antes-de-exponer-esto-fuera-de-localhost",
)
# En producción esto es el connection string de Postgres (Neon), vía la
# variable de entorno DATABASE_URL — ver README, sección "Despliegue". En
# local, sin esa variable, sigue siendo el archivo SQLite de siempre.
app.config["DB_PATH"] = config.get_database_dsn()

# Se corre acá (al importar el módulo), no solo dentro de main() — en
# producción gunicorn importa `app` directamente y nunca pasa por
# `if __name__ == "__main__"`, así que si init_schema solo viviera ahí las
# tablas nunca se crearían en un despliegue nuevo.
_startup_conn = db.get_conn(app.config["DB_PATH"])
db.init_schema(_startup_conn)
_startup_conn.close()


# --------------------------------------------------------------------------
# Conexión a la base: una por request (patrón estándar de Flask + sqlite3).
# --------------------------------------------------------------------------
def get_db():
    if "db" not in g:
        g.db = db.get_conn(app.config["DB_PATH"])
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def current_user():
    if "user_id" not in session:
        return None
    conn = get_db()
    cur = conn.execute("SELECT * FROM users WHERE user_id = ?", (session["user_id"],))
    row = cur.fetchone()
    return dict(row) if row else None


@app.context_processor
def inject_globals():
    user = current_user()
    team = db.get_team_by_user(get_db(), user["user_id"]) if user else None
    jornada_actual = db.get_current_open_jornada(get_db())
    return {"usuario_actual": user, "equipo_actual": team, "jornada_actual": jornada_actual}


# --------------------------------------------------------------------------
# Páginas
# --------------------------------------------------------------------------
@app.route("/")
def index():
    if "user_id" not in session:
        return redirect(url_for("login"))
    return redirect(url_for("equipo"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("equipo"))

    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    name = request.form.get("name", "").strip()
    if not email:
        return render_template("login.html", error="Escribe un correo.")

    user = db.get_user_by_email(get_db(), email)
    if user is None:
        if not name:
            return render_template("login.html", error="Primera vez: también necesitamos un nombre.")
        user_id = teams.create_user(get_db(), name, email)
    else:
        user_id = user["user_id"]

    session["user_id"] = user_id
    return redirect(url_for("equipo"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/equipo")
@login_required
def equipo():
    conn = get_db()
    user = current_user()
    team = db.get_team_by_user(conn, user["user_id"])
    return render_template(
        "equipo.html",
        team=team,
        squad=db.get_team_squad(conn, team["team_id"]) if team else [],
        squad_composition=teams.SQUAD_COMPOSITION,
        budget=teams.BUDGET,
        max_per_real_team=teams.MAX_PLAYERS_PER_REAL_TEAM,
    )


@app.route("/alineacion")
@login_required
def alineacion():
    conn = get_db()
    user = current_user()
    team = db.get_team_by_user(conn, user["user_id"])
    if team is None:
        return redirect(url_for("equipo"))
    jornada = db.get_current_open_jornada(conn)
    return render_template(
        "alineacion.html",
        team=team,
        jornada=jornada,
        squad=db.get_team_squad(conn, team["team_id"]),
    )


@app.route("/jornada")
@login_required
def jornada_view():
    conn = get_db()
    user = current_user()
    team = db.get_team_by_user(conn, user["user_id"])
    if team is None:
        return redirect(url_for("equipo"))
    jornadas_disponibles = db.get_known_jornadas(conn)
    seleccionada = request.args.get("j", type=int)
    if seleccionada is None and jornadas_disponibles:
        seleccionada = jornadas_disponibles[-1]
    return render_template(
        "jornada.html",
        team=team,
        jornadas_disponibles=jornadas_disponibles,
        seleccionada=seleccionada,
    )


@app.route("/admin")
@login_required
def admin():
    conn = get_db()
    return render_template("admin.html", jornadas=db.get_admin_jornadas_overview(conn))


@app.route("/liga")
@login_required
def liga():
    conn = get_db()
    user = current_user()
    team = db.get_team_by_user(conn, user["user_id"])
    if team is None:
        return redirect(url_for("equipo"))
    mis_ligas = db.get_team_leagues(conn, team["team_id"])
    return render_template("liga.html", team=team, mis_ligas=mis_ligas)


# --------------------------------------------------------------------------
# API JSON — usada por el JS de cada página. Todas devuelven
# {"error": "..."} con 400 si una regla de negocio no se cumple; el
# mensaje es el mismo que escribió teams.py/lineups.py/etc. pensado para
# mostrarse tal cual al usuario.
# --------------------------------------------------------------------------
def _team_or_404():
    user = current_user()
    team = db.get_team_by_user(get_db(), user["user_id"])
    if team is None:
        return None
    return team


@app.route("/api/players")
@login_required
def api_players():
    conn = get_db()
    cur = conn.execute(
        """SELECT p.player_id, p.name, p.position_group, t.name AS real_team,
                  p.team_id AS real_team_id, pp.price, pp.points_used,
                  p.nationality, p.flag_url, t.color_primary, t.color_secondary, t.logo_url
           FROM players p
           JOIN player_prices pp ON pp.player_id = p.player_id
           LEFT JOIN teams t ON t.team_id = p.team_id
           ORDER BY pp.points_used DESC, p.name"""
    )
    return jsonify([dict(r) for r in cur.fetchall()])


@app.route("/api/team", methods=["POST"])
@login_required
def api_create_team():
    conn = get_db()
    user = current_user()
    if db.get_team_by_user(conn, user["user_id"]):
        return jsonify({"error": "Ya tienes un equipo. Usa transferencias para cambiarlo."}), 400

    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    player_ids = data.get("player_ids") or []
    if not name:
        return jsonify({"error": "El equipo necesita un nombre."}), 400

    try:
        team_id, cost = teams.create_fantasy_team(conn, user["user_id"], name, player_ids)
    except ValidationError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"team_id": team_id, "cost": cost})


@app.route("/api/transfer", methods=["POST"])
@login_required
def api_transfer():
    conn = get_db()
    team = _team_or_404()
    if team is None:
        return jsonify({"error": "No tienes equipo todavía."}), 400

    data = request.get_json(force=True)
    jornada = db.get_current_open_jornada(conn)
    if jornada is None:
        return jsonify({"error": "No hay ninguna jornada abierta en este momento."}), 400

    try:
        from fantasy_liga.transfers import make_transfer
        cost = make_transfer(conn, team["team_id"], jornada, data.get("player_out_id"), data.get("player_in_id"))
    except ValidationError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"cost": cost, "jornada": jornada})


@app.route("/api/lineup")
@login_required
def api_get_lineup():
    conn = get_db()
    team = _team_or_404()
    if team is None:
        return jsonify({"error": "No tienes equipo todavía."}), 400
    jornada = request.args.get("jornada", type=int) or db.get_current_open_jornada(conn)
    lineup = lineups.get_lineup(conn, team["team_id"], jornada) if jornada else []
    return jsonify({"jornada": jornada, "lineup": lineup})


@app.route("/api/lineup", methods=["POST"])
@login_required
def api_set_lineup():
    conn = get_db()
    team = _team_or_404()
    if team is None:
        return jsonify({"error": "No tienes equipo todavía."}), 400

    data = request.get_json(force=True)
    jornada = data.get("jornada")
    picks = data.get("picks") or []
    try:
        lineups.set_lineup(conn, team["team_id"], jornada, picks)
    except ValidationError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True})


@app.route("/api/jornada/<int:jornada>")
@login_required
def api_jornada_points(jornada):
    conn = get_db()
    team = _team_or_404()
    if team is None:
        return jsonify({"error": "No tienes equipo todavía."}), 400
    try:
        resultado = lineups.compute_team_points(conn, team["team_id"], jornada)
    except ValidationError as e:
        return jsonify({"error": str(e)}), 400

    player_ids = list(resultado["detalle_jugadores"].keys())
    placeholders = ",".join("?" * len(player_ids)) if player_ids else "NULL"
    cur = conn.execute(
        f"""SELECT p.player_id, p.name, p.position_group, p.nationality, p.flag_url,
                   t.color_primary, t.color_secondary, t.logo_url
            FROM players p LEFT JOIN teams t ON t.team_id = p.team_id
            WHERE p.player_id IN ({placeholders})""",
        player_ids,
    )
    names = {r["player_id"]: dict(r) for r in cur.fetchall()}
    lineup = lineups.get_lineup(conn, team["team_id"], jornada)
    cap_id = next((r["player_id"] for r in lineup if r["is_captain"]), None)
    vice_id = next((r["player_id"] for r in lineup if r["is_vice_captain"]), None)

    detalle = []
    for pid, info in resultado["detalle_jugadores"].items():
        extra = names.get(pid, {})
        detalle.append({
            "player_id": pid,
            "name": extra.get("name", f"#{pid}"),
            "position_group": extra.get("position_group"),
            "nationality": extra.get("nationality"),
            "flag_url": extra.get("flag_url"),
            "color_primary": extra.get("color_primary"),
            "color_secondary": extra.get("color_secondary"),
            "logo_url": extra.get("logo_url"),
            "points": info["points"],
            "minutes": info["minutes"],
            "is_captain": pid == cap_id,
            "is_vice_captain": pid == vice_id,
            "doubled": pid == resultado["capitan_duplicado"],
        })
    detalle.sort(key=lambda d: -d["points"])

    resultado["detalle_jugadores"] = detalle
    return jsonify(resultado)


@app.route("/api/league", methods=["POST"])
@login_required
def api_create_league():
    conn = get_db()
    team = _team_or_404()
    if team is None:
        return jsonify({"error": "No tienes equipo todavía."}), 400
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "La liga necesita un nombre."}), 400
    try:
        league_id, code = leagues.create_league(conn, name, team["team_id"])
    except ValidationError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"league_id": league_id, "invite_code": code})


@app.route("/api/league/join", methods=["POST"])
@login_required
def api_join_league():
    conn = get_db()
    team = _team_or_404()
    if team is None:
        return jsonify({"error": "No tienes equipo todavía."}), 400
    data = request.get_json(force=True)
    code = (data.get("code") or "").strip().upper()
    try:
        league_id = leagues.join_league(conn, code, team["team_id"])
    except ValidationError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"league_id": league_id})


@app.route("/api/admin/jornada/open", methods=["POST"])
@login_required
def api_admin_open():
    conn = get_db()
    data = request.get_json(force=True)
    try:
        open_jornada(conn, data.get("jornada"), force=bool(data.get("force")))
    except ValidationError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True})


@app.route("/api/admin/jornada/lock", methods=["POST"])
@login_required
def api_admin_lock():
    conn = get_db()
    data = request.get_json(force=True)
    try:
        resultados, avisos = lock_jornada(conn, data.get("jornada"))
    except ValidationError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"equipos_calculados": len(resultados), "avisos": avisos})


def _sync_authorized():
    """La llamada automática (GitHub Actions) manda el secreto en un
    header porque no tiene sesión de navegador; un operador ya logueado
    puede disparar el mismo sync a mano desde /admin sin necesitarlo."""
    secret = os.environ.get("SYNC_SECRET")
    if secret and request.headers.get("X-Sync-Secret") == secret:
        return True
    return "user_id" in session


@app.route("/api/admin/sync", methods=["POST"])
def api_admin_sync():
    """Trae partidos/plantillas nuevos y recalcula precios — lo mismo que
    scripts/update_data.py, pero corriendo dentro del proceso web para
    escribir en la misma base persistente que usan los usuarios (ver
    README, sección "Despliegue", sobre por qué no se usa un job aparte).
    Lo llama GitHub Actions cada pocas horas (Fase 5) y también se puede
    disparar a mano desde /admin."""
    if not _sync_authorized():
        return jsonify({"error": "No autorizado."}), 403

    conn = get_db()
    client = EspnClient()
    try:
        _, players, unknown = pipeline.refresh_teams_and_players(client, conn)
        today = dt.datetime.now(dt.timezone.utc)
        date_from = config.CLAUSURA_2026_START.replace("-", "")
        date_to = (today + dt.timedelta(days=21)).strftime("%Y%m%d")
        summary = pipeline.ingest_date_range(client, conn, date_from, date_to)
        precios = pricing.generate_prices(conn)
    except Exception as e:  # nunca queremos que un fallo de red tumbe el sync silenciosamente
        return jsonify({"error": f"{type(e).__name__}: {e}"}), 502

    return jsonify({
        "jugadores_actualizados": len(players),
        "posiciones_sin_mapear": unknown,
        "partidos_procesados": summary["processed"],
        "partidos_omitidos_no_finalizados": summary["skipped_not_final"],
        "avisos_jornada": summary["jornada_warnings"],
        "precios_generados": precios,
    })


@app.route("/api/leagues")
@login_required
def api_leagues():
    conn = get_db()
    team = _team_or_404()
    if team is None:
        return jsonify([])
    mis_ligas = db.get_team_leagues(conn, team["team_id"])
    out = []
    for lg in mis_ligas:
        out.append({
            "league_id": lg["league_id"],
            "name": lg["name"],
            "invite_code": lg["invite_code"],
            "standings": leagues.standings(conn, lg["league_id"]),
        })
    return jsonify(out)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=app.config["DB_PATH"])
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    if args.db != app.config["DB_PATH"]:
        app.config["DB_PATH"] = args.db
        conn = db.get_conn(args.db)
        db.init_schema(conn)
        conn.close()

    app.run(host="127.0.0.1", port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()
