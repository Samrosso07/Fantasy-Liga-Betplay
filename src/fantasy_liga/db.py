"""
Capa de almacenamiento. Soporta dos motores con el mismo código de
llamada en el resto del proyecto (pipeline.py, teams.py, web/app.py, etc.):

  - SQLite (desarrollo local y tests — rápido, sin nada que instalar).
  - PostgreSQL vía psycopg2 (producción en Neon — ver README "Despliegue").

`get_conn` detecta cuál usar según el DSN que recibe: una ruta de archivo
(o ":memory:") es SQLite; un string que empieza con "postgres" es Postgres.
El resto del código nunca necesita saber cuál de los dos hay debajo: sigue
escribiendo `conn.execute(sql, params)` con placeholders `?` o `:nombre` y
leyendo filas como diccionarios (`row["columna"]`), exactamente como
cuando este proyecto solo hablaba SQLite — `_Connection` traduce los
placeholders y adapta tipos (ver más abajo) cuando el motor es Postgres.

Todas las escrituras son upserts (INSERT ... ON CONFLICT DO UPDATE) para
que el pipeline se pueda re-correr tantas veces como haga falta sin
duplicar filas ni fallar — importante de cara a la Fase 5 (automatización
por cron), y esa sintaxis de upsert la soportan igual los dos motores.
"""
import csv
import json
import os
import re
import sqlite3

try:
    import psycopg2
    import psycopg2.extras
except ImportError:  # psycopg2 es opcional para quien solo use SQLite local
    psycopg2 = None


