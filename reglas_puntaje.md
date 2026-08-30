# Reglas de puntaje — Fantasy Liga BetPlay

Versión 1.0 · Fase 1 del MVP · Basado en la fuente de datos validada en la Fase 0 (API interna de ESPN, competición `col.1`).

Este documento define cómo se convierte una actuación real de un jugador en la Liga BetPlay en puntos de fantasy. Está inspirado en el sistema de Fantasy Premier League (FPL), pero cada regla fue adaptada — y en varios casos verificada en vivo contra la API — a los campos que **realmente** entrega ESPN para esta liga. Donde la verificación fue directa, se indica `[Confirmado]`. Donde se asume algo razonable pero no probado exhaustivamente, se indica `[Supuesto — validar en Fase 2]`.

---

## 1. Alcance

- Cubre una temporada/torneo a la vez (actualmente Clausura 2026). Apertura y Clausura se tratan como competiciones separadas si en el futuro se quiere sumar ambas.
- La unidad de puntaje es la **jornada** (matchday/fecha). Un jugador recibe un puntaje de jornada por cada partido de su equipo real en esa fecha (normalmente uno solo).
- La clave de cada registro de puntaje es `(jugador_id, partido_id, jornada)`, no `(jugador_id, jornada)` — esto importa si un jugador es transferido de un equipo real a otro a mitad de temporada: cada aparición se ata a su equipo real de ese partido, no a un equipo fijo.
- Jugadores que no fueron convocados o no entraron al campo: **0 puntos** esa jornada (no negativo).

## 2. Mapeo de posiciones

ESPN no expone un grupo de posición fantasy (portero/defensa/mediocampista/delantero) directamente; expone la posición táctica del jugador en el roster del equipo (`athlete.position.abbreviation`), que es más granular. Hay que agruparla.

**Importante:** para asignar la posición de un jugador (draft, reglas de plantilla, tabla de puntaje) se debe usar la posición del **roster del equipo** (`/teams/{id}/roster`), no la posición de esa alineación puntual en el resumen del partido — en el partido, un jugador suplente que no entró aparece con la etiqueta `SUB`, que no es una posición real.

`[Confirmado — Fase 2]`: se recorrieron los 20 rosters completos (650 jugadores) y los 18 partidos jugados hasta el 28-ago-2026. Hallazgo relevante: el endpoint de roster no usa las etiquetas tácticas granulares — usa un esquema genérico de solo 4 valores (`G`/`D`/`M`/`F`), que es en realidad **más simple y más limpio** como fuente de la posición fantasy que las etiquetas del resumen del partido. La tabla granular de abajo sigue existiendo (se ve en los resúmenes de partido) pero solo se usa como respaldo si un jugador no aparece en el roster maestro.

| Grupo fantasy | Roster del equipo (fuente principal) | Resumen de partido (respaldo, granular) |
|---|---|---|
| **POR** (Portero) | `G` `[Confirmado]` | `G` |
| **DEF** (Defensa) | `D` `[Confirmado]` | `RB` `LB` `CD` `CD-L` `CD-R` |
| **MED** (Mediocampista) | `M` `[Confirmado]` | `AM` `AM-L` `AM-R` `CM` `CM-L` `CM-R` `LM` `RM` `DM` |
| **DEL** (Delantero) | `F` `[Confirmado]` | `F` `LF` `RF` `RCF` `CF-L` `CF-R` |

2 de 650 jugadores no tienen posición asignada en el roster (probablemente lesionados de larga duración o fichajes recién anunciados sin ficha completa) — quedan sin puntaje hasta que ESPN les asigne una.

## 3. Minutos jugados (derivados, no vienen como campo directo)

ESPN no entrega `minutesPlayed`. Se deriva así, usando campos que sí están confirmados:

1. **Inicio:**
   - Titular (`starter: true`) → arranca en el minuto 0.
   - Suplente que ingresó → su minuto de entrada es el `clock` del evento de sustitución que aparece en el registro del jugador que **salió**, específicamente en `subbedOutFor.athlete.id` (identifica a quién entró) cruzado con `plays[].clock` de quien salió `[Confirmado — estructura verificada]`.
   - Suplente que nunca ingresó → 0 minutos, no puntúa.
