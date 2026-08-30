#!/usr/bin/env python
"""
Actualiza la base de datos de la Liga BetPlay: equipos, plantillas,
partidos (jugados y programados), estadísticas por jugador y puntajes de
fantasy. También numera la próxima jornada aunque todavía no se haya
jugado (usa --days-ahead), para poder abrirla y que la gente arme su
alineación con anticipación — ver reglas_equipos.md §5.

Uso típico (todo lo jugado hasta hoy + 21 días de partidos programados):
    python scripts/update_data.py

Rango explícito:
    python scripts/update_data.py --from 20260801 --to 20260828

Reprocesar aunque ya existan en la base (por si se corrigieron datos):
    python scripts/update_data.py --force
"""
import argparse
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from fantasy_liga import config, db, pipeline
from fantasy_liga.espn_client import EspnClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="date_from", default=None, help="YYYYMMDD")
    parser.add_argument("--to", dest="date_to", default=None, help="YYYYMMDD")
    parser.add_argument("--days-back", type=int, default=None,
                         help="Si no se pasa --from, cuántos días atrás mirar. "
                              "Por defecto no se usa: se arranca desde el inicio "
                              "del torneo (config.CLAUSURA_2026_START) para que la "
                              "numeración de jornadas nunca quede corrida — pásalo "
                              "solo para una actualización incremental rápida cuando "
                              "ya se sabe que las jornadas anteriores están completas.")
    parser.add_argument("--days-ahead", type=int, default=21,
                         help="Además de lo ya jugado, cuántos días hacia adelante mirar "
                              "para traer los partidos programados de la próxima jornada "
                              "(default: 21 — alcanza para tener siempre la jornada que "
                              "sigue numerada y lista para abrir, ver reglas_equipos.md §5)")
    parser.add_argument("--db", default=config.get_database_dsn(),
                         help="Ruta SQLite o, si está DATABASE_URL en el entorno, ese Postgres")
    parser.add_argument("--force", action="store_true",
                         help="Reprocesa partidos aunque ya existan en la base")
    parser.add_argument("--skip-rosters", action="store_true",
                         help="No actualiza equipos/plantillas (ahorra ~21 requests)")
    parser.add_argument("--no-cache", action="store_true",
                         help="No guarda copia cruda de las respuestas en data/raw/matches")
    parser.add_argument("--export-csv", action="store_true",
                         help="Exporta un CSV por jornada a data/jornadas/")
    args = parser.parse_args()

    today = dt.datetime.now(dt.timezone.utc)
    date_to = args.date_to or (today + dt.timedelta(days=args.days_ahead)).strftime("%Y%m%d")
    if args.date_from:
        date_from = args.date_from
    elif args.days_back is not None:
        date_from = (today - dt.timedelta(days=args.days_back)).strftime("%Y%m%d")
    else:
        # Sin --from ni --days-back: se escanea desde el inicio del torneo.
        # Es 1 sola llamada al scoreboard sin importar el rango — no cuesta
        # más — y evita que la numeración de jornadas quede corrida si
        # alguien corre el script sin pensarlo (ver reglas_puntaje.md §7.4).
        date_from = config.CLAUSURA_2026_START.replace("-", "")

    conn = db.get_conn(args.db)
    db.init_schema(conn)
    client = EspnClient()

    if not args.skip_rosters:
        print("Actualizando equipos y plantillas...")
        _, players, unknown = pipeline.refresh_teams_and_players(client, conn)
        print(f"  {len(players)} jugadores en {len(set(p['team_id'] for p in players))} equipos.")
        if unknown:
            print(f"  Aviso: posiciones sin mapear en config.POSITION_GROUP_MAP: {unknown}")

    print(f"Descargando partidos finalizados entre {date_from} y {date_to}...")
    cache_dir = None if args.no_cache else "data/raw/matches"
    summary = pipeline.ingest_date_range(
        client, conn, date_from, date_to, force=args.force, cache_dir=cache_dir,
    )
    print(f"  Procesados: {summary['processed']}")
    print(f"  Omitidos (aún no finalizados/aplazados): {summary['skipped_not_final']}")
    print(f"  Omitidos (ya estaban en la base): {summary['skipped_cached']}")
    if summary["jornada_warnings"]:
        print("  Avisos de asignación de jornada (revisar data/jornada_overrides.csv):")
        for w in summary["jornada_warnings"]:
            print(f"    - {w}")

    if args.export_csv:
        exported = db.export_all_jornadas_csv(conn, out_dir="data/jornadas")
        print(f"CSVs exportados para {len(exported)} jornadas en data/jornadas/")

    conn.close()


if __name__ == "__main__":
    main()
