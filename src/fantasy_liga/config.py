"""
Configuración central del pipeline: liga/temporada objetivo, mapeo de posiciones
y tabla de puntos.

La tabla de puntos es una transcripción literal de la sección 4 de
`reglas_puntaje.md`. Si cambian las reglas, ese documento se edita primero y
este archivo se actualiza para que coincida — no al revés.
"""

import os

LEAGUE_SLUG = "col.1"           # Liga BetPlay (Categoría Primera A) en la API de ESPN
SEASON_YEAR = 2026

# Fase 5: en producción (Render) esto viene de la variable de entorno
# DATABASE_URL apuntando a Postgres (Neon) — ver README, sección
# "Despliegue". En desarrollo local, sin esa variable, se usa el archivo
# SQLite de siempre. db.get_conn() detecta cuál es cuál por el prefijo.
def get_database_dsn(default="data/fantasy.db"):
    return os.environ.get("DATABASE_URL", default)

# Fecha de arranque del torneo que se está siguiendo (Clausura 2026, primera
# fecha jugada el 24-jul-2026, confirmado por prensa: El Espectador/Infobae).
# Sirve de piso para la asignación de jornadas: el feed de ESPN para `col.1`
# trae de arrastre los dos partidos de la final del Apertura 2026 (Nacional
# vs Junior, ida y vuelta, principios de junio) mezclados en el mismo
# calendario — no son parte de la fase de todos-contra-todos del Clausura y
# se descartan por fecha, no por heurística de equipos/tandas.
CLAUSURA_2026_START = "2026-07-24"

ESPN_BASE = "https://site.web.api.espn.com/apis/site/v2/sports/soccer/{league}"

# --- Mapeo de posiciones ESPN -> grupo fantasy -------------------------------
# Ver reglas_puntaje.md, sección 2. Las marcadas [Confirmado] se vieron en
# alineaciones reales durante la Fase 0; el resto son abreviaturas esperadas
# del mismo esquema de ESPN, pendientes de confirmar con el barrido completo
# de los 20 rosters (ver reglas_puntaje.md, sección 7, punto 1).
POSITION_GROUP_MAP = {
    # Portero
    "G": "POR",
    # Defensas
    "D": "DEF",  # etiqueta genérica del endpoint de roster [Confirmado]
    "RB": "DEF", "LB": "DEF", "CD": "DEF", "CD-L": "DEF", "CD-R": "DEF",
    "CB": "DEF", "LWB": "DEF", "RWB": "DEF", "WB": "DEF",
    # Mediocampistas
    "M": "MED",  # etiqueta genérica del endpoint de roster [Confirmado]
    "AM": "MED", "AM-L": "MED", "AM-R": "MED",
    "CM": "MED", "CM-L": "MED", "CM-R": "MED",
    "LM": "MED", "RM": "MED", "DM": "MED", "CDM": "MED",
    # Delanteros
    "F": "DEL", "LF": "DEL", "RF": "DEL", "RCF": "DEL", "CF-L": "DEL", "CF-R": "DEL",
    "ST": "DEL", "LW": "DEL", "RW": "DEL",
}

UNKNOWN_POSITION_GROUP = "DESCONOCIDA"