def _schema_sql(dialect):
    """DDL de todas las tablas. Las únicas diferencias reales entre motores
    son el autoincremento de clave primaria y el default de "ahora" — todo
    lo demás (tipos, ON CONFLICT, CHECK, índices) es SQL que entienden los
    dos igual."""
    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if dialect == "sqlite" else "SERIAL PRIMARY KEY"
    now = "(datetime('now'))" if dialect == "sqlite" else "CURRENT_TIMESTAMP"
    return f"""
CREATE TABLE IF NOT EXISTS teams (
    team_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT
);

CREATE TABLE IF NOT EXISTS players (
    player_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    team_id INTEGER REFERENCES teams(team_id),
    position_raw TEXT,
    position_group TEXT,
    jersey TEXT
);

CREATE TABLE IF NOT EXISTS matches (
    match_id INTEGER PRIMARY KEY,
    date_utc TEXT NOT NULL,
    status TEXT,
    home_team_id INTEGER REFERENCES teams(team_id),
    away_team_id INTEGER REFERENCES teams(team_id),
    home_score INTEGER,
    away_score INTEGER,
    jornada INTEGER
);

CREATE TABLE IF NOT EXISTS player_match_stats (
    player_id INTEGER,
    match_id INTEGER,
    team_id INTEGER,
    position_raw TEXT,
    position_group TEXT,
    started INTEGER,
    minutes INTEGER,
    minutes_estimated INTEGER DEFAULT 0,
    totalGoals INTEGER DEFAULT 0,
    goalAssists INTEGER DEFAULT 0,
    yellowCards INTEGER DEFAULT 0,
    redCards INTEGER DEFAULT 0,
    ownGoals INTEGER DEFAULT 0,
    saves INTEGER DEFAULT 0,
    goalsConceded INTEGER DEFAULT 0,
    PRIMARY KEY (player_id, match_id)
);

CREATE TABLE IF NOT EXISTS player_match_points (
    player_id INTEGER,
    match_id INTEGER,
    jornada INTEGER,
    points INTEGER NOT NULL,
    breakdown TEXT,
    PRIMARY KEY (player_id, match_id)
);

CREATE INDEX IF NOT EXISTS idx_matches_jornada ON matches(jornada);
CREATE INDEX IF NOT EXISTS idx_points_jornada ON player_match_points(jornada);

-- ---- Fase 3: usuarios, equipos, ligas, transferencias ---------------------
-- Ver reglas_equipos.md para el porqué de cada regla que estas tablas hacen
-- cumplir (o dejan que la capa de negocio en teams.py/lineups.py/etc. haga
-- cumplir antes de escribir).

CREATE TABLE IF NOT EXISTS users (
    user_id {pk},
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL DEFAULT {now}
);

-- Precio vigente de cada jugador. Una sola fila por jugador (no dinámico
-- por jornada en el MVP, ver reglas_equipos.md §2.2) — regenerarla es una
-- acción explícita (pricing.generate_prices), por eso no hay historial aquí.
CREATE TABLE IF NOT EXISTS player_prices (
    player_id INTEGER PRIMARY KEY REFERENCES players(player_id),
    price INTEGER NOT NULL,
    points_used INTEGER NOT NULL,
    generated_at TEXT NOT NULL DEFAULT {now}
);

CREATE TABLE IF NOT EXISTS fantasy_teams (
    team_id {pk},
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    name TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT {now}
);

-- La plantilla de 15 de un equipo. price_paid queda fijo al precio del
-- momento de la compra (así vender-y-recomprar no es gratis si el precio
-- subió mientras tanto, aunque el MVP no tenga precios dinámicos todavía).
CREATE TABLE IF NOT EXISTS fantasy_team_squad (
    team_id INTEGER NOT NULL REFERENCES fantasy_teams(team_id),
    player_id INTEGER NOT NULL REFERENCES players(player_id),
    price_paid INTEGER NOT NULL,
    PRIMARY KEY (team_id, player_id)
);

CREATE TABLE IF NOT EXISTS jornada_status (
    jornada INTEGER PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('abierta', 'cerrada'))
);

-- Alineación titular de un equipo en una jornada. Solo hay fila para los
-- 11 titulares (la banca son los 4 de fantasy_team_squad que no aparecen
-- aquí esa jornada) — ver reglas_equipos.md §3.
CREATE TABLE IF NOT EXISTS fantasy_team_lineup (
    team_id INTEGER NOT NULL,
    jornada INTEGER NOT NULL,
    player_id INTEGER NOT NULL,
    is_captain INTEGER NOT NULL DEFAULT 0,
    is_vice_captain INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (team_id, jornada, player_id)
);

CREATE TABLE IF NOT EXISTS transfers_log (
    id {pk},
    team_id INTEGER NOT NULL,
    jornada INTEGER NOT NULL,
    player_out_id INTEGER NOT NULL,
    player_in_id INTEGER NOT NULL,
    cost INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT {now}
);

-- Puntaje final de un equipo en una jornada, materializado cuando el
-- operador cierra la jornada (jornada_admin.lock_jornada). Es la fuente
-- para las tablas de posiciones — no se recalcula sola después de cerrada.
CREATE TABLE IF NOT EXISTS team_points (
    team_id INTEGER NOT NULL,
    jornada INTEGER NOT NULL,
    points INTEGER NOT NULL,
    transfers_cost INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (team_id, jornada)
);

CREATE TABLE IF NOT EXISTS leagues (
    league_id {pk},
    name TEXT NOT NULL,
    invite_code TEXT NOT NULL UNIQUE,
    creator_team_id INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT {now}
);

CREATE TABLE IF NOT EXISTS league_members (
    league_id INTEGER NOT NULL REFERENCES leagues(league_id),
    team_id INTEGER NOT NULL REFERENCES fantasy_teams(team_id),
    joined_at TEXT NOT NULL DEFAULT {now},
    PRIMARY KEY (league_id, team_id)
);

CREATE INDEX IF NOT EXISTS idx_lineup_team_jornada ON fantasy_team_lineup(team_id, jornada);
CREATE INDEX IF NOT EXISTS idx_team_points_team ON team_points(team_id);
"""


_NAMED_PARAM_RE = re.compile(r":(\w+)")
_VALUES_CLAUSE_RE = re.compile(r"VALUES\s*(\([^()]*\))", re.IGNORECASE)


def _translate_sql(sql):
    """`?` -> `%s`, `:nombre` -> `%(nombre)s` — solo se llama en el camino
    de Postgres; SQLite recibe el SQL tal cual lo escribió cada función."""
    sql = _NAMED_PARAM_RE.sub(r"%(\1)s", sql)
    return sql.replace("?", "%s")


