# Fantasy Liga Colombiana (BetPlay) — MVP

Fantasy football para la Liga BetPlay Dimayor. Arquitectura: **pipeline de
datos → lógica de negocio → interfaz**, la misma que el proyecto de
predicción NFL en el que se basa este.

## Estado del proyecto

- ✅ **Fase 0** — Fuente de datos validada: API interna (no documentada) de
  ESPN, `col.1`. Ver el resumen entregado en el chat para el comparativo
  contra API-Football, Sportmonks, Sofascore/FBref y la web oficial de
  DIMAYOR.
- ✅ **Fase 1** — Reglas de puntaje: [reglas_puntaje.md](reglas_puntaje.md).
- ✅ **Fase 2** — Pipeline de datos. Probado contra datos reales: 650
  jugadores / 20 equipos, 49 partidos del Clausura 2026 a la fecha.
- ✅ **Fase 3** — Usuarios, equipos, ligas privadas, transferencias:
  [reglas_equipos.md](reglas_equipos.md). Probado de punta a punta contra
  la base real (`scripts/demo_fase3.py`).
- ✅ **Fase 4** — Interfaz web local (`web/`). Probada con Playwright contra
  datos reales: armar equipo, alineación con capitán, puntaje por jornada y
  ligas privadas, todo funcionando e interactivo.
- 🔧 **Fase 5** — Automatización + despliegue (en curso). Ver "Despliegue"
  más abajo.

## Identidad visual

Cada jugador muestra su bandera de país (viene de ESPN, capturada al
actualizar plantillas) y el escudo real de su equipo (`teams.logo_url`,
también de ESPN). Si el escudo no carga, cae automáticamente a un círculo
partido a la mitad con los dos colores del equipo — esos colores **no**
salen del campo `alternateColor` de ESPN (ese campo resultó estar mal, por
defecto en negro para la mitad de la liga); se investigó cada uno de los
20 equipos por separado y quedaron a mano en `config.TEAM_COLORS`. El logo
de la Liga BetPlay está en `web/static/img/liga_betplay_logo.png`
(descargado una vez, no enlazado en vivo).

## Correr la interfaz web

```bash
python web/app.py               # sirve en http://127.0.0.1:5000
python web/app.py --port 5050    # otro puerto, si el 5000 está ocupado
```

Necesita que `data/fantasy.db` ya tenga jugadores (correr primero
`scripts/update_data.py` de la Fase 2). Entrar es solo dar un correo y un
nombre — **no hay contraseña**, es una decisión de alcance para jugar entre
amigos, no para exponerlo tal cual sin revisar seguridad. Esto es para
correrlo en tu compu mientras trabajás en el proyecto; para que tus amigos
entren sin que la tengas prendida, ver "Despliegue" más abajo.

Páginas: `/equipo` (armar plantilla o hacer transferencias si ya tienes
una), `/alineacion` (11 titulares + capitán/vice de la jornada abierta),
`/jornada` (puntaje real jugador por jugador de cualquier jornada),
`/liga` (crear/unirse a una liga privada y ver la tabla de posiciones),
`/admin` (abrir la próxima jornada para que la gente arme su alineación, y
cerrarla cuando se jueguen sus partidos para calcular puntos — sin esto,
nadie puede tocar su alineación; ver reglas_equipos.md §5).

**Antes de abrir una jornada por primera vez**, corré
`python scripts/update_data.py` — desde la Fase 4 también trae los
partidos *programados* (no solo los jugados), así la próxima jornada
queda numerada y lista para abrirse antes de que se juegue de verdad.

## Despliegue