2. **Fin:**
   - Si el jugador tiene `subbedOut: true` → su fin es el `clock` de su propio evento de sustitución (`plays[]` con `substitution: true`).
   - Si el jugador terminó el partido en cancha → fin = minuto final del partido (90', con el ajuste de tiempo añadido que indique el reloj del evento más cercano al pitido final; para el MVP se aproxima a 90 fijos, lo que puede subestimar 1–5 minutos en partidos con adición larga — aceptable para el MVP).
   - Si el jugador fue expulsado (`redCard: true` en algún elemento de `plays[]`) → su fin es el minuto de la expulsión, sin importar si "seguía en cancha" nominalmente.
3. `minutos = fin − inicio`, con piso en 0.
4. **Red de seguridad:** ESPN sí entrega `appearances` (0 o 1) como campo directo y confirmado. Si la derivación anterior falla o da un resultado inconsistente (p. ej. negativo), se usa como respaldo: `appearances = 1` sin más datos → se otorga el punto mínimo por jugar (1 pto), sin el bono de 60'+.

`[Supuesto — validar en Fase 2]`: no se confirmó si el jugador que **entra** de cambio también trae su propio registro de entrada en `plays[]`, o si esa información solo vive en el registro de quien **sale** (vía `subbedOutFor`). Se debe confirmar con un partido real antes de programar esta lógica; si falta, el emparejamiento por `subbedOutFor` alcanza igual porque ya contiene el `athlete.id` de quien entra.

## 4. Tabla de puntos

| Acción | POR | DEF | MED | DEL |
|---|---:|---:|---:|---:|
| Jugar entre 1 y 59 minutos | +1 | +1 | +1 | +1 |
| Jugar 60 minutos o más | +2 | +2 | +2 | +2 |
| Gol marcado | +6 | +6 | +5 | +4 |
| Asistencia | +3 | +3 | +3 | +3 |
| Portería en cero (ver 4.1) | +4 | +4 | +1 | 0 |
| Cada 2 goles recibidos (ver 4.2) | −1 | −1 | 0 | 0 |
| Cada 3 atajadas | +1 | — | — | — |
| Tarjeta amarilla | −1 | −1 | −1 | −1 |
| Tarjeta roja | −3 | −3 | −3 | −3 |
| Autogol | −2 | −2 | −2 | −2 |

Todos los insumos de esta tabla están `[Confirmado]` como campos existentes en la API: `totalGoals`, `goalAssists`, `yellowCards`, `redCards`, `ownGoals`, `saves`, `goalsConceded`.

### 4.1 Portería en cero

Se otorga si el jugador jugó **60 minutos o más** y su propio valor de `goalsConceded` en ese partido es **0**.

Se usa el `goalsConceded` del jugador, no el marcador final del equipo — verificado que ESPN calcula este campo **por jugador según su ventana real en cancha**, no como un total fijo por equipo. Prueba realizada: en Atlético Nacional 2–1 Deportivo Cali, dos laterales del mismo equipo (Nacional) mostraron `goalsConceded` distintos entre sí (0 y 1) dentro del mismo partido, lo que confirma que el dato ya viene ajustado por el tiempo en cancha de cada jugador — no hay que cruzarlo manualmente con el minuto del gol. `[Confirmado]`

### 4.2 Goles recibidos (POR y DEF)

Se usa directamente `goalsConceded` del jugador (mismo campo y misma verificación de 4.1): `floor(goalsConceded / 2)` puntos negativos. Aplica a cualquier jugador de POR o DEF que haya jugado al menos 1 minuto, sin importar si llegó a 60'.

### 4.3 Atajadas (solo POR)

`floor(saves / 3)` puntos. Campo `saves` `[Confirmado]`.

## 5. Multiplicador de capitán

No es parte del puntaje base del jugador — se aplica al calcular el puntaje del **equipo de un usuario** en la Fase 3 (duplica el puntaje del jugador marcado como capitán en esa jornada). Se documenta aquí solo como referencia porque es una regla de puntaje que el usuario reconocerá de FPL; su implementación vive en la lógica de equipos, no en la tabla de la sección 4.

## 6. Reglas de FPL que quedan fuera del MVP (y por qué)

| Regla de FPL | Motivo de exclusión |
|---|---|
| Puntos de bonificación (BPS) por partido | El BPS de FPL se calcula con ~40 métricas ponderadas (pases completados, duelos ganados, etc.) que la API de ESPN no expone de forma confiable a nivel de jugador para esta liga. Se puede revisar en una fase posterior si se cambia o complementa la fuente de datos. |
| Penal atajado / penal fallado | ESPN entrega `penaltyKickGoals`/`penaltyKickShots` solo a nivel de **equipo**, no de jugador. No hay forma confirmada de atribuir un penal a un jugador específico sin depender de parsear el texto libre de `keyEvents`, que no se verificó como confiable. Candidato a revisar en Fase 2 si se necesita. |
| Contribución defensiva (tackles + intercepciones + despejes) — regla añadida por FPL en temporadas recientes | Esos conteos solo están disponibles agregados por equipo en el boxscore, no por jugador. |
| Puntos por jugar de portero fuera de su arco / distribución | No aplica al fútbol colombiano de forma estándar en FPL tampoco; se omite por simplicidad. |

## 7. Validaciones pendientes antes de programar el pipeline (Fase 2)

Estas son las verificaciones puntuales que quedaron abiertas en esta fase y que conviene cerrar con un par de llamadas a la API antes de automatizar nada:

1. ~~Recorrer los 20 rosters y completar la tabla de la sección 2 sin huecos.~~ **Cerrado en Fase 2** — ver sección 2.
2. Confirmar el formato del `clock` en tiempo de adición (p. ej. `"45+2'"`) y cómo parsearlo a minuto entero. **Cerrado en Fase 2** — se parsea como `parte_entera + adición` (`45+2'` → 47); implementado y probado en `transform.parse_clock`.
3. Confirmar si el jugador que entra de cambio trae su propio evento de entrada en `plays[]`, o si basta con el emparejamiento vía `subbedOutFor` de quien sale (ver sección 3). **Cerrado en Fase 2** — el emparejamiento vía `subbedOutFor` del jugador que sale es suficiente y es lo que implementa el pipeline; no fue necesario depender del registro propio del que entra.
4. **Resuelto.** Ni ESPN (`calendarType: "day"`, sin campo `week`/`round`) ni la API pública de DIMAYOR exponen un número de jornada limpio. `jornadas.py` lo deriva agrupando partidos por fecha y por "un equipo no juega dos veces la misma jornada", con un piso de fecha (`config.CLAUSURA_2026_START = "2026-07-24"`, confirmado por prensa — El Espectador/Infobae) para que la numeración arranque siempre en el jugado real de la jornada 1 y no en lo que sea que se haya descargado primero. Se validó contra prensa: la jornada 1 calculada por el heurístico coincide exactamente con las fechas 24–27 de julio reportadas.

   Los partidos aplazados que **todavía no se han vuelto a jugar** no rompen nada — el pipeline ahora los guarda igual en `matches` con `status=STATUS_POSTPONED` y `jornada=NULL`, en vez de desaparecer del todo. El caso que sí necesita corrección manual es cuando un aplazado **se reprograma** para una fecha que cae cerca de la siguiente jornada sin chocar con ningún equipo de esa jornada todavía: el heurístico lo puede fusionar con la jornada equivocada (reproducido y confirmado en `tests/test_jornadas.py::test_aplazado_reprogramado_antes_de_la_siguiente_jornada_necesita_override`). Para esos casos existe `data/jornada_overrides.csv` (columnas `match_id,jornada`), que siempre tiene prioridad sobre el heurístico — se llena a mano cruzando contra el calendario oficial de DIMAYOR cuando ESPN confirme la nueva fecha del partido reprogramado. **Importante:** después de agregar una fila hay que volver a correr el pipeline y revisar la tabla `jornada, partidos, desde, hasta` (sección "Verificación" de este documento no aplica aquí, ver README) porque quitar un partido del conteo automático puede correr el número de las jornadas vecinas — no es un error, es cómo funciona el conteo secuencial, pero hay que confirmarlo visualmente cada vez.

   Nota aparte, no relacionada con aplazados: la jornada 1 real quedó en 9 partidos, no 10. Se investigó a fondo (ver `git log` / historial de esta sesión): Atlético Nacional y Boyacá Chicó no tienen ningún partido entre sí en el feed de ESPN en todo el rango junio–agosto, ni jugado ni aplazado — no es un hueco del heurístico, es un partido que DIMAYOR aparentemente nunca programó todavía para ese cruce (posible ajuste de calendario porque Nacional jugó la final del Apertura hasta el 8 de junio). No hay `match_id` que overridear porque el partido no existe en la fuente. Se deja como aviso visible (el pipeline lo marca) en vez de intentar adivinar una fecha.

## 8. Ejemplo de cálculo

Defensor central que juega los 90 minutos, marca un gol, recibe una tarjeta amarilla, y su equipo termina con `goalsConceded = 1` para él en ese partido:

```
+2   (60+ minutos)
+6   (gol, como DEF)
−1   (tarjeta amarilla)
+0   (goalsConceded = 1 → sin portería en cero)
−0   (floor(1/2) = 0 → sin descuento por goles recibidos)
─────
+7   puntos en esa jornada
```

Portero que juega los 90 minutos, hace 4 atajadas, y su equipo no recibe goles:

```
+2   (60+ minutos)
+4   (portería en cero)
+1   (floor(4/3) = 1, por atajadas)
─────
+7   puntos en esa jornada
```