def _coerce_param(value):
    # psycopg2 manda un bool de Python como literal boolean de Postgres, y
    # estas columnas son INTEGER (0/1) en los dos motores para que el resto
    # del código (sumas, comparaciones) se comporte exactamente igual sin
    # importar cuál motor hay debajo.
    return int(value) if isinstance(value, bool) else value


def _coerce_params(params):
    if params is None:
        return None
    if isinstance(params, dict):
        return {k: _coerce_param(v) for k, v in params.items()}
    return [_coerce_param(v) for v in params]


class _Connection:
    """Envoltorio delgado sobre una conexión sqlite3 o psycopg2 para que el
    resto del proyecto pueda seguir escribiendo `conn.execute(sql, params)`
    / `conn.executemany(...)` / `conn.commit()` y leyendo filas como
    diccionarios sin que le importe cuál motor hay debajo. Ver el docstring
    del módulo."""

    def __init__(self, raw, dialect):
        self._raw = raw
        self.dialect = dialect

    def execute(self, sql, params=None):
        if self.dialect == "sqlite":
            return self._raw.execute(sql, params) if params is not None else self._raw.execute(sql)
        cur = self._raw.cursor()
        cur.execute(_translate_sql(sql), _coerce_params(params))
        return cur

    def executemany(self, sql, seq_of_params):
        if self.dialect == "sqlite":
            return self._raw.executemany(sql, seq_of_params)

        seq_of_params = [_coerce_params(p) for p in seq_of_params]
        cur = self._raw.cursor()
        if not seq_of_params:
            return cur

        # psycopg2.executemany hace un viaje de red por fila — contra un
        # Postgres remoto (Neon) eso vuelve lentísimo un upsert de cientos
        # de filas (el sync de cada jornada, o la siembra inicial). Cuando
        # el SQL es un INSERT de una sola fila VALUES (...), se manda como
        # un solo INSERT de varias filas con execute_values — mismo upsert,
        # una sola ida y vuelta. Si no calza ese patrón (p. ej. un UPDATE
        # fila por fila como set_team_colors), se cae al camino de siempre.
        match = _VALUES_CLAUSE_RE.search(sql)
        if match and isinstance(seq_of_params[0], dict):
            template = _translate_sql(match.group(1))
            sql_bulk = _translate_sql(sql[:match.start(1)] + "%s" + sql[match.end(1):])
            psycopg2.extras.execute_values(cur, sql_bulk, seq_of_params, template=template)
            return cur

        cur.executemany(_translate_sql(sql), seq_of_params)
        return cur

    def executescript(self, script):
        if self.dialect == "sqlite":
            return self._raw.executescript(script)
        cur = self._raw.cursor()
        cur.execute(script)  # psycopg2 acepta varias sentencias separadas por ';' en un execute()
        self._raw.commit()
        return cur

    def commit(self):
        self._raw.commit()

    def close(self):
        self._raw.close()


def _is_postgres_dsn(dsn):
    return dsn.startswith("postgres://") or dsn.startswith("postgresql://")


def get_conn(dsn):
    """dsn: ruta de archivo SQLite (o ":memory:") para desarrollo/tests, o
    un connection string "postgresql://..." (ej. el de Neon) en
    producción — ver README, sección Despliegue."""
    if _is_postgres_dsn(dsn):
        if psycopg2 is None:
            raise RuntimeError(
                "Se pidió una conexión a Postgres pero psycopg2 no está "
                "instalado — correr: pip install psycopg2-binary"
            )
        raw = psycopg2.connect(dsn, cursor_factory=psycopg2.extras.RealDictCursor)
        return _Connection(raw, "postgres")

    os.makedirs(os.path.dirname(dsn) or ".", exist_ok=True)
    raw = sqlite3.connect(dsn)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    return _Connection(raw, "sqlite")