# --- Colores de camiseta por equipo real (para la interfaz) -----------------
# ESPN expone `color`/`alternateColor` por equipo, pero `alternateColor`
# resultó estar mal — por defecto en negro para la mitad de la liga (ej.
# Atlético Nacional salía verde+negro en vez de verde+blanco). Se investigó
# cada equipo por separado (RSSSF, prensa deportiva, Wikipedia) en vez de
# confiar en ese campo. Llave = team_id real de ESPN (tabla `teams`).
TEAM_COLORS = {
    9761:  ("#0A2E6B", "#FFFFFF"),  # Alianza FC — azul marino y blanco
    8109:  ("#DA1A32", "#FFFFFF"),  # América de Cali — rojo y blanco
    6137:  ("#FFD400", "#1B5E20"),  # Atlético Bucaramanga — amarillo y verde (leopardo)
    4815:  ("#C60C30", "#001B5E"),  # Atlético Junior — rojo y azul marino
    5264:  ("#058C42", "#FFFFFF"),  # Atlético Nacional — verde y blanco
    5480:  ("#000000", "#FFFFFF"),  # Boyacá Chicó FC — negro y blanco (ajedrezado)
    6101:  ("#E4032E", "#000000"),  # Cúcuta Deportivo — rojo y negro
    5489:  ("#7A1F3D", "#FFC72C"),  # Deportes Tolima — vinotinto y oro
    2672:  ("#0EA83A", "#FFFFFF"),  # Deportivo Cali — verde y blanco
    5485:  ("#D2232A", "#003DA5"),  # Deportivo Pasto — rojo y azul
    5486:  ("#F7D117", "#D2232A"),  # Deportivo Pereira — amarillo y rojo
    4928:  ("#0A2E6B", "#E4032E"),  # Fortaleza CEIF — azul marino y rojo
    2690:  ("#D80028", "#0033A0"),  # Independiente Medellín — rojo y azul
    5488:  ("#E33439", "#FFFFFF"),  # Independiente Santa Fe — rojo y blanco
    7445:  ("#FFFFFF", "#000000"),  # Internacional de Bogotá — blanco y negro
    10309: ("#4FC3F7", "#FFFFFF"),  # Jaguares de Córdoba — celeste y blanco
    7915:  ("#FFFFFF", "#000000"),  # Llaneros FC — blanco y negro
    5484:  ("#003DA5", "#FFFFFF"),  # Millonarios — azul y blanco
    2919:  ("#FFFFFF", "#0B6E4F"),  # Once Caldas — blanco y verde
    9762:  ("#FFC72C", "#000000"),  # Águilas Doradas — dorado y negro
}
DEFAULT_TEAM_COLORS = ("#3a4666", "#3a4666")  # gris azulado, para equipos sin mapear

def map_position(position_raw):
    """Traduce una abreviatura de ESPN a grupo fantasy (POR/DEF/MED/DEL).

    "SUB" (suplente no ingresado, sin posición real asignada en ese partido)
    y cualquier abreviatura no vista devuelven DESCONOCIDA en vez de adivinar
    — mejor visible y ruidoso que un jugador mal clasificado en silencio.
    """
    if not position_raw:
        return UNKNOWN_POSITION_GROUP
    return POSITION_GROUP_MAP.get(position_raw.upper(), UNKNOWN_POSITION_GROUP)


# --- Tabla de puntos (reglas_puntaje.md, sección 4) --------------------------
POSITION_POINTS = {
    "POR": {"appearance_1_59": 1, "appearance_60": 2, "goal": 6, "assist": 3,
            "clean_sheet": 4, "yellow": -1, "red": -3, "own_goal": -2},
    "DEF": {"appearance_1_59": 1, "appearance_60": 2, "goal": 6, "assist": 3,
            "clean_sheet": 4, "yellow": -1, "red": -3, "own_goal": -2},
    "MED": {"appearance_1_59": 1, "appearance_60": 2, "goal": 5, "assist": 3,
            "clean_sheet": 1, "yellow": -1, "red": -3, "own_goal": -2},
    "DEL": {"appearance_1_59": 1, "appearance_60": 2, "goal": 4, "assist": 3,
            "clean_sheet": 0, "yellow": -1, "red": -3, "own_goal": -2},
}

# Cliente HTTP: identificación honesta + ritmo conservador. La API de ESPN no
# es pública/documentada (ver Fase 0); nos comportamos como buen ciudadano:
# una corrida por jornada, no polling agresivo, con pausa entre requests.
REQUEST_DELAY_SECONDS = 0.3
REQUEST_TIMEOUT_SECONDS = 25
USER_AGENT = (
    "FantasyLigaColombiana/0.1 (proyecto personal, no comercial; "
    "uso respetuoso de la API publica de ESPN)"
)