Para que tus amigos entren desde una URL real sin que tu compu esté
prendida, la app corre en [Render](https://render.com) (gratis) con la
base de datos en [Neon](https://neon.tech) (Postgres gratis para
siempre). SQLite no sirve acá — ningún hosting gratis con disco
persistente sigue existiendo en 2026 (Render y Fly.io lo sacaron de sus
planes gratis) — así que en producción `db.py` habla con Postgres en vez
de con el archivo local; en tu compu, sin nada configurado, sigue siendo
SQLite exactamente igual que siempre (`db.get_conn` detecta cuál es cuál
por el connection string que recibe).

**Por qué la actualización automática no vive en GitHub Actions
directamente:** si el pipeline corriera en un runner de GitHub y
commiteara la base actualizada al repo, cada corrida **borraría** los
equipos, ligas y alineaciones que tus amigos armaron entre una corrida y
la otra — esos datos solo existen en la base desplegada, no en git. En
vez de eso, GitHub Actions solo golpea un endpoint (`/api/admin/sync`) de
la app ya corriendo; la app hace el trabajo puertas adentro, escribiendo
directo en su propia base — así los datos de referencia (partidos,
precios) se actualizan sin tocar nada de lo que armaron los usuarios.

### 1. Crear la base en Neon

1. Cuenta gratis en [neon.tech](https://neon.tech) (sin tarjeta).
2. Crear un proyecto — el nombre no importa.
3. Copiar el **connection string** (empieza con `postgresql://`) — lo vas
   a necesitar en el paso siguiente.

### 2. Desplegar en Render

1. Cuenta en [render.com](https://render.com), conectada a tu GitHub.
2. **New → Blueprint**, elegí este repositorio — Render lee `render.yaml`
   y arma el servicio solo.
3. Cuando pida la variable `DATABASE_URL`, pegá el connection string de
   Neon del paso anterior. `FANTASY_SECRET_KEY` y `SYNC_SECRET` los genera
   Render solo (no hay que tocarlos).
4. Al terminar el primer deploy, la URL pública queda como
   `https://fantasy-liga-betplay.onrender.com` (o el nombre que hayas
   puesto). Esa es la URL que le pasás a tus amigos.
5. **Importante:** en el dashboard de Render, copiá el valor que le tocó a
   `SYNC_SECRET` (Environment → SYNC_SECRET) — lo necesitás en el paso 3.

El plan free de Render "duerme" el servicio tras ~15 minutos sin tráfico
y tarda unos segundos en despertar con la primera visita después de eso
— normal, no es una falla.

### 3. Automatizar la actualización de datos

En GitHub: **Settings → Secrets and variables → Actions**, agregar dos
secrets del repositorio:

- `APP_URL`: la URL de Render del paso anterior (sin `/` al final).
- `SYNC_SECRET`: el mismo valor que copiaste del dashboard de Render.

Con eso, [.github/workflows/sync.yml](.github/workflows/sync.yml) llama a
`/api/admin/sync` cada 6 horas — trae partidos y plantillas nuevos y
recalcula precios, igual que `scripts/update_data.py` pero corriendo
dentro de la app desplegada. También podés dispararlo a mano desde la
pestaña **Actions** del repo ("Run workflow"), o desde el botón
"Sincronizar ahora" en `/admin` una vez logueado.

Abrir y cerrar jornadas (`/admin`) sigue siendo una acción manual — ver
reglas_equipos.md §5 y §8 para el porqué de esa decisión.

## Instalación

```bash
pip install -r requirements.txt
```

## Uso

```bash
# Actualización incremental (últimos 10 días, no repite partidos ya guardados)
python scripts/update_data.py

# Rango explícito + exportar un CSV por jornada
python scripts/update_data.py --from 20260801 --to 20260828 --export-csv

# Forzar reprocesamiento (por si ESPN corrigió datos de un partido ya guardado)
python scripts/update_data.py --force

# Ver todas las opciones
python scripts/update_data.py --help
```

Corre los tests (no necesitan red, usan fixtures):

```bash
python -m pytest tests/ -v
```

## Estructura

```
src/fantasy_liga/
  config.py         # liga/temporada, mapeo de posiciones, tabla de puntos
  espn_client.py     # cliente HTTP sobre la API de ESPN
  transform.py       # JSON crudo -> filas planas + derivación de minutos
  scoring.py          # aplica la tabla de puntos de reglas_puntaje.md
  jornadas.py          # agrupa partidos en jornadas (ESPN no da ese número)
  db.py                 # esquema + upserts idempotentes (SQLite local, Postgres en prod)
  pipeline.py            # orquesta todo lo anterior (Fase 2)
  pricing.py              # genera el precio de cada jugador (reglas_equipos.md §2)
  teams.py                 # usuarios + validación de plantillas (§1-2)
  lineups.py                # alineación titular, capitán, puntaje de equipo (§3-4)
  transfers.py                # transferencias entre jornadas (§5)
  leagues.py                   # ligas privadas + tabla de posiciones (§6-7)
  jornada_admin.py              # abrir/cerrar jornadas (§5)
web/
  app.py              # Flask: rutas HTML + API JSON, envuelve src/fantasy_liga
  templates/           # login, equipo, alineación, jornada, liga (Jinja2)
  static/css/style.css  # sistema de diseño (dark, con acento dorado)
  static/js/*.js          # interactividad de cada página (fetch a la API)
scripts/
  update_data.py     # CLI de la Fase 2
  demo_fase3.py       # prueba de extremo a extremo de la Fase 3 con datos reales
tests/                # unitarios, sin red (fixtures a mano + los ejemplos
                       # de reglas_puntaje.md/reglas_equipos.md, para que
                       # documento y código nunca se desincronicen sin que
                       # un test lo note)
.github/workflows/
  sync.yml            # cron cada 6h: llama /api/admin/sync en Render (Fase 5)
  tests.yml            # corre pytest en cada push
render.yaml           # blueprint de despliegue (ver "Despliegue")
data/
  fantasy.db              # SQLite, se crea al correr el pipeline (no versionado)
  raw/matches/*.json       # copia cruda de cada resumen de partido descargado
  jornadas/jornada_NN.csv  # export legible por jornada
  jornada_overrides.csv    # opcional: match_id,jornada — para corregir a mano
                            # los casos que el heurístico de jornadas no
                            # resuelva bien (partidos aplazados, típicamente)
```

## Esquema de la base de datos

**Fase 2** — `teams` · `players` (posición ya agrupada en POR/DEF/MED/DEL)
· `matches` (con `jornada`) · `player_match_stats` (minutos derivados +
stats crudas de ESPN) · `player_match_points` (puntos + desglose en JSON).

**Fase 3** — `users` · `player_prices` · `fantasy_teams` ·
`fantasy_team_squad` (plantilla de 15) · `fantasy_team_lineup` (11
titulares + capitán por jornada) · `transfers_log` · `team_points`
(puntaje final por jornada, materializado al cerrarla) · `leagues` ·
`league_members` · `jornada_status` (abierta/cerrada, administrado a mano).

## Cosas a tener presentes (heredadas de las Fases 0–2)

- **La fuente es una API no documentada.** Uso respetuoso: el cliente pausa
  entre requests y se identifica con un User-Agent propio. Antes de exponer
  esto públicamente (no solo entre amigos), vale la pena migrar a
  API-Football (~$19/mes) — la capa `espn_client.py` está aislada
  justamente para que ese cambio no toque el resto del pipeline.
- **La jornada es derivada, no viene de la fuente.** `jornadas.py` agrupa
  partidos por fecha con un heurístico documentado, anclado a la fecha real
  de inicio del Clausura 2026 (24-jul, confirmada por prensa) para que la
  numeración nunca arranque corrida. Los aplazados que aún no se juegan
  quedan visibles en `matches` con `jornada=NULL`. Cuando un aplazado se
  reprograma y el heurístico lo fusiona con la jornada equivocada (caso
  real, cubierto por test), se corrige a mano en
  `data/jornada_overrides.csv` — después de cada fila nueva, volver a
  correr el pipeline y revisar la tabla de conteo por jornada, porque quitar
  un partido del conteo automático puede correr el número de las vecinas.
  Detalle completo en `reglas_puntaje.md`, sección 7.4.
- **2 de 650 jugadores no tienen posición** en el roster de ESPN (probable
  lesión de larga duración o ficha incompleta) — quedan sin puntaje hasta
  que ESPN les asigne una.