def _add_column_if_missing(conn, table, column, coltype):
    if conn.dialect == "sqlite":
        cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    else:
        cur = conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = %s",
            (table,),
        )
        cols = {row["column_name"] for row in cur.fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {coltype}")


def init_schema(conn):
    conn.executescript(_schema_sql(conn.dialect))
    # Migraciones aditivas (columnas agregadas después del primer diseño del
    # esquema) — ninguno de los dos motores tiene "ADD COLUMN IF NOT
    # EXISTS" con la misma sintaxis, así que se revisa a mano. Ver
    # config.TEAM_COLORS y transform.parse_roster.
    _add_column_if_missing(conn, "teams", "color_primary", "TEXT")
    _add_column_if_missing(conn, "teams", "color_secondary", "TEXT")
    _add_column_if_missing(conn, "teams", "logo_url", "TEXT")
    _add_column_if_missing(conn, "players", "nationality", "TEXT")
    _add_column_if_missing(conn, "players", "flag_url", "TEXT")
    conn.commit()


def set_team_colors(conn, team_colors, default_colors):
    """team_colors: {team_id: (primary_hex, secondary_hex)} — ver
    config.TEAM_COLORS. Los equipos sin mapear quedan con default_colors en
    vez de NULL, para que la interfaz nunca tenga que adivinar."""
    cur = conn.execute("SELECT team_id FROM teams")
    rows = []
    for r in cur.fetchall():
        primary, secondary = team_colors.get(r["team_id"], default_colors)
        rows.append({"team_id": r["team_id"], "primary": primary, "secondary": secondary})
    conn.executemany(
        "UPDATE teams SET color_primary = :primary, color_secondary = :secondary WHERE team_id = :team_id",
        rows,
    )
    conn.commit()


def upsert_teams(conn, rows):
    conn.executemany(
        """INSERT INTO teams (team_id, name, slug, logo_url)
           VALUES (:team_id, :name, :slug, :logo_url)
           ON CONFLICT(team_id) DO UPDATE SET
               name=excluded.name, slug=excluded.slug, logo_url=excluded.logo_url""",
        rows,
    )
    conn.commit()


def upsert_players(conn, rows):
    conn.executemany(
        """INSERT INTO players (player_id, name, team_id, position_raw, position_group, jersey,
                                 nationality, flag_url)
           VALUES (:player_id, :name, :team_id, :position_raw, :position_group, :jersey,
                   :nationality, :flag_url)
           ON CONFLICT(player_id) DO UPDATE SET
               name=excluded.name, team_id=excluded.team_id,
               position_raw=excluded.position_raw, position_group=excluded.position_group,
               jersey=excluded.jersey, nationality=excluded.nationality,
               flag_url=excluded.flag_url""",
        rows,
    )
    conn.commit()


def get_players_map(conn):
    """player_id -> {name, team_id, position_raw, position_group}"""
    cur = conn.execute("SELECT * FROM players")
    return {row["player_id"]: dict(row) for row in cur.fetchall()}


def match_already_processed(conn, match_id):
    """True solo si el partido ya quedó guardado como FINALIZADO. Partidos
    aplazados/pendientes sí tienen fila en `matches` (para que el calendario
    se vea completo, ver pipeline.ingest_date_range) pero deben poder
    reprocesarse en cuanto ESPN los marque como jugados."""
    cur = conn.execute(
        "SELECT 1 FROM matches WHERE match_id = ? AND status = 'STATUS_FULL_TIME'",
        (match_id,),
    )
    return cur.fetchone() is not None


def upsert_match(conn, row):
    conn.execute(
        """INSERT INTO matches (match_id, date_utc, status, home_team_id, away_team_id,
                                 home_score, away_score)
           VALUES (:match_id, :date_utc, :status, :home_team_id, :away_team_id,
                   :home_score, :away_score)
           ON CONFLICT(match_id) DO UPDATE SET
               date_utc=excluded.date_utc, status=excluded.status,
               home_team_id=excluded.home_team_id, away_team_id=excluded.away_team_id,
               home_score=excluded.home_score, away_score=excluded.away_score""",
        row,
    )
    conn.commit()


def upsert_player_match_stats(conn, rows):
    if not rows:
        return
    conn.executemany(
        """INSERT INTO player_match_stats
               (player_id, match_id, team_id, position_raw, position_group,
                started, minutes, minutes_estimated,
                totalGoals, goalAssists, yellowCards, redCards, ownGoals, saves, goalsConceded)
           VALUES
               (:player_id, :match_id, :team_id, :position_raw, :position_group,
                :started, :minutes, :minutes_estimated,
                :totalGoals, :goalAssists, :yellowCards, :redCards, :ownGoals, :saves, :goalsConceded)
           ON CONFLICT(player_id, match_id) DO UPDATE SET
               team_id=excluded.team_id, position_raw=excluded.position_raw,
               position_group=excluded.position_group, started=excluded.started,
               minutes=excluded.minutes, minutes_estimated=excluded.minutes_estimated,
               totalGoals=excluded.totalGoals, goalAssists=excluded.goalAssists,
               yellowCards=excluded.yellowCards, redCards=excluded.redCards,
               ownGoals=excluded.ownGoals, saves=excluded.saves,
               goalsConceded=excluded.goalsConceded""",
        rows,
    )
    conn.commit()


def upsert_player_match_points(conn, rows):
    if not rows:
        return
    conn.executemany(
        """INSERT INTO player_match_points (player_id, match_id, jornada, points, breakdown)
           VALUES (:player_id, :match_id, :jornada, :points, :breakdown)
           ON CONFLICT(player_id, match_id) DO UPDATE SET
               jornada=excluded.jornada, points=excluded.points, breakdown=excluded.breakdown""",
        rows,
    )
    conn.commit()


def get_all_matches(conn):
    cur = conn.execute("SELECT * FROM matches")
    return [dict(row) for row in cur.fetchall()]


def update_match_jornada(conn, match_id, jornada):
    conn.execute("UPDATE matches SET jornada = ? WHERE match_id = ?", (jornada, match_id))


def update_points_jornada(conn, match_id, jornada):
    conn.execute(
        "UPDATE player_match_points SET jornada = ? WHERE match_id = ?",
        (jornada, match_id),
    )


def export_jornada_csv(conn, jornada, out_path):
    """Vuelca el detalle de una jornada (jugador, equipo, stats, puntos) a CSV
    — el formato simple que pide la Fase 2 para inspección humana o para que
    lo consuma la interfaz más adelante."""
    cur = conn.execute(
        """SELECT p.name AS jugador, t.name AS equipo, s.position_group AS posicion,
                  m.match_id, s.minutes, s.totalGoals AS goles, s.goalAssists AS asistencias,
                  s.yellowCards AS amarillas, s.redCards AS rojas, s.ownGoals AS autogoles,
                  s.saves AS atajadas, s.goalsConceded AS goles_recibidos,
                  pt.points AS puntos
           FROM player_match_points pt
           JOIN player_match_stats s ON s.player_id = pt.player_id AND s.match_id = pt.match_id
           JOIN players p ON p.player_id = pt.player_id
           JOIN matches m ON m.match_id = pt.match_id
           LEFT JOIN teams t ON t.team_id = s.team_id
           WHERE pt.jornada = ?
           ORDER BY pt.points DESC""",
        (jornada,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        if not rows:
            f.write("")
            return
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


# --------------------------------------------------------------------------
# Fase 3: helpers de acceso a datos. La validación de reglas de negocio
# (presupuesto, composición, formación, ventana de transferencias, etc.)
# vive en teams.py / lineups.py / transfers.py / leagues.py — estas
# funciones solo leen y escriben, no deciden si algo está permitido.
# --------------------------------------------------------------------------

def upsert_player_prices(conn, rows):
    if not rows:
        return
    now = "datetime('now')" if conn.dialect == "sqlite" else "CURRENT_TIMESTAMP"
    conn.executemany(
        f"""INSERT INTO player_prices (player_id, price, points_used)
            VALUES (:player_id, :price, :points_used)
            ON CONFLICT(player_id) DO UPDATE SET
                price=excluded.price, points_used=excluded.points_used,
                generated_at={now}""",
        rows,
    )
    conn.commit()


def get_player_price(conn, player_id):
    cur = conn.execute("SELECT price FROM player_prices WHERE player_id = ?", (player_id,))
    row = cur.fetchone()
    return row["price"] if row else None


def get_player_prices_map(conn):
    cur = conn.execute("SELECT player_id, price FROM player_prices")
    return {row["player_id"]: row["price"] for row in cur.fetchall()}


def create_user(conn, name, email):
    # RETURNING en vez de cur.lastrowid: lastrowid no existe en psycopg2,
    # y RETURNING lo soportan tanto SQLite (3.35+) como Postgres igual.
    cur = conn.execute(
        "INSERT INTO users (name, email) VALUES (?, ?) RETURNING user_id", (name, email)
    )
    user_id = cur.fetchone()["user_id"]
    conn.commit()
    return user_id


def get_user_by_email(conn, email):
    cur = conn.execute("SELECT * FROM users WHERE email = ?", (email,))
    row = cur.fetchone()
    return dict(row) if row else None


def create_fantasy_team(conn, user_id, name, squad_rows):
    """squad_rows: lista de {"player_id": int, "price_paid": int} — se
    asume ya validada por teams.py."""
    cur = conn.execute(
        "INSERT INTO fantasy_teams (user_id, name) VALUES (?, ?) RETURNING team_id",
        (user_id, name),
    )
    team_id = cur.fetchone()["team_id"]
    conn.executemany(
        "INSERT INTO fantasy_team_squad (team_id, player_id, price_paid) VALUES (?, ?, ?)",
        [(team_id, r["player_id"], r["price_paid"]) for r in squad_rows],
    )
    conn.commit()
    return team_id


def get_team(conn, team_id):
    cur = conn.execute("SELECT * FROM fantasy_teams WHERE team_id = ?", (team_id,))
    row = cur.fetchone()
    return dict(row) if row else None


def get_team_squad(conn, team_id):
    cur = conn.execute(
        """SELECT s.player_id, s.price_paid, p.name, p.team_id AS real_team_id,
                  p.position_group, p.nationality, p.flag_url,
                  t.name AS real_team_name, t.color_primary, t.color_secondary, t.logo_url
           FROM fantasy_team_squad s
           JOIN players p ON p.player_id = s.player_id
           LEFT JOIN teams t ON t.team_id = p.team_id
           WHERE s.team_id = ?""",
        (team_id,),
    )
    return [dict(r) for r in cur.fetchall()]


def replace_squad_player(conn, team_id, player_out_id, player_in_id, price_paid):
    conn.execute(
        "DELETE FROM fantasy_team_squad WHERE team_id = ? AND player_id = ?",
        (team_id, player_out_id),
    )
    conn.execute(
        "INSERT INTO fantasy_team_squad (team_id, player_id, price_paid) VALUES (?, ?, ?)",
        (team_id, player_in_id, price_paid),
    )
    conn.commit()


def get_jornada_status(conn, jornada):
    cur = conn.execute("SELECT status FROM jornada_status WHERE jornada = ?", (jornada,))
    row = cur.fetchone()
    return row["status"] if row else None


def set_jornada_status(conn, jornada, status):
    conn.execute(
        """INSERT INTO jornada_status (jornada, status) VALUES (?, ?)
           ON CONFLICT(jornada) DO UPDATE SET status=excluded.status""",
        (jornada, status),
    )
    conn.commit()


def set_lineup(conn, team_id, jornada, lineup_rows):
    """lineup_rows: lista de {"player_id", "is_captain", "is_vice_captain"}
    — exactamente los 11 titulares. Reemplaza cualquier alineación previa
    de ese equipo en esa jornada."""
    conn.execute(
        "DELETE FROM fantasy_team_lineup WHERE team_id = ? AND jornada = ?",
        (team_id, jornada),
    )
    conn.executemany(
        """INSERT INTO fantasy_team_lineup
               (team_id, jornada, player_id, is_captain, is_vice_captain)
           VALUES (:team_id, :jornada, :player_id, :is_captain, :is_vice_captain)""",
        [{**r, "team_id": team_id, "jornada": jornada} for r in lineup_rows],
    )
    conn.commit()


def get_player_jornada_result(conn, player_id, jornada):
    """Puntos y minutos reales de un jugador en una jornada, o None si su
    equipo real no jugó esa jornada (aplazado, o el jugador no fue
    convocado) — en ese caso el llamador debe tratarlo como 0."""
    cur = conn.execute(
        """SELECT pt.points, s.minutes
           FROM player_match_points pt
           JOIN player_match_stats s
               ON s.player_id = pt.player_id AND s.match_id = pt.match_id
           WHERE pt.player_id = ? AND pt.jornada = ?""",
        (player_id, jornada),
    )
    row = cur.fetchone()
    return dict(row) if row else None


def get_lineup(conn, team_id, jornada):
    cur = conn.execute(
        "SELECT * FROM fantasy_team_lineup WHERE team_id = ? AND jornada = ?",
        (team_id, jornada),
    )
    return [dict(r) for r in cur.fetchall()]


def get_last_lineup_jornada(conn, team_id, before_jornada):
    cur = conn.execute(
        """SELECT MAX(jornada) AS j FROM fantasy_team_lineup
           WHERE team_id = ? AND jornada < ?""",
        (team_id, before_jornada),
    )
    row = cur.fetchone()
    return row["j"] if row and row["j"] is not None else None


def count_transfers_this_jornada(conn, team_id, jornada):
    cur = conn.execute(
        "SELECT COUNT(*) c FROM transfers_log WHERE team_id = ? AND jornada = ?",
        (team_id, jornada),
    )
    return cur.fetchone()["c"]


def log_transfer(conn, team_id, jornada, player_out_id, player_in_id, cost):
    conn.execute(
        """INSERT INTO transfers_log (team_id, jornada, player_out_id, player_in_id, cost)
           VALUES (?, ?, ?, ?, ?)""",
        (team_id, jornada, player_out_id, player_in_id, cost),
    )
    conn.commit()


def get_transfers_cost(conn, team_id, jornada):
    cur = conn.execute(
        "SELECT COALESCE(SUM(cost), 0) c FROM transfers_log WHERE team_id = ? AND jornada = ?",
        (team_id, jornada),
    )
    return cur.fetchone()["c"]


def upsert_team_points(conn, team_id, jornada, points, transfers_cost):
    conn.execute(
        """INSERT INTO team_points (team_id, jornada, points, transfers_cost)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(team_id, jornada) DO UPDATE SET
               points=excluded.points, transfers_cost=excluded.transfers_cost""",
        (team_id, jornada, points, transfers_cost),
    )
    conn.commit()


def get_all_team_ids(conn):
    cur = conn.execute("SELECT team_id FROM fantasy_teams")
    return [r["team_id"] for r in cur.fetchall()]


def create_league(conn, name, invite_code, creator_team_id):
    cur = conn.execute(
        "INSERT INTO leagues (name, invite_code, creator_team_id) VALUES (?, ?, ?) "
        "RETURNING league_id",
        (name, invite_code, creator_team_id),
    )
    league_id = cur.fetchone()["league_id"]
    conn.execute(
        "INSERT INTO league_members (league_id, team_id) VALUES (?, ?)",
        (league_id, creator_team_id),
    )
    conn.commit()
    return league_id


def get_league_by_code(conn, invite_code):
    cur = conn.execute("SELECT * FROM leagues WHERE invite_code = ?", (invite_code,))
    row = cur.fetchone()
    return dict(row) if row else None


def invite_code_exists(conn, invite_code):
    cur = conn.execute("SELECT 1 FROM leagues WHERE invite_code = ?", (invite_code,))
    return cur.fetchone() is not None


def add_league_member(conn, league_id, team_id):
    # ON CONFLICT DO NOTHING en vez de "INSERT OR IGNORE" (sintaxis solo de
    # SQLite) — la tabla ya tiene PRIMARY KEY (league_id, team_id).
    conn.execute(
        """INSERT INTO league_members (league_id, team_id) VALUES (?, ?)
           ON CONFLICT (league_id, team_id) DO NOTHING""",
        (league_id, team_id),
    )
    conn.commit()


def get_league_standings(conn, league_id, upto_jornada=None):
    jornada_filter = "AND tp.jornada <= :upto" if upto_jornada is not None else ""
    cur = conn.execute(
        f"""SELECT ft.team_id, ft.name AS equipo, u.name AS usuario,
                   COALESCE(SUM(tp.points), 0) AS puntos_totales,
                   MAX(tp.jornada) AS ultima_jornada
            FROM league_members lm
            JOIN fantasy_teams ft ON ft.team_id = lm.team_id
            JOIN users u ON u.user_id = ft.user_id
            LEFT JOIN team_points tp ON tp.team_id = ft.team_id {jornada_filter}
            WHERE lm.league_id = :league_id
            GROUP BY ft.team_id""",
        {"league_id": league_id, "upto": upto_jornada},
    )
    rows = [dict(r) for r in cur.fetchall()]

    # Desempate: puntos de la última jornada jugada (ver reglas_equipos.md §7)
    def last_jornada_points(team_id):
        cur2 = conn.execute(
            """SELECT points FROM team_points WHERE team_id = ?
               ORDER BY jornada DESC LIMIT 1""",
            (team_id,),
        )
        r = cur2.fetchone()
        return r["points"] if r else 0

    for r in rows:
        r["puntos_ultima_jornada"] = last_jornada_points(r["team_id"])
    rows.sort(key=lambda r: (-r["puntos_totales"], -r["puntos_ultima_jornada"]))
    for i, r in enumerate(rows, start=1):
        r["posicion"] = i
    return rows


# --------------------------------------------------------------------------
# Fase 4: helpers puntuales para la interfaz web (web/app.py). Nada de
# validación de reglas de negocio aquí tampoco — solo consultas.
# --------------------------------------------------------------------------

def get_team_by_user(conn, user_id):
    """El equipo del usuario, si ya armó uno. La interfaz asume un equipo
    por usuario (simplificación de UX — el esquema en sí no lo impide, ver
    reglas_equipos.md)."""
    cur = conn.execute(
        "SELECT * FROM fantasy_teams WHERE user_id = ? ORDER BY team_id LIMIT 1",
        (user_id,),
    )
    row = cur.fetchone()
    return dict(row) if row else None


def get_current_open_jornada(conn):
    cur = conn.execute(
        "SELECT jornada FROM jornada_status WHERE status = 'abierta' ORDER BY jornada DESC LIMIT 1"
    )
    row = cur.fetchone()
    return row["jornada"] if row else None


def get_admin_jornadas_overview(conn):
    """Todas las jornadas conocidas (jugadas o programadas), con cuántos
    partidos tienen jugados/en total y su estado de apertura — para la
    pantalla de administración (web/app.py, ruta /admin)."""
    cur = conn.execute(
        """SELECT jornada,
                  COUNT(*) AS total_partidos,
                  SUM(CASE WHEN status = 'STATUS_FULL_TIME' THEN 1 ELSE 0 END) AS jugados,
                  MIN(date_utc) AS desde, MAX(date_utc) AS hasta
           FROM matches
           WHERE jornada IS NOT NULL
           GROUP BY jornada ORDER BY jornada"""
    )
    rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        r["status"] = get_jornada_status(conn, r["jornada"])
    return rows


def get_known_jornadas(conn):
    """Jornadas con al menos un partido real jugado — para el selector de
    la pantalla de puntaje por jornada."""
    cur = conn.execute(
        """SELECT DISTINCT jornada FROM matches
           WHERE jornada IS NOT NULL AND status = 'STATUS_FULL_TIME'
           ORDER BY jornada"""
    )
    return [r["jornada"] for r in cur.fetchall()]


def get_team_leagues(conn, team_id):
    cur = conn.execute(
        """SELECT l.* FROM leagues l
           JOIN league_members lm ON lm.league_id = l.league_id
           WHERE lm.team_id = ? ORDER BY l.league_id""",
        (team_id,),
    )
    return [dict(r) for r in cur.fetchall()]


def export_all_jornadas_csv(conn, out_dir):
    cur = conn.execute(
        "SELECT DISTINCT jornada FROM matches WHERE jornada IS NOT NULL ORDER BY jornada"
    )
    jornadas = [row["jornada"] for row in cur.fetchall()]
    for j in jornadas:
        export_jornada_csv(conn, j, os.path.join(out_dir, f"jornada_{j:02d}.csv"))
    return jornadas
